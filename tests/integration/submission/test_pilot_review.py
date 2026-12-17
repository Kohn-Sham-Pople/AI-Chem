"""Synthetic scheduler only. The v7 command is inspected but never executed."""
from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import field, preflight
from submission_support import make_case, FakeScheduler


@pytest.fixture
def case(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import open_d_pilot as pilot
    review = pilot.review_policy
    root = tmp_path/'pilot'
    root.mkdir()
    monkeypatch.setattr(pilot,'ROOT',root)
    monkeypatch.setattr(pilot.node,'ROOT',root)
    req,config,raw,cwd = make_case(tmp_path,live=False,job_path=['/usr/bin','/bin'])
    profile = raw['profile']
    bundle = preflight.build_submission_plan(req,config).bundle
    profile.update(live_authorization=None,effective_execution_evidence=None)
    request = tmp_path/'request.json'
    request.write_bytes(canonical(req))
    monkeypatch.setenv('PILOT_REQUEST',str(request))
    monkeypatch.setattr(pilot.site,'SCRIPT',sha256((cwd/'run.sh').read_bytes()))
    monkeypatch.setattr(pilot.site,'reviewed_script',lambda data:None)
    monkeypatch.setattr(pilot.node,'inputs',lambda r,fresh:None)
    fake = FakeScheduler(profile,tmp_path/'scheduler')
    monkeypatch.setattr(pilot.f,'BoundedRunner',lambda p:fake)
    plan = dict(request=req,calculation_key='test',production_wall_seconds=None,
                runtime_walltime=None,scheduler_walltime=None)
    r = dict(version=7,execution_scope='production',token=review.TOKEN,leg=pilot.LEG,walltime='01:00:00',
             candidate_sha256=pilot.site.CANDIDATE,entry=dict(path=str(root/'bin/rehearsal-entry')),
             scratch_cwd=str(cwd),evidence_root=str(root),manifest_sha256=bundle.manifest_sha256,
             calculation_key='test',draft_sha256='c'*64,acceptance_sha256='b'*64,margin_seconds=120,
             client={k:profile[k] for k in ('qsub_path','qsub_timeout_seconds','sge_client_env')},
             job_path=profile['job_path'],runtime=dict(cell='default'),role_paths=pilot.site.role_paths(),
             fixed_environment={'SHELL':'/bin/csh'},request_sha256=sha256(canonical(req)),
             rqs_sha256=profile['scheduler_rqs_evidence']['sha256'],dialect_sha256=profile['dialect_evidence']['sha256'])
    accepted = dict(job='40051')
    (root/'accepted-40051.json').write_bytes(canonical(accepted))
    (root/'intent.draft.json').write_bytes(canonical(dict(token=review.TOKEN)))
    r.update(python_pins={},acceptance_sha256=review.digest(accepted),
             draft_sha256=sha256((root/'intent.draft.json').read_bytes()),
             fence=str(field.fence_path(profile,pilot.LEG)),bundle_key=pilot.derive_bundle_key(bundle,profile),
             cwd_metadata=pilot.site.cwd_metadata(bundle.path))
    (root/'bootstrap-scope.json').write_bytes(canonical(dict(pins_sha256=review.digest({}))))
    (root/'mpi-release.json').write_bytes(canonical(r))
    audit = root/'plan-review-synthetic'
    audit.mkdir()
    refs = pilot.science.references([],plan,None)
    (audit/'references.json').write_bytes(canonical(refs))
    spec = pilot.node.spec_for(r)
    identity = pilot.node.plan_identity(r)
    saved = dict(identity,reference_sha256=review.digest(refs),walltime=pilot.budget(plan,refs))
    for name,value in [('RELEASE',identity['release_sha256']),('COMMAND',identity['command_digest']),
                       ('PLAN',review.digest(saved))]:
        monkeypatch.setattr(review,name,value)
    report = dict(saved,plan_sha256=review.PLAN,plan_file=str(audit/'pilot-plan.json'),
                  reference_report=str(audit/'references.json'),proposed_argv=list(spec.argv),cwd=spec.cwd,
                  fence_state='UNARMED',dispatch_allowed=False)
    (audit/'pilot-plan.json').write_bytes(canonical(report))
    auth = root/'authorization-v1'
    auth.mkdir()
    proposal = review.proposal(profile,plan,bundle,r,report,refs,refs)
    args = SimpleNamespace(token=r['token'],plan_sha256=review.PLAN,proposal_sha256=review.digest(proposal))
    def dispatch():
        return pilot.dispatch_reviewed(profile,plan,bundle,report,proposal,args.plan_sha256,args.token)
    def approve():
        return review.approve(auth,proposal,'synthetic review only',pilot.f.save)
    return SimpleNamespace(**locals())


def test_no_reference_proposal_and_single_dispatch(case):
    c = case
    assert c.proposal['reference_comparison'] == 'UNRESOLVED'
    assert c.proposal['scientific_gate'] == 'PENDING' and c.proposal['approval'] is None
    assert c.proposal['resource_policy']['sufficiency'] == 'UNVERIFIED'
    assert not list(c.auth.iterdir()) and not c.fake.calls
    assert c.report['walltime']['registered_match'] is False
    c.approve()
    p = c.review.authorized(c.auth,c.proposal)
    assert p['site_options']['walltime'] == '01:00:00'
    # This approval cannot authorize a generic script-mode submission.
    assert preflight.execution_report(c.bundle,p)['blockers']
    assert not c.fake.calls
    result = c.dispatch()
    assert result['job'] == '1001' and result['scientific_gate'] == 'PENDING'
    fence = loads(field.fence_path(p,c.pilot.LEG).read_bytes())
    assert fence['argv'] == list(c.spec.argv) and fence['proposal_sha256'] == c.args.proposal_sha256
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        c.dispatch()
    assert c.fake.calls == ['qstat','qsub']


@pytest.mark.parametrize('fault,code',[
    ('token','PILOT_APPROVAL'),('plan','PILOT_APPROVAL'),('changed_profile','PILOT_REVIEW_SCOPE'),
    ('command','PILOT_REVIEW_SCOPE'),('environment','PILOT_REVIEW_SCOPE'),
    ('budget','PILOT_REVIEW_SCOPE'),('release','OPEN_D_SITE_PIN'),
    ('missing_resource','PILOT_APPROVAL_CHANGED'),('unapproved_environment','PILOT_APPROVAL_CHANGED'),
    ('auth','PILOT_APPROVAL_CHANGED'),('quota','QUOTA_EXCEEDED'),('duplicate','PILOT_DUPLICATE'),
    ('deadline','PILOT_REVIEW_SCOPE'),('fence','FIELD_ALREADY_ARMED')])
def test_dispatch_rejects_drift(case,fault,code):
    c = case
    c.approve()
    if fault == 'token':
        c.args.token = '0'*32
    if fault == 'plan':
        c.args.plan_sha256 = '0'*64
    if fault == 'changed_profile':
        c.profile['max_queries'] += 1
    if fault == 'command':
        c.proposal['effective_execution']['command_digest'] = '0'*64
    if fault == 'environment':
        c.proposal['effective_execution']['entry_path'] = '/other'
    if fault == 'budget':
        c.proposal['resource_policy']['scheduler_seconds'] += 1
    if fault == 'release':
        (c.root/'mpi-release.json').write_bytes(b'{}')
    if fault in ('missing_resource','unapproved_environment'):
        path = c.auth/'decision.json'
        row = loads(path.read_bytes())
        del row['approved_resource_sha256' if fault == 'missing_resource' else 'approved_execution_sha256']
        path.write_bytes(canonical(row))
    if fault == 'auth':
        (c.auth/'live-authorization.json').write_bytes(b'{}')
    if fault in ('quota','duplicate'):
        c.fake.manual = [dict(job_id='2222',owner=c.profile['expected_owner']['name'],cwd='/external',
            name='other',token='7'*32,manifest=c.r['manifest_sha256'] if fault=='duplicate' else '0'*64,
            pe='mpi_32',slots=320 if fault=='quota' else 32,qsub_time=time.time())]
    if fault == 'deadline':
        c.report['walltime']['cleanup_margin_seconds'] = 5
    if fault == 'fence':
        field.fence_path(c.profile,c.pilot.LEG).write_bytes(b'preserve')
    with pytest.raises(InputError,match=code):
        c.dispatch()
    assert 'qsub' not in c.fake.calls
    assert field.fence_path(c.profile,c.pilot.LEG).exists() == (fault=='fence')


def test_missing_decision_and_confirmation(case,monkeypatch):
    c = case
    with pytest.raises(FileNotFoundError):
        c.dispatch()
    monkeypatch.setattr(c.review.sys.stdin,'isatty',lambda:True)
    monkeypatch.setattr(c.review.sys.stdout,'isatty',lambda:True)
    monkeypatch.setattr('builtins.input',lambda prompt:'yes')
    for op in ('dispatch','approve'):
        with pytest.raises(InputError,match='PILOT_CONFIRMATION'):
            c.review.confirm(op,c.args)
    assert not c.fake.calls and not list(c.auth.iterdir())


@pytest.mark.parametrize('fault',['time','preflight','margin','walltime','registered'])
def test_resource_gate(case,fault):
    c = case
    if fault == 'time':
        c.refs['matches'] = [dict(elapsed_seconds='3255')]
    if fault == 'preflight':
        c.report['walltime']['preflight_inclusive_seconds'] = 3600
    if fault == 'margin':
        c.r['margin_seconds'] = 0
    if fault == 'walltime':
        c.r['walltime'] = '02:00:00'
    if fault == 'registered':
        c.plan['runtime_walltime'] = '02:00:00'
    with pytest.raises(InputError,match='PILOT_INSUFFICIENT_WALLTIME' if fault=='time' else 'PILOT_DEADLINE'):
        c.review.resources(c.plan,c.r,c.report,[c.refs])


def test_uncertain_response_never_retries(case):
    case.approve()
    case.fake.stdout = b'unknown'
    with pytest.raises(InputError,match='SUBMISSION_UNCERTAIN'):
        case.dispatch()
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        case.dispatch()
    assert case.fake.calls.count('qsub') == 1


def test_operator_path_replays_frozen_plan_without_repreparing(case,monkeypatch):
    c = case
    pilot = c.pilot
    before = {p:p.read_bytes() for p in c.root.rglob('*') if p.is_file()}
    monkeypatch.setattr(pilot.f,'offline_profile',lambda:c.profile)
    monkeypatch.setattr(pilot.site,'reconcile',lambda *a,**kw:({},c.audit))
    monkeypatch.setattr(pilot.mpi,'original',lambda p:(dict(history={}),{},None))
    monkeypatch.setattr(pilot,'close_mpi',lambda *a:(c.accepted,dict(witness=dict(path='/test'),compiler={})))
    monkeypatch.setattr(pilot.site,'candidate',lambda path:c.plan)
    monkeypatch.setenv('PILOT_CONFIG',str(c.config))
    monkeypatch.setattr(pilot,'original_inputs',lambda *a:(c.bundle,None))
    monkeypatch.setattr(pilot,'check_build',lambda *a:({'entry':c.r['entry']},{},{}))
    monkeypatch.setattr(pilot.integrity,'inventory',lambda *a,**kw:{})
    monkeypatch.setattr(pilot,'prepare',lambda *a:pytest.fail('reprepared'))
    c.args.references = []
    out = pilot.run('propose',[],args=c.args)
    assert out['proposal_sha256'] == c.args.proposal_sha256
    assert list(c.auth.iterdir()) == [Path(out['proposal_file'])]
    monkeypatch.setattr(c.review.sys.stdin,'isatty',lambda:True)
    monkeypatch.setattr(c.review.sys.stdout,'isatty',lambda:True)
    answers = iter(['APPROVE EXECUTION AND 3600s RESOURCE AND ONE LIVE PILOT '+c.args.proposal_sha256,
                    'synthetic review only','SUBMIT ONE VASP PILOT '+c.args.proposal_sha256])
    monkeypatch.setattr('builtins.input',lambda prompt:next(answers))
    assert pilot.run('approve',[],args=c.args)['submitted'] is False
    assert not c.fake.calls
    assert pilot.run('dispatch',[],args=c.args)['job'] == '1001'
    assert c.fake.calls == ['qstat','qsub']
    assert all(p.read_bytes()==content for p,content in before.items())
