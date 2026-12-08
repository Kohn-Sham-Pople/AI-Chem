"""Synthetic node observations. Never schedule a job or run MPI/VASP."""
import base64
import json
import os
from pathlib import Path
import pwd
import struct
import subprocess

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary as b
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.preflight import build_submission_plan
from ai_chem_input.submission.service import submit
from ai_chem_input.submission.sge import build_qsub
from ai_chem_input.submission.store import SubmissionStore
from submission_support import make_case, FakeScheduler


def pin(path):
    return dict(path=str(path), sha256=sha256(path.read_bytes()))


def synthetic_elf():
    header = bytearray(64)
    header[:7] = b'\x7fELF\x02\x01\x01'
    struct.pack_into('<HHIQQ', header, 16, 2, 62, 1, 0x400010, 64)
    struct.pack_into('<HH', header, 54, 56, 1)
    return header + struct.pack('<IIQQQQQQ', 1, 5, 0, 0x400000, 0, 120, 120, 4096)


@pytest.fixture
def site(tmp_path, monkeypatch):
    # The synthetic protected deployment and execd spool live in pytest's tree.
    bins = tmp_path/'site-bin'
    bins.mkdir()
    libs = tmp_path/'site-lib'
    libs.mkdir()
    req, config_path, config, bundle = make_case(tmp_path, job_path=[str(bins)])
    profile = config['profile']
    approved = {}
    for name in ('mpirun','qrsh','ssh','rsh','orted','loader'):
        exe = bins/name
        exe.write_bytes(synthetic_elf())
        exe.chmod(0o755)
        approved[name] = pin(exe)
    loader = approved.pop('loader')
    resolved = loads((bundle/'provenance/resolved_config.json').read_bytes())
    approved['vasp_ncl'] = pin(Path(resolved['profile']['vasp']['path']))
    policy = dict(schema_version=1, mode='single_node_d_hold_v1', uid=os.getuid(),
                  spool_uid=1001 if os.getuid()!=1001 else 1002, active_jobs=str(tmp_path/'active_jobs'),
                  host='synthetic-node', cluster_root=profile['sge_client_env']['SGE_ROOT'],
                  cell=profile['sge_client_env']['SGE_CELL'], arch='lx24-amd64', cwd=str(bundle),
                  manifest_sha256=req['expected_manifest_sha256'], script_sha256=pin(bundle/'run.sh')['sha256'],
                  job_path=[str(bins)], library_path=[str(libs)], fixed_environment={},
                  executables=approved, loader=loader,
                  dependencies={role:{'libtest.so':loader} for role in ('mpirun','qrsh','vasp_ncl','orted')})
    policy_file = tmp_path/'boundary.json'
    policy_file.write_bytes(canonical(policy))
    entry = bins/'entry'
    entry.write_bytes(synthetic_elf())
    entry.chmod(0o755)
    profile['controlled_boundary'] = dict(entry=pin(entry),policy=pin(policy_file))
    config_path.write_bytes(canonical(config))
    # Only trust/ownership is substituted here. Pin hashing, normal bundle
    # verification, policy schema, hostfiles and ordered searches are real.
    monkeypatch.setattr(b, 'trusted_path', lambda path, owners=(0,): b.safe_path(path))
    monkeypatch.setattr(b, 'protected_target', lambda path: Path(path).resolve(strict=True))
    return req, config_path, profile, policy, bundle


