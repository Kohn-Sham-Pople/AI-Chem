"""Independent release expectations. No real approval or billable transport."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal, localcontext
import time

import pytest

from ai_chem_agent import Stop, tariff_evidence as evidence
from ai_chem_agent.profiles import MODELS, Usage, maximum, nano
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import (digest, fixture_grant, scope, tariff, generation_ceiling,
                                        LIVE_OPERATIONS)
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_report import plan, reconcile
from ai_chem_agent.smoke_wire import (Question, Replica, wire, count_receipt, generation_bound)
from ai_chem_agent.transport import COUNT
from ai_chem_input.config import loads

# Official column order, Standard in nUSD per token.
EXPECTED = {
    'gpt-6-luna': ((100,500,10,125,250),(200,750,20,250,500)),
    'gpt-6.1-terra': ((1000,5000,50,1250,2500),(2000,7500,100,2500,5000)),
    'gpt-6.2-sol': ((2000,10000,100,2500,5000),(4000,15000,200,5000,10000)),
    'gpt-6.3-astra': ((8000,40000,400,10000,20000),(16000,60000,800,20000,40000)),
}
NOW = 1798372800
CTX = scope('a'*40)
MODEL = MODELS[0]


@pytest.mark.parametrize('model',EXPECTED)
@pytest.mark.parametrize('inputs',[271999,272000,272001])
def test_reviewed_prices_and_entire_request_threshold(model,inputs):
    row = tariff(model,NOW,False)
    assert row.billable_input_ceiling is None and row.bound_evidence is None
    card = evidence.CARDS[model]
    assert card['reviewed']=='2026-12-27' and card['currency']=='USD'
    assert card['service_tier']=='default' and card['unit']=='1000000 tokens'
    assert card['source_sha256']!=row.pricing_evidence
    for band,expected in zip(('short','long'),EXPECTED[model]):
        assert tuple(Decimal(x)*1000 for x in card[band])==expected
    i,o,c,w,z=EXPECTED[model][inputs>272000]
    assert Usage(inputs,23,cached=inputs-8,reasoning=22,write30=2,write12=3).cost(model)==(
        3*i+23*o+(inputs-8)*c+2*w+3*z)
    assert maximum(model,inputs,23)==inputs*z+23*o


@pytest.mark.parametrize('value,result',[('0.0000000001',1),('0.000000001',1),
                                          ('0.10000000001',100000001),('5.00000000001',5000000001)])
def test_nano_rounds_up_under_reduced_decimal_precision(value,result):
    with localcontext() as ctx:
        ctx.prec=4
        assert nano(value)==result


@pytest.mark.parametrize('field,bad',[('short',[-1]*5),('long',[True]*5),('tier','Flex'),
                                      ('currency','EUR'),('short_through',272001),('source','')])
def test_tariff_tampering_independent_of_fee(monkeypatch,field,bad):
    cards=deepcopy(evidence.CARDS)
    cards[MODEL][field]=bad
    monkeypatch.setattr(evidence,'CARDS',cards)
    with pytest.raises(Stop,match='PRICE_EVIDENCE'):
        tariff(MODEL,NOW,False)
    assert evidence.count_fee_usd()==Decimal('0')


def test_no_unsupported_tariff_or_cache_assumption():
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        evidence.price_pin('other')
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        evidence.price_pin(MODEL,'priority')
    with pytest.raises(Stop,match='USAGE_UNKNOWN'):
        Usage(100,10,cached=90,write12=30)
    with pytest.raises(Stop,match='TOKEN_LIMIT'):
        maximum(MODEL,8192,None)
    with pytest.raises(Stop,match='USAGE_UNKNOWN'):
        Usage(32,10,reasoning=11)


def test_separate_free_count_and_missing_generation_evidence(monkeypatch):
    assert tuple(EXPECTED)==MODELS and not LIVE_OPERATIONS
    assert evidence.count_fee_usd()==Decimal('0')
    for m in EXPECTED:
        row=tariff(m,NOW,False)
        assert row.count_fee==0
        with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
            generation_ceiling(row,8192,False)
        with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
            generation_ceiling(replace(row,billable_input_ceiling=922000,bound_evidence='0'*64),1,False)
    monkeypatch.setattr(evidence,'OUTPUT',None)
    with pytest.raises(Stop,match='OUTPUT_BOUND_UNVERIFIED'):
        tariff(MODEL,NOW,False)
    assert tariff(MODEL,NOW,False,count_only=True).count_fee==0
    monkeypatch.setattr(evidence,'COUNT',dict(evidence.COUNT,fee_usd='1'))
    with pytest.raises(Stop,match='COUNT_TARIFF_UNVERIFIED'):
        tariff(MODEL,NOW,False,count_only=True)
    assert evidence.price_pin(MODEL)


def test_comparison_scenario_does_not_authorize():
    p=plan(CTX)
    assert p['generation_cost_bound']=='UNVERIFIED' and p['budget_nusd']==0
    assert p['budget_reservation_permitted'] is p['live_api_approval'] is False
    assert p['example']['basis']=='ESTIMATE_ONLY'
    assert p['example']['generation_nusd']==3694080000
    assert p['example']['count_requests']==56 and p['example']['generation_requests']==52


@pytest.fixture
def db(tmp_path):
    create_private(tmp_path/'offline')
    return Journal(tmp_path/'offline',CTX,True)


def count_scope():
    return replace(fixture_grant(CTX,NOW),models=(MODEL,),operation='COUNT_ONLY',stages=('S1',),
                   total_limit=0,daily_limit=0,request_limit=0,model_limits=(0,),
                   max_counts=1,max_requests=1,max_generations=0)


def test_count_scope_zero_budget_authorization_and_isolation(db):
    g=count_scope()
    client=Replica()
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        Stage(db,None,client)
    with pytest.raises(Stop,match='APPROVAL_SCOPE'):
        Stage(db,g,client,wall=lambda:NOW).run(MODEL,'S2')
    with pytest.raises(Stop,match='COUNT_ONLY'):
        g.permits('generation','S1')
    assert not db.read().steps
    Stage(db,g,client,wall=lambda:NOW).run(MODEL,'S1')
    t=reconcile(db)['totals']
    assert t['token_count_requests']==1 and t['generation_requests']==0 and t['reserved_nusd']==0
    assert db.read().calls[0]['cost_status']=='SETTLED'
    with pytest.raises(Stop,match='COUNT_ONLY'):
        db.record('RESERVE',db.read().steps[0]['attempt'],NOW,grant=g,category='generation')


@pytest.mark.parametrize('changes',[dict(stages=('S1','S2')),dict(max_generations=1),
                                     dict(stages=('S3',)),dict(model_limits=(1,)),
                                     dict(operation='GENERATION'),dict(total_limit=1)])
def test_no_count_escalation(changes):
    with pytest.raises(Stop,match='APPROVAL_SCOPE|LIMITS'):
        replace(count_scope(),**changes).verify(CTX,NOW,True)


def pair_and_receipt():
    q=Question('S3','U2',MODEL,1024)
    try:
        pair=q.build()
        client=Replica()
        client.begin('U2')
        price=tariff(MODEL,NOW,True)
        receipt=count_receipt(pair,client.send(COUNT,pair.count,1,lambda:False),MODEL,price)
        return pair,receipt,price
    finally:
        q.conv.close()


@pytest.mark.parametrize('field',['tools','input','instructions','model','reasoning','tool_choice',
                                  'text','parallel_tool_calls','truncation','max_output_tokens'])
def test_count_payload_must_match_even_before_receipt(field):
    pair,receipt,_=pair_and_receipt()
    count=loads(pair.count)
    assert receipt['common']==digest(count)
    if field=='tools':
        count['tools'][0]['parameters']['additionalProperties']=True
    else:
        count[field]='changed'
    with pytest.raises(Stop,match='COUNT_BINDING'):
        _=replace(pair,count=wire(count)).binding


@pytest.mark.parametrize('field,value',[('background',True),('service_tier','fast'),
                                         ('prompt_cache_retention','12h'),('stream',True),
                                         ('previous_response_id','response'),('store',True)])
def test_unreviewed_features_blocked(field,value):
    pair,_,_=pair_and_receipt()
    data=loads(pair.create)
    data[field]=value
    with pytest.raises(Stop,match='COUNT_BINDING'):
        _=replace(pair,create=wire(data)).binding


def test_stale_even_when_both_mutated_and_count_only_cannot_generate():
    pair,r,t=pair_and_receipt()
    grant=fixture_grant(CTX,NOW)
    count,create=loads(pair.count),loads(pair.create)
    count['instructions']=create['instructions']='changed'
    changed=replace(pair,count=wire(count),create=wire(create))
    with pytest.raises(Stop,match='COUNT_BINDING'):
        generation_bound(changed,r,grant,t,True,NOW)
    with pytest.raises(Stop,match='COUNT_ONLY'):
        generation_bound(pair,r,count_scope(),t,True,NOW)


def test_generation_reservation_and_replayed_settlement(db):
    g=replace(fixture_grant(CTX,NOW),operation='GENERATION',stages=('S2',))
    observed=[]
    def before_send(state):
        if state=='SENDING':
            row=db.read().calls[-1]
            observed.append((row['category'],row['reserved_maximum_cost'],row['dispatch']))
    Stage(db,g,Replica(),wall=lambda:NOW,checkpoint=before_send).run(MODEL,'S2')
    assert observed==[('count',0,'POSSIBLE'),('generation',2048*250+1024*500,'POSSIBLE')]
    before=db.read()
    values=before.results[2].copy()
    for k in ('event','at','attempt'):
        del values[k]
    db.record('RESULT',before.steps[0]['attempt'],NOW+1,**values)
    assert db.read().tip==before.tip
    values['actual_usage_cost']=0
    with pytest.raises(Stop,match='REPLAY'):
        db.record('RESULT',before.steps[0]['attempt'],NOW+1,**values)


def test_simultaneous_reservations_and_restart(db):
    g=count_scope()
    db.record('CLAIM','a',NOW,model=MODEL,stage='S1',grant=g)
    pair=Question('S1','G4',MODEL,1024).build()
    from dataclasses import asdict
    from ai_chem_agent.profiles import PRICE_VERSION
    def reserve(_):
        j=Journal(db.root,CTX)
        try:
            j.record('RESERVE','a',NOW,grant=g,category='count',binding=pair.binding,
                     bound=dict(maximum=0,basis='SYNTHETIC'),key='G4',turn=1,
                     price_version=PRICE_VERSION,tariff=digest(asdict(tariff(MODEL,NOW,True))),
                     reserved_maximum_cost=0)
            return 'ok'
        except Stop as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve,range(2)))==['REQUEST_LIMIT','ok']
    assert len(db.read().calls)==1 and db.read().held
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        Stage(db,g,Replica(),wall=lambda:NOW).run(MODEL,'S1')


def test_generation_does_not_rerun_after_lost_reply(db):
    g=replace(fixture_grant(CTX,NOW),operation='GENERATION',stages=('S2',))
    class Lost(Replica):
        def send(self,path,*args):
            if path!=COUNT:
                raise TimeoutError
            return super().send(path,*args)
    with pytest.raises(Stop,match='TIMEOUT'):
        Stage(db,g,Lost(),wall=lambda:NOW).run(MODEL,'S2')
    new=Journal(db.root,CTX)
    assert reconcile(new)['totals']['pending_nusd']==2048*250+1024*500
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        Stage(new,g,Replica(),wall=lambda:NOW).run(MODEL,'S2')
