"""Fixed single-host diagnostic. No production script or user-selectable command."""
import base64
import os
from pathlib import Path
import signal
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import mpi_integrity as integrity
import mpi_trace
import open_d_site as site
from ai_chem_input.config import loads
from ai_chem_input.errors import require
from ai_chem_input.paths import fsync_dir, inspect, read_small, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.sge import job_path_value


ARTIFACTS = ('mpi-start.json','runtime.before','runtime.after','mca.before.json','mca.after.json','cwd.before.json','cwd.after.json','search.before','bash-loader.json',
                 'witness-loader.json','initial-elf.json','rank-manifest.json','rank-failure.wait.json','signal.wait.json')


def save(path,record):
    write_new(path,canonical(record))
    fsync_dir(path.parent)


def fixed_environment(env,release,node_cwd):
    root = release['scratch_cwd']
    tmp = env['TMPDIR']
    expected = dict(release['fixed_environment'])
    for key in ('SGE_O_WORKDIR','SGE_CWD_PATH'):
        if key in expected:
            expected[key] = root
    job = env['JOB_ID']
    name = 'ac_'+release['token']
    runtime = release['runtime']
    spool = Path(runtime['active_jobs'])/(job+'.1')
    expected.update(JOB_ID=job,JOB_NAME=name,TMPDIR=tmp,QUEUE='all.q',PE='mpi_32',NSLOTS='32',
                    NHOSTS='1',NQUEUES='1',SGE_TASK_ID='undefined',PE_HOSTFILE=str(spool/'pe_hostfile'),
                    SGE_ROOT=runtime['cluster_root'],SGE_CELL=runtime['cell'],ARC=runtime['arch'],
                    AI_CHEM_RUN_TOKEN=release['token'],AI_CHEM_MANIFEST_SHA256=release['draft_sha256'],
                    PATH=tmp+':'+job_path_value(release))
    if runtime['library_path']:
        expected['LD_LIBRARY_PATH'] = ':'.join(runtime['library_path'])
    for key,value in dict(TMP=tmp,REQUEST=name,REQNAME=name,SGE_JOB_SPOOL_DIR=str(spool),
                          HOSTNAME='node134',PWD=root,JOB_SCRIPT=release['entry']['path'],
                          SGE_STDOUT_PATH=root+'/joined.log',SGE_STDERR_PATH=root+'/joined.log').items():
        if key in env:
            expected[key] = value
    if env.get('SGE_STDERR_PATH') == root+'/'+name+'.e'+job:
        expected['SGE_STDERR_PATH'] = env['SGE_STDERR_PATH']
    if expected != env:
        save(Path(root)/'mpi-environment-diff.json',boundary.environment_difference(expected,env))
    require(expected == env and env['SHELL'] == '/bin/csh','MPI_FIXED_ENVIRONMENT')
    require(not any(k.startswith(('OMPI_MCA_','OPAL_','ORTE_','PMIX_')) for k in env),'MPI_OVERRIDE')
    bash = dict(env,LD_LIBRARY_PATH=site.INTEL)
    site.check_bash_entry(bash,root,job,node_cwd)
    return bash


def validate_exec(event,release,case,node_cwd):
    root = release['scratch_cwd']
    witness = release['witness']['path']
    expected = {release['runtime']['shell']['path']:['/bin/bash','./'+case+'.bash'],
                site.ORTERUN:[site.MPI,'-np','32','-machinefile',os.environ['TMPDIR']+'/machines',witness,case],
                witness:[witness,case]}
    exe = event['exe']
    require(exe in expected and event['argv'] == expected[exe],'MPI_UNEXPECTED_EXEC')
    verify_trace_cwd([event],node_cwd)
    site.node_cwd(root,release['cwd_metadata'],node_cwd)
    ld = site.INTEL if exe == release['runtime']['shell']['path'] else site.library_environment(site.INTEL)['post_script']
    require(event['library_path'] == [ld],'MPI_LIBRARY_ENVIRONMENT')
    pin = release['witness']['sha256'] if exe == witness else release['rank_map_pins'][exe]
    require(inspect(exe)['sha256'] == pin,'MPI_EXEC_CHANGED')


