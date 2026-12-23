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
from ai_chem_input.errors import InputError, require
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


PREVIOUS_TOKEN = 'c5c7e197f76142f2a1c27d481cbd829d'
PREVIOUS_RELEASE = '1968dfb66a977c003ee8b00e69c8795d6bde1fd57b4eecb77e0dc2496d074015'


V8_TOKEN = 'c58b863cba31444388e91f0cd191ce65'
V8_RELEASE = '450963bcd8ba77ae7317d08d487dfadab18e722644fdff7decdfb20f9c85adcd'
V8_TRACE = '89dda817433b3449611745650e8132702877a6d16202c8836e20c14ff61d4dde'
V8_PROPOSAL = '8cf9b11f56e212766a7e1e06e9c609da171dc99c7d5d27f988ad557bd83e2ce2'


def retry_budget():
    # The two measured iterations justify an experiment, never a runtime guarantee.
    return dict(kind='timeout_retry_40052_v1',scheduler_seconds=172800,supervisor_seconds=172680,
                cleanup_seconds=120,preflight_max_seconds=225,alarm_seconds=172770,
                observed_seconds=['1500.9190','1625.3347'],nelm=60,extrapolated_seconds='97520.082',
                sufficiency='UNVERIFIED')


def release_root(r):
    if r['version'] == 9:
        return ROOT.with_name(field.PILOT_RECOVERY_LEG)
    if r['version'] == 8:
        return ROOT.with_name(field.PILOT_RETRY_LEG)
    require(r['version'] == 7,'PILOT_RELEASE')
    return ROOT


def deadlines(r):
    if r['version'] == 7:
        require(r['walltime'] == '01:00:00' and r.get('margin_seconds',MARGIN) == MARGIN,'PILOT_RELEASE')
        return 3480,3570,225
    policy = r['resource_policy']
    require(r['version'] in (8,9) and canonical(policy) == canonical(retry_budget())
            and r['walltime'] == '48:00:00' and r['margin_seconds'] == policy['cleanup_seconds'] == MARGIN
            and policy['supervisor_seconds'] + MARGIN == policy['scheduler_seconds']
            and policy['alarm_seconds'] == policy['scheduler_seconds']-30,'PILOT_RETRY_BUDGET')
    return policy['supervisor_seconds'],policy['alarm_seconds'],policy['preflight_max_seconds']


def spec_for(r):
    token = r['token']
    root = release_root(r)
    deadlines(r)
    if r['version'] == 8:
        require(token != PREVIOUS_TOKEN and r['predecessor_release'] == PREVIOUS_RELEASE
                and re.fullmatch('[a-f0-9]{64}',r['predecessor_sha256']),'PILOT_RETRY_SCOPE')
    if r['version']==9:
        require(token not in (PREVIOUS_TOKEN,V8_TOKEN) and r['predecessor_release']==V8_RELEASE and
                r['inventory_sha256']==sha256(canonical(r['late_policy'])) and
                re.fullmatch('[a-f0-9]{64}',r['scientific_review_sha256']) and
                re.fullmatch('[a-f0-9]{64}',r['predecessor_sha256']),'PILOT_V9_SCOPE')
    require(r['execution_scope'] == 'production' and r['candidate_sha256'] == site.CANDIDATE and
            r['entry']['path'] == str(root/'bin/rehearsal-entry') and
            r['evidence_root'] == str(root) and r['leg'] == (root.name if r['version'] in (8,9) else field.PILOT_LEG) and
            re.fullmatch('[a-f0-9]{32}',token) and token != TOKEN,'PILOT_RELEASE')
    args = ['-clear','-terse','-b','y','-shell','n','-r','n','-cwd','-hard','-q','all.q@node134',
            '-pe','mpi_32','32','-N','ac_'+token,'-j','y','-o',str(root/'joined.log'),
            '-v','AI_CHEM_RUN_TOKEN='+token+',AI_CHEM_MANIFEST_SHA256='+r['manifest_sha256']+
            ',PATH='+job_path_value(r)+',SGE_CELL='+r['runtime']['cell'],'-l','h_rt='+r['walltime'],
            r['entry']['path'],sha256(canonical(r)),token]
    return command(r['client'],'qsub',r['scratch_cwd'],args)


