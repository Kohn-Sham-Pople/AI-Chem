from dataclasses import replace
from datetime import datetime, timezone

import pytest

from ai_chem_input.early_integration import synthetic as syn
from ai_chem_input.early_integration.snapshot import Measurement, ResultIndex
from ei_support import listing, session, single, snapshot


def resource(**values):
    view = replace(syn.fixture().observation,**values)
    return session(snapshot(observation=view)).dispatch('get_available_resources',{})


@pytest.mark.parametrize('demands,cap,req,unseen,gap,total,window',[
    ((32,32,32),320,32,None,224,None,False), ((),320,32,None,320,None,False),
    ((32,)*9,320,32,0,32,320,True), ((32,)*10,320,32,0,0,352,False),
    ((32,)*9,320,32,32,32,352,False), ((7,8),60,5,40,45,60,True),
    ((33,12),40,1,0,-5,46,False), ((17,),None,8,0,None,25,False),
    ((17,),100,None,0,83,None,False), (None,320,32,0,None,None,False)])
def test_resource_arithmetic(demands,cap,req,unseen,gap,total,window):
    r = resource(demands=demands,cap=cap,requested=req,unseen=unseen)
    d = r['data']
    assert d['observed_gap']==gap and d['total']==total
    assert d['active_jobs']==(len(demands) if demands is not None else None)
    assert d['S_seen']==(sum(demands) if demands is not None else None)
    assert d['selected_request_id'] is None and not r['guards']['live_dispatch_allowed']
    assert d['eligibility']==('RESOURCE_WINDOW_ONLY' if window else 'HOLD')
    if total is not None and cap is not None and total>cap:
        assert 'QUOTA_EXCEEDED' in r['reasons']


@pytest.mark.parametrize('change',[dict(quality=('TRUNCATED',)),dict(quality=('ERROR',)),dict(demands=None)])
def test_bad_inventory_does_not_become_zero(change):
    r = resource(**change)
    assert r['status']=='HOLD'
    assert all(r['data'][k] is None for k in ('S_seen','S_unseen','total','active_jobs','observed_gap'))


def test_controller_hold_preserved_separately():
    r = resource(unseen=0,holds=('PILOT_LIMIT','unsafe external input'),not_evaluated=None,flags=None)
    assert r['data']['total']==128 and r['status']=='HOLD'
    assert set(r['reasons'])=={'PILOT_LIMIT','CONTROLLER_HOLD'}
    assert r['data']['flags'] is r['data']['not_evaluated'] is None


@pytest.mark.parametrize('age,expected',[(-1,'FUTURE'),(0,'FRESH'),(4,'FRESH'),(5,'FRESH'),(6,'STALE'),
                                         (None,'UNKNOWN')])
def test_snapshot_freshness(age,expected):
    raw = syn.fixture()
    m = replace(raw.manifest,observed_at=None if age is None else syn.AS_OF-age)
    r = session(snapshot(manifest=m,observation=replace(raw.observation,unseen=0)))
    result = r.dispatch('get_available_resources',{})
    assert result['freshness']==expected
    assert (result['data']['S_seen']==96)==(expected=='FRESH')
    assert (result['status']=='OK')==(expected=='FRESH')


@pytest.mark.parametrize('missing',['timezone','snapshot_max_age_seconds'])
def test_missing_clock_policy(missing):
    s = session(ctx=replace(syn.context(),**{missing:None}))
    assert s.dispatch('get_available_resources',{})['freshness']=='UNKNOWN'
    if missing=='timezone':
        assert listing(s,window='ENDED_YESTERDAY')['reason']=='TIME_UNKNOWN'


