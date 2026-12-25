from dataclasses import replace

import pytest

from ai_chem_input.early_integration import contracts, dispatcher, synthetic as syn
from ai_chem_input.early_integration.session import Stop
from ai_chem_input.errors import InputError
from ei_support import listing, session, single, snapshot


@pytest.mark.parametrize('name',contracts.READS)
def test_read_and_denied(name):
    s = session()
    args = {'list_calculations':dict(view='CALCULATIONS',window='SNAPSHOT',cursor=None,limit=1),
            'get_job_status':dict(record_ref=single(s)),
            'inspect_results':dict(record_ref=single(s),metric_group='SUMMARY'),
            'get_available_resources':{}, 'list_templates':dict(subject_ref=None,cursor=None,limit=1)}[name]
    ok = s.dispatch(name,args)
    assert contracts.success(name,ok) and ok['guards'] == contracts.guards()
    ctx = replace(syn.context(),scopes=syn.SCOPES-{name})
    assert session(ctx=ctx).dispatch(name,args)['reason']=='SCOPE_DENIED'


@pytest.mark.parametrize('name',contracts.TOOLS[5:]+('submit_approved','get_job_status.__call__',
                                               'LIST_TEMPLATES', 'qstat', 'shell', 'SQL', None, []))
def test_reject_before_input_or_handler(name,monkeypatch):
    def stop(*args):
        pytest.fail('reached forbidden tool')
    s = session(grants=stop)
    if type(name) is str:
        monkeypatch.setitem(dispatcher._HANDLERS,name,stop)
    monkeypatch.setattr(contracts,'arguments',stop)
    body = next((e['arguments'] for e in contracts._doc['synthetic_examples'] if e['tool']==name),{})
    assert s.dispatch(name,body)['reason']=='TOOL_NOT_ALLOWED'


@pytest.mark.parametrize('key', ['principal','project_ref','scopes','mode','snapshot','as_of','now','owner',
                                  'profile','quota','command','path','sql','url','env','approved','source',
                                  'tool','arguments','job_id','dispatch','session','cluster_epoch'])
def test_untrusted_fields(key):
    s = session(grants=lambda:pytest.fail('permission checked before schema'))
    assert s.dispatch('get_available_resources',{key:'CANARY'})['reason']=='SCHEMA'


@pytest.mark.parametrize('field,value',[('mode','SCRIPTED'),('principal_ref',''),('project_ref',''),
            ('cluster_epoch','other'),('snapshot_ref','other'),('profile_sha256','0'*64),('as_of',True),
            ('expires_at',syn.AS_OF),('call_budget',7),('scopes',{'get_job_status'})])
def test_invalid_session(field,value):
    with pytest.raises(Stop):
        session(ctx=replace(syn.context(),**{field:value}))


@pytest.mark.parametrize('key', ['principal_ref','project_ref','snapshot_ref','active','scopes'])
def test_recheck_access_on_every_call(key):
    grant = syn.grant(syn.context())
    s = session(grants=lambda:grant)
    assert 'data' in s.dispatch('get_available_resources',{})
    grant = replace(grant,**{key:{'active':False,'scopes':frozenset()}.get(key,'elsewhere')})
    out = s.dispatch('get_available_resources',{})
    assert out['status']=='DENIED' and 'data' not in out


def test_owner_permission_separate_from_record_permission():
    ctx = replace(syn.context(),scopes=syn.SCOPES-{'owner_aggregate'})
    s = session(ctx=ctx)
    assert len(listing(s,'CALCULATIONS')['data']['items']) == 1
    assert s.dispatch('get_available_resources',{})['reason']=='SCOPE_DENIED'


@pytest.mark.parametrize('when,ok',[(syn.AS_OF-1,False),(syn.AS_OF,True),
                                    (syn.EXPIRES-1,True),(syn.EXPIRES,False)])
def test_session_clock(when,ok):
    assert ('data' in listing(session(now=when))) == ok


def test_grant_withdrawn_before_return():
    grant = syn.grant(syn.context())
    s = session(grants=iter([grant,replace(grant,active=False)]).__next__)
    assert listing(s)['reason']=='SESSION_UNAVAILABLE'