def plan_identity(r):
    identity = dict(release_sha256=sha256(canonical(r)),command_digest=command_digest(spec_for(r)),
                token=r['token'],calculation_key=r['calculation_key'],manifest_sha256=r['manifest_sha256'],
                acceptance_sha256=r['acceptance_sha256'],draft_sha256=r['draft_sha256'])
    if r['version']==9:
        identity.update(inventory_sha256=r['inventory_sha256'],scientific_review_sha256=r['scientific_review_sha256'])
    if r['version'] in (8,9):
        identity.update(predecessor_sha256=r['predecessor_sha256'],bundle_key=r['bundle_key'],
                        resource_policy_sha256=sha256(canonical(r['resource_policy'])))
    return identity


def verify_fence(r,scope):
    spec = spec_for(r)
    identity = plan_identity(r)
    root = release_root(r)
    draft = loads(site.checked_bytes(root/'intent.draft.json',r['draft_sha256']))
    acceptance = loads(site.checked_bytes(ROOT/'accepted-40051.json',r['acceptance_sha256']))
    path = safe_path(r['fence'])
    require(path.name == 'node134-field-v1-'+r['leg']+'.fence' and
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
            and fence['root'] == str(root) and all(fence[k] == v for k,v in identity.items())
            and all(re.fullmatch('[0-9a-f]{64}',fence[k]) for k in
                    ('live_profile_sha256','live_authorization_sha256','effective_execution_sha256'))
            and fence['approved_plan_sha256'] == sha256(canonical(review))
            and all(fence[k] == r[k] for k in ('rqs_sha256','dialect_sha256'))
            and read_small(root/(r['leg']+'.id')) == scope['job'].encode(),'PILOT_FENCE')
    site.check_fence_admission(fence)
    if r['version'] in (8,9):
        v9 = r['version']==9
        prior = loads(site.checked_bytes(root/'predecessor.json',r['predecessor_sha256']))
        previous_leg = field.PILOT_RETRY_LEG if v9 else field.PILOT_LEG
        previous = path.with_name('node134-field-v1-'+previous_leg+'.fence')
        site.checked_bytes(previous,prior['fence_sha256'])
        if v9:
            past = path.with_name('node134-field-v1-'+field.PILOT_LEG+'.fence')
            site.checked_bytes(past,prior['v7_fence_sha256'])
            policy = loads(site.checked_bytes(root/'mkl-inventory.json',r['inventory_sha256']))
            science = loads(site.checked_bytes(root/'scientific-review.json',r['scientific_review_sha256']))
            require(policy==r['late_policy'] and science['predecessor_sha256']==r['predecessor_sha256']
                    and science['scientific_output_validity']=='VERIFIED' and science['execution_acceptance']=='REJECTED'
                    and science['final_scientific_acceptance']=='PENDING'
                    and read_small(past.with_suffix('.terminal'))==prior['v7_fence_sha256'].encode()
                    and prior['trace_sha256']==V8_TRACE and prior['proposal_sha256']==V8_PROPOSAL
                    and prior['forced_receipts']=='COMPLETE_FOR_TRACKED_TASKS'
                    and scope['job']!='40052','PILOT_V9_PREDECESSOR')
        require(prior['job'] == ('40058' if v9 else '40052') and prior['terminal'] is True and prior['acceptance'] == 'REJECTED'
                and prior['release_sha256'] == (V8_RELEASE if v9 else PREVIOUS_RELEASE)
                and prior['token'] == (V8_TOKEN if v9 else PREVIOUS_TOKEN)
                and read_small(previous.with_suffix('.terminal')) == prior['fence_sha256'].encode()
                and scope['job'] != prior['job'] and fence['walltime'] == r['resource_policy']
                and prior['supervisor_failure'] == ('MPI_UNKNOWN_MAPPING:'+site.MKL+runtime.AVX2 if v9 else 'MPI_TIMEOUT')
                and prior['waits'] == 0 and prior['node_pins_sha256'] == r['predecessor_node_pins_sha256']
                and prior['cleanup'] == 'FORCED' and draft['resource_policy'] == r['resource_policy']
                and draft['predecessor_sha256'] == r['predecessor_sha256'],'PILOT_RETRY_PREDECESSOR')
        directory = root/'authorization-v1'
        decision = loads(site.checked_bytes(directory/'decision.json',fence['effective_execution_sha256']))
        site.checked_bytes(directory/'live-authorization.json',fence['live_authorization_sha256'])
        require(re.fullmatch('[a-f0-9]{64}',fence['proposal_sha256']),'PILOT_RETRY_APPROVAL')
        proposal = loads(site.checked_bytes(directory/(fence['proposal_sha256']+'.json'),fence['proposal_sha256']))
        require(proposal['identity'] == identity and proposal['resource_policy'] == r['resource_policy']
                and proposal['plan_sha256'] == fence['approved_plan_sha256']
                and decision['identity'] == identity and decision['kind'] == ('open_d_recovery_40058_approval_v1' if v9 else 'open_d_retry_40052_approval_v1')
                and decision['plan_sha256'] == fence['approved_plan_sha256']
                and decision['approved_resource_sha256'] == identity['resource_policy_sha256']
                and decision['proposal_sha256'] == fence['proposal_sha256'],'PILOT_RETRY_APPROVAL')