def ranks_ready(trace,active,witness):
    tasks = {e['pid']:e['start_ticks'] for e in trace['execs'] if e['exe'] == witness}
    if len(tasks) != 32:
        return None
    for rank in range(32):
        name = '%s-signal-%02d' % (os.environ['AI_CHEM_RUN_TOKEN'],rank)
        path = Path.cwd()/'rank-evidence'/name
        if not path.exists() or b'fdinfo2 flags:' not in read_small(path):
            return None
    for pid,ticks in tasks.items():
        require(active.get(pid) == dict(pid=pid,start_ticks=ticks),'MPI_SIGNAL_IDENTITY')
        status = (Path('/proc')/str(pid)/'status').read_text().splitlines()
        caught, = [int(s.split()[1],16) for s in status if s.startswith('SigCgt:')]
        if not caught & (1 << (signal.SIGTERM-1)):
            return None
    return tasks


def verify_trace_cwd(events,node_cwd):
    for event in events:
        site.check_cwd_predicates('OPEN_D_CWD_CHANGED',dict(
            tracee_path=(event['cwd'],node_cwd['metadata']['path']),
            tracee_identity=(event['cwd_identity'],node_cwd['identity'])))


def verify_map_coverage(record):
    def key(event):
        return event['pid'],event['start_ticks'],event['exe']
    images = record['execs']
    require(len(images) == 34,'MPI_RUNTIME_MAP_COVERAGE')
    required = {key(image) for image in images}
    # With a tail exec the original Bash image has no separate exit stop.
    if images[0]['pid'] == images[1]['pid']:
        required.remove(key(images[0]))
    require(required <= {key(sample) for sample in record['maps']},'MPI_RUNTIME_MAP_COVERAGE')


def verify_termination(trace,case,rows,witness,shell):
    def key(row):
        return row['pid'],row['start_ticks']
    waits = {key(w):w['raw'] for w in trace['waits']}
    require(len(trace['waits']) == len(trace['forks'])+1 and trace['cleanup'] == 'REAPED' and len(waits) == len(trace['waits']) and
            set(waits) == {key(trace['root']),*(key(f['child']) for f in trace['forks'])},'MPI_RECEIPT_SET')
    def normal(process):
        value = waits.get(key(process))
        require(type(value) is int and 0 <= value <= 65535 and value == (os.WEXITSTATUS(value) << 8),'MPI_EXIT_UNRESOLVED')
        return os.WEXITSTATUS(value)
    launches = [e for e in trace['execs'] if e['exe'] == site.ORTERUN]
    shells = [e for e in trace['execs'] if e['exe'] == shell]
    ranks = [e for e in trace['execs'] if e['exe'] == witness]
    require(len(launches) == len(shells) == 1 and key(shells[0]) == key(trace['root']) and
            len(ranks) == 32 and set(rows) == set(range(32)) and
            {key(r) for r in ranks} == {key(r) for r in rows.values()},'MPI_PROCESS_SET')
    launcher = launches[0]
    parents = {key(f['child']):key(f['parent']) for f in trace['forks']}
    def descended(row,parent):
        current = key(row)
        for _ in range(len(parents)+1):
            if current == key(parent):
                return True
            current = parents.get(current)
        return False
    require(descended(launcher,trace['root']) and all(descended(r,launcher) for r in ranks),'MPI_LINEAGE')
    delivered = {key(s) for s in trace['signals'] if s['signal'] == signal.SIGTERM}
    require(delivered == ({key(r) for r in ranks} if case == 'signal' else set()),'MPI_SIGNAL_DELIVERY')
    for rank,row in rows.items():
        expected = 73 if rank == 0 and case == 'rank-failure' else 0
        require(normal(row) == expected,'MPI_RANK_EXIT')
    code = normal(launcher)
    require(normal(trace['root']) == code and (code != 0 if case == 'rank-failure' else code == 0),
            'MPI_PROPAGATION')
    return dict(launcher_exit=code,bash_boundary_exit=code,same_pid=key(launcher)==key(trace['root']),
                term_deliveries=len(delivered))


