"""B3-C uses reference rates and invented boundary facts only in local unit tests."""
from dataclasses import replace

import pytest

from ai_chem_agent import Stop, generation_review as review, smoke_policy as policy
from ai_chem_agent import tariff_evidence as proofs
from ai_chem_agent.bounds import Ceiling
from ai_chem_agent.profiles import MODELS, PRICE_VERSION, Usage, nano
from ai_chem_agent.smoke_wire import count_matrix, Question, Replica, wire, count_receipt, generation_bound
from ai_chem_agent.transport import COUNT
from ai_chem_input.config import loads

NOW = 1798330000
M = MODELS[0]
CTX = policy.scope('d'*40)
RATES = (
    ((100,10,500,125,250),(200,20,750,250,500)),
    ((1000,50,5000,1250,2500),(2000,100,7500,2500,5000)),
    ((2000,100,10000,2500,5000),(4000,200,15000,5000,10000)),
    ((8000,400,40000,10000,20000),(16000,800,60000,20000,40000)))


@pytest.mark.parametrize('idx',range(4))
@pytest.mark.parametrize('n',[271999,272000,272001])
def test_threshold_and_no_double_billing(idx,n):
    model = MODELS[idx]
    ordinary,cached,out,w30,w12 = RATES[idx][int(n>272000)]
    assert Usage(n,1024,reasoning=1024).cost(model)==n*ordinary+1024*out
    assert Usage(n,1024,cached=n).cost(model)==n*cached+1024*out
    assert Usage(n,1,10,1,3,7).cost(model)==(n-20)*ordinary+10*cached+out+3*w30+7*w12
    assert policy.generation_reserve(model,n,1024,False)==n*w30+1024*out


@pytest.mark.parametrize('usd,n',[('0.00000000001',1),('0.000000001',1),
                                  ('4.9999999999',5000000000),('5',5000000000)])
def test_budget_units(usd,n):
    assert nano(usd)==n
    with pytest.raises(Stop,match='COST'):
        nano(float(usd))


def test_source_binding_and_stale_policy(monkeypatch):
    assert len(review.pricing_review()['sources'])==13
    with pytest.raises(Stop,match='STALE_REVIEW'):
        review.pricing_review('superseded')
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        proofs.price_pin(M,'batch')
    monkeypatch.setitem(proofs.REVIEW['cache'],'sha256','0'*64)
    with pytest.raises(Stop,match='SOURCE_CHANGED'):
        review.report(CTX)


def test_observation_does_not_authorize():
    report = review.report(CTX)
    assert report['observed']['total']==1455
    assert list(report['observed']['tokens'].values())==[349,349,408,349]
    assert list(report['observed']['wire_bytes'].values())==[2549,2552,2550,2552]
    assert report['observed']['independently_reconciled'] is False
    assert policy.digest(count_matrix())==report['s1_matrix']==policy.COUNT_MATRIX
    assert report['prior_counts']==4 and report['remaining_counts']==report['generations']==52
    assert report['operational_budget_nusd']==report['approved_requests']==0
    assert not report['policy_candidate']['approved'] and report['live_dispatch']=='HOLD'
    assert report['scenarios']['H']['total_nusd'] is None
    assert not policy.REVIEWED_TARIFFS and not policy.LIVE_OPERATIONS
    assert all(b['max_billable_input'] is None for b in report['bounds'].values())


@pytest.mark.parametrize('name,total',zip('ABCDEFGIJKL',(
    236598700,421302700,790710700,1034342400,1329868800,1920921600,3694080000,
    2216448000,338295724000,1477632000,379895724000)))
def test_independent_scenarios(name,total):
    s = review.report(CTX)['scenarios'][name]
    assert s['total_nusd']==total==sum(s['by_stage_nusd'].values())
    assert s['remaining_nusd']==5000000000-total and s['classification']=='ESTIMATED'
    assert [r['generations'] for r in s['stages'].values()]==[0,4,8,24,16]
    for r in [*s['models'].values(),*s['stages'].values()]:
        assert r['input_nusd']+r['write_premium_nusd']+r['output_nusd']==r['total_nusd']
    for r in s['models'].values():
        assert r['counts']==r['generations']==13
        assert r['per_request_nusd']*13==r['total_nusd']