def test_yesterday_half_open_missing_end_and_stable_order():
    # Synthetic local time for a +09:00 project, independent of process TZ.
    noon = int(datetime(2027,1,10,3,tzinfo=timezone.utc).timestamp())
    midnight = noon-12*3600
    ctx = replace(syn.context(),as_of=noon,expires_at=noon+60)
    base = syn.fixture().records[3]
    def row(i,t):
        return replace(base,access=replace(base.access,key=str(i),expires_at=noon+60),
                       scheduler='TERMINAL',ended_at=t,observed_at=noon)
    records = tuple(row(i,t) for i,t in enumerate(
        (midnight-1,midnight-86400,midnight,midnight-86401,None)))
    s = session(snapshot(records=records[::-1],history_complete=True),ctx,now=noon)
    r = listing(s,'CALCULATIONS','ENDED_YESTERDAY')
    assert [x['ended_at'] for x in r['data']['items']]==[midnight-1,midnight-86400]
    assert not r['data']['complete'] and r['unresolved']==['END_TIME_UNKNOWN']


def test_project_count_separate_from_aggregate_and_unlinked():
    s = session()
    assert len(listing(s,'CALCULATIONS')['data']['items'])==1
    assert s.dispatch('get_available_resources',{})['data']['active_jobs']==3
    assert not listing(s)['data']['complete']


def test_accounting_and_prior_records_never_merge():
    s = session()
    rows = listing(s)['data']['items']
    a, good, bad = [s.dispatch('get_job_status',dict(record_ref=x['record_ref'])) for x in rows]
    assert a['data']['scope']=='ACCOUNTING_ONLY' and a['data']['scheduler']=='TERMINAL'
    assert a['data']['failed']==a['data']['exit_status']==0 and a['data']['execution']=='UNKNOWN'
    for report, state, scf in [(good,'PASS','VERIFIED'), (bad,'REJECTED','UNKNOWN')]:
        d = report['data']
        assert d['scope']=='HISTORICAL_SUMMARY' and not d['identity_verified']
        assert d['execution']==state and d['output']=='VERIFIED' and d['scf']==scf
        assert d['collector']=='HELD' and d['scientific_gate']=='PENDING'
        assert not any(report['guards'].values()) and report['freshness']=='STALE'
        held = s.dispatch('inspect_results',dict(record_ref=d['record_ref'],metric_group='ENERGY'))
        assert held['status']=='HOLD' and held['data']['metrics']==[]
    assert len({r['evidence'][0]['ref'] for r in (a,good,bad)})==3


def test_unbound_success_claims_suppressed():
    r = replace(syn.fixture().records[0],execution='PASS',collector='ACCEPTED',scientific_gate='APPROVED')
    s = session(snapshot(records=(r,)))
    d = s.dispatch('get_job_status',dict(record_ref=single(s,'OBSERVED_JOBS')))['data']
    assert d['execution']==d['collector']==d['scientific_gate']=='UNKNOWN'


def results(record=None, decision=None, metric=None, group='ENERGY'):
    r = replace(syn.fixture().records[3],scheduler='TERMINAL',ended_at=syn.OBSERVED-10,
                failed=0,exit_status=0,execution='PASS',output='VERIFIED',scf='VERIFIED',
                collector='ACCEPTED',scientific_gate='APPROVED')
    m = Measurement('FREE_ENERGY','-7.12340000','EV','CELL','synthetic_static','proof',True)
    v = ResultIndex('linked','synthetic_static','v1','VALIDATED',False,True,syn.OBSERVED,
                    'proof',(replace(m,**(metric or {})),))
    s = session(snapshot(records=(replace(r,**(record or {})),),results=(replace(v,**(decision or {})),)))
    return s.dispatch('inspect_results',dict(record_ref=single(s),metric_group=group))


@pytest.mark.parametrize('group', ['ENERGY','SUMMARY','SCF','MAGNETISM'])
def test_metric_filter_and_precision(group):
    r = results(group=group)
    if group in ('ENERGY','SUMMARY'):
        m, = r['data']['metrics']
        assert m['value_decimal']=='-7.12340000' and m['unit']=='EV' and m['basis']=='CELL'
        assert m['evidence_ref']==r['evidence'][-1]['ref'] and m['protocol_ref'].startswith('protocol_')
        assert r['status']=='OK'
    else:
        assert r['status']=='HOLD' and not r['data']['metrics']
    assert not any(r['guards'].values())


