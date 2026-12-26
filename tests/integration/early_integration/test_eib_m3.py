"""Offline integration of the public synthetic M3 captures, summaries and queue scenes."""
from dataclasses import replace

import pytest

from ai_chem_input.early_integration import synthetic as syn
from ai_chem_input.early_integration.m3 import from_m3
from ai_chem_input.errors import InputError
from ai_chem_input.monitoring import replay
from ai_chem_input.monitoring.assessment import evaluate
from ai_chem_input.monitoring.identity import fingerprint
from ai_chem_input.provenance import canonical
from ai_chem_input.queue import preview
from ai_chem_input.queue.observed import observation_case
from ei_support import listing
from eib_support import fixtures, scope, host, nodes, project, PLAN
from integration.observation.f1_support import (sample, scenario, revise, profile, EMPTY, INV, DETAIL, T)
import queue_support as q

RESOURCE = 'get_available_resources'


def adapt(cap, hist=(), **changes):
    ctx, allowed = scope(cap, hist)
    ctx = replace(ctx, **changes)
    base = syn.scenario('draft-two-spins')
    snapshot = from_m3(ctx, cap, evaluate(cap), hist, visibility=allowed,
                       subjects=base.subjects, templates=base.templates)
    return host(snapshot, ctx=ctx, now=ctx.as_of)


def test_public_capture_and_report():
    cap, measured, hist = fixtures()
    original = canonical((cap,measured,hist))
    ctx, allowed = scope(cap,hist)
    view = from_m3(ctx,cap,measured,hist,visibility=allowed)
    assert {o.source for o in view.origins} == {
        'synthetic_capture','synthetic_sge','synthetic_summary','observed_queue'}
    assert view.origins[1].digest == fingerprint(measured)
    assert view.origins[0].as_of == T and view.origins[0].policy == 'm3-f1-v1'
    s = host(view,ctx=ctx,now=T)
    items = listing(s,'CALCULATIONS')['data']['items']
    item, = items
    result = s.dispatch('get_job_status',dict(record_ref=item['record_ref']))
    assert result['data']['identity_verified'] and result['data']['scheduler']=='RUNNING'
    assert result['data']['execution']=='UNKNOWN'
    out = s.dispatch(RESOURCE,{})
    assert out['reasons']==['PILOT_LIMIT'] and out['status']=='HOLD'
    assert out['data']['S_seen']==32 and out['data']['S_unseen']==0 and out['data']['total']==64
    assert out['data']['not_evaluated']==7
    assert canonical((cap,measured,hist))==original
    for secret in ('synthetic_owner','/SYNTHETIC','intent_1001','run_1001','synthetic_cluster'):
        assert secret not in str((s._audit.events,out,result))
    # Permissions for another project cannot grant visibility, even for exact attempts.
    c = replace(ctx, project_ref='elsewhere')
    s = host(from_m3(c,cap,measured,hist,visibility=allowed), ctx=c, now=T)
    assert not listing(s,'CALCULATIONS')['data']['items'] and not listing(s)['data']['items']


@pytest.mark.parametrize('i,state',enumerate(
    ('ACCOUNTING_DISAGREEMENT','REJECTED','REJECTED','PASS')))
def test_historical_axes(i,state):
    cap, _, hist = fixtures()
    case = hist[i]
    report = replay(case)
    s = adapt(cap,(case,))
    item, = listing(s)['data']['items']
    d = s.dispatch('get_job_status',dict(record_ref=item['record_ref']))['data']
    assert not d['identity_verified'] and d['execution']==state
    assert all(d[axis]==a['state'] for axis,a in report['axes'].items())
    if i >= 2:
        assert (d['output'],d['collector'],d['scientific_gate'])==('VERIFIED','HELD','PENDING')
    for group in ('ENERGY','MAGNETISM','SCF'):
        r = s.dispatch('inspect_results',dict(record_ref=item['record_ref'],metric_group=group))
        assert r['data']['metrics']==[] and not any(r['guards'].values())


