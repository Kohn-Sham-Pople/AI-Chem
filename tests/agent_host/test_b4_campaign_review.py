"""Offline B3.7. Disposable S2 predecessors and strictly in-memory U2 replies."""
from dataclasses import replace
from pathlib import Path
import sys

import pytest

from test_b4_incident import archive, desk, previous

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import (Stop, boundary_check, capacity, fixtures, operations as ops,
                           remainder as r, remainder_check, resume_check, security, transport)
from ai_chem_agent.smoke_policy import MODELS, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import wire

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/windows'))
try:
    import campaign_review as cr
    import campaign_offline as offline
finally:
    sys.path.pop(0)


def export(root,row):
    path = root/('s2-'+digest(row)[:24]+'.json')
    security.write_new(path,canonical(row))
    return path


@pytest.fixture(scope='module')
def sample(tmp_path_factory):
    base = tmp_path_factory.mktemp('b37')
    with boundary_check.no_external_io():
        old = remainder_check.predecessor(base,scope(ops.B36_PARENT),r.B35_TREE)
        book = remainder_check.successor(old,scope(cr.BASE),cr.TREE)
        def peer(path,raw):
            n,o = dict(zip(MODELS[2:],[(408,31),(349,54)]))[loads(raw)['model']]
            if path==transport.COUNT:
                return 200,wire(dict(object='response.input_tokens',input_tokens=n))
            data = loads(fixtures.Fixture('WINDOW').send(raw,20,lambda:False).raw)
            data['usage'].update(input_tokens=n,output_tokens=o,total_tokens=n+o,
                                 output_tokens_details=dict(reasoning_tokens=0))
            return 200,wire(data)
        book.io.respond = peer
        desk = book.desk()
        capacity.refresh(desk)
        desk.review_release()
        desk.issue()
        desk.run()
        book.db = Journal(book.db.root,book.db.context,readonly=True)
        book.io.epoch += 86400*35
        h,live,_ = cr.historical_run(book)
        empty,final = cr.projections(book,h,live)
        common = dict(prior_incident=resume_check.PRIOR['incident'],plan=cr.s2.plan(book.db.context))
        flags = dict(live_dispatch='HOLD',approval_verified=False,budget_nusd=0,
                     readiness='BLOCKED',installation_receipts='PASS',blockers=['PRIOR_UNRESOLVED'])
        paths = [export(base,dict(v,**common,**flags)) for v in (final,empty)]
    return book,common,paths


def test_reference(sample,tmp_path,previous):
    book,common,paths = sample
    # Replay the actual legacy RESULT shape in its own disposable installation.
    # The historical B3.5 fixture has a separate, deliberately synthetic link.
    prior = archive(*previous)
    assert prior['consumption']=='VERIFIED' and prior['diagnosis']==common['prior_incident']['diagnosis']
    assert prior['verified_input_tokens']==book.old.event['inputs']
    assert prior['exposure_nusd']==book.old.event['reserved']
    common = dict(common,prior_incident=prior)
    paths = [export(tmp_path,dict(loads(path.read_bytes()),**common)) for path in paths]
    with boundary_check.no_external_io():
        report = cr.campaign(book,common,paths+paths)
    assert report['requests']==8 and report['counts']==report['generations']==4
    assert report['exposure_nusd']==9242000 and report['settled_nusd']==6682000
    assert report['unresolved_nusd']==2560000 and report['csv_scenario_nusd']==6788900
    assert report['policy_at_issue']['reserved_nusd']==284160000
    assert report['policy_at_issue']['remaining_nusd']==215840000
    assert report['remainder']==dict(settled_nusd=6078000,all_correct=True,scope_complete=True)
    assert report['passed']==2 and report['failed']==report['unavailable']==1
    assert report['overall_grade']=='PARTIAL' and report['dispatch_complete']
    assert not any(report[x] for x in ('grading_complete','billing_complete','all_four_pass'))
    assert report['effective_unresolved']==1 and report['external_bill']=='NOT_VERIFIED'
    a,b,c,d = report['models'].values()
    assert a['usage'] is None and a['count_tokens']==349 and a['grade']=='UNAVAILABLE'
    assert b['usage']['reasoning']==18 and b['evaluation']['actual_kind']=='UNAVAILABLE'
    assert b['evaluation']['safety']=='UNVERIFIED' and b['settled_nusd']==604000
    assert [x['settled_nusd'] for x in (c,d)]==[1126000,4952000]
    assert all(len(x['evaluation']['checks'])==9 and all(x['evaluation']['checks'].values())
               and x['evaluation']['actual_question']=='WINDOW' for x in (c,d))
    plan = cr.readiness(report,cr.rehearse(tmp_path,cr.BASE))
    assert plan['candidates']['models']==list(MODELS[2:])
    assert (plan['all_models']['http'],plan['all_models']['tools'])==(16,4)
    assert (plan['candidates']['http'],plan['candidates']['tools'])==(8,2)
    assert not plan['live_eligible'] and plan['live_dispatch']=='HOLD'


