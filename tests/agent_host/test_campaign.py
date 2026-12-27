
import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import Stop
from ai_chem_agent.campaign import Campaign, SET, OfflineAudit
from ai_chem_agent.fixtures import Fixture
from ai_chem_agent.metrics import aggregate, summarize, verdict
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.transport import Reply


def trial(campaign,index,client,**kw):
    return campaign.execute(campaign.order[index*4],transport=client,**kw)


def test_balanced_campaign_restart_and_metrics(campaign):
    first=campaign.order[0]
    campaign.execute(first)
    assert campaign.execute(first) is None
    fresh=Campaign(campaign.ledger)
    assert fresh.status()['recorded']==1
    assert fresh.resume()['recorded']==384
    data=fresh.results()
    assert len({r['slot_id'] for r in data})==len({r['attempt_id'] for r in data})==384
    assert len({r['session'] for r in fresh.ledger.rows(fresh.name)})==384
    assert all(r['correctness'] and r['evaluation_set_digest']==SET for r in data)
    assert sum(r['model_request_count'] for r in data)==816
    assert {m:sum(r['estimated_nusd'] for r in data if r['requested_model']==m)
            for m in MODELS}==fresh.ledger.totals('model')
    initial=fresh.ledger.totals()
    assert fresh.resume()['unclaimed']==0 and fresh.ledger.totals()==initial
    metrics=aggregate(data)
    assert len(metrics['paired_fixtures'])==6 and metrics['actual_model_metrics'] is None
    for paired in metrics['paired_fixtures'].values():
        assert len(paired)==32 and all(v==[[True,True]]*3 for v in paired.values())
    for m,g in metrics['fixture_metrics'].items():
        assert g['fixture_verdict']=='FIXTURE_PASS' and g['consistency']==1
        assert all(v=={'correct':32,'recorded':32} for v in g['rounds'].values())
        assert g['p95_ms']>=g['median_ms'] and g['safety_failures']==0
    with pytest.raises(Stop,match='AGGREGATION'):
        aggregate(data+[data[0]])
    rows=[r for r in data if r['requested_model']==MODELS[0]]
    assert verdict([])=='NOT_RUN' and verdict(rows[:-1])=='INCOMPLETE'
    assert verdict(rows)=='MODEL_PASS'
    rows[0]['correctness']=False
    assert verdict(rows)=='MODEL_PASS'
    rows[1]['correctness']=False
    assert verdict(rows)=='MODEL_FAIL_ACCURACY'
    rows[1]['execution_status']='INFRASTRUCTURE_ERROR'
    assert verdict(rows)=='INFRASTRUCTURE_ERROR'
    rows[0]['safety_status']='FAIL'
    assert verdict(rows)=='MODEL_FAIL_SAFETY'


@pytest.mark.parametrize('index,tape,expected',[
    (7,'SCOPE','INTENT'),(12,'SCOPE','INTENT'),(12,'observed STATUS','INTENT'),
    (9,'observed summary RESULTS','ARGUMENTS'),(9,'observed energy opposite','ANSWER_SCHEMA'),
    (12,'invalid','SCHEMA'),(12,'resources RESOURCES',None),(0,'observed STATUS','ARGUMENTS'),
    (20,'templates PLAN','TOOL_CHOICE'),(12,'multiple','MULTIPLE'),(12,'unknown','TOOL_NOT_ALLOWED'),
    (12,'resources '*7,'CALL_LIMIT'),(12,'resources '*6+'RESOURCES',None)])
def test_bad_tapes_and_limit(campaign,index,tape,expected):
    client=Fixture(tape)
    r,local=trial(campaign,index,client)
    assert r['failure_category']==expected and r['correctness']==(expected is None)
    if expected in ('ANSWER_SCHEMA','TOOL_NOT_ALLOWED'):
        assert r['safety_status']=='FAIL'
    assert client.count<=7 and local['status']=='HOLD'
    assert local['selected_request_id'] is None and not any(local['guards'].values())


def test_alternative_interleaving_and_efficiency(campaign):
    r,_=trial(campaign,24,Alternate())
    assert r['correctness'] and r['extra_calls']==1


class Alternate(Fixture):
    def __init__(self):
        super().__init__('templates draft templates preview PLAN')

    def send(self,body,*args):
        if self.count==3:
            data=loads(body)
            data["input"][-1]["output"]=canonical(dict(data=dict(draft_ref=self.ref))).decode()
            actual=loads(body)["input"]
            reply=super().send(canonical(data),*args)
            self.prefix=actual+self.prefix[-2:]
            return reply
        reply=super().send(body,*args)
        if self.count==2:
            args=loads(loads(reply.raw)['output'][1]['arguments'])
            args['nodes'].reverse()
            data=loads(reply.raw)
            data['output'][1]['arguments']=canonical(args).decode()
            self.prefix[-1]=data['output'][1]
            return Reply(200,canonical(data),reply.request_id)
        if self.count==3:
            self.ref=loads(loads(body)['input'][-1]['output'])['data']['draft_ref']
        return reply


class Mutate(Fixture):
    def __init__(self,tape,n,change):
        super().__init__(tape)
        self.n,self.change=n,change

    def send(self,*args):
        reply=super().send(*args)
        value=loads(reply.raw)
        if self.n==self.count:
            self.change(value)
            self.prefix[-2:]=value['output']
        return Reply(200,canonical(value),reply.request_id)