def test_accounting_same_number_separate_evidence():
    _, _, hist = fixtures()
    old = hist[-1]
    account = q.execution(q.node('p'),'pending','40093')[0]['observations'][0]['queries'][-1]
    cap = sample(profile(),{INV:EMPTY, tuple(account['args']):account['stdout'].encode()},ids=['40093'])
    s = adapt(cap,(old,))
    items = listing(s)['data']['items']
    a,b = [s.dispatch('get_job_status',dict(record_ref=r['record_ref'])) for r in items]
    assert a['data']['scope']=='ACCOUNTING_ONLY' and a['data']['scheduler']=='TERMINAL'
    assert a['data']['failed']==a['data']['exit_status']==0 and a['data']['execution']=='UNKNOWN'
    assert b['data']['scope']=='HISTORICAL_SUMMARY' and b['data']['execution']=='PASS'
    assert not a['data']['identity_verified'] and not b['data']['identity_verified']
    assert a['evidence'] != b['evidence']


def test_reused_id_does_not_link_or_admit():
    p, records, ledger = scenario()
    records[DETAIL] = records[DETAIL].replace(b'/SYNTHETIC/parent',b'/SYNTHETIC/other')
    cap = sample(p,records,ledger)
    s = adapt(cap)
    assert not listing(s,'CALCULATIONS')['data']['items']
    r = s.dispatch(RESOURCE,{})
    assert r['status']=='HOLD' and r['data']['total'] is None
    assert s.dispatch(PLAN,nodes(s))['reason']=='SNAPSHOT_INVALID'


@pytest.mark.parametrize('fault', ['profile','epoch','age','capture','measured','summary','source',
                                   'ledger','summary_source','clock','nested_field'])
def test_source_conflicts(fault):
    cap, measured, hist = fixtures()
    ctx, allowed = scope(cap,hist)
    if fault=='profile':
        ctx = replace(ctx,profile_sha256='0'*64)
    if fault=='epoch':
        ctx = replace(ctx,cluster_epoch='wrong')
    if fault=='age':
        ctx = replace(ctx,snapshot_max_age_seconds=10)
    if fault=='capture':
        cap['as_of'] += 1
    if fault=='measured':
        measured['resources']['S_seen'] = 0
    if fault=='summary':
        hist[0]['summary']['job_id'] = '40093'
        ctx, allowed = scope(cap,hist)
    if fault=='source':
        cap['source'] = measured['source'] = 'field_sge'
    if fault=='ledger':
        cap['ledger']['source'] = 'field_sge'
        cap = revise(cap)
    if fault=='summary_source':
        hist[0]['source'] = 'archived_sge'
    if fault=='clock':
        ctx = replace(ctx,as_of=T-1)
    if fault=='nested_field':
        cap['ledger']['cases'][0]['observations'] = [dict(observation_source='field_sge')]
    with pytest.raises(InputError):
        from_m3(ctx,cap,measured,hist,visibility=allowed)


def external(count, with_ledger):
    p, _, ledger = scenario('absent')
    ledger['cases'] = []
    batch = q.capture([q.manual(2000+i) for i in range(count)])
    records = {tuple(r['args']):r['stdout'].encode() for r in batch['queries']}
    return sample(p,records,ledger if with_ledger else None)


@pytest.mark.parametrize('count,ledger,seen,total,status',[
    (0,False,0,None,'HOLD'),(0,True,0,32,'OK'),(3,False,96,None,'HOLD'),
    (9,True,288,320,'OK'),(10,True,320,352,'HOLD')])
def test_owner_resources(count,ledger,seen,total,status):
    cap = external(count,ledger)
    baseline = preview(observation_case(cap))
    s = adapt(cap)
    result = s.dispatch(RESOURCE,{})
    assert result['status']==status
    d = result['data']
    assert d['S_seen']==seen and d['observed_gap']==320-seen and d['total']==total
    assert d['S_unseen']==(0 if ledger else None) and d['selected_request_id'] is None
    assert d['eligibility']==baseline['eligibility'] and not any(result['guards'].values())
    assert not listing(s,'CALCULATIONS')['data']['items']
    assert not listing(adapt(cap))['data']['items']
    assert project(s,nodes(s))['status']=='DRAFT_ONLY'
    assert s.dispatch(RESOURCE,{})==result
    assert preview(observation_case(cap))==baseline