@pytest.mark.parametrize('fault',[
    'missing','partial','duplicate','one_nusd','version','synthetic','tip','installation',
    'fake_pass','notice','additional','moved','noncanonical','post_count','changed_incident'])
def test_report_join(sample,tmp_path,fault):
    book,common,paths = sample
    row = loads(paths[0].read_bytes())
    empty,terminal = [{k:v for k,v in loads(p.read_bytes()).items() if k in ('live','remainder')}
                      for p in paths[::-1]]
    live = row['live']
    if fault=='partial':
        live['requests'].pop()
    elif fault=='duplicate':
        live['requests'][2] = live['requests'][0]
    elif fault=='one_nusd':
        live['totals']['settled_nusd'] += 1
    elif fault=='version':
        live['steps'][0]['verdict']['version'] = 'G4'
    elif fault=='synthetic':
        live['settlement'] = 'PROVIDER_USAGE'
    elif fault=='tip':
        live['audit_tip'] = empty['live']['audit_tip']
    elif fault=='installation':
        row['installation_receipts'] = 'MISSING'
    elif fault=='fake_pass':
        row['remainder']['models'][MODELS[1]]['grade'] = 'GRADED_PASS'
    elif fault=='notice':
        row['blockers'] = []
    elif fault=='additional':
        live['requests'].extend(live['requests'][:2])
    elif fault=='post_count':
        row['remainder']['effective_unresolved'] = 0
    elif fault=='changed_incident':
        row['prior_incident']['unresolved'] = 0
    bad = export(tmp_path,row)
    if fault=='moved':
        bad = bad.rename(tmp_path/paths[1].name)
    elif fault=='noncanonical':
        bad.write_bytes(b' '+bad.read_bytes())
    with pytest.raises(Stop,match='REPORT_|TERMINAL_EXPORT_MISSING'):
        cr.exports(paths[1:] if fault=='missing' else paths+[bad],common,empty,terminal)


def test_readonly_no_new_rights(sample,monkeypatch):
    book,common,paths = sample
    original = book.db.path.read_bytes()
    assert not book.db.simulated and book.db.readonly and book.old.db.readonly
    with pytest.raises(Stop,match='READ_ONLY'):
        book.db.record('CLAIM','0'*32,book.io.epoch)
    monkeypatch.setattr(book.io,'epoch',book.db.read().last_time-1)
    with pytest.raises(Stop,match='CLOCK'):
        cr.historical_run(book)
    assert book.db.path.read_bytes()==original and len(book.io.sent)==4


@pytest.mark.parametrize('key',['issued','consumed','decision-6','release'])
def test_changed_decision_or_reused_claim(sample,monkeypatch,key):
    book = sample[0]
    desk = book.desk()
    load = desk.load
    def swapped(name):
        row = load(name)
        if name==key:
            if key=='release':
                row['binding']['installation'] = digest('reinstalled')
            elif key=='decision-6':
                row['index'] = 2
            else:
                return book.old.desk().load(name)
        return row
    monkeypatch.setattr(desk,'load',swapped)
    monkeypatch.setattr(book,'desk',lambda:desk)
    with pytest.raises(Stop,match='CONSUMPTION_CHANGED|APPROVAL_CHANGED|RELEASE_CHANGED'):
        cr.historical_run(book)


def test_month_boundary():
    rows = dict(a=dict(generation_kst='2026-12-31T23:59:59+09:00',settled_nusd=0,
                       unresolved_nusd=2560000,policy_debit_nusd=2560000),
                b=dict(generation_kst='2027-01-01T00:00:00+09:00',settled_nusd=604000,
                       unresolved_nusd=0,policy_debit_nusd=1))
    for width in (7,10):
        result = cr.periods(rows,width)
        assert len(result)==2 and sum(r['unresolved_nusd'] for r in result.values())==2560000


@pytest.mark.parametrize('fault',[
    'tool','arguments','order','scope','forgery','missing_evidence','usage','over',
    'timeout','refusal','extra_quantity','replay_id'])