def imaginary(monkeypatch):
    # Pinned test evidence exists in memory for this pure arithmetic check only.
    proof = policy.BillingProof(Ceiling(M,922000,1024,True,'test-only'),
                                policy.digest('synthetic proof'),NOW,NOW+5,'default',
                                policy.ENDPOINTS,PRICE_VERSION,True,True,'DEFAULT_30M')
    row = replace(policy.tariff(M,NOW,False),billable_input_ceiling=922000,bound_evidence=proof)
    monkeypatch.setattr(policy,'REVIEWED_TARIFFS',(row,))
    return row


def test_hypothetical_review_and_recovery(monkeypatch):
    row = imaginary(monkeypatch)
    assert policy.tariff(M,NOW,False)==row
    assert policy.generation_ceiling(row,349,False,NOW)==922000
    assert policy.generation_reserve(M,922000,1024,False)==231268000
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        policy.tariff(M,NOW+5,False)
    assert not policy.LIVE_OPERATIONS


@pytest.mark.parametrize('change',[
    dict(all_extras_excluded=False),dict(includes_failed_requests=False),dict(tier='priority'),
    dict(cache_policy='unknown'),dict(fixed_price_version='stale'),dict(source_sha256=''),
    dict(ceiling=Ceiling(M,922000,1024,False,'unknown overhead')),
    dict(ceiling=Ceiling(M,8192,1024,True,'policy')),
    dict(ceiling=Ceiling(M,349,1024,True,'observed')),
    dict(ceiling=Ceiling('unsupported',922000,1024,True,'wrong model'))])
def test_incomplete_review_never_admitted(monkeypatch,change):
    row = imaginary(monkeypatch)
    row = replace(row,bound_evidence=replace(row.bound_evidence,**change))
    monkeypatch.setattr(policy,'REVIEWED_TARIFFS',(row,))
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        policy.tariff(M,NOW,False)


@pytest.mark.parametrize('model',MODELS)
def test_no_promotion_of_observed_count_or_budget(model):
    row = policy.tariff(model,NOW,False)
    for value in (review.REFERENCE[model],8192,922000,1050000):
        with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
            policy.generation_ceiling(replace(row,billable_input_ceiling=value),349,False,NOW)
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        policy.tariff('invalid',NOW,False)


def test_changed_tool_output_invalidates_previous_count():
    q = Question('S3','U2',M,1024)
    try:
        client = Replica()
        client.begin('U2')
        first = q.build()
        client.send(COUNT,first.count,5,lambda:False)
        from ai_chem_agent.adapter import decode,normalize
        from ai_chem_agent.transport import PATH
        data = decode(client.send(PATH,first.create,5,lambda:False))
        assert not q.accept(data,normalize(data))
        pair = q.build()
        t = policy.tariff(M,NOW,True)
        receipt = count_receipt(pair,client.send(COUNT,pair.count,5,lambda:False),M,t)
        def alter(raw):
            doc = loads(raw)
            doc['input'][-1]['output'] = 'changed'
            return wire(doc)
        changed = replace(pair,count=alter(pair.count),create=alter(pair.create))
        with pytest.raises(Stop,match='COUNT_BINDING'):
            generation_bound(changed,receipt,policy.fixture_grant(CTX,NOW),t,True,NOW)
    finally:
        q.conv.close()


def test_hypothetical_exposure_may_exceed_policy(monkeypatch):
    from ai_chem_agent.smoke_store import History
    row = imaginary(monkeypatch)
    bound = policy.generation_ceiling(row,349,False,NOW)
    amount = policy.generation_reserve(M,bound,1024,False)
    h = History([])
    h.budget(policy.fixture_grant(CTX,NOW),M,'generation',amount,NOW)
    with pytest.raises(Stop,match='BUDGET'):
        h.budget(replace(policy.fixture_grant(CTX,NOW),request_limit=amount-1),
                 M,'generation',amount,NOW)
    assert review.report(CTX)['scenarios']['J']['models'][MODELS[-1]]['per_request_nusd']>nano('5')