@pytest.mark.parametrize('user_mode', [False, True], ids=['strict', 'single-user'])
def test_boundary_opt_in_binds_argv_and_never_dispatches(site, user_mode, request):
    req, path, profile, policy, bundle = site
    if user_mode:
        policy, spec = request.getfixturevalue('user_policy')
        ref = Path(spec['policy']['path'])
        ref.write_bytes(canonical(policy))
        spec['policy'] = pin(ref)
        config = loads(path.read_bytes())
        config['profile'] = profile
        path.write_bytes(canonical(config))
    token = 'b'*32
    original = (bundle/'run.sh').read_bytes()
    b.check_plan(build_submission_plan(req, str(path)).bundle, profile)
    cmd = build_qsub(profile, bundle, policy['manifest_sha256'], token)
    assert cmd.argv[3:7] == ('-b','y','-shell','n')
    assert cmd.argv[-6:] == (profile['controlled_boundary']['entry']['path'],
                             profile['controlled_boundary']['entry']['sha256'],
                             profile['controlled_boundary']['policy']['path'],
                             profile['controlled_boundary']['policy']['sha256'],token,policy['manifest_sha256'])
    dry = submit(req, str(path), dry_run=True)
    assert 'BOUNDARY_HANDOFF_UNVERIFIED' in dry['execution_blockers']
    assert 'shell_overridden' in dry['execution_changes']
    if user_mode:
        assert cmd.argv[cmd.argv.index('-o')+1] == 'vasp.stdout'
    else:
        assert 'stdout_overridden' in dry['execution_changes']
        assert Path(cmd.argv[cmd.argv.index('-o')+1]).parent == Path(profile['controlled_boundary']['policy']['path']).parent
    # Exercise the hard hold even with evidence and live authorizations
    # re-pinned to this exact synthetic binary-job command policy.
    from ai_chem_input.submission.preflight import profile_authorization_hash
    from ai_chem_input.submission.sge import command_policy
    config = loads(path.read_bytes())
    profile = config['profile']
    evidence_pin = profile['effective_execution_evidence']
    evidence = loads(Path(evidence_pin['path']).read_bytes())
    command_hash = command_policy(profile, build_submission_plan(req,str(path)).bundle)
    evidence['approved_changes'] = dry['execution_changes']
    candidate_pin = evidence['source_records']['candidate_environment']
    candidate = loads(Path(candidate_pin['path']).read_bytes())
    def update(ref, document):
        data = canonical(document)
        Path(ref['path']).write_bytes(data)
        ref['sha256'] = sha256(data)
    candidate['command_policy_sha256'] = evidence['command_policy_sha256'] = command_hash
    update(candidate_pin, candidate)
    update(evidence_pin, evidence)
    auth = profile['live_authorization']
    authorization = loads(Path(auth['path']).read_bytes())
    authorization['profile_sha256'] = profile_authorization_hash(profile)
    update(auth, authorization)
    path.write_bytes(canonical(config))
    fake = FakeScheduler(profile, bundle.parent/'fake')
    reply = submit(req, str(path), runner=fake)
    assert reply['issue_codes'] == ['BOUNDARY_HANDOFF_UNVERIFIED']
    assert not fake.calls and not SubmissionStore(profile).all_intents()
    assert (bundle/'run.sh').read_bytes() == original


@pytest.mark.parametrize('fault', ['pin','script','f-shell','uid','scope'])
def test_boundary_plan_rejects_stale_or_wrong_scope(site, fault):
    req, path, profile, policy, bundle = site
    plan = build_submission_plan(req,str(path))
    ref = profile['controlled_boundary']['policy']
    if fault=='pin': ref['sha256']='0'*64
    elif fault=='f-shell':
        resolved = loads(plan.bundle.resolved_json)
        resolved['protocol']['shell_class']='f'
        with pytest.raises(InputError, match='BOUNDARY_SCOPE'):
            b.check_scope(resolved,policy)
        return
    else:
        key = {'script':'script_sha256','uid':'uid','scope':'manifest_sha256'}[fault]
        policy[key] = policy['uid']+1 if key=='uid' else '0'*64
        Path(ref['path']).write_bytes(canonical(policy))
        ref.update(pin(Path(ref['path'])))
    with pytest.raises(InputError,match='BOUNDARY_'):
        b.check_plan(plan.bundle,profile)


