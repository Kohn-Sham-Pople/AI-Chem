"""Isolated, one-use open_d production entry and shared offline receipt checks."""
import os
from pathlib import Path
import re
import signal
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import mpi_integrity as integrity
import mpi_node_runtime as runtime
import mpi_supervisor as supervisor
import mpi_trace
import open_d_site as site
from ai_chem_input.config import loads
from ai_chem_input.errors import require
from ai_chem_input.paths import inspect, private_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.sge import command, command_digest, job_path_value

JOB = '40051'
TOKEN = '7ce73306d30b498b9144d9ce2946153b'
RELEASE = '63433ed027016789c2f6064cf5f15f610c5b04a4b573d887938e50bcc297aa3d'
ROOT = Path.home()/'AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-v1'
MARGIN = 120
LIMIT = 64*1024*1024
save = supervisor.save


def spec_for(r):
    token = r['token']
    require(r['version'] == 7 and r['execution_scope'] == 'production' and
            r['candidate_sha256'] == site.CANDIDATE and r['walltime'] == '01:00:00' and
            r['entry']['path'] == str(ROOT/'bin/rehearsal-entry') and
            r['evidence_root'] == str(ROOT) and r['leg'] == field.PILOT_LEG and
            re.fullmatch('[a-f0-9]{32}',token) and token != TOKEN,'PILOT_RELEASE')
    args = ['-clear','-terse','-b','y','-shell','n','-r','n','-cwd','-hard','-q','all.q@node134',
            '-pe','mpi_32','32','-N','ac_'+token,'-j','y','-o',str(ROOT/'joined.log'),
            '-v','AI_CHEM_RUN_TOKEN='+token+',AI_CHEM_MANIFEST_SHA256='+r['manifest_sha256']+
            ',PATH='+job_path_value(r)+',SGE_CELL='+r['runtime']['cell'],'-l','h_rt='+r['walltime'],
            r['entry']['path'],sha256(canonical(r)),token]
    return command(r['client'],'qsub',r['scratch_cwd'],args)


def plan_identity(r):
    return dict(release_sha256=sha256(canonical(r)),command_digest=command_digest(spec_for(r)),
                token=r['token'],calculation_key=r['calculation_key'],manifest_sha256=r['manifest_sha256'],
                acceptance_sha256=r['acceptance_sha256'],draft_sha256=r['draft_sha256'])


def verify_fence(r,scope):
    spec = spec_for(r)
    identity = plan_identity(r)
    draft = loads(site.checked_bytes(ROOT/'intent.draft.json',r['draft_sha256']))
    acceptance = loads(site.checked_bytes(ROOT/'accepted-40051.json',r['acceptance_sha256']))
    path = safe_path(r['fence'])
    require(path.name == 'node134-field-v1-'+field.PILOT_LEG+'.fence' and
            acceptance['release_sha256'] == RELEASE and acceptance['job'] == JOB and
            acceptance['token'] == TOKEN and acceptance['acceptance'] == 'ACCEPTED_MPI_REHEARSAL' and
            acceptance['node_pins'] == r['accepted_node_pins'] and
            all(draft[k] == r[k] for k in ('token','calculation_key','manifest_sha256','acceptance_sha256','fence')),
            'PILOT_HISTORY')
    for name,digest in acceptance['fences'].items():
        require(Path(name).name == name,'PILOT_HISTORY')
        site.checked_bytes(path.with_name(name),digest)
    fence = loads(read_small(path))
    review = dict(identity,reference_sha256=fence['reference_sha256'],walltime=fence['walltime'])
    require(scope['job'] not in acceptance['jobs'] and scope['token'] == r['token']
            and scope['entry'] == list(spec.argv[-3:]) and fence['argv'] == list(spec.argv)
            and fence['root'] == str(ROOT) and all(fence[k] == v for k,v in identity.items())
            and all(re.fullmatch('[0-9a-f]{64}',fence[k]) for k in
                    ('live_profile_sha256','live_authorization_sha256','effective_execution_sha256'))
            and fence['approved_plan_sha256'] == sha256(canonical(review))
            and all(fence[k] == r[k] for k in ('rqs_sha256','dialect_sha256'))
            and read_small(ROOT/(field.PILOT_LEG+'.id')) == scope['job'].encode(),'PILOT_FENCE')
    site.check_fence_admission(fence)


