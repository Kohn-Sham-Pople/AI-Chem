"""Run with python -I -S -B -X utf8. No cwd imports, profile scripts or account probes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE = '45a7bde09ed963610c913ec351476ebc013f8eab'
B1_BASE = '2511e7e0192e7531d2d88a5f1fcc96932ca9f85c'
B2_BASE = 'b8d71080ed717a046945ae937042196c2c0cc01d'
B3_BASE = '08285bf535c7a7b49deb7afcffdae7744b9d9920'
B36_BASE = '861d04e9bc1d746cd19a396f5934571121e1605d'
REMAINDER_LIVE = ('S2RemainderReleaseReview','S2RemainderIssue','S2RemainderRun','S2RemainderRevoke')
REMAINDER = ('S2RemainderPreflight','S2RemainderRefresh','S2RemainderPractice',*REMAINDER_LIVE)
B35_BASE = '486c795bcdb9b8d6a0c8df55bb872223542aedee'
CARRY_LIVE = ('S2CarryReleaseReview','S2CarryIssue','S2CarryRun','S2CarryRevoke','S2CarrySettle')
CARRY = ('S2CarryPreflight','S2CarryRefresh',*CARRY_LIVE)
B34_BASE = 'b2055d9eab1b71883786bf8f4596d967c8a9d3b2'
EVIDENCE = ('S2EvidenceCheck','S2EvidencePrepare','S2EvidenceTranscribe')
B33_BASE = 'e3cad95a3280e687d61460f2d86e3493e6b18329'
RESUME = ('S2ManualSettle','S2ResumeSelect','S2ResumeRecord','S2ResumeReleaseReview','S2ResumeIssue','S2ResumeRun')
B32_BASE = '7b7d20e3ed12ce6694ed6dac409364f5d91a289b'
B31_BASE = '5d0915bf2f13e5f80d0a9eaf292528a434a1d5bc'
MANAGED = ('S2ReleaseReview','S2Issue','S2ManagedRun','S2Revoke','S2PersonalReleaseReview','S2PersonalIssue','S2PersonalRun','S2ResidualReleaseReview','S2ResidualIssue','S2ResidualRun','S2KeyReleaseReview','S2KeyIssue','S2KeyRun')
WIN = os.name == 'nt'
MARKER = b'AI-Chem EI-C2-B1 private offline runtime\n'


ACTIONS = ('EnvironmentCheck','InitializePersistent','OfflineValidate','TokenCountPreview',
           'LivePreflight','SmokePlan','SmokeDryRun','SmokeRun','SmokeStatus','CostReconcile',
           'ExportSmokeReport','PersistenceStart','PersistenceVerify','PersistenceStatus',
           'CountOnlyPlan','CountOnlyStatus','CountOnlyApprove','CountOnlyRun',
           'CountOnlyReconcile','ExportCountReport',
           'PriorS1Review','GenerationReview','GenerationRehearsal','ExportGenerationReview',
           'S2KeyCheck','S2KeyPreview','S2KeyRecord','S2KeyWithdraw',
           'S2ResidualCheck','S2ResidualPreview','S2ResidualRecord','S2ResidualWithdraw',
           'S2AccountCheck','S2AccountPreview','S2AccountRecord','S2AccountWithdraw',
           'S2BoundaryCheck','S2Evidence',*MANAGED,
           *REMAINDER,*CARRY,*EVIDENCE,'S2CSVReview',*RESUME,'S2History','S2Plan','S2Preflight','S2Rehearsal','S2Run','S2Reconcile','ExportS2Report')
CONTRACT = REPO/'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'


def contract_check(path):
    from ai_chem_agent import check
    raw = path.read_bytes()
    pin = '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635'
    if hashlib.sha256(raw).hexdigest()!=pin:
        check(hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=pin,
              'CHECKOUT_LINE_ENDING_MISMATCH')
        check(False,'CONTRACT_DIGEST_MISMATCH')


def source(expected):
    def git(*args):
        return subprocess.check_output(['git','--no-optional-locks','-c','core.fsmonitor=false',
                                        '-C',str(REPO),*args], stderr=subprocess.DEVNULL,
                                       timeout=25).decode('utf8').strip()
    head = git('rev-parse','HEAD')
    if (not re.fullmatch('[a-f0-9]{40}',head) or head==BASE or (expected and head!=expected)
            or git('status','--porcelain','--untracked-files=all')):
        raise ValueError
    git('merge-base','--is-ancestor',BASE,head)
    if git('show','-s','--format=%P',head)!=B36_BASE:
        raise ValueError
    version = git('--version')
    if not re.fullmatch(r'git version [\w.+-]+',version):
        raise ValueError
    return head, version.split()[-1]


def confined(root):
    from ai_chem_agent import check
    from ai_chem_agent.security import check_windows_path, windows_location
    check(root.is_absolute() and '..' not in root.parts and REPO!=root
          and REPO not in root.parents and root not in REPO.parents, 'RUNTIME_LOCATION')
    if WIN:
        check_windows_path(root)
        local = Path(os.environ['LOCALAPPDATA'])
        check(local in root.parents, 'LOCAL_ONLY')
        windows_location(root.parent)
        check(sys.getwindowsversion().build >= 22000 and
              (3,12,8) <= sys.version_info[:3] < (3,13,0), 'WINDOWS_TARGET')
    check(root.parent.resolve(strict=True)==root.parent, 'RUNTIME_LOCATION')


def tree(path):
    from ai_chem_agent.security import verify
    verify(path, directory=True)
    for item in path.iterdir():
        if stat.S_ISDIR(item.lstat().st_mode):
            tree(item)
        else:
            verify(item)


def runtime(root, create):
    from ai_chem_agent import check
    from ai_chem_agent.security import create_private, verify, write_new
    marker = root/'runtime.id'
    if create and not os.path.lexists(root):
        create_private(root)
        write_new(marker,MARKER)
    verify(root,directory=True,root=True)
    verify(marker)
    check(marker.read_bytes()==MARKER, 'RUNTIME_CONFLICT')
    tree(root)
    for name in ('offline','reports','temp'):
        folder = root/name
        if create and not folder.exists():
            create_private(folder)
        verify(folder,directory=True,root=True)


def windows_setup(args, root):
    from ai_chem_agent import check
    from ai_chem_agent.security import create_private, verify, write_new
    from prepare import activate, provision, WHEEL
    from ai_chem_input.provenance import sha256
    env = root/'venv'
    exe = env/'Scripts'/'python.exe'
    seal = root/'venv.sha256'
    if args.action in ('Initialize','InitializePersistent'):
        provision(root,args.wheel,args.download)
        if not env.exists():
            import venv
            create_private(env)
            # No pip, activation or site packages. No .pth files are evaluated.
            venv.EnvBuilder(with_pip=False,symlinks=False).create(env)
            tree(env)
            write_new(seal,sha256(exe.read_bytes()+(env/'pyvenv.cfg').read_bytes()).encode())
    elif (root/WHEEL).exists():
        activate(root)
    if env.exists():
        verify(env,directory=True,root=True)
        verify(seal)
        check(seal.read_bytes()==sha256(exe.read_bytes()+(env/'pyvenv.cfg').read_bytes()).encode(),
              'VENV_CHANGED')
    if args.action not in ('Test','EnvironmentCheck'):
        check(exe.exists(), 'VENV_REQUIRED')
        if not os.path.samefile(sys.executable,exe):
            # Re-enter through the verified isolated interpreter. Never forward setup flags.
            check(not args.child, 'VENV')
            command = [str(exe),'-I','-S','-B','-X','utf8',str(HERE/'agent.py'),args.action,
                       '--runtime',str(root),'--child','--expected',args.expected]
            for option in ('model','stage','lane'):
                if getattr(args,option,None):
                    command.extend(['--'+option,getattr(args,option)])
            env_vars = {k:os.environ[k] for k in ('SystemRoot','LOCALAPPDATA','PATH')}
            if getattr(args,'host_pid',None):
                command.extend(['--host-pid',str(args.host_pid)])
            # Never hide a temporary ancestor when re-entering the venv.
            env_vars.update({k:os.environ[k] for k in ('TEMP','TMP') if k in os.environ})
            if args.action in (*REMAINDER,*CARRY,*EVIDENCE,'S2CSVReview','S2Reconcile','ExportS2Report',*RESUME):
                env_vars.update({k:os.environ[k] for k in ('USERPROFILE','AICHEM_EXPORT_DIR',
                    'AICHEM_USAGE_CSV','AICHEM_COST_CSV','AICHEM_LOCAL_REVIEW') if k in os.environ})
            raise SystemExit(subprocess.call(command,cwd=REPO,env=env_vars,close_fds=True))
    return env.exists()


def main(args, out):
    contract_check(CONTRACT)
    from ai_chem_agent import check
    from ai_chem_agent.readiness import (gates, local_checks, zone_ready, documents, publish,
                                          metadata, validation, observe_offline)
    from ai_chem_agent.campaign import Campaign, TEST_CAPS
    from ai_chem_agent.ledger import Ledger
    states = gates()
    out['gates'] = states
    states['SOURCE_INTEGRITY']='FAIL'
    action = args.action
    if action.startswith('S2') or action=='ExportS2Report':
        check(not args.model and not args.stage and args.expected
              and args.lane==('live' if action in ('S2Run',*MANAGED,*RESUME,*CARRY_LIVE,*REMAINDER_LIVE) else 'offline'),'EXPLICIT_SCOPE')
        if action in ('S2Run',*MANAGED,*RESUME,*CARRY_LIVE,*REMAINDER_LIVE):
            check(WIN and args.host_pid,'WINDOWS_REQUIRED')
            check(action in ('S2Revoke',*REMAINDER_LIVE),'PRIOR_UNRESOLVED')
    check(action not in (*EVIDENCE,'S2CSVReview',*RESUME,'S2AccountRecord','S2KeyRecord','S2ResidualRecord'),'POLICY_INACTIVE')
    if action=='SmokeRun':
        check(args.expected and args.stage and args.model and args.lane=='live','EXPLICIT_SCOPE')
    if action in ('CountOnlyApprove','CountOnlyRun'):
        check(WIN and args.expected and args.lane=='live' and not args.stage
              and not args.model and args.host_pid, 'EXPLICIT_SCOPE')
    check(action not in ('CountOnlyApprove','CountOnlyRun','SmokeRun'),'LIVE_DISABLED')
    head, git_version = source(args.expected)
    args.expected = head
    states['SOURCE_INTEGRITY']='PASS'
    root = Path(args.runtime)
    create = action in ('Initialize','InitializePersistent')
    test = action in ('Test','EnvironmentCheck','PriorS1Review','S2History')
    check(create or not (args.wheel or args.download), 'MODE')
    if WIN:
        from ai_chem_agent import persistence
        # Keep the old source, state, databases and all B3-A receipts untouched.
        check(root.name=='AI-Chem-B4-B3-6', 'VERSIONED_ROOT')
        persistence.native_locations(root, creating=create or test)
    confined(root)
    exists = os.path.lexists(root)
    out.update(runtime_exists=exists, platform=sys.platform, python=sys.version.split()[0],
               sqlite=sqlite3.sqlite_version, git=git_version, commit=head, venv=False)
    if WIN:
        from ai_chem_agent.winacl import current
        check(current(), 'ACL_TOKEN')
        out['acl_api']='AVAILABLE'
    else:
        out['acl_api']='NOT_APPLICABLE'
        check(not args.download and not args.wheel,'WINDOWS_SETUP_ONLY')
    if action=='S2History':
        check(WIN,'WINDOWS_REQUIRED')
        from s2_actions import history
        out['prior'] = {k:v for k,v in history(root).items() if k!='event'}
        check(source(head)==(head,git_version),'SOURCE_CHANGED')
        return
    if action=='PriorS1Review':
        check(WIN and args.lane=='offline' and not args.model and not args.stage,'PRIOR_SCOPE')
        from ai_chem_agent.count_only import prior_s1
        old = root.with_name('AI-Chem-B3-A')
        persistence.native_locations(old)
        out['prior_s1'] = prior_s1(old)
        check(source(head)==(head,git_version),'SOURCE_CHANGED')
        return
    if action in ('S2Run',*MANAGED,*RESUME,*CARRY_LIVE,*REMAINDER_LIVE):
        check(sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
    if exists or not test:
        if WIN:
            states['WINDOWS_BOOTSTRAP']='FAIL'
            states['WINDOWS_NATIVE_ACL']='FAIL'
        runtime(root,create)
        out['runtime_exists']=True
        if WIN:
            states['WINDOWS_NATIVE_ACL']='PASS'
            out['venv']=windows_setup(args,root)
    from importlib.util import find_spec
    out.update(zoneinfo=zone_ready(), tzdata=find_spec('tzdata') is not None)
    if test and (not exists or action=='EnvironmentCheck'):
        from ai_chem_agent.campaign import corpus
        states['CONTRACT_INTEGRITY']='FAIL'
        corpus()
        states['CONTRACT_INTEGRITY']='PASS'
        if WIN:
            states['WINDOWS_BOOTSTRAP']='NOT_RUN'
        return
    check(out['zoneinfo'] and (not WIN or out['tzdata']), 'TIMEZONE')
    if action in REMAINDER:
        from s2_actions import remainder_action
        check(WIN and out['venv'] and args.host_pid,'WINDOWS_REQUIRED')
        if action!='S2RemainderPreflight':
            check(sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
        states['WINDOWS_BOOTSTRAP']='PASS'
        remainder_action(root,args,out,lambda:source(head)==(head,git_version))
        return
    if action in CARRY:
        from s2_actions import capacity_action
        check(WIN and out['venv'] and args.host_pid,'WINDOWS_REQUIRED')
        if action!='S2CarryPreflight':
            check(sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
        states['WINDOWS_BOOTSTRAP']='PASS'
        capacity_action(root,args,out,lambda:source(head)==(head,git_version))
        return
    local_checks(states)
    marker = root/'state'/'b2.id'
    b2 = action in ACTIONS or marker.exists()
    folder = root/'offline'/('b2-campaign' if b2 else 'ei-c2a-private')
    reports = root/'reports'
    if b2:
        from smoke_actions import setup, commands
        reports = reports/'b2'
        setup(root,head,create,out)
        if action=='S2Revoke':
            from ai_chem_agent.operations import revoke
            revoke(root/'state')
            out['revoked']=True
            return
    if create:
        db = Ledger(folder,TEST_CAPS) if folder.exists() else Ledger.create(folder,TEST_CAPS)
        Campaign(db,create=True)
    states['PERSISTENT_LEDGER']='FAIL'
    db = Ledger(folder,TEST_CAPS)
    run = Campaign(db)
    out.update(ledger=run.status())
    states['PERSISTENT_LEDGER']='PASS'
    if WIN:
        states['WINDOWS_BOOTSTRAP']='PASS'
    if test or create:
        return
    execute = action in ('Validate','OfflineValidate')
    if not execute and out['ledger']['recorded']==0 and out['ledger']['review']==0:
        out['offline_validation']='NOT_RUN'
        check(action=='Readiness','OFFLINE_REQUIRED')
        return
    if WIN:
        states['WINDOWS_OFFLINE_CAMPAIGN']='FAIL'
    out['offline_validation']='FAIL'
    with observe_offline(folder):
        rows, summary = validation(folder,states,execute)
    out['ledger']=run.status()
    check(source(head)==(head,git_version), 'SOURCE_CHANGED')
    runtime(root,False)
    verified = states.copy()
    if WIN:
        verified['WINDOWS_OFFLINE_CAMPAIGN']='PASS'
    meta = metadata(head,git_version,verified,summary)
    meta.update(venv=out['venv'], zoneinfo=out['zoneinfo'], tzdata=out['tzdata'])
    publish(reports,documents(rows,meta),execute)
    runtime(root,False)
    out.update(gates=verified,campaign=summary,offline_validation='PASS')
    if b2:
        commands(root,args,out,lambda: source(head)==(head,git_version))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['Test','Initialize','Validate','Readiness',*ACTIONS])
    parser.add_argument('--runtime',required=True)
    parser.add_argument('--expected')
    parser.add_argument('--model',choices=('gpt-6-luna','gpt-6.1-terra','gpt-6.2-sol','gpt-6.3-astra'))
    parser.add_argument('--stage',choices=('S1','S2','S3','S4','S5'))
    parser.add_argument('--lane',choices=('offline','live'),default='offline')
    parser.add_argument('--host-pid',type=int)
    parser.add_argument('--child',action='store_true')
    options=parser.add_mutually_exclusive_group()
    options.add_argument('--download',action='store_true')
    options.add_argument('--wheel')
    args = parser.parse_args()
    out = dict(action=args.action, actual_api_requests=0, actual_cost_usd=0,
               api_synthetic='DISABLED', live_dispatch='HOLD', operational_budget_nusd=0,
               live_api_approval=False, model_eval='NOT_RUN', verified_live_bound='UNVERIFIED')
    code = 0
    try:
        if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
            raise ValueError
        sys.path[:0]=[str(HERE),str(REPO/'agent_host'),str(REPO/'src')]
        main(args,out)
        out['summary'] = ('오프라인 검증 통과.' if out.get('offline_validation')=='PASS'
                          else '사전 점검 또는 초기화 완료. 검증 결과를 확인하세요.')
        out['summary'] += ' 계산 제출은 차단 상태입니다.'
        if 'remainder' in out:
            out['summary'] = out['remainder'].get('next_action','HOLD')
        if args.action in CARRY:
            out['summary'] = out['capacity']['next_action']
        if args.action in EVIDENCE:
            out['summary'] = out['evidence']['next_action']
        if args.action=='CountOnlyRun':
            out['summary'] = 'S1 입력 토큰 계산 결과를 확인하세요. 생성과 계산 제출은 차단 상태입니다.'
        if args.action=='SmokeRun':
            out['summary'] = '지정된 한 단계 종료. 비용과 보류 상태를 확인하세요.'
    except KeyboardInterrupt:
        out.update(error='INTERRUPTED',summary='중단됨. 원장을 보존하고 상태를 확인하세요.')
        code = 130
    except Exception as exc:
        from ai_chem_agent import Stop
        error = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,48}',str(exc)) else 'CHECK_FAILED'
        if isinstance(exc,sqlite3.OperationalError) and ('locked' in str(exc) or 'busy' in str(exc)):
            error = 'BUSY'
        if args.action.startswith('Persistence') or error.startswith(('PERSISTENCE','INSTALLATION')):
            out.update(windows_persistence='BLOCKED',persistence_status='PERSISTENCE_BLOCKED')
        out.update(error=error,summary='검사 실패. 재전송하지 말고 차단 항목을 확인하세요.')
        code = 4
    print(json.dumps(out,ensure_ascii=WIN,sort_keys=True))
    sys.exit(code)