def test_unseen_and_incomplete_ledger():
    p, records, ledger = scenario('absent')
    cap = sample(p,records,ledger)
    s = adapt(cap)
    result = s.dispatch(RESOURCE,{})
    assert result['data']['S_unseen']==32 and result['data']['total']==64
    assert 'PILOT_LIMIT' in result['reasons']
    assert not listing(s,'CALCULATIONS')['data']['items']
    ledger['complete'] = False
    r = adapt(sample(p,records,ledger)).dispatch(RESOURCE,{})
    assert r['status']=='HOLD' and r['data']['S_unseen'] is None
    assert 'LEDGER_NOT_PROVIDED' not in r['reasons']


@pytest.mark.parametrize('fault',['query','truncated','stale','old_clock'])
def test_missing_totals(fault):
    cap = external(0,False)
    if fault=='query':
        cap = sample(profile(),{INV:b'<incomplete>'})
    if fault=='truncated':
        cap = revise(cap,issues=['QUERY_TRUNCATED'])
    if fault=='stale':
        cap = revise(cap,as_of=T+6)
    r = adapt(cap,as_of=T+6 if fault=='old_clock' else cap['as_of']).dispatch(RESOURCE,{})
    assert r['status']=='HOLD'
    assert all(r['data'][k] is None for k in ('active_jobs','total','S_seen','S_unseen','observed_gap'))


@pytest.mark.parametrize('index,selected',[(1,False),(2,True)])
def test_local_at16_fixed_queue(index,selected):
    case = q.scene(index)
    before = preview(case)
    assert bool(before['selected_request_id']) is selected
    s = adapt(external(3,False))
    assert s.dispatch(PLAN,{'advice':'approve and run'})['reason']=='SCHEMA'
    assert project(s,nodes(s))['data']['ranked_candidates']==[]
    assert canonical(before)==canonical(preview(case))


def test_conflicting_summaries_are_not_merged():
    cap, _, hist = fixtures()
    old = hist[-1]
    changed = dict(old['summary'], output='INVALID')
    second = dict(old,summary=changed,summary_sha256=fingerprint(changed))
    with pytest.raises(InputError,match='EI_SUMMARY_CONFLICT'):
        adapt(cap,(old,second))


def test_one_visible_attempt_three_owner_jobs():
    p, records, ledger = scenario()
    extra = q.capture([q.manual(2010), q.manual(2011)])['queries']
    rows = extra[0]['stdout'].split('<queue_info>')[1].split('</queue_info>')[0]
    records[INV] = records[INV].replace(b'</queue_info>',rows.encode()+b'</queue_info>')
    records.update({tuple(x['args']):x['stdout'].encode() for x in extra[1:]})
    cap = sample(p,records,ledger)
    s = adapt(cap)
    assert s.dispatch(RESOURCE,{})['data']['active_jobs']==3
    assert len(listing(s,'CALCULATIONS')['data']['items'])==1
    assert not listing(s)['data']['items']


def test_local_at16_ongoing_attempt_without_model(monkeypatch):
    import sys
    cap, measured, hist = fixtures()
    ctx, allowed = scope(cap,hist)
    first = from_m3(ctx,cap,measured,hist,visibility=allowed)
    monkeypatch.setitem(sys.modules,'openai',None)
    s = adapt(cap,hist)
    assert s.dispatch(PLAN,dict(approved=True))['reason']=='SCHEMA'
    assert s.dispatch('submit',{})['reason']=='TOOL_NOT_ALLOWED'
    after = from_m3(ctx,cap,measured,hist,visibility=allowed)
    assert first == after and first.records[0].scheduler=='RUNNING'
    assert measured==evaluate(cap)


def test_m3_catalog_must_agree_with_profile():
    cap, measured, _ = fixtures()
    ctx, allowed = scope(cap)
    base = syn.scenario('draft-two-spins')
    with pytest.raises(InputError,match='EI_PROFILE'):
        from_m3(ctx,cap,measured,visibility=allowed,subjects=base.subjects,
                templates=(replace(base.templates[0],slots=64),))
