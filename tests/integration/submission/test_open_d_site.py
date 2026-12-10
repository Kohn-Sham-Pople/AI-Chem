import os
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
        return dict(path=path,uid=uid,gid=gid,kind=stat.S_IFDIR,mode=0o755)
    rows = [directory('/opt/vasp',0,0),*(directory(p,521,100) for p in site.INSTALLER_DIRS)]
    rows.append(dict(path=site.VASP,uid=0,gid=0,kind=stat.S_IFREG,mode=0o755))
    with pytest.raises(InputError,match='AUTHORITY_PENDING'):
        site.ownership(rows,site.VASP,100,False)
    site.ownership(rows,site.VASP,100,True)
    with pytest.raises(InputError,match='SITE_OWNER'):
        site.ownership(rows,site.MPI,100,True)
    rows[1]['mode'] = 0o775
    with pytest.raises(InputError,match='INSTALLER_SCOPE'):
        site.ownership(rows,site.VASP,100,True)
    rows[1]['mode'] = 0o755
    rows[-1]['uid'] = 521
    with pytest.raises(InputError,match='SITE_OWNER'):
        site.ownership(rows,site.VASP,100,False)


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
             'library_path=expected','stat 345 (mpi-witness) S 123 321 '+'0 '*16+'789',*status,*fds,
             'map 7f00-8000 r-xp 00000000 08:01 35 /lib64/libmpi.so',
             'finalized received=0 planned_exit=73']
    def parse(values):
        return site.rank_snapshot('\n'.join(values).encode(),'rank-failure',0,scope,'expected')
    assert parse(lines) == dict(pid=345,start_ticks=789,maps={'/lib64/libmpi.so':(8,1,35)})
    for index,change,issue in [(0,lines[0].replace('40001','40002'),'IDENTITY'),(-1,'finalized received=0 planned_exit=0','INCOMPLETE'),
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
    candidate = tmp_path/'review'/'candidate.json'
    first = site.prepare_rehearsal(candidate)
    again = site.prepare_rehearsal(candidate)
    assert observed == list(site.JOBS)*2 and first['token'] == again['token']
    assert first['draft_sha256'] == again['draft_sha256'] and first['dispatch_allowed'] is False
    fence = field.fence_path(profile,'open-d-mpi-v1')
    fence.write_bytes(b'permanent')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        site.prepare_rehearsal(candidate)
    assert fence.read_bytes() == b'permanent' and all(f.read_bytes() == old for f,old in historical.items())


def test_installer_requires_independently_retained_evidence(site,tmp_path,monkeypatch):
    # Synthetic site record. The approval is never persisted or used by the Controller.
    record = tmp_path/'site-record'
    record.write_bytes(b'synthetic evidence for this unit test')
    file_access = []
    def trusted(name, owners):
        file_access.append((name,owners))
        return Path(name)
    monkeypatch.setattr(boundary,'trusted_path',trusted)
    review = dict(scope='node134_open_d_loader_observation_v1',candidate_sha256=site.CANDIDATE,
                  uid=521,principal='fixture',group='users',gid=100,operator_uid=1078,authorized_installer=True,
                  directories=list(site.INSTALLER_DIRS),vasp_sha256=site.SITE_HASH[site.VASP],
                  replacement_risk_accepted=True,reviewer='test',authority_reference='fixture')
    def verify(r):
        site.verify_authority(r,site.CANDIDATE,'fixture',100)
    with pytest.raises(InputError,match='OPEN_D_INSTALLER_EVIDENCE'):
        verify(review)
    review['installer_evidence'] = dict(path=str(record),sha256=sha256(record.read_bytes()))
    for change in (dict(authorized_installer=False),dict(principal='unrelated'),
                   dict(replacement_risk_accepted=False),dict(directories=['/opt'])):
        with pytest.raises(InputError,match='AUTHORITY_PENDING'):
            verify(dict(review,**change))
    assert not file_access
    verify(review)
    assert file_access == [(str(record),(0,1078))]
    record.write_bytes(b'changed')
    with pytest.raises(InputError,match='OPEN_D_SITE_PIN'):
        verify(review)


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


def test_loader_replay_bound_to_private_capture(site,tmp_path,monkeypatch):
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
        return dict(operand=role,canonical=role,sha256='a'*64,
                    elf=dict(needed=[] if role == library else ['libexample.so']))
    monkeypatch.setattr(site,'sample_elf',sample)
    monkeypatch.chdir(tmp_path)
    captures = dict(allocation=scope,cache_sha256=cache['sha256'],probes={},inventory_sha256=sha256(canonical({})))
    review = dict(scratch_cwd=str(tmp_path),closures={})
    for role in (site.MPI,site.VASP):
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
