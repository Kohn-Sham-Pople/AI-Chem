"""Local B3.24 review only. Each pass starts with a fresh isolated interpreter."""
import os
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
if __name__=='__main__':
    if not (os.name=='nt' and sys.flags.isolated and sys.flags.no_site and
            sys.flags.dont_write_bytecode and sys.flags.utf8_mode):
        raise SystemExit('ISOLATION_REQUIRED')
    local = Path(os.environ['LOCALAPPDATA'])
    roots = []
    for version,commit in [('10','6dca870596a51fba063d9d9f46ca478f7bca92fe'),
                           ('11','e8b0a8d21a990ec007a293d46bb967c8fbd1912f'),
                           ('12a','ae7556a27545e16e9c34273023c975896ebc9f37'),
                           ('13','e233c709feac8ea7cfe6482bc08b030d3ac01904'),
                           ('14','d2a372a7643531df1d53c4cb7368add56d014ae0'),
                           ('15','b833ccbdf64f9b88d9d926051ffc9e86354d4029'),
                           ('16','fd3a016ce6638ffbd103a8a5797825d040aa6275'),
                           ('17','a216fe7fa124e52e69a06ff11eab7f1f1fe4150b'),
                           ('18','76c34c1c07b8bb68651a3863e7f6ec0bc5ada138'),
                           ('19','7631d167c82b7d61321727756987a8c81901f9a9'),
                           ('20','c6f430118e6f9938003c9716c70d02c0b8a17131'),
                           ('21','156a60169b4a469281749b884b3c7c8a24a36ee4'),
                           ('22','6656611e17d5f73b71a204cbc6d5d3b71ddf4074'),
                           ('23','b1a31b252b1b53b8d048848eeb725564ec8f7a4b')]:
        path = local/('AI-Chem-B4-B3-%s-src'%version)
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (path.resolve()!=path or subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit
                or subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
        roots.append(path/'scripts/windows')
        if version=='10':
            roots.extend([path/'agent_host',path/'src'])
    sys.path[:0] = list(map(str,[*roots,REPO/'scripts/windows']))

from contextlib import contextmanager
from uuid import uuid4
import threading
import time
from ai_chem_agent import Stop, security, check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import canonical, sha256
import s324_review as review
import s324_history as history
import s324_exports as exports
import s324_report as report

ROOT = 'AI-Chem-B4-B3-24'
RECEIPT = 'verified-b324.json'


def restrict(out):
    def hook(event,args):
        if event.startswith('socket.') and event in ('socket.connect','socket.sendto','socket.getaddrinfo'):
            raise Stop('OFFLINE_ONLY')
        if event=='sqlite3.connect':
            check(str(args[0]).endswith('?mode=ro'),'SQLITE_READ_ONLY')
        if event=='open':
            if not args[2] & (os.O_CREAT|os.O_WRONLY|os.O_RDWR|os.O_APPEND|os.O_TRUNC):
                return
        elif event not in ('os.rename','os.link','os.remove','os.mkdir','os.rmdir','os.chmod'):
            return
        for name in args[:2 if event in ('os.rename','os.link') else 1]:
            if not isinstance(name,int) and name!=os.devnull:
                path = Path(os.path.abspath(name))
                check(out==path or out in path.parents,'WRITE_SCOPE')
    return hook


def inspect(folder,files,receipt):
    security.verify(folder,directory=True,root=True)
    names = {p.name for p in folder.iterdir()}
    check(names in (set(files),set(files)|{RECEIPT}),'REPORT_SET')
    for name,content in files.items():
        path = folder/name
        security.verify(path)
        check(path.read_bytes()==content,'REPORT_CHANGED')
    if RECEIPT in names:
        history.s3_cli.verify_file(folder/RECEIPT,receipt)


@contextmanager
def staging(root):
    # Explicit paths even on Linux (dir_fd relative cleanup is outside the audit hook).
    # Never touch a previous invocation's private staging directory.
    folder = root/('.stage-'+uuid4().hex)
    security.create_private(folder)
    try:
        yield folder
    finally:
        if os.path.lexists(folder):
            security.verify(folder,directory=True,root=True)
            for child in folder.iterdir():
                security.verify(child)
                child.unlink()
            folder.rmdir()


def publish(root,files,stable,expected=None):
    pins = {name:sha256(raw) for name,raw in files.items()}
    key = digest(pins)
    folder = root/key
    receipt = dict(scope='B324_OFFLINE',package=key,pins=pins,verification='INDEPENDENT_REPLAY',
                   new_real_api_calls=0,live_dispatch='HOLD')
    check(expected is None or key==expected,'INPUT_CHANGED')
    if expected is None and not os.path.lexists(root):
        security.create_private(root)
    security.verify(root,directory=True,root=True)
    if not os.path.lexists(folder):
        check(expected is None,'MISSING_AUDIT')
        with staging(root) as stage:
            for name,raw in files.items():
                security.write_new(stage/name,raw)
            inspect(stage,files,receipt)
            stable()
            check(not os.path.lexists(folder),'PUBLISH_CONFLICT')
            stage.rename(folder)
    inspect(folder,files,receipt)
    stable()
    if expected is not None:
        path = folder/RECEIPT
        if not os.path.lexists(path):
            with staging(root) as stage:
                src = stage/RECEIPT
                security.write_new(src,canonical(receipt))
                stable()
                inspect(folder,files,receipt)
                if os.name=='nt':
                    src.rename(path)
                else:
                    os.link(src,path)
                    src.unlink()
        history.s3_cli.verify_file(path,receipt)
        inspect(folder,files,receipt)
    return key


def project(snapshot,prior,level,lane,files,head,tree):
    data = review.reconcile(*snapshot,lane,level)
    data.update(commit=head,tree=tree)
    for row in data['attempts']:
        if row['stage'] in ('S4','S5'):
            policy = history.POLICIES[int(row['version'].split('.')[1])-18]
            check(row.get('matrix') in (None,policy.MATRIX),'MATRIX')
            row['matrix'] = policy.MATRIX
            row['policy'] = policy.PIN
    data['cost']['external'] = exports.compare(files,prior,data['attempts'])
    return data


def summary(data):
    c = data['cost']
    print('B324_OFFLINE · 독립 대조 완료 ·',data['evidence'],'· S1',data['s1']['status'])
    for stage,r in data['stages'].items():
        print(stage,r['status'],'통과/시도',r['success'],'HTTP/도구',r['http'],r['tools'])
    print('선정 Sol·Astra 각 5/5 · 정산/미결 nUSD',c['paid'],c['pending'],
          '외부',c['external']['coverage'],'최종 청구 미검증')
    if c['external']['optional']:
        print(c['external']['optional'])
    print('Sol 우선 검토, 고위험 시 Astra 별도 심의 · B4 종료 및 EI-C2-C 실전 HOLD')
    print('부분 평가·미결·신규 권한 없음 · NEW_REAL_API_CALLS=0 LIVE_DISPATCH=HOLD')


def run(action,head,tree,expected=None):
    import agent
    import s2_actions
    check(action in ('Audit','Verify') and (action=='Audit')==(expected is None)
          and all(re.fullmatch('[a-f0-9]{40}',x) for x in (head,tree)), 'OFFLINE_ONLY')
    check(REPO==local/(ROOT+'-src'),'SOURCE_LOCATION')
    out = local/ROOT
    agent.confined(out)
    owner = s2_actions.operator()
    downloads = Path.home()/'Downloads'
    history.sources(local,REPO,head,tree)
    progress('S1')
    with history.retained_inputs(local):
        snapshot,prior,verify,level = history.history(local,owner,progress)
        progress('CSV')
        files = exports.discover(downloads)
        data = project(snapshot,prior,level,'operator',files,head,tree)

        def stable():
            verify()
            history.sources(local,REPO,head,tree)
            check(owner==s2_actions.operator() and exports.discover(downloads)==files,'INPUT_CHANGED')
        progress(action)
        key = publish(out,report.render(data),stable,expected)
    if expected:
        summary(data)
    print('B324_PACKAGE='+key,flush=True)


def progress(label):
    global stage
    stage = label


def heartbeat():
    while not done.wait(15):
        print(stage,'경과',int(time.monotonic()-start),'초',flush=True)


if __name__=='__main__':
    sys.addaudithook(restrict(local/ROOT))
    start,done,stage = time.monotonic(),threading.Event(),'source'
    threading.Thread(target=heartbeat,daemon=True).start()
    try:
        run(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        reason = history.final.safe(exc)
        if reason=='LOCAL_CHECK':
            reason = type(exc).__name__
        print('stage='+stage,'reason='+reason,'HOLD 보존='+ROOT,'원본·지문·읽기 권한 확인 후 오프라인 재대조')
        sys.exit(4)
    finally:
        done.set()