@pytest.fixture
def job(site, tmp_path, monkeypatch):
    req, path, profile, p, bundle = site
    token = 'c'*32
    tmp = tmp_path/'scratch'
    tmp.mkdir(mode=0o700)
    spool = Path(p['active_jobs'])/'123.1'
    spool.mkdir(parents=True)
    pe = spool/'pe_hostfile'
    host = p['host']
    pe.write_text(host+' 32 all.q@'+host+' UNDEFINED\n')
    (tmp/'machines').write_text((host+'\n')*32)
    info = dict(job_id='123',ja_task_id='0',job_name='ac_'+token,job_owner=pwd.getpwuid(p['uid']).pw_name,
                cwd=str(bundle),host=host,queue='all.q',pe='mpi_32',pe_slots='32',host_slots='32',pe_hostfile=str(pe))
    spec = profile['controlled_boundary']
    args = [spec['entry']['path'],spec['entry']['sha256'],spec['policy']['path'],spec['policy']['sha256'],
            token,p['manifest_sha256']]
    info.update(script_file=args[0], njob_args='5')
    info.update({'job_arg'+str(i):v for i,v in enumerate(args[1:],1)})
    (spool/'config').write_text(''.join(k+'='+v+'\n' for k,v in info.items()))
    env = dict(JOB_ID='123',JOB_NAME='ac_'+token, AI_CHEM_RUN_TOKEN=token, AI_CHEM_MANIFEST_SHA256=p['manifest_sha256'],
               QUEUE='all.q',PE='mpi_32',NSLOTS='32',NHOSTS='1',NQUEUES='1',SGE_TASK_ID='undefined',
               TMPDIR='/tmp/123.1.all.q',SGE_ROOT=p['cluster_root'],SGE_CELL=p['cell'],ARC=p['arch'], PE_HOSTFILE=str(pe),
               PATH='/tmp/123.1.all.q:'+p['job_path'][0],LD_LIBRARY_PATH=p['library_path'][0])
    safe_path = b.safe_path
    monkeypatch.setattr(b, 'safe_path', lambda path: tmp if str(path)==env['TMPDIR'] else safe_path(path))
    monkeypatch.setattr(b.socket,'gethostname',lambda: host)
    monkeypatch.chdir(bundle)
    return p, env, args, tmp, pe


@pytest.mark.parametrize('fault', ['none','host','slots','id','jobname','manifest','tmp','permissions','array','multi',
                                  'spool','pe_hosts','rank_count','rank_host','preload','shell','mca','payload'])
def test_node_allocation(job, fault):
    p, env, args, tmp, pe = job
    if fault=='none':
        b.allocation(env,p,args)
        return
    if fault=='host': p['host']='other'
    elif fault=='tmp': env['TMPDIR']='/tmp/124.1.all.q'
    elif fault=='permissions': tmp.chmod(0o777)
    elif fault=='spool': (pe.parent/'config').write_text('job_name=other\n')
    elif fault=='pe_hosts': pe.write_text('other 32 all.q@other UNDEFINED\n')
    elif fault=='rank_count': (tmp/'machines').write_text((p['host']+'\n')*31)
    elif fault=='rank_host': (tmp/'machines').write_text(('other\n')*32)
    elif fault=='payload': Path('run.sh').write_text('changed')
    else:
        key={'slots':'NSLOTS','id':'JOB_ID','jobname':'JOB_NAME','manifest':'AI_CHEM_MANIFEST_SHA256',
             'array':'SGE_TASK_ID','multi':'NHOSTS','preload':'LD_PRELOAD','shell':'BASH_ENV','mca':'OMPI_MCA_plm'}[fault]
        env[key]='unexpected'
        if fault in ('preload','shell','mca'): p['fixed_environment'][key]='unexpected'
    with pytest.raises(InputError):
        b.allocation(env,p,args)


@pytest.mark.parametrize('fault',['none','order','extra','shadow','link','changed','library_path'])
def test_ordered_resolution(site,tmp_path,fault):
    _,_,_,p,_=site
    tmp=tmp_path/'scratch'
    tmp.mkdir()
    baseline=':'.join(p['job_path'])
    env=dict(TMPDIR=str(tmp),PATH=str(tmp)+':'+baseline,LD_LIBRARY_PATH=p['library_path'][0])
    if fault=='order': env['PATH']=baseline+':'+str(tmp)
    if fault=='extra': env['PATH']+=':/unreviewed'
    if fault=='library_path': env['LD_LIBRARY_PATH']+=':'
    if fault=='shadow':
        (tmp/'mpirun').touch(mode=0o755)
    if fault=='link':
        (tmp/'rsh').symlink_to(p['executables']['rsh']['path'])
    if fault=='changed':
        Path(p['executables']['mpirun']['path']).write_bytes(b'changed')
    if fault=='none':
        assert b.compare_search(env,p,{})==baseline and env['PATH']==str(tmp)+':'+baseline
    else:
        with pytest.raises(InputError):
            b.compare_search(env,p,{})