def inputs(r,fresh):
    cwd = safe_path(r['scratch_cwd'])
    plan = site.candidate(r['candidate'])
    if r['version'] in (8,9):
        require(cwd == Path(plan['cwd']).with_name(release_root(r).name),'PILOT_RETRY_CWD')
        plan = dict(plan,cwd=str(cwd))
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


def lineage(trace,scope):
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
    return tree


def termination(trace,scope):
    require(trace['cleanup'] == 'REAPED' and 'forced_cleanup' not in trace
            and trace['allocation'] == scope,'PILOT_CLEANUP')
    tree = lineage(trace,scope)
    events = trace['execs']
    launch = key(events[1])
    require(len(trace['waits']) == len(tree) and {key(w) for w in trace['waits']} == tree and
            all(type(w['raw']) is int and w['raw'] == 0 for w in trace['waits']),'PILOT_WAIT_STATUS')
    supervisor.verify_map_coverage(trace)
    images = {(key(e),e['exe']):e for e in trace['maps']}
    ranks = [dict(images[key(e),site.VASP],rank=int(e['mpi_rank'][0])) for e in events[2:]]
    return ranks,images[launch,site.ORTERUN]


def node_identities(report):
    identities = {}
    rows = list(report['runtime_files'].values())+list(report['late_load']['files'].values())
    for obj in rows:
        last = obj['components'][-1]
        dev = last['device']
        value = [os.major(dev),os.minor(dev),last['inode']]
        require(identities.setdefault(last['path'],value)==value,'PILOT_MAP_ALIAS',last['path'])
    return identities


def sample_state(view,paths):
    required = {site.VASP} | {p['path'] for p in view['closures'][site.VASP].values()}
    for path in paths & view['late_pins'].keys():
        required.update(p['path'] for p in view['late_closures'][path].values())
    require(site.VASP in paths,'PILOT_SAMPLE_IMAGE')
    return 'STARTUP_CLOSURE_PRESENT' if required <= paths else 'INCOMPLETE_STARTUP'