def inputs(r,fresh):
    cwd = safe_path(r['scratch_cwd'])
    plan = site.candidate(r['candidate'])
    require(plan['cwd'] == str(cwd) and plan['manifest_sha256'] == r['manifest_sha256']
            and plan['calculation_key'] == r['calculation_key'],'PILOT_IDENTITY')
    manifest = loads(site.checked_bytes(cwd/'provenance/manifest.json',r['manifest_sha256']))
    site.checked_bytes(cwd/'READY.json',r['ready_sha256'])
    require(manifest['generated_files'] == plan['inputs'] and manifest['identity'] == plan['identity']
            and manifest['science_identity'] == plan['science_identity'],'PILOT_MANIFEST')
    for name,pin in manifest['payload_files'].items():
        require(not Path(name).is_absolute() and '..' not in Path(name).parts,'PILOT_PATH')
        inspect(cwd/name,expected=pin)
    site.checked_bytes(cwd/'run.sh',site.SCRIPT)
    if fresh:
        expected = set(manifest['payload_files']) | {'READY.json','provenance/manifest.json','provenance','provenance/source'}
        for path in cwd.rglob('*'):
            safe_path(path)
            require(str(path.relative_to(cwd)) in expected,'PILOT_STALE_OUTPUT')
    return plan


def exec_role(event,scope):
    tmp = '/tmp/'+scope['job']+'.1.all.q/machines'
    contract = {'/bin/bash':('bash',['/bin/bash','./run.sh']),
                site.ORTERUN:('launcher',[site.MPI,'-np','32','-machinefile',tmp,site.VASP]),
                site.VASP:('vasp',[site.VASP])}
    exe = event['exe']
    require(exe in contract and event['argv'] == contract[exe][1],'PILOT_EXEC',exe)
    role = contract[exe][0]
    site.check_library_path(role,event['pid'],event['library_path'])
    if role == 'vasp':
        require(event['mpi_size'] == ['32'] and len(event['mpi_rank']) == 1 and
                event['mpi_rank'][0] in {str(i) for i in range(32)},'PILOT_RANK')
    return role


def key(e):
    return e['pid'],e['start_ticks']


def termination(trace,scope):
    require(trace['cleanup'] == 'REAPED' and trace['allocation'] == scope,'PILOT_CLEANUP')
    events = trace['execs']
    require([exec_role(e,scope) for e in events] == ['bash','launcher']+['vasp']*32 and
            key(events[0]) == key(trace['root']),'PILOT_PROCESS_SET')
    tree = {key(trace['root'])}
    parents = {}
    for fork in trace['forks']:
        parent,child = key(fork['parent']),key(fork['child'])
        require(parent in tree and child not in tree,'PILOT_LINEAGE')
        tree.add(child)
        parents[child] = parent
    launch = key(events[1])
    require(launch in tree and {int(e['mpi_rank'][0]) for e in events[2:]} == set(range(32))
            and len({e['pid'] for e in events[2:]}) == 32,'PILOT_RANK_SET')
    for event in events[2:]:
        current = key(event)
        require(current != launch,'PILOT_LINEAGE')
        while current in parents and current != launch:
            current = parents[current]
        require(current == launch,'PILOT_LINEAGE')
    require(len(trace['waits']) == len(tree) and {key(w) for w in trace['waits']} == tree and
            all(type(w['raw']) is int and w['raw'] == 0 for w in trace['waits']),'PILOT_WAIT_STATUS')
    supervisor.verify_map_coverage(trace)
    images = {(key(e),e['exe']):e for e in trace['maps']}
    ranks = [dict(images[key(e),site.VASP],rank=int(e['mpi_rank'][0])) for e in events[2:]]
    return ranks,images[launch,site.ORTERUN]