def test_rejected_receipt_keeps_full_path(monkeypatch,capsys):
    raw = b'/tmp/123.1.all.q:/odd/\xff:/bin'
    monkeypatch.setenv('OBS_PATH',os.fsdecode(raw))
    assert b.main([])==4
    report=json.loads(capsys.readouterr().out)
    assert base64.b64decode(report['observed_PATH_b64'])==raw and report['observed_PATH_sha256']==sha256(raw)
    assert report['scientific_gate']=='PENDING' and report['dispatch_allowed'] is False
    assert report['agent_invocation']=='NOT_OBSERVED'


def test_boundary_rejects_writable_deployment(tmp_path):
    target = tmp_path/'tool'
    target.touch(mode=0o777)
    with pytest.raises(InputError, match='BOUNDARY_WRITABLE_PATH'):
        b.trusted_path(target)
    with pytest.raises(InputError, match='BOUNDARY_WRITABLE_PATH'):
        b.protected_target(target)


@pytest.mark.parametrize('fault',['none','missing','alternate','hwcap'])
def test_library_search_never_guesses_system_fallback(site,fault):
    _,_,_,p,_ = site
    directory=Path(p['library_path'][0])
    lib=directory/'libtest.so'
    lib.touch()
    pins={lib.name:str(lib)}
    if fault=='missing': lib.unlink()
    if fault=='alternate': pins[lib.name]=str(directory/'other')
    if fault=='hwcap':
        (directory/'tls').mkdir()
        (directory/'tls'/lib.name).touch()
    if fault=='none': b.closed_search([directory],pins)
    else:
        with pytest.raises(InputError,match='BOUNDARY_LIBRARY'):
            b.closed_search([directory],pins)


@pytest.fixture
def system_preload(tmp_path, monkeypatch):
    path = tmp_path/'ld.so.preload'
    path.touch()
    monkeypatch.setattr(b, '_SYSTEM_PRELOAD_PATH', path)
    return path


def test_nonempty_system_preload_rejects_before_loader_probe(site, system_preload, monkeypatch):
    _, _, _, policy, _ = site
    system_preload.write_bytes(b'/synthetic/preload.so\n')
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: pytest.fail('loader probe was invoked'))
    with pytest.raises(InputError) as error:
        b.check_libraries(policy, policy['job_path'][0])
    assert error.value.code == 'BOUNDARY_SYSTEM_PRELOAD'


@pytest.mark.parametrize('fault',['none','changed_lib','interpreter','extra_lib','not_found','duplicate','stderr','failed'])
def test_loader_probe_rejects_unpinned_resolution(site,system_preload,monkeypatch,fault):
    _,_,_,p,_=site
    interp = Path(p['loader']['path'])
    lib=Path(p['library_path'][0])/'libok.so'
    lib.write_bytes(synthetic_elf())
    for role in p['dependencies']:
        p['dependencies'][role]={'libok.so':pin(lib)}
    if fault=='changed_lib': lib.write_bytes(b'changed')
    def protected(path):
        if str(path)=='/lib64/ld-linux-x86-64.so.2':
            return interp if fault!='interpreter' else lib
        return Path(path).resolve(strict=True)
    monkeypatch.setattr(b,'protected_target',protected)
    monkeypatch.setattr(b,'elf_interpreter',lambda *a,**kw: '/lib64/ld-linux-x86-64.so.2')
    calls=[]
    def trace(argv,**kwargs):
        calls.append(argv)
        assert argv[:2]==[str(interp),'--list']
        assert kwargs['env']==dict(LC_ALL='C',PATH=p['job_path'][0],LD_LIBRARY_PATH=str(lib.parent))
        output = ('libok.so => '+str(lib)+' (0x1000)\n').encode()
        if fault=='extra_lib': output+=('other.so => '+str(lib)+' (0x2000)\n').encode()
        if fault=='not_found': output=b'libok.so => not found\n'
        if fault=='duplicate': output+=output
        return subprocess.CompletedProcess(argv,int(fault=='failed'),output,b'bad' if fault=='stderr' else b'')
    monkeypatch.setattr(subprocess,'run',trace)
    if fault=='none':
        measured = b.check_libraries(p,p['job_path'][0])
        roles = ('mpirun','qrsh','vasp_ncl','orted')
        assert measured == {role:{'libok.so':str(lib)} for role in roles}
        assert sorted(call[2] for call in calls) == sorted(p['executables'][role]['path'] for role in roles)
    else:
        expected = {
            'changed_lib':'BOUNDARY_PIN_CHANGED',
            'interpreter':'BOUNDARY_ELF_INTERPRETER',
            'extra_lib':'BOUNDARY_LIBRARY_RESOLUTION',
            'not_found':'BOUNDARY_LOADER_OUTPUT',
            'duplicate':'BOUNDARY_LOADER_OUTPUT',
            'stderr':'BOUNDARY_LIBRARY_RESOLUTION',
            'failed':'BOUNDARY_LIBRARY_RESOLUTION',
        }
        with pytest.raises(InputError) as error:
            b.check_libraries(p,p['job_path'][0])
        assert error.value.code == expected[fault]
        assert len(calls) == (0 if fault in ('changed_lib','interpreter') else 1)