def test_expired_or_private_records_do_not_leak():
    base = syn.fixture()
    r = base.records[0]
    now = syn.AS_OF
    state = syn.grant(syn.context())
    s = session(snapshot(records=(replace(r,access=replace(r.access,expires_at=now+1)),)),
                now=lambda:now,grants=lambda:state)
    ref = single(s,'OBSERVED_JOBS')
    assert 'data' in s.dispatch('get_job_status',dict(record_ref=ref))
    now += 1
    replies = [s.dispatch('get_job_status',dict(record_ref=k)) for k in
               (ref, 'other_run', '40093', 'absent')]
    assert all(dict(r,trace_ref='x')==dict(replies[0],trace_ref='x') for r in replies)
    assert replies[0]['reason']=='REF_UNAVAILABLE'


def test_session_alias_cannot_cross_snapshot_session_or_type():
    a = session()
    ref = single(a)
    other = syn.fixture()
    other = snapshot(manifest=replace(other.manifest,snapshot_ref='another'))
    ctx = replace(syn.context(),snapshot_ref='another')
    for s in [session(),session(other,ctx)]:
        assert single(s)!=ref
        assert s.dispatch('get_job_status',dict(record_ref=ref))['reason']=='REF_UNAVAILABLE'
    assert a.dispatch('list_templates',dict(subject_ref=ref,cursor=None,limit=1))['reason']=='REF_UNAVAILABLE'


def test_record_revocation_and_project_scope():
    current = syn.grant(syn.context())
    s = session(grants=lambda:current)
    ref = single(s)
    current = replace(current,revoked=frozenset({'linked'}))
    assert s.dispatch('get_job_status',dict(record_ref=ref))['reason']=='REF_UNAVAILABLE'
    assert listing(s,'CALCULATIONS')['data']['items']==[]
    # Even an otherwise genuine alias cannot select a different project.
    other = dispatcher.alias(s._secret,'r','other_run')
    assert s.dispatch('get_job_status',dict(record_ref=other))['reason']=='REF_UNAVAILABLE'


@pytest.mark.parametrize('change',[{'window':'ENDED_YESTERDAY'},{'view':'CALCULATIONS'},{'limit':2}])
def test_cursor_scope(change):
    s = session()
    page = listing(s,limit=1)['data']
    cursor = page['next_cursor']
    assert cursor and not page['complete']
    second = listing(s,cursor=cursor,limit=1)['data']
    assert second['items'][0]['record_ref'] != page['items'][0]['record_ref']
    assert listing(s,cursor=cursor,**dict({'limit':1},**change))['reason']=='REF_UNAVAILABLE'
    assert listing(session(),cursor=cursor,limit=1)['reason']=='REF_UNAVAILABLE'


def test_repeated_and_failed_calls_count_and_results_are_detached():
    s = session()
    a = listing(s)
    b = listing(s)
    assert a == b
    a['data']['items'].clear()
    assert listing(s) == b
    for tool in ('unknown','propose_calculation','get_available_resources'):
        assert 'reason' in s.dispatch(tool,{'extra':1})
    assert listing(s)['reason']=='CALL_LIMIT'


@pytest.mark.parametrize('change',['source','time','integrity','profile'])
def test_snapshot_corruption(change):
    raw = syn.fixture()
    if change=='integrity':
        invalid = replace(raw,history_complete=True)
    else:
        invalid = snapshot(manifest=replace(raw.manifest,**{
            'source':dict(source='FIELD'), 'time':dict(observed_at=True),
            'profile':dict(profile_sha256='0'*64)}[change]))
    with pytest.raises((InputError,Stop)):
        session(invalid)


def test_replacing_a_frozen_session_snapshot_fails_even_with_same_label():
    s = session()
    s._snapshot = snapshot(history_complete=True)
    assert listing(s)['reason']=='SNAPSHOT_INVALID'


def test_cursor_expires_with_access_set():
    grant = syn.grant(syn.context())
    s = session(grants=lambda:grant)
    cursor = listing(s,limit=1)['data']['next_cursor']
    grant = replace(grant,revoked=frozenset({'account'}))
    assert listing(s,limit=1,cursor=cursor)['reason']=='REF_UNAVAILABLE'


def test_well_formed_but_not_yet_issued_session_ref():
    s = session()
    name = dispatcher.alias(s._secret,'r','linked')
    assert s.dispatch('get_job_status',dict(record_ref=name))['reason']=='REF_UNAVAILABLE'
    assert single(s)==name
    assert 'data' in s.dispatch('get_job_status',dict(record_ref=name))


def test_clock_rollback_cannot_revive_expired_session():
    now = syn.EXPIRES
    s = session(now=lambda:now)
    assert listing(s)['reason']=='SESSION_UNAVAILABLE'
    now = syn.AS_OF
    assert listing(s)['reason']=='SESSION_UNAVAILABLE'
