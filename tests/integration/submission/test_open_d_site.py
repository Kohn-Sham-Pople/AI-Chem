from pathlib import Path
import stat
import subprocess

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import sha256
from ai_chem_input.submission import boundary


@pytest.fixture
def site(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import open_d_site
    return open_d_site


def table(*tags):
    rows = list(tags)+[(0,'NULL','0x0')]
    return 'Dynamic section at offset 0x10 contains %d entries:\n'%len(rows)+''.join(
        f' 0x{value:016x} ({tag})  {data}\n' for value,tag,data in rows)


@pytest.mark.parametrize('role,tags', [('orterun',[15]),('vasp',[15,29]),('vasp',[29,15])])
def test_site_loader_exact_dynamic_tags(site,role,tags):
    t = {15:'RPATH',29:'RUNPATH'}
    obs = table((1,'NEEDED','Shared library: [libmpi.so.12]'),*((n,t[n],'Library path: ['+site.MPI_LIB+']') for n in tags))
    reported = site.dynamic_tags(obs,site.VASP if role=='vasp' else site.ORTERUN)
    assert reported['needed'] == ['libmpi.so.12']
    assert reported['search'] == [dict(tag=t[n],components=[site.MPI_LIB]) for n in tags]


@pytest.mark.parametrize('path', ['','relative','/opt/unreviewed','$ORIGIN','/lib64:',':/opt','/opt/mpi/../lib'])
def test_site_search_components_are_literal(site,path):
    with pytest.raises(InputError,match='OPEN_D_ELF_SEARCH_DIRECTORY'):
        site.dynamic_tags(table((15,'RPATH','Library rpath: ['+path+']')),site.ORTERUN)


@pytest.mark.parametrize('tag',[0x6ffffefa,0x6ffffefb,0x6ffffefc,0x7ffffffd,0x7fffffff])
def test_audit_filter_and_alias_tags_rejected(site,tag):
    with pytest.raises(InputError,match='OPEN_D_ELF_AUDIT_FILTER'):
        site.dynamic_tags(table((tag,'unknown','[library]')),'/lib64/libx.so')


def test_missing_duplicate_and_dependency_rpath(site):
    rpath = (15,'RPATH','['+site.MPI_LIB+']')
    for target,records in ((site.VASP,[rpath]),(site.ORTERUN,[rpath,rpath]),('/lib64/dep',[rpath])):
        with pytest.raises(InputError,match='OPEN_D_ELF_TAG_SET'):
            site.dynamic_tags(table(*records),target)


def test_default_policy_still_rejects_real_elf_with_rpath(site,tmp_path):
    path = tmp_path/'synthetic'
    subprocess.run(['cc','-x','c','-','-Wl,--disable-new-dtags,-rpath,'+site.MPI_LIB,'-o',str(path)],
                   input=b'int main(void){return 0;}',check=True)
    with pytest.raises(InputError,match='BOUNDARY_ELF_SEARCH_POLICY'):
        boundary.elf_interpreter(path)
    output = subprocess.check_output(['readelf','-W','-l','-d',path],env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
    assert site.dynamic_tags(output.decode(),site.ORTERUN)['search'][0]['components'] == [site.MPI_LIB]


def test_owner_exception_is_per_component_and_operand(site):
    def directory(path,uid,gid):
        return dict(path=path,uid=uid,gid=gid,kind=stat.S_IFDIR,mode=0o755,effective_writable=False)
    rows = [directory('/opt/vasp',0,0),*(directory(p,521,100) for p in site.INSTALLER_DIRS)]
    rows.append(dict(path=site.VASP,uid=0,gid=0,kind=stat.S_IFREG,mode=0o755,effective_writable=False))
    assert site.numeric_owner(rows)['identity_authenticated'] is False
    with pytest.raises(InputError,match='SITE_OWNER'):
        site.ownership(rows,site.MPI,100)
    rows[1]['mode'] = 0o775
    with pytest.raises(InputError,match='INSTALLER_SCOPE'):
        site.ownership(rows,site.VASP,100)
    rows[1]['mode'] = 0o755
    rows[-1]['uid'] = 521
    with pytest.raises(InputError,match='SITE_OWNER'):
        site.ownership(rows,site.VASP,100)


def test_exact_bash_form_and_phases(site,monkeypatch,tmp_path):
    raw = ('#$ -S /bin/bash\n'+'\n'.join(site.BODY)+'\n').encode()
    monkeypatch.setattr(site,'SCRIPT',sha256(raw))
    assert site.reviewed_script(raw)['static_status'] == 'FINAL_SIMPLE_COMMAND_WITH_EXPLICIT_BASH'
    masked = raw+b'exit 0\n'
    monkeypatch.setattr(site,'SCRIPT',sha256(masked))
    with pytest.raises(InputError,match='SITE_SCRIPT'):
        site.reviewed_script(masked)
    monkeypatch.chdir(tmp_path)
    env = dict(SGE_O_WORKDIR=str(tmp_path),TMPDIR='/tmp/7.1.all.q',NSLOTS='32',LD_LIBRARY_PATH=site.INTEL)
    st = tmp_path.stat()
    ident = [st.st_dev,st.st_ino]
    libs = site.check_bash_entry(env,str(tmp_path),'7',ident)
    assert libs['post_script'] == site.INTEL+':'+site.MKL+':'+site.INTEL and not libs['approved']
    for key,value in [('IFS','/'),('CDPATH','.'),('BASH_ENV','/tmp/env'),('BASH_FUNC_cd%%','() { :; }'),
                      ('SGE_O_WORKDIR','/tmp/*'),('NSLOTS','32 *'),('LD_LIBRARY_PATH','')]:
        with pytest.raises(InputError):
            site.check_bash_entry(dict(env,**{key:value}),str(tmp_path),'7',ident)
    with pytest.raises(InputError,match='CWD_CHANGED'):
        site.check_bash_entry(env,str(tmp_path),'7',[0,0])
    for v in (None,'','/lib64',site.INTEL+':'):
        with pytest.raises(InputError,match='LIBRARY_TAIL'):
            site.library_environment(v)


def test_closure_uses_edges_and_observed_loader(site,monkeypatch):
    loader = '/lib64/ld-2.12.so'
    monkeypatch.setattr(boundary,'protected_target',Path)
    output = b'liba => /lib64/liba (0x1)\nlibb => /lib64/libb (0x2)\n/lib64/ld-2.12.so (0x3)\n'
    a = dict(operand='/lib64/liba',elf={'needed':['libb']})
    b = dict(operand='/lib64/libb',elf={'needed':[]})
    exe = dict(elf={'needed':['liba']})
    assert set(site.check_closure(output,dict(liba=a,libb=b),exe,loader)) == {'liba','libb'}
    b['elf']['needed'] = ['missing']
    with pytest.raises(InputError,match='SITE_NEEDED'):
        site.check_closure(output,dict(liba=a,libb=b),exe,loader)
    a['elf']['needed'] = []
    with pytest.raises(InputError,match='ORPHAN'):
        site.check_closure(output,dict(liba=a,libb=b),exe,loader)


def test_subcases_never_reference_scientific_operand(site):
    scripts = site.diagnostic_bodies(Path('/private/rehearsal/bin/mpi-witness'))
    assert set(scripts) == {'rank-failure','signal'}
    for case,body in scripts.items():
        assert body.splitlines()[:-1] == list(site.BODY[:-1])
        assert site.VASP not in body and body.rstrip().endswith('mpi-witness '+case)
    with pytest.raises(InputError):
        site.diagnostic_bodies(Path('/tmp/not a valid operand'))


def test_rank_identity_maps_and_planned_exit(site):
    scope = dict(job='40001',token='a'*32)
    status = ['status '+name+':  0' for name in ('SigBlk','SigIgn','SigCgt')]
    fds = [line for fd in range(3) for line in ('fd%d /dev/null'%fd,'fdinfo%d flags:  01'%fd)]
    lines = ['rank=0 size=32 host=node134 job=40001 token=%s pid=345 ppid=123 pgid=321 case=rank-failure'%scope['token'],
             'library_path='+site.role_paths()['witness'],'stat 345 (mpi-witness) S 123 321 '+'0 '*16+'789',*status,*fds,
             'map 7f00-8000 r-xp 00000000 08:01 35 /lib64/libmpi.so',
             'finalized received=0 planned_exit=73']
    def parse(values):
        return site.rank_snapshot('\n'.join(values).encode(),'rank-failure',0,scope)
    assert parse(lines) == dict(pid=345,start_ticks=789,maps={'/lib64/libmpi.so':(8,1,35)})
    for index,change,issue in [(1,'library_path='+site.role_paths()['launcher'],'MPI_LIBRARY_ENVIRONMENT'),
                              (0,lines[0].replace('40001','40002'),'IDENTITY'),(-1,'finalized received=0 planned_exit=0','INCOMPLETE'),
                              (2,lines[2].replace('123','120'),'PID'),(3,'','SIGNALS'),(6,'','FDS'),
                              (-2,lines[-2].replace('r-xp','rwxp'),'HANDOFF_UNKNOWN_MAPPING')]:
        corrupted = lines.copy()
        corrupted[index] = change
        with pytest.raises(InputError,match=issue):
            parse(corrupted)


def test_plan_is_repeatable_and_a_consumed_fence_stops_preparation(site,tmp_path,monkeypatch):
    from types import SimpleNamespace
    from ai_chem_input.provenance import canonical
    from ai_chem_input.submission import field
    import field_diagnostic as diag
    import field_rehearsal as field_cli
    lock = tmp_path/'lock'
    lock.mkdir(mode=0o700)
    profile = dict(roots={'lock':str(lock)},expected_owner={'name':'researcher'})
    monkeypatch.setattr(field_cli,'offline_profile',lambda:profile)
    monkeypatch.setattr(site,'dossier',lambda _:dict(rehearsal={'max_allocations':1},objects={site.MPI:{'elf':{}},site.VASP:{'elf':{}}}))
    monkeypatch.setattr(diag,'qstat_defaults',lambda _: {})
    monkeypatch.setattr(diag,'query',lambda *a:SimpleNamespace(stdout=a[-1].encode()))
    observed = []
    monkeypatch.setattr(diag,'verify_listing',lambda raw,j,t,o:observed.append(j))
    monkeypatch.setattr(diag,'verify_missing_detail',lambda raw,j:None)
    monkeypatch.setattr(diag,'accounting',lambda *a:dict(failed='0',exit_status='0'))
    legs = ('script',field.DIAGNOSTIC_LEG,*field.BOOTSTRAP_LEGS,field.WAIT_LEG,field.ENV_LEG,field.WAIT_RECOVERY_LEG)
    historical = {}
    for job,leg in zip(site.JOBS,legs):
        old = tmp_path/leg
        old.mkdir()
        (old/(leg+'.id')).write_text(job)
        (old/(leg+'.qsub.stdout')).write_text(job+'\n')
        f = field.fence_path(profile,leg)
        historical[f] = canonical(dict(token=('%032d'%int(job)),root=str(old)))
        f.write_bytes(historical[f])
    first,_ = site.reconcile(profile,tmp_path/'root')
    again,_ = site.reconcile(profile,tmp_path/'root')
    assert observed == list(site.JOBS)*2 and first == again
    assert all(first[job]['token'] == '%032d'%int(job) for job in site.JOBS)
    fence = field.fence_path(profile,'open-d-mpi-v1')
    fence.write_bytes(b'permanent')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        site.reconcile(profile,tmp_path/'root')
    assert fence.read_bytes() == b'permanent' and all(f.read_bytes() == old for f,old in historical.items())


def test_unresolved_owner_and_effective_access(site,monkeypatch):
    def unresolved(uid):
        raise KeyError(uid)
    monkeypatch.setattr(site.pwd,'getpwuid',unresolved)
    rows = [dict(path=p,uid=521,gid=100,mode=0o755,kind=stat.S_IFDIR,effective_writable=False)
            for p in site.INSTALLER_DIRS]
    assert site.numeric_owner(rows)['uid'] == 521
    rows[1]['effective_writable'] = True
    with pytest.raises(InputError,match='EFFECTIVE_WRITE'):
        site.numeric_owner(rows)
    rows[1].update(effective_writable=False,gid=101)
    with pytest.raises(InputError,match='INSTALLER_SCOPE'):
        site.numeric_owner(rows)


def test_site_candidate_reader_preserves_file_and_rejects_changes(site,tmp_path,monkeypatch):
    from ai_chem_input.provenance import canonical
    data = canonical(dict(mode=site.MODE,identity=dict(stage_id='s01_e6',calculation_id='ac13_d_fm01'),
                          script=dict(sha256=site.SCRIPT),dispatch_allowed=False,scientific_gate='PENDING'))
    path = tmp_path/'candidate.json'
    path.write_bytes(data)
    monkeypatch.setattr(site,'CANDIDATE',sha256(data))
    assert site.candidate(path)['scientific_gate'] == 'PENDING'
    assert path.read_bytes() == data
    path.write_bytes(data+b'\n')
    with pytest.raises(InputError,match='OPEN_D_SITE_PIN'):
        site.candidate(path)
    assert path.read_bytes() == data+b'\n'


@pytest.mark.parametrize('mpi_only',[False,True])
def test_loader_replay_bound_to_private_capture(site,tmp_path,monkeypatch,mpi_only):
    from ai_chem_input.provenance import canonical
    work = tmp_path/'elf-capture-example'
    work.mkdir()
    scope, loader, cache = {'job':'42'}, '/lib64/ld-2.12.so', {'sha256':'c'*64}
    libs = site.library_environment(site.INTEL)
    monkeypatch.setattr(site,'node_prerequisites',lambda *a:(scope,loader,cache,libs))
    monkeypatch.setattr(site,'search_inventory',lambda _: {})
    monkeypatch.setattr(boundary,'protected_target',Path)
    library = '/lib64/libexample.so'
    def sample(role,installer=False):
        assert not mpi_only or role != site.VASP
        return dict(operand=role,canonical=role,sha256='a'*64,
                    elf=dict(needed=[] if role == library else ['libexample.so']))
    monkeypatch.setattr(site,'sample_elf',sample)
    monkeypatch.chdir(tmp_path)
    captures = dict(allocation=scope,cache_sha256=cache['sha256'],probes={},inventory_sha256=sha256(canonical({})))
    review = dict(scratch_cwd=str(tmp_path),closures={})
    if mpi_only:
        review['execution_scope'] = 'mpi-only'
    for role in (site.MPI,) if mpi_only else (site.MPI,site.VASP):
        review['closures'][role] = {'libexample.so':dict(path=library,sha256='a'*64)}
        rec = dict(argv=[loader,'--list',role],cwd=str(tmp_path),returncode=0,
                   env=dict(LC_ALL='C',LD_DEBUG='libs',LD_LIBRARY_PATH=libs['post_script']))
        for key,data in [('stdout',('libexample.so => '+library+' (0x01)\n'+loader+' (0x02)\n').encode()),
                         ('stderr',b'find library=libexample.so\ntrying file=/lib64/libexample.so\n')]:
            path = work/(Path(role).name+'.'+key)
            path.write_bytes(data)
            rec[key],rec[key+'_sha256'] = str(path),sha256(data)
        captures['probes'][role] = rec
        (work/(Path(role).name+'.result')).write_bytes(canonical(rec))
    (work/'captures.json').write_bytes(canonical(captures))
    plan = dict(diagnostic=dict(runtime=dict(loader={'path':loader})))
    result = site.node_evidence(plan,review,captures,'synthetic')
    if mpi_only:
        assert result['objects'].keys() == {site.MPI}
    assert result['mca_runtime'] == 'UNVERIFIED' and result['dispatch_allowed'] is False
    captures['probes'][site.MPI]['stdout'] = str(tmp_path/'different'/'mpirun.stdout')
    with pytest.raises(InputError,match='OPEN_D_CAPTURE_SCOPE'):
        site.node_evidence(plan,review,captures,'synthetic')


def test_every_rank_requires_the_pinned_witness_and_mpi(site,tmp_path,monkeypatch):
    scope = dict(job='42',token='a'*32)
    monkeypatch.setattr(site,'node_prerequisites',lambda *a:(scope,None,None,site.library_environment(site.INTEL)))
    binary = tmp_path/'bin'/'mpi-witness'
    monkeypatch.setattr(boundary,'verify_pin',lambda *a,**kw:binary)
    monkeypatch.chdir(tmp_path)
    case = 'rank-failure'
    (tmp_path/(case+'.bash')).write_text(site.diagnostic_bodies(binary)[case])
    (tmp_path/'rank-evidence').mkdir()
    (tmp_path/'rank-evidence'/(scope['token']+'-rank-failure-00')).write_bytes(b'rank')
    env = dict(JOB_ID='42',AI_CHEM_RUN_TOKEN=scope['token'],SGE_O_WORKDIR=str(tmp_path),NSLOTS='32',
               TMPDIR='/tmp/42.1.all.q',LD_LIBRARY_PATH=site.INTEL)
    ctx = dict(argv=['/bin/bash','./rank-failure.bash'],initial_environment=env,
               rank_sha256={str(i):sha256(b'rank') for i in range(32)})
    captures = dict(allocation=scope,cases={'rank-failure':ctx,'signal':{}})
    st = tmp_path.stat()
    review = dict(scratch_cwd=str(tmp_path),witness={},cwd_identity=[st.st_dev,st.st_ino])
    for missing in ('/lib64/libmpi.so.12',str(binary)):
        maps = {k:(8,1,45) for k in (str(binary),'/lib64/libmpi.so.12') if k != missing}
        monkeypatch.setattr(site,'rank_snapshot',lambda *a:dict(pid=1,start_ticks=20,maps=maps))
        with pytest.raises(InputError,match='OPEN_D_RANK_EXECUTABLE'):
            site.rank_evidence({},review,captures,scope['token'])


def test_bash_entry_rejects_writable_or_divergent_cwd(site,tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    st = tmp_path.stat()
    ident = [st.st_dev,st.st_ino]
    env = dict(SGE_O_WORKDIR=str(tmp_path),TMPDIR='/tmp/7.1.all.q',NSLOTS='32',LD_LIBRARY_PATH=site.INTEL)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED'):
        site.check_bash_entry(dict(env,SGE_CWD_PATH='/old/bundle'),str(tmp_path),'7',ident)
    tmp_path.chmod(0o770)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED'):
        site.check_bash_entry(env,str(tmp_path),'7',ident)


@pytest.mark.parametrize('library',[
    'libmpi.so.12.0.7','libmpi_mpifh.so.12.0.1','libmpi_usempi_ignore_tkr.so.6.2.0',
    'libmpi_usempif08.so.11.1.1','libopen-rte.so.12.0.4'])
def test_exact_mpi_dso_search_layout(site,library):
    path = site.MPI_LIB+'/'+library
    rpath = (15,'RPATH','['+site.MPI_LIB+']')
    runpath = (29,'RUNPATH','['+site.MPI_LIB+']')
    elf = site.dynamic_tags(table(rpath),path)
    assert elf['search'] == [dict(tag='RPATH',components=[site.MPI_LIB])]
    assert 'down the dependency chain' in elf['scope']
    for name,tags in ((path,()),(path,(runpath,)),(path,(rpath,runpath)),('/other/'+library,(rpath,))):
        with pytest.raises(InputError,match='OPEN_D_ELF_TAG_SET'):
            site.dynamic_tags(table(*tags),name)


def test_dual_tags_only_on_reviewed_private_witness(site,tmp_path,monkeypatch):
    monkeypatch.setenv('HOME',str(tmp_path))
    root = tmp_path/'AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-v1'
    path = str(root/'bin/mpi-witness')
    tags = [(29,'RUNPATH','['+site.MPI_LIB+']'),(15,'RPATH','['+site.MPI_LIB+']')]
    digest = 'f0151dc7cc921d6b0873aed1dcebdcb8fc66022a4b09591e4ec3652a5558a13f'
    elf = site.dynamic_tags(table(*tags),path,witness_digest=digest)
    assert [row['tag'] for row in elf['search']] == ['RUNPATH','RPATH']
    assert 'direct dependencies only' in elf['scope']
    for wrong,pin in (('/tmp/mpi-witness',digest),(path,'1'*64)):
        with pytest.raises(InputError,match='OPEN_D_WITNESS_SCOPE'):
            site.dynamic_tags(table(*tags),wrong,witness_digest=pin)
    for records,pin in ((tags,None),(tags[:1],digest),(tags[1:],digest),(tags+tags,digest)):
        with pytest.raises(InputError,match='OPEN_D_ELF_TAG_SET'):
            site.dynamic_tags(table(*records),path,witness_digest=pin)
    for bad in ('relative',site.MPI_LIB+':',':'+site.MPI_LIB,site.MPI_LIB+':/lib64'):
        with pytest.raises(InputError,match='OPEN_D_ELF_SEARCH_DIRECTORY'):
            site.dynamic_tags(table(tags[0],(15,'RPATH','['+bad+']')),path,witness_digest=digest)
    with pytest.raises(InputError,match='OPEN_D_DYNAMIC_TAG'):
        site.dynamic_tags(table(*tags,(0x6ffeeeee,'unknown','0')),path,witness_digest=digest)


@pytest.mark.parametrize('target,dependencies', [
    ('/lib64/libc-2.12.so', ['ld-linux-x86-64.so.2']),
    ('/bin/bash', ['libtinfo.so.5', 'libdl.so.2', 'libc.so.6']),
])
def test_centos6_prelink_preserves_needed_and_search_policy(site, target, dependencies):
    metadata = [(0x6ffffdf5, 'GNU_PRELINKED', '2026-12-14T00:00:00'),
                (0x6ffffdf8, 'CHECKSUM', '0x12345678')]
    if target == '/bin/bash':
        metadata += [(0x6ffffdf6, 'GNU_CONFLICTSZ', '48 (bytes)'),
                     (0x6ffffdf7, 'GNU_LIBLISTSZ', '60 (bytes)'),
                     (0x6ffffef8, 'GNU_CONFLICT', '0x400300'),
                     (0x6ffffef9, 'GNU_LIBLIST', '0x400380')]
    needed = [(1, 'NEEDED', f'Shared library: [{name}]') for name in dependencies]
    assert site.dynamic_tags(table(*needed, *metadata), target) == dict(
        needed=dependencies, search=[], scope='no object-local search tags')
    for tag, code in [
        ((0x6ffffdfa, 'UNKNOWN', '0x0'), 'OPEN_D_DYNAMIC_TAG'),
        ((0x6ffffefc, 'AUDIT', '[unreviewed.so]'), 'OPEN_D_ELF_AUDIT_FILTER'),
        ((15, 'RPATH', f'[{site.MPI_LIB}]'), 'OPEN_D_ELF_TAG_SET'),
    ]:
        with pytest.raises(InputError, match=code):
            site.dynamic_tags(table(*needed, *metadata, tag), target)


def test_prelink_tag_scope(site):
    checksum = (0x6ffffdf8, 'CHECKSUM', '0x12345678')
    conflict = (0x6ffffef8, 'GNU_CONFLICT', '0x400300')
    with pytest.raises(InputError, match='OPEN_D_DYNAMIC_TAG:0x6ffffdf8'):
        site.dynamic_tags(table(checksum), site.MPI_LIB+'/libexample.so')
    with pytest.raises(InputError, match='OPEN_D_DYNAMIC_TAG:0x6ffffef8'):
        site.dynamic_tags(table(conflict), '/lib64/libc-2.12.so')


def test_prelinked_bash_requires_loader_dependency_closure(site, monkeypatch):
    monkeypatch.setattr(boundary, 'protected_target', Path)
    loader = '/lib64/ld-2.12.so'
    bash = dict(elf=site.dynamic_tags(table(
        (1, 'NEEDED', 'Shared library: [libc.so.6]'),
        (0x6ffffef9, 'GNU_LIBLIST', '0x400380')), '/bin/bash'))
    libc = dict(operand='/lib64/libc.so.6', elf=site.dynamic_tags(table(
        (1, 'NEEDED', 'Shared library: [ld-linux-x86-64.so.2]'),
        (0x6ffffdf8, 'CHECKSUM', '0x12345678')), '/lib64/libc-2.12.so'))
    listing = b'libc.so.6 => /lib64/libc.so.6 (0x1)\n/lib64/ld-2.12.so (0x2)\n'
    assert site.check_closure(listing, {'libc.so.6': libc}, bash, loader) == {
        'libc.so.6': '/lib64/libc.so.6'}
    with pytest.raises(InputError, match='OPEN_D_SITE_NEEDED:libc.so.6'):
        site.check_closure(b'/lib64/ld-2.12.so (0x2)\n', {}, bash, loader)


def test_cwd_metadata_crosses_hosts_but_local_identity_must_stay_stable(site,tmp_path,monkeypatch):
    import json
    cwd = tmp_path/'job'
    cwd.mkdir(mode=0o700)
    monkeypatch.chdir(cwd)
    portable = site.cwd_metadata(str(cwd))
    assert set(portable) == {'path','uid','gid','mode'}
    entry = site.node_cwd(str(cwd),portable)
    # Renaming and replacing the path retains portable metadata, but the
    # process remains in the original directory until it explicitly moves.
    cwd.rename(tmp_path/'moved')
    cwd.mkdir(mode=0o700)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED') as failure:
        site.node_cwd(str(cwd),portable,entry)
    detail = json.loads(failure.value.field)
    assert detail['process_cwd'] == {'actual':str(tmp_path/'moved'),'expected':str(cwd)}
    assert detail['path_inode']['actual'] != detail['path_inode']['expected']
    monkeypatch.chdir(cwd)
    assert site.node_cwd(str(cwd),portable)['identity'] != entry['identity']
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED') as failure:
        site.node_cwd(str(cwd),portable,entry)
    detail = json.loads(failure.value.field)
    assert detail['local_inode']['expected'] == entry['identity'][1]
    assert 'local_device' not in detail


def test_cwd_rejects_symlink_and_reports_metadata_drift(site,tmp_path,monkeypatch):
    import json
    cwd = tmp_path/'job'
    cwd.mkdir(mode=0o700)
    monkeypatch.chdir(cwd)
    original = site.cwd_metadata(str(cwd))
    cwd.chmod(0o750)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED') as failure:
        site.node_cwd(str(cwd),original)
    assert json.loads(failure.value.field)['path_mode'] == {'expected':0o700,'actual':0o750}
    alias = tmp_path/'alias'
    alias.symlink_to(cwd,target_is_directory=True)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED') as failure:
        site.cwd_metadata(str(alias))
    assert 'canonical_path' in json.loads(failure.value.field)