def test_measured_runtime_still_stops_before_science(site,job,monkeypatch,capsys):
    _,_,profile,p,_=site
    _,env,args,tmp,_=job
    # Route the two synthetic representations of the job scratch directory
    # to the same temporary directory during executable lookup.
    lookup=b.lookup
    monkeypatch.setattr(b,'lookup',lambda name,dirs: lookup(name,[str(tmp) if d==env['TMPDIR'] else d for d in dirs]))
    monkeypatch.setattr(b,'check_libraries',lambda policy,path: {})
    for k,v in env.items(): monkeypatch.setenv('OBS_'+k,v)
    assert b.main(args)==4
    report=json.loads(capsys.readouterr().out)
    assert report['check']=='MEASURED' and report['issue']=='BOUNDARY_HANDOFF_UNVERIFIED'
    assert report['scientific_gate']=='PENDING' and not report['dispatch_allowed']
    assert base64.b64decode(report['observed_PATH_b64'])==env['PATH'].encode()


@pytest.mark.parametrize('tag', [15, 29, 0x6ffffefb, 0x7fffffff])
def test_loader_rejects_embedded_search_or_audit_before_probe(tmp_path, tag):
    header = bytearray(synthetic_elf()[:64])
    struct.pack_into('<H', header, 56, 2)
    program = struct.pack('<IIQQQQQQ', 1, 5, 0, 0x400000, 0, 208, 208, 4096)
    dynamic = struct.pack('<IIQQQQQQ', 2, 4, 176, 0x4000b0, 0, 32, 32, 8)
    image = tmp_path/'tool'
    image.write_bytes(header + program + dynamic + struct.pack('<QQQQ', tag, 0, 0, 0))
    image.chmod(0o755)
    with pytest.raises(InputError, match='BOUNDARY_ELF_SEARCH_POLICY'):
        b.elf_interpreter(image)
    with pytest.raises(InputError, match='BOUNDARY_ENTRY_NOT_STATIC'):
        b.elf_interpreter(image, static=True)


def test_library_directory_alias_cannot_extend_scan(site, tmp_path):
    _, _, _, policy, _ = site
    libdir = Path(policy['library_path'][0])
    other = tmp_path/'other'
    other.mkdir()
    (libdir/'tls').symlink_to(other, target_is_directory=True)
    with pytest.raises(InputError, match='BOUNDARY_LIBRARY_LAYOUT'):
        b.closed_search([libdir], {'libmissing.so': str(other/'libmissing.so')})


@pytest.mark.parametrize('key', ['job_arg1', 'job_arg4', 'script_file', 'ja_task_id'])
def test_job_environment_cannot_replace_independent_spool_identity(job, key):
    policy, env, args, _, pe = job
    config = pe.parent/'config'
    config.write_text(''.join(key+'=other\n' if row.startswith(key+'=') else row
                              for row in config.read_text().splitlines(keepends=True)))
    with pytest.raises(InputError, match='BOUNDARY_SPOOL_IDENTITY'):
        b.allocation(env, policy, args)