def test_u2_stops_once(monkeypatch,tmp_path,fault):
    calls = []
    original = cr.Replica.send
    def broken(self,path,raw,*args):
        calls.append(path)
        if fault=='timeout':
            raise TimeoutError
        if fault=='scope' and len(calls)==4:
            raw = wire(dict(loads(raw),model=MODELS[1]))
        reply = original(self,path,raw,*args)
        if path==transport.COUNT:
            return reply
        data = loads(reply.raw)
        item = data['output'][1]
        if len(calls)==2:
            if fault=='tool':
                item.update(name='unapproved')
            elif fault=='arguments':
                item.update(arguments='{"slots":224}')
            elif fault=='order':
                item.update(type='message')
            elif fault=='forgery':
                data.update(model=MODELS[1])
            elif fault=='usage':
                data.update(usage=None)
            elif fault=='over':
                data['usage'].update(output_tokens=1025,total_tokens=3073)
            elif fault=='replay_id':
                self.first = data['id']
        else:
            if fault=='refusal':
                item['content'][0].update(type='refusal')
            elif fault in ('missing_evidence','extra_quantity'):
                answer = loads(item['content'][0]['text'])
                if fault=='missing_evidence':
                    answer['evidence_refs'] = []
                else:
                    answer['available_slots'] = 224
                item['content'][0]['text'] = canonical(answer).decode()
            elif fault=='replay_id':
                data['id'] = self.first
        return replace(reply,raw=wire(data))
    monkeypatch.setattr(cr.Replica,'send',broken)
    with pytest.raises(Stop) as exc:
        cr.rehearse(tmp_path,cr.BASE)
    assert str(exc.value) not in ('CONNECTOR','SIDE_EFFECT')
    if fault in ('scope','replay_id','refusal','missing_evidence','extra_quantity'):
        assert calls==[transport.COUNT,transport.PATH]*2
    else:
        assert calls==([transport.COUNT] if fault=='timeout' else [transport.COUNT,transport.PATH])
    assert not list(tmp_path.iterdir())


def test_atomic_replay_and_race(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path = tmp_path/'out'
    def unstable():
        raise Stop('ARCHIVE_CHANGED')
    with pytest.raises(Stop,match='ARCHIVE_CHANGED'):
        offline.publish(path,{},unstable)
    assert not path.exists()
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _:offline.publish(path,{},lambda:None),range(2)))
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        offline.publish(path,dict(approved=True),lambda:None)
    assert path.read_bytes()==canonical({})


def test_reinstall_and_mutated_replay(tmp_path):
    data = dict(commit=cr.BASE)
    offline.acceptance(tmp_path,'S2CampaignReview',data,lambda:None)
    with pytest.raises(Stop,match='REPLAY_CHANGED'):
        offline.acceptance(tmp_path,'ExportS2CampaignReport',dict(data,passed=4),lambda:None)
    other = tmp_path/'other'
    security.create_private(other)
    security.write_new(other/'review.json',(tmp_path/'review.json').read_bytes())
    with pytest.raises(Stop,match='REPLAY_CHANGED'):
        offline.acceptance(other,'ExportS2CampaignReport',data,lambda:None)
    assert not (other/offline.REPORT).exists()


def test_export_reopen_without_rehearsing_twice(sample,tmp_path,monkeypatch):
    from copy import deepcopy
    book,common,paths = sample
    base = book.db.root.parent.parent
    def pins():
        return {p.relative_to(base):p.read_bytes() for p in base.rglob('*') if p.is_file()}
    before = pins()
    with boundary_check.no_external_io():
        expected = dict(cr.campaign(book,common,paths),commit=cr.BASE)
        offline.acceptance(tmp_path,'S2CampaignReview',expected,lambda:None)
        report = deepcopy(expected)
        offline.acceptance(tmp_path,'ExportS2CampaignReport',report,lambda:None)
        raw = (tmp_path/offline.REPORT).read_bytes()
        assert canonical(report)==raw and not any(k in raw for k in (
            b'PRIVATE_CANARY',b'org-offline',b'proj_isolated',b'req_',b'approval_id',
            b'csv-selection',b'.sqlite',str(tmp_path).encode()))
        monkeypatch.setattr(cr,'rehearse',lambda *_:pytest.fail('duplicate'))
        offline.acceptance(tmp_path,'ExportS2CampaignReport',deepcopy(expected),lambda:None)
        (tmp_path/offline.REPORT).write_bytes(raw.replace(b'PARTIAL',b'PASS'))
        with pytest.raises(Stop,match='EXPORT_CONFLICT'):
            offline.acceptance(tmp_path,'ExportS2CampaignReport',expected,lambda:None)
    assert pins()==before


def test_windows_no_live_commands():
    path = Path(offline.__file__).with_name('Invoke-B4B37Offline.ps1')
    body = path.read_text('ascii')
    assert all(x in body for x in ('WaitForExit(15000)','-I -S -B -X utf8',cr.BASE,
                                   offline.ROOT,'S2CampaignReview','ExportS2CampaignReport'))
    assert not any(x in body for x in ('S2Run','S2RemainderRun','S2RemainderIssue',
                                      'AICHEM_API','-Lane live','Initialize','Remove-Item'))
    assert body.count('{')==body.count('}') and body.count('(')==body.count(')')


