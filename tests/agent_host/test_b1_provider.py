"""Synthetic identities, independent settlement, upper bounds and business errors."""
from functools import partial
import os

import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from ai_chem_agent import Stop, bounds, provider
from ai_chem_agent.adapter import envelope
from ai_chem_agent.campaign import Campaign, TEST_CAPS
from ai_chem_agent.fixtures import Fixture
from ai_chem_agent.ledger import Ledger
from ai_chem_agent.profiles import MODELS, Usage, scenarios, prices
from ai_chem_agent.transport import IsolatedHTTP, Reply

MODEL = MODELS[0]


class Change(Fixture):
    def __init__(self, modify, status=200, n=1):
        super().__init__('resources RESOURCES')
        self.modify,self.status,self.n=modify,status,n

    def send(self,*args):
        reply=super().send(*args)
        if self.count != self.n:
            return reply
        data=loads(reply.raw)
        self.modify(data)
        self.prefix[-2:]=data['output']
        return Reply(self.status, canonical(data), reply.request_id)


def slot(campaign,client):
    return campaign.execute(campaign.order[48],transport=client)[0]


def test_provenance_includes_the_full_wire(campaign):
    wires=[]
    class Collect(Fixture):
        def send(self,body,*args):
            wires.append(body)
            return super().send(body,*args)
    result=slot(campaign,Collect('resources RESOURCES'))
    later=loads(wires[-1])
    assert later['instructions'] and later['tools'] and later['text']['format']['schema']
    assert [v.get('type') for v in later['input'][-3:]]==['reasoning','function_call','function_call_output']
    with campaign.ledger.tx() as db:
        records=db.execute('SELECT snapshot,amount FROM pricing JOIN charges ON charges.id=charge ORDER BY seq').fetchall()
    assert len(records)==2
    for row,wire in zip(records,wires):
        obj=loads(row[0])
        b=obj['basis']
        assert b['synthetic_byte_count']==len(wire) and b['request_sha256']==sha256(wire)
        assert b['mode']=='SYNTHETIC' and b['maximum_output_tokens']==4096
        assert b['verified_input_tokens'] is b['conservative_input_bound'] is b['provider_overhead'] is None
        assert obj['price']['version']==prices(MODEL)['version']
        assert obj['reserved_cost_nusd']>=row[1]
    assert result['actual_cost'] is None and sum(r[1] for r in records)==result['settled_nusd']


def test_bound_modes_and_reviewed_ceiling(monkeypatch):
    b=bounds.describe(b'{}',1)
    assert b.mode=='ESTIMATE_ONLY' and b.conservative_input_bound is None
    with pytest.raises(Stop,match='SYNTHETIC_ONLY'):
        bounds.reservation(MODEL,b)
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        bounds.verified_bound(b'{}',MODEL)
    for limit,included in ((900000,True),(500000,False),(500000,True)):
        c=bounds.Ceiling(MODEL,limit,4096,included,'synthetic-limit')
        monkeypatch.setattr(bounds,'VERIFIED_CEILINGS',(c,))
        if limit==500000 and included:
            verified=bounds.verified_bound(b'{}',MODEL)
            assert verified.mode=='VERIFIED_BOUND' and verified.conservative_input_bound==limit
            with pytest.raises(Stop,match='SYNTHETIC_ONLY'):
                bounds.reservation(MODEL,verified)
        else:
            with pytest.raises(Stop):
                bounds.verified_bound(b'{}',MODEL)


@pytest.mark.parametrize('model',MODELS)
def test_long_whole_request_including_cache(model):
    for n in (271999,272000,272001):
        general,cached,output,w30,w12=prices(model)['short' if n<=272000 else 'long']
        assert Usage(n,25,100,24,10,30).cost(model)==(
            general*(n-140)+100*cached+25*output+w30*10+w12*30)


def test_four_forecasts():
    assert [a['total'] for a in scenarios().values()]==['15.984','31.968','63.936','95.904']


@pytest.mark.parametrize('reported,reason',[
    (MODEL+'-2030-01-01','MODEL_REVISION_UNVERIFIED'),
    (MODEL+'-test','MODEL_REVISION_UNVERIFIED'), (MODEL+'a','MODEL_MISMATCH'),
    (MODELS[2],'MODEL_MISMATCH'), ('other','MODEL_MISMATCH'),
    (None,'MODEL_INVALID'), (123,'MODEL_INVALID')])
def test_unknown_return_preserves_unpriced_usage(campaign,reported,reason):
    def change(data):
        if reported is None:
            data.pop('model')
        else:
            data['model']=reported
    r=slot(campaign,Change(change))
    assert r['failure_category']==reason and r['cost_status']=='USAGE_UNKNOWN'
    assert not r['actual_tools'] and r['estimated_nusd'] is None
    with campaign.ledger.tx() as db:
        assert loads(db.execute('SELECT unpriced_usage FROM pricing').fetchone()[0])['outputs']==128