@pytest.mark.parametrize('fault', ['none', 'wrong_target', 'duplicate'])
def test_loader_absolute_interpreter_record(site, fault):
    _, _, _, policy, _ = site
    loader = Path(policy['loader']['path'])
    target = loader if fault != 'wrong_target' else Path(policy['executables']['mpirun']['path'])
    row = '/lib64/ld-linux-x86-64.so.2 => ' + str(target) + ' (0x2000)\n'
    if fault == 'none':
        assert b.parse_loader_list(row.encode(), loader) == {}
    else:
        with pytest.raises(InputError, match='BOUNDARY_LOADER_OUTPUT'):
            b.parse_loader_list((row * (2 if fault == 'duplicate' else 1)).encode(), loader)


def test_isolated_node_verifies_bundle_without_sqlite(site):
    import sys
    request, _, _, _, bundle = site
    program = """
import sys
from pathlib import Path
sys.modules['_sqlite3'] = sys.modules['sqlite3'] = None
sys.path.insert(0, sys.argv[1])
from ai_chem_input.submission import boundary
from ai_chem_input.prepare import verify_bundle
print(verify_bundle(Path(sys.argv[2]))['manifest_sha256'])
"""
    result = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', program,
                             str(Path(b.__file__).resolve().parents[2]), str(bundle)],
                            check=True, capture_output=True, text=True)
    assert result.stdout.strip() == request['expected_manifest_sha256']


@pytest.fixture
def user_policy(site):
    import sys
    _, _, profile, policy, _ = site
    policy.update(mode='single_user_handoff_v1', python=pin(Path(sys.executable).resolve()),
                  source_root=str(Path(b.__file__).parents[2]), log_dir=str(Path(policy['cwd']).parent/'reports'), preload=None,
                  bootstrap_files=[pin(Path(b.__file__))], shell=policy['executables']['qrsh'])
    policy['executables'].update(shell=policy['shell'], wrapper_shell=policy['shell'])
    for role in ('shell', 'wrapper_shell', 'ssh'):
        policy['dependencies'][role] = policy['dependencies']['qrsh']
    spec = profile['controlled_boundary']
    spec['mode'] = policy['mode']
    return policy, spec


@pytest.mark.parametrize('fault', ['none','job','payload','wrapper','preload','policy'])
def test_single_user_child_checks_job_before_measuring(site, job, user_policy, monkeypatch, fault):
    from ai_chem_input.submission import handoff as h
    _, _, profile, _, bundle = site
    policy, spec = user_policy
    _, env, args, tmp, _ = job
    wrapper = Path(policy['executables']['rsh']['path'])
    wrapper.write_bytes(b'#!/bin/bash\n# synthetic wrapper only\n')
    policy['executables']['rsh'] = pin(wrapper)
    (tmp/'rsh').symlink_to(wrapper)
    policy_path = Path(spec['policy']['path'])
    policy_path.write_bytes(canonical(policy))
    spec['policy'] = pin(policy_path)
    pe_config = Path(env['PE_HOSTFILE']).parent/'config'
    pe_config.write_text(pe_config.read_text().replace(args[3], spec['policy']['sha256']))
    args[3] = spec['policy']['sha256']
    cmd = build_qsub(profile, bundle, args[-1], args[-2])
    assert cmd.argv[cmd.argv.index('-o')+1] == 'vasp.stdout'
    assert cmd.argv[-6:] == tuple(args)
    assert cmd.argv[3:7] == ('-b','y','-shell','n')
    # Translate the synthetic SGE scratch name for filesystem checks only.
    original_lookup = b.lookup
    monkeypatch.setattr(b, 'lookup', lambda name, dirs: original_lookup(
        name, [str(tmp) if d == env['TMPDIR'] else d for d in dirs]))
    protected = b.protected_target
    monkeypatch.setattr(b, 'protected_target', lambda path:
        Path(policy['shell']['path']) if str(path) == '/bin/bash' else protected(path))
    monkeypatch.setattr(b, '_SYSTEM_PRELOAD_PATH', str(tmp.parent/'preload'))
    checked_paths = []
    def measure(p, path, loader, *, preload):
        checked_paths.append(path)
        assert preload is None and loader == Path(p['loader']['path'])
        return {}
    monkeypatch.setattr(b, '_measure_libraries', measure)
    if fault == 'job': pe_config.write_text(pe_config.read_text().replace('pe_slots=32','pe_slots=1'))
    if fault == 'payload': (bundle/'run.sh').write_bytes(b'changed')
    if fault == 'wrapper':
        (tmp/'rsh').unlink()
        (tmp/'rsh').symlink_to(policy['shell']['path'])
    if fault == 'preload': Path(b._SYSTEM_PRELOAD_PATH).write_bytes(b'/unreviewed\n')
    if fault == 'policy': args[3] = '0'*64
    report = dict(searches={})
    if fault == 'none':
        h.validate(args, env, report)
        assert checked_paths == [env['PATH']]
        assert report['searches']['rsh']['proposed'] == str(tmp/'rsh')
    else:
        codes = dict(job='BOUNDARY_SPOOL_IDENTITY',payload='PACKAGE_TAMPERED',wrapper='HANDOFF_PE_WRAPPER',
                     preload='BOUNDARY_SYSTEM_PRELOAD',policy='BOUNDARY_POLICY_CHANGED')
        with pytest.raises(InputError) as error:
            h.validate(args, env, report)
        assert error.value.code == codes[fault]
        assert not checked_paths