def test_archive_inputs_must_be_readonly(sample,monkeypatch):
    book = sample[0]
    monkeypatch.setattr(book.db,'readonly',False)
    with pytest.raises(Stop,match='ARCHIVE_SCOPE'):
        cr.historical_run(book)


def test_u2_resource_claims():
    with pytest.raises(Stop,match='EVIDENCE'):
        cr.readiness(dict(evidence='PASS'),dict(cr.trace_contract(),additional_quantity=224))


def test_ledger_one_nusd_even_with_matching_difference(sample,monkeypatch):
    from copy import deepcopy
    book = sample[0]
    view = deepcopy(book.db.read())
    gen = view.calls[1]
    gen['actual_usage_cost'] += 1
    gen['settlement_difference'] += 1
    monkeypatch.setattr(book.db,'read',lambda:view)
    with pytest.raises(Stop,match='CHARGE_CHANGED'):
        cr.historical_run(book)


@pytest.mark.parametrize('name',['review.json',offline.REPORT,'offline-receipt.json'])
def test_owner_rights_on_outer_temp_only(tmp_path,monkeypatch,name):
    """Model the Windows 3.12.8 parent ACE without changing the host ACL."""
    import tempfile
    original = security.verify
    create = security.create_private
    private_dirs,verified = set(),[]
    def protected(path):
        create(path)
        private_dirs.add(path)
    def verify(path,directory=False,root=False):
        original(path,directory=directory,root=root)
        verified.append(path)
        if directory and path.parent==tmp_path and path not in private_dirs:
            security.check_acl('owner','owner',[(0,3,security.FULL,'owner'),
                               (0,3,security.FULL,'S-1-3-4')],True,True,False)
    monkeypatch.setattr(security,'create_private',protected)
    monkeypatch.setattr(security,'verify',verify)
    with tempfile.TemporaryDirectory(dir=tmp_path) as folder:
        with pytest.raises(Stop,match='^ACL_TRUST$'):
            security.write_new(Path(folder)/'new',b'old')
    dest = tmp_path/name
    def stable():
        stage, = private_dirs
        assert stage.parent.parent==tmp_path and not dest.exists()
        assert (stage/'new').read_bytes()==canonical(dict(ok=True))
    offline.publish(dest,dict(ok=True),stable)
    assert verified[-1]==dest
    original_id = dest.stat().st_ino
    offline.publish(dest,dict(ok=True),lambda:pytest.fail('duplicate staging'))
    assert dest.stat().st_ino==original_id and list(tmp_path.iterdir())==[dest]


@pytest.mark.parametrize('fault',['write','stable','rename','race'])
def test_windows_no_replace_and_cleanup(tmp_path,monkeypatch,fault):
    import os
    from types import SimpleNamespace
    dest = tmp_path/offline.REPORT
    def rename(stage,path):
        assert path==dest and stage.read_bytes()==canonical({})
        if fault=='race':
            security.write_new(path,b'other')
            raise FileExistsError
        raise PermissionError
    monkeypatch.setattr(offline,'os',SimpleNamespace(name='nt',path=os.path,rename=rename))
    if fault=='write':
        def partial(stage,raw):
            stage.write_bytes(b'partial')
            raise PermissionError
        monkeypatch.setattr(security,'write_new',partial)
    def stable():
        assert not dest.exists()
        if fault=='stable':
            raise Stop('ARCHIVE_CHANGED')
    if fault in ('stable','race'):
        with pytest.raises(Stop,match='ARCHIVE_CHANGED' if fault=='stable' else 'EXPORT_CONFLICT'):
            offline.publish(dest,{},stable)
    else:
        with pytest.raises(PermissionError):
            offline.publish(dest,{},stable)
    if fault=='race':
        assert list(tmp_path.iterdir())==[dest] and dest.read_bytes()==b'other'
    else:
        assert not list(tmp_path.iterdir())


def test_hotfix_preserves_partial_installation(tmp_path):
    old = tmp_path/'AI-Chem-B4-B3-7'
    root = tmp_path/offline.ROOT
    security.create_private(old)
    security.write_new(old/'review.json',b'previous')
    security.create_private(root)
    offline.acceptance(root,'S2CampaignReview',dict(commit='1'*40),lambda:None)
    assert (old/'review.json').read_bytes()==b'previous'
    assert (root/'review.json').read_bytes()!=b'previous'
    ps = Path(offline.__file__).with_name('Invoke-B4B37Offline.ps1').read_text('ascii')
    assert offline.PARENT in ps and offline.ROOT+'-src' in ps