def test_exact_and_synthetic_snapshot_drift(campaign,monkeypatch):
    revision=provider.Revision(MODEL,'offline-snapshot','only-test')
    monkeypatch.setattr(provider,'REVISIONS',(revision,))
    assert provider.identify(MODEL,MODEL)['verified_snapshot_id'] is None
    info=provider.identify(MODEL,revision.snapshot)
    assert info['verified_snapshot_id']==revision.snapshot and info['verified_mapping_version']=='only-test'
    r=slot(campaign,Change(lambda data:data.update(model=revision.snapshot),n=2))
    assert r['failure_category']=='MODEL_CHANGED' and r['settled_nusd']>0
    assert campaign.ledger.totals()=={'SETTLED':r['settled_nusd']}


@pytest.mark.parametrize('modify,unknown',[
    (lambda b:b.update(reasoning={'effort':'high'}),False),
    (lambda b:b.update(service_tier='fast'),True),
    (lambda b:b.update(prompt_cache_retention='novel'),True),
    (lambda b:b.update(modalities=['audio']),True),
    (lambda b:b.update(output=[]),False),
    (lambda b:b['usage'].pop('output_tokens_details'),True)])
def test_protocol_and_cost_are_separate(campaign,modify,unknown):
    result=slot(campaign,Change(modify))
    assert result['failure_category'] and not result['actual_tools']
    assert (result['estimated_nusd'] is None)==unknown
    assert (result['settled_nusd']>0) != unknown


@pytest.mark.parametrize('status,code,kind,reason',[
    (400,None,None,'BAD_REQUEST'),(401,None,None,'AUTH'),(403,None,None,'AUTH_FORBIDDEN'),
    (404,'model_not_found',None,'MODEL_UNAVAILABLE'),(400,'unsupported_model',None,'MODEL_UNSUPPORTED'),
    (429,'rate_limit_exceeded','requests','RATE_LIMIT'),
    (429,'rate_limit_exceeded','tokens','TOKEN_RATE_LIMIT'),
    (429,'credit_balance_exhausted','requests','CREDIT_EXHAUSTED'),
    (429,'insufficient_quota',None,'QUOTA'),(429,'billing_hard_limit_reached',None,'BILLING_LIMIT'),
    (500,None,None,'PROVIDER'),(503,None,None,'SERVICE_UNAVAILABLE'),
    (429,'unknown_code',None,'PROVIDER_UNKNOWN')])
def test_provider_vocabulary(status,code,kind,reason):
    error=dict(type=kind,code=code,message='PRIVATE_TEST')
    with pytest.raises(Stop) as exc:
        envelope(Reply(status,canonical(dict(error=error)),'req'),MODEL)
    assert str(exc.value)==reason


@pytest.mark.parametrize('billable',[True,False])
def test_credit_hold_survives_restart(campaign,billable):
    def modify(data):
        data.update(error={'code':'credit_balance_exhausted'})
        if not billable:
            data.pop('usage')
    db=campaign.ledger
    campaign.execute(campaign.order[12])
    pending=db.claim(campaign.order[13][0],'parallel')
    key=db.reserve(pending,1,0,100)
    result=slot(campaign,Change(modify,429))
    assert result['failure_category']=='CREDIT_EXHAUSTED'
    assert (result['estimated_nusd'] is not None)==billable
    fresh=Campaign(Ledger(db.root,TEST_CAPS))
    assert fresh.resume()['hold_reason']=='CREDIT_EXHAUSTED'
    assert len(fresh.results())==2 and fresh.status()['unclaimed']==381
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        db.start(key)


def isolated(mode):
    if mode=='abort':
        os._exit(17)
    if mode=='connect':
        raise ConnectionRefusedError
    if 'EI_B1_SENTINEL' in os.environ:
        raise RuntimeError
    raise TimeoutError


@pytest.mark.parametrize('mode,reason',[('abort','TRANSPORT'),('connect','CONNECTION'),('env','TIMEOUT')])
def test_child_does_not_inherit_or_survive(mode,reason,monkeypatch):
    monkeypatch.setenv('EI_B1_SENTINEL','synthetic')
    client=IsolatedHTTP(partial(isolated,mode))
    with pytest.raises(Stop,match=reason):
        client.send(b'{}',5,lambda:False)
    assert client.outstanding is None


def test_bad_json():
    with pytest.raises(Stop,match='BAD_JSON'):
        envelope(Reply(200,b'{','req'),MODEL)
