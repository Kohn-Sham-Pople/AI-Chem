"""B4-B3.1. Real S2 decisions, journal, worker protocol and settlement, memory peers only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import threading

import pytest

from ai_chem_agent import (Stop, account, boundary_check as bench, key_limit as key, operations as ops,
                           personal, residual, risk, s2, smoke_secret, smoke_policy)
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_policy import KEY_LANES, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical

CTX = scope('3'*40)
INSTALL = digest('isolated install')
TREE = 'c'*40
BIND = ops.Binding(TREE,INSTALL,digest('test sid'),digest('two receipts'),())
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'


def reopen(d):
    return ops.Desk(Journal(d.db.root,CTX),d.local,d.io,key=True)


@pytest.fixture
def desk(tmp_path,request,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('external port')
    for name in ('_console','_pipe'):
        monkeypatch.setattr(smoke_secret,name,forbidden)
    with bench.no_external_io():
        path = tmp_path/ops.ROOT/getattr(request,'param',KEY_LANES[0])
        create_private(path.parent)
        create_private(path)
        db = Journal(path,CTX,create=True)
        yield ops.Desk(db,lambda:BIND,bench.IsolatedIO(db,INSTALL,TREE),key=True)


def prepared(d):
    assert personal.interview(d,store=True)['reviewable']
    d.review_release()
    return reopen(d)


def test_hidden_is_never_proof_or_old_personal_approval(desk):
    d = desk
    assert not (account.REVIEWED_SOURCES or personal.REVIEWED_TERMS or d.io.terms)
    f = personal.interview(d)
    assert f['record']=='DRAFT' and not d.exists('observation-1')
    assert f['unknown']==['cache','failure','extras'] and f['required_choices']==list(key.RISKS)
    assert f['key_attribution']=='UNKNOWN' and f['post_success']=='NOT_ESTABLISHED'
    assert f['provider_bound']=='UNVERIFIED' and not f['eligible']
    for k in ('organization_limit','project_limit'):
        row = f['fields'][k]
        assert row['screen']==key.SOURCES[k] and row['observed']==d.now()
        assert row['visibility']=='NOT_VISIBLE' and row['verification']=='UNKNOWN'
    saved = personal.interview(d,store=True)
    assert saved['reviewable'] and not d.exists('release') and not d.exists('issue')
    assert reopen(d).status()['evidence']==saved
    record = personal.current(d)[2]
    release = d.context()[2]
    assert record['values']['project_limit']==dict(mode='NOT_VISIBLE',source='PROJECT_LIMITS',observed=d.now())
    for method in (residual,personal):
        old = method.assess(record,release,d.now(),())[1]
        assert not old['account_eligible'] and not old['fields']['project_limit']['eligible']
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        d.issue()
    assert not d.io.sent and not d.io.reads


@pytest.mark.parametrize('desk',KEY_LANES,indirect=True)
def test_fresh_end_to_end_key_only_and_private_summary(desk):
    d = desk
    result = bench.exercise(d.db,INSTALL,TREE,lambda:None)
    assert result==bench.summarize(reopen(d).db)==ops.read_record(d.state/'check-seal')
    assert result['provider_bound']=='UNVERIFIED' and result['hypothetical_terms'] is False
    assert result['organization_limit']==result['project_limit']=='NOT_VISIBLE'
    assert result['choices']==list(key.RISKS)
    report = s2.review(d.db)
    counts = result['totals']
    assert counts['external_bill']=='NOT_VERIFIED' and result['actual_api_requests']==0
    assert result['monthly_key']['configured_nusd']==result['monthly_key']['remaining_nusd']==500000000
    wire = canonical([report,result,d.load('observation-1')])
    assert all(v.encode() not in wire for v in ('org-offline','proj_isolated','연구용1','synthetic_','Bearer '))
    if d.db.root.name==KEY_LANES[0]:
        assert result['disposition']=='COMPLETE' and counts['unresolved']==0
        assert counts['reserved_nusd']==284160000 and counts['settled_nusd']==29836800
        assert counts['token_count_requests']==counts['generation_requests']==4
    elif d.db.root.name==KEY_LANES[1]:
        assert result['last_difference']==5040000 and counts['incident_exposure_nusd']==30640000
        assert [r['model'] for r in report['requests']]==[m for m in bench.MODELS[:2] for _ in range(2)]
    else:
        assert counts['unknown_exposure_nusd']==2560000 and counts['total_provider_requests']==2
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(d).run()


@pytest.mark.parametrize('field',personal.QUESTIONS)
def test_incomplete_observations_are_not_authority(desk,field):
    d = desk
    d.io.answers[field] = '?'
    f = personal.interview(d,store=True)
    assert field in f['missing_fields'] and not f['reviewable']
    d.review_release()
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED|PRICE_SCOPE_UNVERIFIED'):
        d.issue()
    assert not d.exists('issue') and not d.io.sent


def test_resume_partial_local_entry_without_refreshing_clock(desk):
    d = desk
    d.io.answers['organization_limit'] = '?'
    before = personal.interview(d,store=True)
    d = reopen(d)
    d.io.epoch += 71
    d.io.prompts.clear()
    d.io.answers['organization_limit'] = 'NOT_VISIBLE'
    after = personal.interview(d,store=True)
    assert after['valid_until']==before['valid_until'] and after['reviewable']
    assert after['fields']['organization_limit']['observed']==d.now()
    assert after['fields']['project_limit']['observed']==before['observed']
    assert [p.split(']')[0] for p in d.io.prompts if p.startswith('[')]==['[organization_limit']
    assert personal.interview(d,store=True)==after and personal.current(d)[0]==2


@pytest.mark.parametrize('field,bad',[
    ('project_scope','SHARED'),('project_scope','EXCLUSIVE_PROJECT_KEY'),('project_scope','TWO_ACTIVE_KEYS'),
    ('access','ALL_FOUR_AND_BOTH'),('access','UNRESTRICTED'),('history','OTHER_USAGE'),
    ('region','REGIONAL'),('plan','NEGOTIATED'),('key_limit','ENFORCED 202612 5.00 REMAINING 0.50'),
    ('key_limit','ENFORCED 202612 0.50 REMAINING 0.499999999'),
    ('key_limit','ENFORCED 202612 0.50 ZERO_USAGE 0.01'),('key_limit','ENFORCED 202612 0.50 REMAINING 0'),
    ('key_limit','ENFORCED 202612 0.50 REMAINING 0.500000001'),
    ('key_limit','ENFORCED 202611 0.50 REMAINING 0.50'),
    ('organization_limit','ENFORCED 202612010900 202701010900 0.2'),
    ('organization_limit','ALERT 202612010900 202612020900 2'),
    ('project_limit','NO_LIMIT'),('project_limit','ENFORCED 202612010900 202701010900 0.50'),
])
def test_no_scope_exceptions(desk,field,bad):
    desk.io.answers[field] = bad
    assert field in personal.interview(desk)['missing_fields']
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        personal.interview(desk,store=True)
    assert not desk.io.sent and not desk.exists('observation-1')


@pytest.mark.parametrize('field',personal.LIMITS)
@pytest.mark.parametrize('bad',['','UNKNOWN','NOT_VISIBLE ','BLOCKED'])
def test_no_inferred_limits(field,bad):
    with pytest.raises(Stop):
        key.parse(field,bad)


@pytest.mark.parametrize('bad',['NO_LIMIT','NOT_VISIBLE','ALERT 202612 0.50 REMAINING 0.50',
    'ENFORCED 202612 0.50','ENFORCED 202613 0.50 REMAINING 0.50','ENFORCED 202612 0.50 ZERO_USAGE -1',
    'ENFORCED 202612 0.5000000001 REMAINING 0.50'])
def test_key_is_mandatory(bad):
    with pytest.raises(Stop,match='KEY_LIMIT_FORMAT|PERIOD'):
        key.parse('key_limit',bad)


def test_calendar_rollover_and_send_margin(desk):
    start,end = key.month_window('202612')
    assert start==int(datetime(2026,12,1,12,tzinfo=timezone.utc).timestamp())
    assert end==int(datetime(2026,12,31,10,tzinfo=timezone.utc).timestamp())
    v = dict(key_limit=key.parse('key_limit',desk.io.answers['key_limit']),history='UNUSED_NEW_PROJECT')
    assert key.reason('key_limit',v,start-1,start+2)=='PERIOD'
    assert not key.reason('key_limit',v,start,end)
    assert key.reason('key_limit',v,end-1,end+1)=='PERIOD'
    desk.io.epoch = end-31
    d = prepared(desk)
    assert d.issue().duration==31
    d.io.epoch += 1
    with pytest.raises(Stop,match='EXPIRED'):
        d.run()
    d.io.epoch += 30
    assert d.status()['evidence']['record']=='EXPIRED' and not d.io.sent


def test_free_history_requires_direct_balance_and_visible_org(desk):
    d = desk
    d.io.answers.update(history='ONLY_RECONCILED_FREE_S1',
                        organization_limit='ENFORCED 202612010900 202701010900 0.50')
    assert 'key_limit' in personal.interview(d)['missing_fields']
    d.io.answers['key_limit'] = 'ENFORCED 202612 0.50 REMAINING 0.50'
    f = personal.interview(d,store=True)
    assert f['reviewable'] and f['monthly_key']['basis']=='REMAINING'
    assert 'organization_limit' not in f['required_choices'] and 'project_limit' in f['required_choices']


@pytest.mark.parametrize('what',['organization_limit','project_limit','key_limit','key_label','project'])
def test_no_hiding_a_previous_limit_or_rotation(desk,what):
    d = desk
    personal.interview(d,store=True)
    old = d.load('observation-1')
    if what in personal.LIMITS:
        old['record']['values'][what] = personal.parse(what,'ENFORCED 202612010900 202612280900 0')
        d.path('observation-1').write_bytes(canonical(dict(body=old,seal=digest(old))))
    else:
        d.io.answers[what] += '2'
    personal.withdraw(d)
    with pytest.raises(Stop,match='LIMIT_OR_TARGET_CHANGED'):
        personal.interview(reopen(d),store=True)
    assert not d.io.sent


@pytest.mark.parametrize('name',key.RISKS)
def test_refusal_of_any_required_item_stops_before_http(desk,name):
    d = prepared(desk)
    ask = d.io.ask
    d.io.ask = lambda msg:'!' if msg.startswith('위험 ['+name+']') else ask(msg)
    with pytest.raises(Stop,match='CANCELLED'):
        d.issue()
    assert d.exists('revoked') and not d.io.sent and not d.io.reads


@pytest.mark.parametrize('fault',['changed','risk','release','key','expired','withdraw','revoke','final'])
def test_no_stale_grant_after_restart(desk,fault):
    d = prepared(desk)
    grant = d.issue()
    assert grant.duration==900 and grant.policy_id==key.ID
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        replace(grant,policy_id=residual.ID).verify(CTX,d.now(),False)
    if fault in ('changed','release','risk'):
        name = dict(changed='observation-1',release='release',risk='decision-2')[fault]
        body = d.load(name)
        if fault=='changed':
            body['record']['values']['organization_limit'] = personal.parse('organization_limit','NO_LIMIT')
        elif fault=='risk':
            body['choices'].pop()
        else:
            body['binding']['tree'] = '0'*40
        d.path(name).write_bytes(canonical(dict(body=body,seal=digest(body))))
    elif fault=='key':
        d.io.answers['key_label'] += '2'
    elif fault=='expired':
        d.io.epoch += 900
    elif fault=='withdraw':
        personal.withdraw(d)
    elif fault=='final':
        ask = d.io.ask
        d.io.ask = lambda msg:'!' if msg.startswith(risk.DECISIONS[-1]) else ask(msg)
    else:
        d.revoke()
    expected = dict(changed='APPROVAL_CHANGED',risk='RISK_CHOICES',release='OFFLINE_RELEASE',
                    key='CREDENTIAL_SCOPE',expired='EXPIRED',withdraw='ACCOUNT_UNVERIFIED',
                    revoke='REVOKED',final='CANCELLED')
    with pytest.raises(Stop,match=expected[fault]):
        reopen(d).run()
    assert not d.io.sent and not d.io.reads


def test_exclusive_claim_under_concurrent_runs(desk):
    d = prepared(desk)
    d.issue()
    barrier = threading.Barrier(2)
    ask = d.io.ask
    d.io.ask = lambda msg:'!' if msg.startswith(risk.DECISIONS[-1]) else ask(msg)

    def attempt(_):
        worker = reopen(d)
        barrier.wait(60)
        try:
            worker.run()
        except FileExistsError:
            return 'RUN_CONSUMED'
        except Stop as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt,range(2)))==['CANCELLED','RUN_CONSUMED']
    assert not d.io.sent and not d.io.reads


class Lost(BaseException):
    pass


@pytest.mark.parametrize('cause',['key429','forbidden','timeout','crash','revoke','withdraw'])
def test_stop_without_switch_or_retry(desk,cause,monkeypatch):
    d = prepared(desk)
    d.issue()
    responder = d.io.respond

    def respond(path,body):
        if path==bench.transport.PATH:
            if cause=='key429':
                return 429,b'{"error":{"code":"api_key_spend_limit_exceeded"}}'
            if cause=='forbidden':
                return 403,b'{"error":{"message":"private detail"}}'
            if cause=='timeout':
                raise TimeoutError()
        return responder(path,body)

    original = smoke_secret.S2Channel.permit

    def permit(channel,*args):
        original(channel,*args)
        if len(d.io.sent)==1:
            if cause=='revoke':
                reopen(d).revoke()
            if cause=='withdraw':
                personal.withdraw(reopen(d))
            if cause=='crash':
                raise Lost()
    d.io.respond = respond
    monkeypatch.setattr(smoke_secret.S2Channel,'permit',permit)
    if cause=='crash':
        with pytest.raises(Lost):
            d.run()
    else:
        expected = dict(key429='BILLING_LIMIT',forbidden='AUTH_FORBIDDEN',timeout='TIMEOUT',
                        revoke='REVOKED',withdraw='ACCOUNT_UNVERIFIED')
        with pytest.raises(Stop,match=expected[cause]):
            d.run()
    assert len(d.io.sent)==(1 if cause in ('revoke','withdraw','crash') else 2)
    assert d.io.reads==1
    report = s2.review(reopen(d).db)
    assert report['totals']['unknown_exposure_nusd']==2560000 and report['disposition']=='HOLD'
    assert b'private detail' not in canonical(report)
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(d).run()


def test_releases_and_ps51_entry(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    import s2_actions
    assert agent.B31_BASE==ops.B31_PARENT and set(agent.MANAGED)==set(ops.ACTIONS)
    assert set(ops.KEY_ACTIONS)<=set(agent.ACTIONS)
    ps = (SCRIPTS/'Invoke-B4B31Offline.ps1').read_text('ascii')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    assert all(s in ps for s in (*KEY_LANES,ops.ROOT,ops.B31_PARENT,key.PIN,key.TEXT,
                                  'AI-Chem-B4-B3-src','INDEPENDENT_RUN','S2KeyCheck','ExportS2Report'))
    assert all(s not in ps for s in (*ops.ACTIONS,'S2KeyRecord','S2Run','-Lane live'))
    prior = scope(ops.B31_PARENT)
    prior.update(policy='ei-c2-b4-b3-1',code='97f275a0adfecb3220ae06fc35b6567ff2d5628e96e3a404fbb507051e0a0c38')
    assert digest(prior)=='709fe5d3dad3eb6d87887bc514c45e1cd052e955bd4e8c5b948fab3db2927dda'
    assert s2_actions.B2_REPORT not in ps
    p = key.policy()
    assert p['default']=='STRICT' and p['active'] is False
    assert p['candidate_nusd']==dict(campaign=5000000000,daily=500000000,stage=500000000,
                                   request=204800000,models=[5000000,45000000,90000000,360000000])
    assert p['matrix']==smoke_policy.S2_MATRIX and p['scenario_s2_nusd']['G']==284160000


def test_missing_usage_history_must_be_completed_before_derivation(desk):
    desk.io.answers['history'] = '?'
    draft = personal.interview(desk,store=True)
    assert not draft['reviewable'] and 'monthly_key' not in draft
    assert set(draft['missing_fields'])=={'history','key_limit'}
    desk.io.answers['history'] = 'UNUSED_NEW_PROJECT'
    desk.io.prompts.clear()
    f = personal.interview(reopen(desk),store=True)
    assert f['reviewable'] and f['monthly_key']['remaining_nusd']==key.CAP
    assert [p.split(']')[0] for p in desk.io.prompts if p.startswith('[')]==['[history']


def test_prior_file_guard_rechecks_bytes_and_busy_journal(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import s2_actions as cmd
    from ai_chem_agent.security import write_new
    monkeypatch.setattr(cmd.persistence,'native_locations',lambda p:None)
    root = tmp_path/ops.ROOT
    for name in ('AI-Chem-B3-A','AI-Chem-B3-C',cmd.ROOT,cmd.B4,'AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3'):
        old = root.with_name(name)
        state = old/'state'
        for path in (old,state,old/'offline',old/'reports',old/'reports'/'b2'):
            create_private(path)
        write_new(state/'b2.id',canonical(dict(databases=dict(offline={}))))
        for file in [old/'runtime.id',state/'persistence-first.json',state/'persistence-second.json',
                     state/'s2-prior.json',old/'offline'/'b2-smoke.sqlite3']:
            write_new(file,b'fixture')
    report = old/'reports'/'b2'/'s2-fixture.json'
    write_new(report,b'original')
    initial = cmd.prior_snapshot(root)
    assert initial==cmd.prior_snapshot(root)
    report.write_bytes(b'modified')
    assert initial!=cmd.prior_snapshot(root)
    report.write_bytes(b'original')
    assert initial==cmd.prior_snapshot(root)
    write_new(old/'state'/'s2-issue',b'fixture')
    assert initial!=cmd.prior_snapshot(root)
    write_new(old/'offline'/'b2-smoke.sqlite3-wal',b'change')
    with pytest.raises(Stop,match='BUSY'):
        cmd.prior_snapshot(root)