def run(r,root,deadline):
    plan = inputs(r,True)
    scope = site.allocation(plan,r['token'])
    verify_fence(r,scope)
    require(not os.path.lexists('/etc/ld.so.preload') and os.confstr('CS_GNU_LIBC_VERSION') == 'glibc 2.12',
            'OPEN_D_NODE_LOADER_ENV')
    cwd = site.node_cwd(r['scratch_cwd'],r['cwd_metadata'])
    bash = supervisor.fixed_environment(dict(os.environ),r,cwd)
    tmp = Path(bash['TMPDIR'])
    require({p.name for p in tmp.iterdir()} == {'machines','rsh'} and
            os.readlink(tmp/'rsh') == str(boundary.verify_pin(r['runtime']['wrapper'])),'MPI_PE_WRAPPER')
    context = dict(plan_identity(r),allocation=scope,supervisor=mpi_trace.identity(os.getpid()),cwd=cwd)
    save(root/'pilot-start.json',context)
    report = dict(issues=[])
    try:
        view = runtime.preflight(r,scope,min(time.monotonic()+225,deadline),report,supervisor.check_user_component_paths)
    finally:
        save(root/'node-runtime.json',report)
    before = report['runtime_files']
    pins = integrity.mapping_pins(view,production=True)
    verified = {}
    trace = dict(context)
    def check_exec(event):
        role = exec_role(event,scope)
        count = len(trace['execs'])
        require(count <= 34 and role == ('bash' if count == 1 else 'launcher' if count == 2 else 'vasp'),
                'PILOT_EXEC_SEQUENCE')
        if role == 'vasp':
            require(all(e['mpi_rank'] != event['mpi_rank'] for e in trace['execs'][2:-1]),'PILOT_DUPLICATE_RANK')
        supervisor.verify_trace_cwd([event],cwd)
        require(inspect(event['exe'])['sha256'] == pins[event['exe']],'PILOT_EXEC_CHANGED')
    def sample(event):
        supervisor.verify_trace_cwd([event],cwd)
        integrity.verify_maps(event['maps'].encode('ascii'),pins,verified)
        require(sum(len(e['maps']) for e in trace['maps']) <= LIMIT//2,'PILOT_MAP_LIMIT')
    inputs(r,True)
    supervisor.check_user_component_paths()
    runtime.verify_loader_cache(r)
    integrity.verify_components(view)
    site.check_bash_entry(bash,r['scratch_cwd'],scope['job'],cwd)
    require(site.allocation(plan,r['token']) == scope and integrity.measure(view['runtime_files'],node_ownership=True)
            == before and time.monotonic() < deadline,'PILOT_RUNTIME_CHANGED')
    try:
        mpi_trace.observe(['/bin/bash','./run.sh'],bash,deadline,trace,check_exec,validate_maps=sample)
        ranks,launcher = termination(trace,scope)
        trace['verified_maps'] = integrity.verify_loaded(trace['maps'],view,production=True)
        trace['integrity'] = integrity.production_integrity(view,before,ranks,launcher)
    finally:
        save(root/'pilot.wait.json',trace)
        inputs(r,False)
        supervisor.check_user_component_paths()
        runtime.verify_loader_cache(r)
        after = dict(runtime_files=integrity.measure(view['runtime_files'],node_ownership=True),
                     candidate_search=site.search_inventory({'approved':runtime.approved_dependencies(view)},
                                                            scope=runtime.review_search_scope(r)),
                     mca=integrity.verify_components(view),cwd=site.node_cwd(r['scratch_cwd'],r['cwd_metadata'],cwd))
        save(root/'pilot-after.json',after)
        require(all(after[k] == report[k] for k in ('runtime_files','candidate_search','mca'))
                and site.allocation(plan,r['token']) == scope,'PILOT_RUNTIME_CHANGED')
        for path,digest in r['python_pins'].items():
            boundary.verify_pin(dict(path=path,sha256=digest),owners=(0,1078))
        boundary.verify_pin(r['entry'],owners=(0,1078))
    save(root/'pilot-result.json',dict(context,evidence={name:inspect(root/name)['sha256'] for name in ARTIFACTS},
                                       outputs={name:inspect(Path(r['scratch_cwd'])/name) for name in plan['expected_outputs']},
                                       **site.STRICT))


ARTIFACTS = ('pilot-start.json','node-runtime.json','pilot.wait.json','pilot-after.json')


def main():
    started = time.monotonic()
    root = private_dir(ROOT)
    digest,token = sys.argv[1:]
    r = loads(site.checked_bytes(root/'mpi-release.json',digest))
    require(r['token'] == token and str(Path.cwd()) == r['scratch_cwd'],'PILOT_ENTRY')
    boundary.verify_pin(r['entry'],owners=(0,1078))
    observed = {k[4:]:v for k,v in os.environ.items() if k.startswith('OBS_')}
    os.environ.clear()
    os.environ.update(observed)
    def interrupt(signo,frame):
        raise InterruptedError(signo)
    for signo in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM):
        signal.signal(signo,interrupt)
    signal.alarm(3600-30)
    for _ in range(100):
        if (root/(field.PILOT_LEG+'.id')).is_file():
            break
        time.sleep(.1)
    save(root/'pilot-entered.json',dict(token=token,release_sha256=digest))
    try:
        run(r,root,started+3600-MARGIN)
    except BaseException as exc:
        save(root/'pilot-failure.json',dict(issue=str(exc),kind=type(exc).__name__,**site.STRICT))
        raise


if __name__ == '__main__':
    main()