def check_user_component_paths():
    require(not os.path.lexists(Path(os.environ['HOME'])/'.openmpi/mca-params.conf'),
            'MPI_USER_MCA_OVERRIDES')
    require(not os.path.lexists(Path(os.environ['HOME'])/'.openmpi/components'),'MPI_USER_MCA_COMPONENTS')


def supervise(root,release,deadline,node_cwd):
    integrity.mpi_only(release)
    token = release['token']
    plan = site.candidate(release['candidate'])
    scope,loader,_,libs = site.node_prerequisites(plan,release,token)
    check_user_component_paths()
    bash = fixed_environment(dict(os.environ),release,node_cwd)
    runtime = release['runtime']
    tmp = Path(bash['TMPDIR'])
    require({p.name for p in tmp.iterdir()} == {'machines','rsh'} and
            os.readlink(tmp/'rsh') == str(boundary.verify_pin(runtime['wrapper'])),'MPI_PE_WRAPPER')
    require(boundary.protected_target('/bin/bash') == boundary.verify_pin(runtime['shell']),'MPI_SHELL')
    integrity.verify_witness(release)
    before = integrity.measure(release['runtime_files'])
    # Component DSOs and the witness receive the same shadow checks as the main images.
    inventory = site.search_inventory({'components':release['component_closure'],
                                       'bash':release['bash_closure']})
    save(root/'search.before',inventory)
    save(root/'runtime.before',before)
    save(root/'mca.before.json',integrity.verify_components(release))
    try:
        field.shell_closure(Path(loader),Path(runtime['shell']['path']),
                            dict(LC_ALL='C',LD_LIBRARY_PATH=site.INTEL),release['bash_closure'],{},
                            record_loader=lambda record:save(root/'bash-loader.json',record))
        witness = release['witness']['path']
        report = {}
        field.shell_closure(Path(loader),Path(witness),dict(LC_ALL='C',LD_LIBRARY_PATH=libs['post_script']),
                            release['witness_closure'],report,record_loader=lambda record:save(root/'witness-loader.json',record))
        stdout = base64.b64decode(report['loader_probe']['stdout_b64'],validate=True)
        site.loader_objects(stdout,witness,release['witness_closure'],dict(elf=release['witness_elf']),loader)
        save(root/'initial-elf.json',site.acquire(plan,release,token))
        (root/'rank-evidence').mkdir(mode=0o700)
        captures = dict(allocation=scope,cases={},node_cwd=node_cwd)
        traces = {}
        for case,body in site.diagnostic_bodies(Path(witness)).items():
            require(time.monotonic() < deadline and site.allocation(plan,token) == scope,'MPI_ALLOCATION_CHANGED')
            require(integrity.measure(release['runtime_files']) == before,'MPI_RUNTIME_CHANGED')
            check_user_component_paths()
            integrity.verify_components(release)
            site.check_bash_entry(bash,str(root),scope['job'],node_cwd)
            site.checked_bytes(root/(case+'.bash'),sha256(body.encode()))
            boundary.verify_pin(release['witness'],owners=(0,1078))
            argv = ['/bin/bash','./'+case+'.bash']
            record = dict(allocation=scope,case=case,release_sha256=sha256(canonical(release)),
                          supervisor=mpi_trace.identity(os.getpid()),manifest=release['draft_sha256'])
            ready = None
            if case == 'signal':
                ready = lambda trace,active:ranks_ready(trace,active,witness)
            try:
                mpi_trace.observe(argv,bash,deadline,record,lambda event:validate_exec(event,release,case,node_cwd),ready)
                verify_map_coverage(record)
                verify_trace_cwd(record['maps'],node_cwd)
                record['verified_maps'] = integrity.verify_loaded(record['maps'],release)
            finally:
                save(root/(case+'.wait.json'),record)
            traces[case] = record
            hashes = {str(i):inspect(root/'rank-evidence'/('%s-%s-%02d'%(token,case,i)))['sha256'] for i in range(32)}
            captures['cases'][case] = dict(argv=argv,initial_environment=bash,rank_sha256=hashes)
        save(root/'rank-manifest.json',captures)
        measured = site.rank_evidence(plan,release,captures,token)
        results = {case:verify_termination(traces[case],case,rows,witness,runtime['shell']['path'])
                   for case,rows in measured['cases'].items()}
        require(site.allocation(plan,token) == scope,'MPI_ALLOCATION_CHANGED')
        return dict(allocation=scope,results=results,rank_maps=measured['rank_executable_maps'],
                    measurement='MPI_REHEARSAL_OBSERVED',**site.STRICT)
    finally:
        after = integrity.measure(release['runtime_files'])
        save(root/'runtime.after',after)
        check_user_component_paths()
        save(root/'mca.after.json',integrity.verify_components(release))
        require(before == after and inventory == site.search_inventory(
                {'components':release['component_closure'],'bash':release['bash_closure']}),'MPI_RUNTIME_CHANGED')
        integrity.verify_witness(release)
        boundary.verify_pin(release['entry'],owners=(0,1078))
        for path,digest in release['python_pins'].items():
            boundary.verify_pin(dict(path=path,sha256=digest),owners=(0,1078))
        for case,body in site.diagnostic_bodies(Path(release['witness']['path'])).items():
            site.checked_bytes(root/(case+'.bash'),sha256(body.encode()))
        save(root/'cwd.after.json',site.node_cwd(str(root),release['cwd_metadata'],node_cwd))