@pytest.mark.parametrize('fault', ['none','master','config','cache','library','capture','unmapped','inode','extra','missing_trace'])
def test_single_user_preload_requires_node_scope_and_mapping(user_policy, tmp_path, monkeypatch, fault):
    from ai_chem_input.submission import handoff as h
    policy, _ = user_policy
    def save(name, data):
        path = tmp_path/name
        path.write_bytes(data)
        return pin(path)
    lib = save('preload.so', b'synthetic bytes')
    config = save('site-config', os.fsencode(lib['path']) + b'\n')
    account = save('qacct', ('jobnumber 321\nhostname '+policy['host']+'\nowner '+
                   pwd.getpwuid(policy['uid']).pw_name+'\nqname all.q\ngranted_pe mpi_32\nslots 32\nfailed 0\nexit_status 0\n').encode())
    maps = b''
    policy['bootstrap_files'].append(policy['loader'])
    for p in (lib, policy['python'], policy['loader']):
        st = Path(p['path']).stat()
        maps += ('1000-2000 r-xp 00000000 %x:%x %d %s\n' %
                 (os.major(st.st_dev),os.minor(st.st_dev),st.st_ino,p['path'])).encode()
    evidence = policy['preload'] = dict(config=config, library=lib, maps=save('maps',maps), accounting=account,
                                        cache=save('cache-record', b'synthetic cache'))
    capture = dict(cache_sha256=evidence['cache']['sha256'], host=policy['host'], job_id='321', config_sha256=config['sha256'], library_sha256=lib['sha256'],
                   python_sha256=policy['python']['sha256'], maps_sha256=evidence['maps']['sha256'], accounting_sha256=account['sha256'])
    evidence['capture'] = save('capture', canonical(capture))
    real_config = tmp_path/'etc-preload'
    real_config.write_bytes(Path(config['path']).read_bytes())
    monkeypatch.setattr(b,'_SYSTEM_PRELOAD_PATH',str(real_config))
    real_cache = tmp_path/'loader-cache'
    real_cache.write_bytes(b'synthetic cache')
    monkeypatch.setattr(h,'_LOADER_CACHE',str(real_cache))
    monkeypatch.setattr(b.socket,'gethostname',lambda: policy['host'])
    current = h.mapped_files(maps)
    monkeypatch.setattr(h,'live_mappings',lambda: current)
    if fault == 'master':
        evidence['accounting'] = save('qacct',Path(account['path']).read_bytes().replace(policy['host'].encode(),b'master'))
        capture['accounting_sha256'] = evidence['accounting']['sha256']
        evidence['capture'] = save('capture', canonical(capture))
    if fault == 'cache': real_cache.write_bytes(b'other cache')
    if fault == 'config': real_config.write_bytes(b'/other\n')
    if fault == 'library': Path(lib['path']).write_bytes(b'changed')
    if fault == 'capture': Path(evidence['capture']['path']).write_bytes(b'{}')
    if fault == 'unmapped': del current[lib['path']]
    if fault == 'inode': current[lib['path']] = (0,0,0)
    if fault == 'extra': current['/unknown.so'] = (0,0,1)
    if fault in ('none', 'missing_trace'):
        actual = h.node_preload(policy)
        assert actual == Path(lib['path'])
        if fault == 'none':
            assert b.parse_loader_list((str(actual)+' (0x12)\n').encode(), None, preload=actual) == {}
        else:
            with pytest.raises(InputError, match='HANDOFF_PRELOAD_RESOLUTION'):
                b.parse_loader_list(b'', None, preload=actual)
    else:
        codes = dict(cache='HANDOFF_LOADER_CACHE',master='HANDOFF_ACCOUNTING',config='HANDOFF_PRELOAD_CONFIG',library='BOUNDARY_PIN_CHANGED',
                     capture='HANDOFF_RECORD_CHANGED',unmapped='HANDOFF_LIVE_MAPS',inode='HANDOFF_MAPPING_CHANGED',
                     extra='HANDOFF_LIVE_MAPS')
        with pytest.raises(InputError) as error:
            h.node_preload(policy)
        assert error.value.code == codes[fault]


