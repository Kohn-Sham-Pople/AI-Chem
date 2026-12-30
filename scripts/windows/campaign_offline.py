"""B3.7 Windows offline composition. No action, lane or root from an earlier CLI."""
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
            sys.flags.utf8_mode and os.name=='nt'):
        raise SystemExit('ISOLATION_REQUIRED')
    sys.path[:0] = [str(HERE),str(REPO/'agent_host'),str(REPO/'src')]

from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.config import loads
from ai_chem_agent import (Stop, boundary_check, check, operations as ops, persistence,
                           resume, risk, s2, security)
from ai_chem_agent.smoke_policy import digest, scope
from ai_chem_agent.smoke_store import Journal
import campaign_review as review

ROOT = 'AI-Chem-B4-B3-7-hotfix'
PARENT = '14dc0ef9150c5387724bea2b7cf4769fdb008423'
REPORT = 's2-campaign-b37.json'


def source(path,head,parent,tree):
    def git(*args):
        return subprocess.check_output(['git','--no-optional-locks','-c','core.fsmonitor=false',
                                        '-C',str(path),*args],stderr=subprocess.DEVNULL,timeout=30)
    check(git('show','-s','--format=%H %P %T','HEAD').decode('ascii').split()==[head,parent,tree]
          and not git('status','--porcelain','--untracked-files=all'),'SOURCE_CHANGED')


def snapshot(old):
    """Complement prior_snapshot with the two latest installs and the independent anchor."""
    import s2_actions
    pins = [s2_actions.prior_snapshot(old)]
    def pin(path):
        pins.append((persistence.identity(path),sha256(path.read_bytes())))
    def folder(path):
        pins.append(persistence.identity(path,True))
        for child in sorted(path.iterdir()):
            if child.is_dir():
                folder(child)
            else:
                pin(child)
    folder(old.with_name('AI-Chem-Luna-settlement-v1'))
    folder(old.with_name(ops.CARRY_ROOT)/'luna-review')
    for root in (old.with_name(ops.CAPACITY_ROOT),old):
        persistence.native_locations(root)
        pin(root/'runtime.id')
        folder(root/'state')
        for lane in sorted(loads((root/'state'/'b2.id').read_bytes())['databases']):
            check(lane in ('offline','live','s2-offline',*risk.RISK_LANES,*boundary_check.LANES),
                  'INSTALLATION_CHANGED')
            db = root/lane/'b2-smoke.sqlite3'
            check(not any(os.path.lexists(str(db)+s) for s in ('-journal','-wal','-shm')),'BUSY')
            pin(db)
            if lane in boundary_check.LANES:
                pin(db.parent/'check-seal')
    reports = old/'reports'/'b2'
    pins.append(persistence.identity(reports,True))
    for path in sorted(reports.glob('s2-*.json')):
        pin(path)
    return digest(pins)


def replay(old,unchanged):
    return replay_inputs(old,unchanged)[0]


def replay_inputs(old,unchanged):
    import s2_actions
    args = SimpleNamespace(expected=review.BASE,action='S2CampaignReview')
    prior = s2_actions.history(old)
    book = s2_actions.capacity_book(old,args,unchanged,prior=prior)
    check(book.db.root.name=='live' and type(book.io) is ops.LocalIO,'ARCHIVE_SCOPE')
    ctx = book.db.context
    def read(lane):
        return Journal(old/lane,ctx,readonly=True)
    immutable = dict(plan=s2.plan(ctx),prior_incident=prior['incident'],resume_policy=resume.policy(),
                     synthetic=s2.review(read('s2-offline')),
                     boundary={k:boundary_check.summarize(read(k)) for k in boundary_check.LANES},
                     strict=dict(provider_bound='UNVERIFIED',reason='BOUND_UNVERIFIED',
                                 automatic_exception=False))
    expected = risk.assessment(immutable['plan'])
    expected.update(scope='B4_A_FIXTURES_ONLY',examples={k:risk.summary(read(k)) for k in risk.RISK_LANES})
    immutable['risk'] = expected
    return review.campaign(book,immutable,sorted((old/'reports'/'b2').glob('s2-*.json'))),book