@pytest.mark.parametrize('kind,field,value',[
    ('record','collector','HELD'),('record','output','INVALID'),('record','execution','REJECTED'),
    ('record','scientific_gate','PENDING'),('record','scf','NOT_CONVERGED'),('record','exit_status',1),
    ('decision','public',False),('decision','revoked',True),('decision','version','unknown'),
    ('decision','decision','PENDING'),('decision','observed_at',syn.AS_OF+1),('decision','record','other'),
    ('metric','unit',''),('metric','basis',''),('metric','metric','UNREGISTERED'),
    ('metric','protocol','other'),('metric','public',False),('metric','evidence_key','other')])
def test_suppressed_values(kind,field,value):
    r = results(**{kind:{field:value}})
    assert r['status']=='HOLD' and not r['data']['metrics']
    assert '7.1234' not in str(r)


@pytest.mark.parametrize('invalid',['NaN','+5','1e3','0.'+'2'*17,'1'*19])
def test_bad_decimal_never_rounded(invalid):
    r = results(metric={'value_decimal':invalid})
    assert r['status']=='REVIEW_REQUIRED' and 'data' not in r


def test_catalog_not_cartesian_product_or_authorization():
    first = syn.fixture().templates[0]
    second = replace(first,access=syn.access('row2'),method='method2',spins=('spin3',),
                     options=(('field','opt'),))
    s = session(snapshot(templates=(second,first)))
    def page(subject=None,cursor=None):
        return s.dispatch('list_templates',dict(subject_ref=subject,limit=1,cursor=cursor))['data']
    a = page()
    b = page(cursor=a['next_cursor'])
    assert a['complete'] and b['next_cursor'] is None
    x,y = a['items'][0],b['items'][0]
    assert x['subject_ref']==y['subject_ref'] and x['method_refs']!=y['method_refs']
    assert not set(x['spin_refs']) & set(y['spin_refs'])
    assert x['allowed_options']==[] and len(y['allowed_options'])==1
    assert page(x['subject_ref'])['items']==[x]


def test_missing_catalog_and_expiry():
    s = session(snapshot(templates=()))
    r = s.dispatch('list_templates',dict(subject_ref=None,limit=1,cursor=None))
    assert r['status']=='PARTIAL' and not r['data']['complete'] and not r['data']['items']
    expired = replace(syn.fixture().templates[0],access=replace(syn.access('old'),expires_at=syn.AS_OF))
    s = session(snapshot(templates=(expired,)))
    assert not s.dispatch('list_templates',dict(subject_ref=None,limit=1,cursor=None))['data']['items']


def test_incomplete_registered_template_never_gets_a_fabricated_method_ref():
    row = replace(syn.fixture().templates[0],method='')
    result = session(snapshot(templates=(row,))).dispatch(
        'list_templates',dict(subject_ref=None,cursor=None,limit=1))
    assert result['reasons']==['CATALOG_INCOMPLETE'] and result['data']['items']==[]


def test_yesterday_excludes_conflicting_end():
    row = replace(syn.fixture().records[3],ended_at=syn.AS_OF-86400,scheduler='RUNNING')
    s = session(snapshot(records=(row,),history_complete=True))
    result = listing(s,'CALCULATIONS','ENDED_YESTERDAY')
    assert result['unresolved']==['END_TIME_UNKNOWN'] and not result['data']['items']
    assert not result['data']['complete']


def test_bad_clock_cannot_support_history_query():
    s = session(snapshot(manifest=replace(syn.fixture().manifest,clock_basis='UNVERIFIED')))
    assert listing(s,window='ENDED_YESTERDAY')['reason']=='TIME_UNKNOWN'


def test_uncertain_submission_cannot_disclose_measurements():
    assert not results(record={'submission':'SUBMISSION_UNCERTAIN'})['data']['metrics']


def test_public_evidence_ref_resolves_only_in_local_session():
    s = session()
    resource = s.dispatch('get_available_resources',{})
    projected, = resource['evidence']
    entry = s._evidence[projected['ref']]
    assert entry.source_digest == syn.fixture().digest()
    assert entry.observed_at == projected['observed_at'] and entry.key == 'owner'
    assert 'owner' not in str(resource)
    assert projected['ref'] not in session()._evidence
