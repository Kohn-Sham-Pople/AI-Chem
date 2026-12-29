"""B3.4 isolated cases. No dashboard, Windows installation or network required."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
from threading import Barrier

import pytest

from ai_chem_agent import (Stop, boundary_check, carry, carry_check, evidence, key_limit,
                           operations as ops, personal, reconciliation as csvs, resume,
                           resume_check as fixture, s2, settlement, smoke_secret, worksheet)
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import MODELS, digest, scope
from ai_chem_agent.smoke_store import day
from ai_chem_input.provenance import canonical

CTX = scope('4'*40)


@pytest.fixture
def case(tmp_path,request,monkeypatch):
    with boundary_check.no_external_io():
        for name in ('_console','_pipe','hidden'):
            monkeypatch.setattr(smoke_secret,name,lambda *a:pytest.fail('Windows input'))
        yield carry_check.sandbox(tmp_path,CTX,'2'*40,getattr(request,'param',0))


def desk(case):
    return ops.Desk(case.db,case.local,case.io,key=True,book=case)


def ready(case):
    carry_check.observe(case)
    case.claim('A')
    d = desk(case)
    assert personal.interview(d,store=True)['reviewable']
    d.review_release()
    return d


def snapshot(root):
    return {p.relative_to(root):(p.read_bytes(),p.stat().st_mtime_ns) if p.is_file() else None
            for p in root.rglob('*')}


def test_initial_rounded_display_suffix_and_dash_are_not_records(case,tmp_path):
    before = snapshot(tmp_path)
    r = evidence.report(case)
    assert before==snapshot(tmp_path) and not case.review.exists()
    o,a = r['original'],r['review']
    assert o['evidence_status']=='ARITHMETIC_MATCH_ONLY' and o['matched_requests']==1
    assert o['missing_evidence']==['KEY_LINK','COST_SCOPE','FINALITY']
    assert o['calculated_nusd']==o['reported_nusd']==106900 and o['delta_nusd']==0
    assert a['reason']=='KEY_LINK' and a['full_id_match']=='NOT_CHECKED'
    assert r['historical_unresolved']==r['effective_unresolved']==1 and r['new_unresolved']==0
    assert r['settled_nusd']==r['released_nusd']==0 and r['exposure_nusd']==2560000
    with pytest.raises(Stop):
        evidence.tracking(fixture.KEY[-6:])
    with pytest.raises(Stop):
        csvs.money('0.00011')
    v = evidence.observations(fixture.KEY)
    evidence.save_review(case,case.local(),o,v,case.now())
    r = evidence.report(case)
    assert r['review']['level']=='ID_MATCH_ONLY' and r['review']['reason']=='KEY_CUSTODY_UNCERTAIN'
    assert r['review']['capacity']['observed_remaining']=='UNKNOWN'
    assert r['settlement_status']=='NOT_SETTLED' and not case.state.exists() and not case.io.sent


@pytest.mark.parametrize('bad',['','example','key-','key-abc','KEY-example','key-xxxx\nsecond',
                               'https://example.invalid','key-trailing ','sk-'+'do-not-hash','key-sk-invalid',
                               'key-abc\x001234','key-abc,other'])
def test_never_hash_or_echo_nonpublic_input(bad,monkeypatch,capsys):
    monkeypatch.setattr(csvs,'identifier',lambda *a:pytest.fail('digest before validation'))
    with pytest.raises(Stop,match='^PUBLIC_ID_FORMAT$'):
        evidence.tracking(bad)
    assert capsys.readouterr()==('','')


@pytest.mark.parametrize('key',['key-Example','key-Xxample','key-exampleOther'])
def test_full_id_exact(case,key,monkeypatch):
    monkeypatch.setattr(worksheet,'hidden',lambda prompt:key)
    with pytest.raises(Stop,match='ID_CONFLICT'):
        worksheet.prepare(case)
    assert not case.review.exists() and not case.io.sent


def test_prepare_and_withdraw(case,monkeypatch):
    count = []
    def read(prompt):
        count.append(prompt)
        return fixture.KEY
    monkeypatch.setattr(worksheet,'hidden',read)
    ask = case.io.ask
    case.io.ask = lambda q:'?' if '교체' in q else ask(q)
    worksheet.prepare(case)
    item = case.review/'review-00001.json'
    raw = item.read_bytes()
    assert fixture.KEY.encode() not in raw and fixture.TARGET['project'].encode() not in raw
    assert case.evidence()['evidence_status']=='ARITHMETIC_MATCH_ONLY'
    case.io.ask = lambda q:'KEEP'
    worksheet.prepare(case)
    assert len(count)==1 and len(list(case.review.iterdir()))==1
    case.io.ask = lambda q:'WITHDRAW'
    worksheet.prepare(case)
    with pytest.raises(Stop,match='WITHDRAWN'):
        evidence.report(case)
    assert item.read_bytes()==raw and not case.state.exists()


@pytest.mark.parametrize('change,reason',[
    (dict(custody='NO'),'KEY_CUSTODY_UNCERTAIN'),(dict(custody='UNKNOWN'),'KEY_CUSTODY_UNCERTAIN'),
    (dict(filters='UNKNOWN'),'ACTIVITY_SCOPE_REQUIRED'),(dict(unique='NO'),'OBSERVATION_CONFLICT'),
    (dict(window=[fixture.DATA+1,fixture.DATA+86400]),'ACTIVITY_SCOPE_REQUIRED'),
    (dict(window=[fixture.DATA,fixture.DATA+86399]),'ACTIVITY_SCOPE_REQUIRED'),
    (dict(changes='UNKNOWN'),'CURRENT_REVIEW_REQUIRED'),(dict(exclusive='UNKNOWN'),'CURRENT_NET_BALANCE_REQUIRED'),
    (dict(limit=None),'CURRENT_NET_BALANCE_REQUIRED')])
def test_visibility_and_custody(case,change,reason):
    carry_check.observe(case,**change)
    assert evidence.report(case)['review']['reason']==reason
    with pytest.raises(Stop):
        case.claim('A')
    assert not case.state.exists() and not case.io.sent


def test_key_balance_review_only(case):
    value = key_limit.parse('key_limit',case.io.answers['key_limit'])
    assert carry.capacity(case.event,case.evidence(),value,True,case.now(),case.now()+900)['internal_nusd']==497440000
    value.update(basis='LIMIT_ONLY',remaining_nusd=None,observed_nusd=None)
    carry_check.observe(case,limit=value)
    r = evidence.report(case)['review']
    assert r['capacity']['internal_nusd']==497440000 and r['capacity']['observed_remaining']=='UNKNOWN'
    assert r['provisional_A']=='BLOCKED'
    with pytest.raises(Stop,match='CURRENT_NET_BALANCE_REQUIRED'):
        case.claim('A')
    assert resume.balance(value,dict(paid=106900,previous_month='202612'),case.now(),case.now()+31,
                          281600000)=='CURRENT_NET_BALANCE_REQUIRED'


@pytest.mark.parametrize('text,reason',[('0.281599999','REMAINING'),('0.5','BALANCE_CONFLICT'),
                                        ('0.499893099','BALANCE_CONFLICT')])
def test_balance_conflict(case,text,reason):
    carry_check.observe(case,limit=key_limit.parse('key_limit','ENFORCED 202612 0.50 REMAINING '+text))
    with pytest.raises(Stop,match=reason):
        case.claim('A')
    assert not case.state.exists() and not case.io.sent


def test_model_cap_and_day(case):
    a = carry.budget(case.event,case.now())
    assert a==dict(held_nusd=2560000,reserve_nusd=281600000,total_nusd=284160000,
                   before_nusd=497440000,after_nusd=215840000,luna_nusd=2560000,
                   excess_nusd=0,daily_prior_nusd=2560000)
    assert carry.budget(case.event,case.now()+86400)["daily_prior_nusd"]==0
    assert carry.budget(case.event,case.event['sent'])['daily_prior_nusd']==2560000
    b = carry.budget(case.event,case.now(),'B')
    assert (b['total_nusd'],b['luna_nusd'],b['excess_nusd'])==(286720000,5120000,120000)
    with pytest.raises(Stop,match='LUNA_MODEL_LIMIT'):
        case.claim('B')
    assert not case.io.prompts and not case.io.sent and not case.io.reads and not case.state.exists()


def test_independent_axes(case,tmp_path):
    directory = tmp_path/'source'
    fixture.supplement(directory)
    (directory/'key.json').unlink()
    case.files['support'] = directory
    r = evidence.report(case)
    assert r['original']['missing_evidence']==['KEY_LINK','COST_SCOPE','FINALITY']
    assert r['review']['independent']==dict(key='UNKNOWN',activity='SOURCE_REVIEWED',billing='SOURCE_REVIEWED')
    (directory/'billing.source').write_bytes(b'changed')
    assert evidence.report(case)['review']['level']=='REVIEW_REQUIRED'


def sources(case,folder):
    fixture.supplement(folder)
    case.files['support'] = folder
    data = {}
    for p in folder.glob('*.json'):
        data[p.stem] = json.loads(p.read_bytes())
        del data[p.stem]['sha256']
        p.unlink()
    return data


def test_transcription(case,tmp_path,monkeypatch):
    folder = tmp_path/'source'
    data = sources(case,folder)
    monkeypatch.setattr(worksheet,'enter',lambda io,k:dict(data[k]))
    case.io.ask = lambda _:'TRANSCRIBE'
    result = worksheet.transcribe(case)
    assert result==case.evidence() and result['evidence_status']=='MANUAL_REVIEW_CANDIDATE'
    assert not case.state.exists()
    with pytest.raises(Stop):
        worksheet.transcribe(case)


@pytest.mark.parametrize('fault',['duplicate','csv','draft','clock','amount','missing','reuse','late'])
def test_no_inferred_finality(case,tmp_path,monkeypatch,fault):
    folder = tmp_path/'source'
    data = sources(case,folder)
    carry_check.observe(case)
    if fault in ('duplicate','csv','draft'):
        p = dict(duplicate=folder/'key.source',csv=case.files['folder']/fixture.USAGE,
                 draft=case.review/'review-00001.json')[fault]
        (folder/'billing.source').write_bytes(p.read_bytes())
    elif fault=='clock':
        data['billing']['finalized'] = case.now()+1
    elif fault=='amount':
        data['billing']['amount_nusd'] += 1
    elif fault=='missing':
        del data['billing']['finalized']
    elif fault=='reuse':
        data['key']['project'] = digest('different')
    def confirm(_):
        if fault=='late':
            (folder/'activity.source').write_bytes(b'another')
        return 'TRANSCRIBE'
    case.io.ask = confirm
    monkeypatch.setattr(worksheet,'enter',lambda io,k:data[k])
    with pytest.raises(Stop):
        worksheet.transcribe(case)
    assert not list(folder.glob('*.json')) and not case.state.exists()


def test_draft_change_and_reuse(case):
    first = carry_check.observe(case)
    assert carry_check.observe(case)==first
    case.io.epoch += 1
    second = carry_check.observe(case,exclusive='UNKNOWN')
    assert second['previous']==digest(first)
    (case.files['folder']/fixture.COST).write_bytes(fixture.export(True)+b'\n')
    with pytest.raises(Stop):
        case.claim('A')
    assert not case.state.exists()


def test_competing_version(case,tmp_path):
    old = settlement.Book(case.db,case.local,case.io,fixture.PRIOR,isolated_files=dict(case.files))
    assert old.state==case.state
    old.files['support'] = tmp_path/'sources'
    fixture.supplement(old.files['support'])
    carry_check.observe(case)
    barrier = Barrier(2)
    ask = case.io.ask
    def pause(message):
        barrier.wait(timeout=20)
        return ask(message)
    case.io.ask = pause
    def run(action):
        try:
            action()
            return 1
        except (Stop,FileExistsError):
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(run,(old.settle,lambda:case.claim('A'))))==1
    assert len(list(case.state.iterdir()))==1
    with pytest.raises(Stop):
        case.claim('A')
    assert not case.io.sent


def test_partial_claim_fails_closed(case):
    create_private(case.state)
    assert evidence.report(case)['claim']=='PARTIAL_CLAIM'
    with pytest.raises(Stop):
        case.claim('A')
    with pytest.raises(Stop):
        case.verify(case.local())
    assert not list(case.state.iterdir())


def test_release_and_windows(monkeypatch):
    scripts = Path(__file__).resolve().parents[2]/'scripts/windows'
    monkeypatch.syspath_prepend(str(scripts))
    import agent
    import s2_actions
    assert agent.B34_BASE==ops.B34_PARENT
    ps = (scripts/'Invoke-B4B34Offline.ps1').read_text('ascii')
    assert all(s in ps for s in (ops.CARRY_ROOT,ops.RESUME_ROOT+'-src',ops.B34_PARENT,
               s2_actions.B33_REPORT,'@(1,2)','powershell.exe','-Part $number','6,2,2'))
    assert not any(s in ps for s in (*ops.ACTIONS,*ops.RESUME_ACTIONS,'-Lane live','S2Run','S2EvidencePrepare'))
    assert ps.index('ExportS2Report')<ps.index('S2EvidenceCheck')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    old = scope(ops.B34_PARENT)
    old.update(code=s2_actions.B33_CODE,policy='ei-c2-b4-b33-1')
    assert digest(old)=='29520c19a604bbf2de1ba706bfca4c9fcf33427557a8596fe7d3b9e3bf59cd3b'
    assert carry.policy()['options']=={'A':resume.policy()['options']['A']}
    assert carry.policy()['active'] is False and carry.policy()['default']=='STRICT'


def test_six_decisions_then_follow_up(case,tmp_path):
    d = ready(case)
    with pytest.raises(Stop):
        d.run()
    assert not case.io.sent
    pending = evidence.report(case)
    assert pending['settlement_status']=='NOT_SETTLED' and pending['effective_unresolved']==1
    assert pending['provisional_observed_nusd']==106900 and pending['exposure_nusd']==2560000
    grant = d.issue()
    assert grant.policy_id==carry.ID and grant.models==MODELS[1:]
    assert grant.stage_limit==grant.daily_limit==497440000 and grant.total_limit==4997440000
    assert grant.max_requests==6 and grant.plan_digest==resume.policy()['options']['A']['matrix']
    assert grant.duration<=900 and not case.io.terms
    assert set(carry.EXTRA)<={r['item'] for r in d.load('decision-2')['choices']}
    assert not case.io.sent and not case.io.reads
    with pytest.raises(Stop,match='RUN_NOT_TERMINAL'):
        case.settlement_review()
    claim = (case.state/'carry').read_bytes()
    result = desk(case).run()
    assert result['disposition']=='COMPLETE' and result['incident_disposition']=='HOLD'
    assert result['effective_unresolved']==1 and result['previous_settled_nusd']==0
    assert result['combined_exposure_nusd']==2560000+result['totals']['settled_nusd']
    assert [m for _,m in case.io.sent]==[m for m in MODELS[1:] for _ in range(2)]
    assert d.exists('consumed') and d.exists('decision-6')
    folder = tmp_path/'final'
    fixture.supplement(folder)
    case.files['support'] = folder
    final = case.settlement_review()
    assert final['replaced_nusd']==106900 and final['released_nusd']==2453100
    assert final['combined_nusd']==106900+result['totals']['settled_nusd']
    assert final['effective_unresolved']==0 and final['evaluation']=='UNAVAILABLE'
    assert case.final_view()==final and (case.state/'carry').read_bytes()==claim
    assert s2.review(case.db)==result
    for action in (case.settlement_review,desk(case).run,lambda:case.claim('A'),lambda:case.claim('B')):
        with pytest.raises(Stop):
            action()
    (folder/'billing.source').write_bytes(b'adjusted')
    with pytest.raises(Stop,match='ADJUSTMENT_REQUIRED'):
        case.final_view()
    assert len(case.io.sent)==6


@pytest.mark.parametrize('case',[1,2],indirect=True)
def test_terra_stop_and_independent_legacy_settlement(case,tmp_path):
    d = ready(case)
    d.issue()
    with pytest.raises(Stop):
        d.run()
    report = s2.review(case.db)
    assert report['disposition']=='HOLD' and report['previous_exposure_nusd']==2560000
    assert [m for _,m in case.io.sent]==[MODELS[1]]*2
    assert report['totals']['reserved_nusd']==25600000
    folder = tmp_path/'final'
    case.files['support'] = folder
    if case.io.lane==ops.KEY_LANES[1]:
        assert report['totals']['incident_exposure_nusd']==30640000
        assert report['requests'][-1]['settlement_difference']==5040000
        fixture.supplement(folder,fault=('billing','adjustments_nusd',1))
        with pytest.raises(Stop,match='ADJUSTMENT_REQUIRED'):
            case.settlement_review()
        assert case.hold.exists()
    else:
        assert report['combined_unknown_nusd']==28160000 and report['effective_unresolved']==2
        fixture.supplement(folder)
        final = case.settlement_review()
        assert final['effective_unresolved']==1 and final['combined_nusd']==25706900
        summary = evidence.report(case)
        assert summary['effective_unresolved']==1 and summary['new_exposure_nusd']==25600000
        assert summary['settled_nusd']==106900 and summary['released_nusd']==2453100
    with pytest.raises(Stop):
        desk(case).run()


@pytest.mark.parametrize('fault',['expired','cancel','risk','revoke','clock','switch','tamper','month'])
def test_zero_http(case,fault):
    d = ready(case)
    original = case.io.ask
    if fault=='risk':
        case.io.ask = lambda q:'!' if 'ACCEPT finality' in q else original(q)
        with pytest.raises(Stop):
            d.issue()
        assert d.exists('revoked')
    else:
        d.issue()
        if fault=='expired':
            case.io.epoch += 870
        if fault=='month':
            case.io.epoch += 31*86400
        if fault=='clock':
            case.io.epoch -= 1
        if fault=='switch':
            old = case.local()
            case.local = lambda:ops.Binding(old.tree,digest('reinstalled'),old.owner,old.receipts,())
        if fault=='tamper':
            (case.state/'carry').write_bytes(b'{}')
        if fault=='revoke':
            d.revoke()
        if fault=='cancel':
            case.io.ask = lambda q:'!' if q.startswith('직전 전송') else original(q)
        with pytest.raises(Stop):
            desk(case).run()
    assert not case.io.sent and not case.io.reads


@pytest.mark.parametrize('fault',['before_settle','timeout','revoked_after_count'])
def test_interruptions_stay_consumed(case,fault):
    d = ready(case)
    d.issue()
    def checkpoint(label):
        if fault=='before_settle' and label=='BEFORE_SETTLE' and len(case.io.sent)==2:
            raise KeyboardInterrupt
        if fault=='revoked_after_count' and label=='SETTLED':
            desk(case).revoke()
    if fault=='timeout':
        answer = case.io.respond
        def respond(path,body):
            if len(case.io.sent)==2:
                raise TimeoutError
            return answer(path,body)
        case.io.respond = respond
    with pytest.raises(Stop):
        d.run(checkpoint)
    assert len(case.io.sent)==(1 if fault=='revoked_after_count' else 2)
    if fault!='revoked_after_count':
        assert s2.review(case.db)['combined_unknown_nusd']==28160000
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        desk(case).run()


def test_real_transcription_questions_and_independent_hashes(case,tmp_path,monkeypatch):
    folder = tmp_path/'records'
    sources(case,folder)
    start,end = '20261228000000','20261229000000'
    facts = iter([start,end,'REQUEST_KEY_CUSTODY_VERIFIED',
                  start,end,'UNIQUE_ORGANIZATION',MODELS[0],'1','349','144','default','100','500',
                  'NONE','ALL_PROJECTS_ALL_ENDPOINTS','0',
                  start,end,'UNIQUE_ORGANIZATION',end,'FINAL_COST','usd','0.000106900','0','0','TRANSCRIBE'])
    target = fixture.TARGET
    ids = iter([target['organization'],target['project'],fixture.KEY,target['key_label'],
                target['organization'],target['project'],fixture.KEY,target['organization']])
    case.io.ask = lambda _:next(facts)
    monkeypatch.setattr(worksheet,'hidden',lambda _:next(ids))
    row = worksheet.transcribe(case)
    assert row['billing']=='REVIEWABLE_COST'
    for part in evidence.PARTS:
        raw = (folder/(part+'.json')).read_bytes()
        assert all(item.encode() not in raw for item in [fixture.KEY,*target.values()])
    assert evidence.report(case)['review']['reason']=='SEPARATE_MANUAL_REVIEW'
    assert not case.state.exists() and not case.io.sent


def test_review_estimate_from_questions(case,monkeypatch):
    monkeypatch.setattr(worksheet,'hidden',lambda _:fixture.KEY)
    answers = iter(['Y','Y','20261223000000 20261229000000','Y','Y','Y','202612 0.50'])
    confirm = case.io.ask
    case.io.ask = lambda q:confirm(q) if 'SAVE ' in q else next(answers)
    worksheet.prepare(case)
    r = evidence.report(case)['review']
    assert r['capacity']['basis']=='REVIEW_ESTIMATE_ONLY'
    assert r['capacity']['observed_remaining']=='UNKNOWN'
    assert r['provisional_A']=='BLOCKED' and r['budget_B']['excess_nusd']==120000
    assert not case.state.exists()


def test_exchange_while_reading(case,monkeypatch):
    file = case.files['folder']/fixture.USAGE
    original = os.fstat
    def swap(fd):
        s = original(fd)
        if s.st_ino==file.stat().st_ino:
            replacement = file.with_suffix('.tmp')
            replacement.write_bytes(file.read_bytes())
            file.rename(file.with_suffix('.old'))
            replacement.replace(file)
        return s
    monkeypatch.setattr(os,'fstat',swap)
    with pytest.raises(Stop,match='EVIDENCE_CHANGED'):
        csvs.read(file)


@pytest.mark.parametrize('fault',['symlink','permission','hardlink','invalid','revoked'])
def test_private_evidence_failures(case,tmp_path,fault):
    folder = tmp_path/'local'
    fixture.supplement(folder)
    case.files['support'] = folder
    path = folder/'activity.json'
    if fault=='permission':
        path.chmod(0o644)
    elif fault=='symlink':
        tmp = tmp_path/'moved'
        path.rename(tmp)
        path.symlink_to(tmp)
    elif fault=='hardlink':
        os.link(path,tmp_path/'link')
    elif fault=='invalid':
        path.write_bytes(b'{')
    else:
        path.unlink()
        (folder/'key.source').write_bytes(b'changed')
    r = evidence.report(case)
    assert r['review']['provisional_A']=='BLOCKED' and 'CONFLICT' in r['review']['independent'].values()
    assert not case.state.exists() and not case.io.sent