def publish(path,value,stable):
    """Same-volume no-replace commit. Identical concurrent writers converge."""
    raw = canonical(value)
    security.verify(path.parent,directory=True,root=True)
    if not os.path.lexists(path):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=path.parent) as temp:
            # Windows temp ACLs can include OWNER RIGHTS. Keep the strict writer
            # inside its own protected directory on the destination volume.
            private = Path(temp)/'private'
            security.create_private(private)
            stage = private/'new'
            security.write_new(stage,raw)
            stable()
            try:
                if os.name=='nt':
                    os.rename(stage,path)
                else:
                    os.link(stage,path)
                    stage.unlink()
            except FileExistsError:
                pass
    security.verify(path)
    check(path.read_bytes()==raw,'EXPORT_CONFLICT')


def acceptance(root,action,report,stable):
    marker = root/'review.json'
    path = root/REPORT
    seal = dict(proof=digest(report),installation=persistence.identity(root,True))
    if action=='S2CampaignReview':
        publish(marker,seal,stable)
        return
    check(action in ('S3Readiness','ExportS2CampaignReport'),'OFFLINE_ONLY')
    security.verify(marker)
    check(marker.read_bytes()==canonical(seal),'REPLAY_CHANGED')
    complete = root/'offline-receipt.json'
    if os.path.lexists(complete):
        security.verify(complete)
        security.verify(path)
        expected = dict(report,s3=review.readiness(report,review.trace_contract()))
        check(path.read_bytes()==canonical(expected)
              and complete.read_bytes()==canonical(dict(seal,export=digest(expected))),
              'EXPORT_CONFLICT')
        stable()
        report.update(expected)
        return
    trace = review.rehearse(root,report['commit'])
    report['s3'] = review.readiness(report,trace)
    stable()
    if action=='ExportS2CampaignReport':
        publish(path,report,stable)
        publish(complete,dict(seal,export=digest(report)),stable)


def execute(action,head,tree):
    import agent
    from ai_chem_agent.readiness import zone_ready
    check(os.name=='nt' and all(re.fullmatch('[0-9a-f]{40}',x) for x in (head,tree)),'WINDOWS_REQUIRED')
    root = Path(os.environ['LOCALAPPDATA'])/ROOT
    old = root.with_name(ops.REMAINDER_ROOT)
    previous = old.with_name(old.name+'-src')
    check(REPO==root.with_name(ROOT+'-src'),'SOURCE_LOCATION')
    def unchanged():
        source(REPO,head,PARENT,tree)
        source(previous,review.BASE,ops.B36_PARENT,review.TREE)
        return True
    unchanged()
    agent.contract_check(agent.CONTRACT)
    agent.confined(root)
    persistence.native_locations(old)
    security.verify(old,directory=True,root=True)
    agent.runtime(old,False)
    check(agent.windows_setup(SimpleNamespace(action=action,child=True),old) and zone_ready(),'RUNTIME')
    if not os.path.lexists(root):
        check(action=='S2CampaignReview','REVIEW_FIRST')
        security.create_private(root)
    security.verify(root,directory=True,root=True)
    start = snapshot(old)
    def stable():
        check(unchanged() and snapshot(old)==start,'ARCHIVE_CHANGED')
    report = replay(old,unchanged)
    report.update(commit=head,tree=tree,archive=start)
    stable()
    acceptance(root,action,report,stable)
    if action!='S2CampaignReview':
        print('전체 S2  전송 {ended}/4  채점 {gradable}/4  통과 {passed}  오답 {failed}  '
              '평가 불가 {unavailable}  {overall_grade}  근거 PASS  실전 HOLD'.format(**report))
        print('모델  카운트/생성  평가  내부정산/미확정 (nUSD)')
        for m,v in report['models'].items():
            print(m,'{count}/{generation}  {grade}  {settled_nusd}/{unresolved_nusd}'.format(**v))
        print('Sol·Astra 한정  완료 {scope_complete}  전부 정답 {all_correct}'.format(**report['remainder']))
        print('내부정산 {settled_nusd}  미확정 {unresolved_nusd}  총 노출 {exposure_nusd} nUSD  '
              '외부 청구 미확인'.format(**report))
        print('S3 U2 모의 검증 PASS  검토 후보',', '.join(report['s3']['candidates']['models']),
              '실전 전원 HOLD',REPORT if action=='ExportS2CampaignReport' else '')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except Exception as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[a-zA-Z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