def main():
    root = Path.cwd()
    digest,token = sys.argv[1:]
    release = loads(site.checked_bytes(root/'mpi-release.json',digest))
    require(release['version'] == 3 and release['token'] == token and release['scratch_cwd'] == str(root),'MPI_ENTRY')
    observed = {k[4:]:v for k,v in os.environ.items() if k.startswith('OBS_')}
    os.environ.clear()
    os.environ.update(observed)
    deadline = time.monotonic()+225
    try:
        node_cwd = site.node_cwd(str(root),release['cwd_metadata'])
    except BaseException as exc:
        save(root/'mpi-failure.json',dict(issue=str(exc),kind=type(exc).__name__,**site.STRICT))
        raise
    save(root/'cwd.before.json',node_cwd)
    # The master fsyncs the one-use ID immediately after parsing qsub's reply.
    for _ in range(100):
        if (root/(release.get('leg',field.MPI_LEG)+'.id')).is_file():
            break
        time.sleep(0.1)
    def interrupt(signo,frame):
        raise InterruptedError(signo)
    signal.signal(signal.SIGTERM,interrupt)
    signal.signal(signal.SIGINT,interrupt)
    signal.signal(signal.SIGALRM,interrupt)
    signal.alarm(230)
    save(root/'mpi-start.json',dict(release_sha256=digest,job=observed['JOB_ID'],token=token,
                                    supervisor=mpi_trace.identity(os.getpid())))
    try:
        result = supervise(root,release,deadline,node_cwd)
    except BaseException as exc:
        save(root/'mpi-failure.json',dict(issue=str(exc),kind=type(exc).__name__,**site.STRICT))
        raise
    hashes = {name:inspect(root/name)['sha256'] for name in ARTIFACTS}
    save(root/'mpi-result.json',dict(result,release_sha256=digest,token=token,evidence=hashes))
    signal.alarm(0)


if __name__ == '__main__':
    main()