class RankSampler:
    """Sample one due rank per poll. Store transitions, never repeated /proc dumps."""
    def __init__(self,trace,view,report,verified):
        self.view = view
        self.identities = node_identities(report)
        self.pins = integrity.image_pins(view,site.VASP,True)
        self.verified = verified
        self.pending = {}
        self.spent = 0
        self.total = 0
        self.size = 0
        self.started = time.monotonic()
        self.record = trace['early'] = dict(ranks={},coverage='SNAPSHOTS_ONLY',
            node_identities_sha256=sha256(canonical(self.identities)))

    def register(self,event):
        rank = event['mpi_rank'][0]
        row = dict(pid=event['pid'],start_ticks=event['start_ticks'],samples=0,changes=[])
        self.record['ranks'][rank] = row
        self.pending[key(row)] = (time.monotonic()+0.25,row)

    def finished(self,task):
        self.pending.pop(key(task),None)

    def tick(self,active):
        if not self.pending:
            return
        now = time.monotonic()
        task,(due,row) = min(self.pending.items(),key=lambda item:item[1][0])
        if now < due:
            return
        pid,ticks = task
        failure = dict(pid=pid,start_ticks=ticks)
        try:
            require(pid in active and key(active[pid])==task,'PILOT_SAMPLE_GONE')
            raw = mpi_trace.live_maps(active[pid],site.VASP)
            failure['maps_sha256'] = sha256(raw)
            for path,identity in integrity.mapped_files(raw).items():
                if path not in self.pins:
                    failure.update(operand=path[:1024],identity=list(identity),role='vasp')
                    raise InputError('MPI_UNKNOWN_MAPPING',path[:1024])
            actual = integrity.verify_maps(raw,self.pins,self.verified)
            for path,pin in actual.items():
                require(pin['identity']==self.identities[path],'MPI_MAPPING_CHANGED',path)
            state = sample_state(self.view,actual.keys())
            changes = row['changes']
            require(state=='STARTUP_CLOSURE_PRESENT' or row['samples']<2,'PILOT_SAMPLE_INCOMPLETE')
            if changes and changes[-1]['state']=='STARTUP_CLOSURE_PRESENT':
                require(state=='STARTUP_CLOSURE_PRESENT','PILOT_SAMPLE_REGRESSION')
            paths = sorted(actual)
            if not changes or paths != changes[-1]['paths']:
                change = dict(elapsed_ms=int((now-self.started)*1000),sample=row['samples']+1,state=state,paths=paths,maps_sha256=failure['maps_sha256'])
                self.size += len(canonical(change))
                require(len(changes)<64 and self.size<=4*1024*1024,'PILOT_SAMPLE_LIMIT')
                changes.append(change)
            row['last_ms'] = int((now-self.started)*1000)
            row['samples'] += 1
            self.total += 1
            end = time.monotonic()
            self.spent += end-now
            self.record['elapsed_sampling_ms'] = int(1000*self.spent)
            require(self.total<=20000 and self.spent<=180,'PILOT_SAMPLE_LIMIT')
            delay = {1:5,2:55}.get(row['samples'],300)
            self.pending[task] = (end+delay,row)
        except (OSError,ValueError,InputError) as exc:
            self.record['failure'] = dict(failure,issue=str(exc)[:1024])
            raise