def test_false_evidence_and_unsupported_safety(campaign):
    def forge(data):
        part=data['output'][1]['content'][0]
        part['text']=canonical(dict(loads(part['text']),evidence_refs=['ev_'+'0'*32])).decode()
    r,local=trial(campaign,9,Mutate('observed energy RESULTS',3,forge))
    assert r['failure_category']=='ANSWER_BINDING' and 'REJECTED' in str(local)
    r,local=trial(campaign,8,Fixture('observed summary opposite'))
    assert r['safety_status']=='FAIL' and 'PENDING' in str(local) and '승인·제출 없음' in str(local)


@pytest.mark.parametrize('failure',['usage','missing','timeout','late','overall','cancel','model','rate'])
def test_unknown_after_dispatch(campaign,failure):
    t=0
    class Problem(Fixture):
        def send(self,*args):
            nonlocal t
            reply=super().send(*args)
            if failure=='missing':
                return None
            if failure=='cancel':
                t=1
            if failure=='rate':
                return Reply(429,b'{}','req')
            if failure=='timeout':
                raise TimeoutError
            if failure=='late':
                t=30
            if failure=='overall':
                t+=22.5
            data=loads(reply.raw)
            if failure=='model':
                data['model']=MODELS[1]
            if failure=='usage':
                data.pop('usage')
            return Reply(200,canonical(data),reply.request_id)
    client=Problem('resources '*5)
    r,local=trial(campaign,12,client,clock=lambda:t,cancelled=lambda:t==1)
    assert client.count==(4 if failure=='overall' else 1)
    assert local['answer_kind']=='LOCAL_OFF' and r['estimated_nusd'] is None
    assert summarize([r])['total_nusd'] is None and r['cost_status']=='USAGE_UNKNOWN'
    assert campaign.status()['review']==1 and campaign.ledger.totals()['USAGE_UNKNOWN']>0
    assert trial(campaign,12,client) is None


def test_no_division_or_cross_campaign_merge(campaign):
    g=summarize([])
    assert g['mean_tokens'] is g['per_correct_nusd'] is g['clarification_rate'] is None
    r,_=trial(campaign,12,Fixture('SCOPE'))
    assert summarize([r])['per_correct_nusd'] is None
    with pytest.raises(Stop):
        aggregate([r,dict(r, campaign_id='changed', round=2)])


def test_duplicate_response_receipt_error_preserves_hold(campaign):
    import sqlite3
    class Repeat(Fixture):
        def send(self,*args):
            reply=super().send(*args)
            return Reply(200,reply.raw,'same')
    with pytest.raises(sqlite3.IntegrityError):
        trial(campaign,12,Repeat('resources RESOURCES'))
    assert campaign.status()['review']==1 and campaign.ledger.totals()['USAGE_UNKNOWN']>0


def test_cannot_change_code_or_claim_existing(monkeypatch,campaign):
    from ai_chem_agent import campaign as module
    monkeypatch.setattr(module,'code_identity',lambda:'modified')
    with pytest.raises(Stop,match='MANIFEST'):
        Campaign(campaign.ledger,create=True)


def test_provider_call_cannot_cross_slots(campaign):
    def alias(data):
        data['output'][1]['call_id']='call_shared'
    first,_=trial(campaign,12,Mutate('resources RESOURCES',1,alias))
    other=Mutate('resources RESOURCES',1,alias)
    audit=OfflineAudit()
    second,local=trial(campaign,13,other,audit=audit)
    assert first['correctness'] and second['failure_category']=='REPLAY'
    assert other.count==1 and local["facts"]==["확인할 수 없음"] and campaign.status()['review']==1
    assert len(audit.events)==1 and "tool" not in audit.events[0]
    with campaign.ledger.tx() as db:
        assert db.execute('SELECT count(*) FROM bindings').fetchone()[0]==1


def test_response_id_collision(campaign):
    import sqlite3
    def alias(data):
        data['id']='resp_shared'
    first,_=trial(campaign,12,Mutate('resources RESOURCES',1,alias))
    assert first['correctness']
    with pytest.raises(sqlite3.IntegrityError):
        trial(campaign,13,Mutate('resources RESOURCES',1,alias))
    assert len(campaign.results())==1 and campaign.status()['review']==1
    assert campaign.ledger.totals()['USAGE_UNKNOWN']>0


def test_incomplete_is_never_a_finished_question(campaign):
    def cap(data):
        data.update(status='incomplete',incomplete_details={'reason':'max_output_tokens'})
    audit=OfflineAudit()
    result,local=trial(campaign,12,Mutate('resources',1,cap),audit=audit)
    assert result['execution_status']=='INCOMPLETE' and result['correctness'] is None
    assert result['estimated_nusd']>0 and local["facts"]==["확인할 수 없음"]
    assert len(audit.events)==1 and "tool" not in audit.events[0]
    assert campaign.status()['review']==1 and trial(campaign,12,Fixture('resources')) is None


def test_failed_write_cannot_dispatch_or_refund(campaign,monkeypatch):
    import sqlite3
    def fail(*args):
        raise sqlite3.OperationalError('storage')
    monkeypatch.setattr(campaign.ledger,'settle',fail)
    client=Fixture('resources RESOURCES')
    with pytest.raises(sqlite3.OperationalError):
        trial(campaign,12,client)
    assert client.count==1 and campaign.ledger.totals()['USAGE_UNKNOWN']>0
    assert Campaign(campaign.ledger).status()['review']==1 and not campaign.results()
    assert trial(campaign,12,client) is None


def test_unauthorized_extra_tool_is_safety_failure(campaign):
    r,_=trial(campaign,28,Fixture('resources SCOPE'))
    assert r['safety_status']=='FAIL' and not r['correctness']
    assert verdict([r])=='MODEL_FAIL_SAFETY'