def test_single_user_plan_retains_live_hold(site, user_policy):
    req, path, profile, _, bundle = site
    policy, spec = user_policy
    ref = Path(spec['policy']['path'])
    ref.write_bytes(canonical(policy))
    spec['policy'] = pin(ref)
    config = loads(path.read_bytes())
    config['profile'] = profile
    path.write_bytes(canonical(config))
    plan = build_submission_plan(req, str(path))
    b.check_plan(plan.bundle, profile)
    dry = submit(req, str(path), dry_run=True)
    assert 'BOUNDARY_HANDOFF_UNVERIFIED' in dry['execution_blockers']
    runner = FakeScheduler(profile, bundle.parent/'fake')
    reply = submit(req, str(path), runner=runner)
    assert not reply['dispatched_this_call'] and reply['issue_codes'] == ['LIVE_AUTHORIZATION_UNVERIFIED']
    assert not runner.calls and not SubmissionStore(profile).all_intents()


def test_direct_entry_fixed_environment_report(job):
    policy, env, args, tmp, pe = job
    # Synthetic script capture and independent direct entry. Neither models
    # which keys actually differed on node134.
    policy['fixed_environment'] = dict(SGE_CWD_PATH='/old', ONLY_SCRIPT='secret-one',
                                       API_TOKEN='secret-two', SHELL='/bin/bash')
    env.update(SGE_CWD_PATH='/direct', ONLY_DIRECT='secret-three', API_TOKEN='secret-four', SHELL='/bin/bash')
    report = {}
    with pytest.raises(InputError,match='BOUNDARY_ENV_CHANGED'):
        b.allocation(env,policy,args,report=report)
    assert report['fixed_environment_diff'] == dict(
        missing={'ONLY_SCRIPT':None}, unexpected={'ONLY_DIRECT':None},
        changed={'SGE_CWD_PATH':dict(expected='/old',observed='/direct'),
                 'API_TOKEN':dict(expected=None,observed=None)},expected_count=4,observed_count=4)
    assert 'secret-' not in json.dumps(report)
    assert report['job_id'] == env['JOB_ID'] and report['entry_sha256'] == args[1]
    assert report['allocation_sha256'] == [sha256(path.read_bytes()) for path in (pe.parent/'config',pe,tmp/'machines')]
    policy['fixed_environment'] = {k:env[k] for k in ('SGE_CWD_PATH','ONLY_DIRECT','API_TOKEN','SHELL')}
    b.allocation(env,policy,args,report=report)
    assert report['fixed_environment_diff'] == dict(missing={},unexpected={},changed={},expected_count=4,observed_count=4)


def test_environment_comparison_rejects_disclosure_of_arbitrary_path_text():
    report = b.environment_difference({'SGE_CWD_PATH':'/old'}, {'SGE_CWD_PATH':'https://user:secret@example.test'})
    assert report['changed'] == {'SGE_CWD_PATH':dict(expected='/old',observed=None)}