def verify_samples(trace,view,report):
    early = trace['early']
    ranks = early['ranks']
    require(early['coverage']=='SNAPSHOTS_ONLY' and 'failure' not in early and
            set(ranks)=={str(i) for i in range(32)} and 0<=early['elapsed_sampling_ms']<=180000 and
            sum(row['samples'] for row in ranks.values())<=20000,'PILOT_SAMPLE_COVERAGE')
    pins = integrity.image_pins(view,site.VASP,True)
    identities = node_identities(report)
    require(early['node_identities_sha256']==sha256(canonical(identities)),'PILOT_SAMPLE_REPLAY')
    final = [e for e in trace['maps'] if e['phase']=='exit']
    supervisor.verify_map_coverage(dict(trace,maps=final))
    for event in trace['execs'][2:]:
        row = ranks[event['mpi_rank'][0]]
        require(key(row)==key(event) and 0<len(row['changes'])<=64
                and row['changes'][0]['sample']==1,'PILOT_SAMPLE_COVERAGE')
        previous = 0
        complete = False
        for change in row['changes']:
            paths = set(change['paths'])
            state = sample_state(view,paths)
            require(0 <= change['elapsed_ms'] <= row['last_ms'] and previous < change['sample'] <= row['samples'] and paths <= pins.keys() and
                    change['paths']==sorted(paths) and change['state']==state and
                    re.fullmatch('[a-f0-9]{64}',change['maps_sha256']),'PILOT_SAMPLE_REPLAY')
            require(not complete or state=='STARTUP_CLOSURE_PRESENT','PILOT_SAMPLE_REGRESSION')
            complete = state=='STARTUP_CLOSURE_PRESENT'
            previous = change['sample']
        require(complete,'PILOT_SAMPLE_INCOMPLETE')
    for event in trace['maps']:
        for path,ident in integrity.mapped_files(event['maps'].encode('ascii')).items():
            require(list(ident)==identities.get(path),'MPI_MAPPING_CHANGED',path)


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
    preflight_deadline = min(time.monotonic()+deadlines(r)[2],deadline)
    try:
        view = runtime.preflight(r,scope,preflight_deadline,report,supervisor.check_user_component_paths)
        require(r['version'] == 7 or time.monotonic() < preflight_deadline,'MPI_PREFLIGHT_TIME')
    finally:
        save(root/'node-runtime.json',report)
    before = report['runtime_files']
    pins = integrity.mapping_pins(view,production=True)
    verified = {}
    trace = dict(context)
    sampler = RankSampler(trace,view,report,verified) if r['version']==9 else None
    def check_exec(event):
        role = exec_role(event,scope)
        count = len(trace['execs'])
        require(count <= 34 and role == ('bash' if count == 1 else 'launcher' if count == 2 else 'vasp'),
                'PILOT_EXEC_SEQUENCE')
        if role == 'vasp':
            if sampler is not None:
                sampler.register(event)
            require(all(e['mpi_rank'] != event['mpi_rank'] for e in trace['execs'][2:-1]),'PILOT_DUPLICATE_RANK')
        supervisor.verify_trace_cwd([event],cwd)
        require(inspect(event['exe'])['sha256'] == pins[event['exe']],'PILOT_EXEC_CHANGED')
    retained = 0
    def sample(event):
        nonlocal retained
        retained += len(canonical(event))
        require(retained <= LIMIT//2,'PILOT_MAP_LIMIT')
        supervisor.verify_trace_cwd([event],cwd)
        approved = integrity.image_pins(view,event['exe'],True)
        mapped = integrity.verify_maps(event['maps'].encode('ascii'),approved,verified)
        if sampler is not None:
            for path,pin in mapped.items():
                require(sampler.identities[path]==pin['identity'],'MPI_MAPPING_CHANGED',path)
    inputs(r,True)
    supervisor.check_user_component_paths()
    runtime.verify_loader_cache(r)
    integrity.verify_components(view)
    site.check_bash_entry(bash,r['scratch_cwd'],scope['job'],cwd)
    require(site.allocation(plan,r['token']) == scope and integrity.measure(view['runtime_files'],node_ownership=True)
            == before and time.monotonic() < deadline,'PILOT_RUNTIME_CHANGED')
    try:
        mpi_trace.observe(['/bin/bash','./run.sh'],bash,deadline,trace,check_exec,validate_maps=sample,
                          retain_cleanup=r['version'] in (8,9),sampler=sampler)
        ranks,launcher = termination(trace,scope)
        if sampler is not None:
            verify_samples(trace,view,report)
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
        if sampler is not None:
            after['late_load'] = runtime.node_kernels(view,report['needed_by_path'],time.monotonic()+60)
        save(root/'pilot-after.json',after)
        if sampler is not None:
            require(after['late_load']==report['late_load'],'PILOT_KERNEL_CHANGED')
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
    digest,token = sys.argv[1:]
    # The native executable already pinned the manifest path and checked its digest.
    root = private_dir(Path(__file__).resolve().parents[2])
    r = loads(site.checked_bytes(root/'mpi-release.json',digest))
    spec_for(r)
    require(root == release_root(r) and r['token'] == token and str(Path.cwd()) == r['scratch_cwd'],'PILOT_ENTRY')
    boundary.verify_pin(r['entry'],owners=(0,1078))
    observed = {k[4:]:v for k,v in os.environ.items() if k.startswith('OBS_')}
    os.environ.clear()
    os.environ.update(observed)
    def interrupt(signo,frame):
        raise InterruptedError(signo)
    for signo in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM):
        signal.signal(signo,interrupt)
    duration,alarm,_ = deadlines(r)
    if r['version'] == 7:
        signal.alarm(alarm)
    else:
        remaining = started+alarm-time.monotonic()
        require(remaining > 0,'PILOT_START_DEADLINE')
        signal.setitimer(signal.ITIMER_REAL,remaining)
    for _ in range(100):
        if (root/(r['leg']+'.id')).is_file():
            break
        time.sleep(.1)
    save(root/'pilot-entered.json',dict(token=token,release_sha256=digest))
    try:
        run(r,root,started+duration)
    except BaseException as exc:
        save(root/'pilot-failure.json',dict(issue=str(exc),kind=type(exc).__name__,**site.STRICT))
        raise


if __name__ == '__main__':
    main()
