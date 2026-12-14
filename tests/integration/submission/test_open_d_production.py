"""Offline production boundary tests. All materials, archives and identities are synthetic."""
import os
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from submission_support import make_case
from test_field_diagnostic import summary


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import open_d_candidate, open_d_termination
    return open_d_candidate,open_d_termination


@pytest.mark.parametrize('prefix,tail,state',[
    ('','','FINAL_SIMPLE_COMMAND'),('exec ','','EXEC_REPLACES_BASH_ON_SUCCESS'),
    ('','\nexit 0','LAUNCHER_FAILURE_MASKED_BY_EXIT_ZERO'),('','\necho finished','TRAILING_COMMAND_SUPPLIES_FINAL_STATUS'),
    ('','\nexit "$?"','EXPLICIT_LAUNCHER_STATUS'),('',' | tee log','SHELL_CONTROL_FLOW_UNRESOLVED'),
    ('if ', '; then exit 0; fi','SHELL_CONTROL_FLOW_UNRESOLVED')])
def test_launcher_control_flow(modules,prefix,tail,state):
    m,_ = modules
    script = '#!/bin/bash\n'+prefix+'mpirun -np "$NSLOTS" -machinefile "${TMPDIR}/machines" '+m.VASP+tail+'\n'
    result = m.script_review(script.encode())
    assert result['static_status'] == state and result['runtime_invocation'] == 'UNOBSERVED'
    assert '\n'.join(result['source_lines']) == script


def test_pinned_candidate_uses_fresh_bundle(modules,tmp_path):
    m,_ = modules
    request,config,_,bundle = make_case(tmp_path,live=False)
    req = tmp_path/'request-for-pilot.json'
    req.write_bytes(canonical(request))
    plan = m.prepare(config,req)
    assert not plan['dispatch_allowed'] and plan['scientific_gate'] == 'PENDING'
    assert plan['vasp'] == loads((bundle/'provenance/resolved_config.json').read_bytes())['profile']['vasp']['path']
    assert plan['manifest_sha256'] == request['expected_manifest_sha256']
    assert plan['inputs']['run.sh']['sha256'] == plan['script']['sha256']
    assert plan['production_wall_seconds'] is None and plan['protocol_incar']['EDIFF'] == '1E-06'
    (bundle/'OUTCAR').write_text('old output')
    with pytest.raises(InputError,match='DIR_ALREADY_USED'):
        m.prepare(config,req)


@pytest.fixture
def receipt(modules,tmp_path):
    _,t = modules
    ctx = dict(job='123',token='9'*32,owner='user',supervisor_pid=1234,child_pid=1235,
               allocation_sha256=['1'*64,'2'*64,'3'*64],**{k:'a'*64 for k in t.PINS})
    measurement = canonical(dict(job_id='123',mode='single_user_handoff_v1',scientific_gate='PENDING',
            dispatch_allowed=False,check='MEASURED',host='node134',**{k:ctx[k] for k in
            ('token','policy_sha256','entry_sha256','manifest_sha256','allocation_sha256')}))
    ctx['measurement_sha256'] = sha256(measurement)
    (tmp_path/(ctx['token']+'.measurement')).write_bytes(measurement)
    path = tmp_path/(ctx['token']+'.exit.json')
    def write(kind,word,value,**patch):
        record = {k:v for k,v in ctx.items() if k != 'owner'}
        record.update(schema_version=1,mode=t.MODE,kind=kind,wait_status=word,value=value)
        record.update(patch)
        path.write_bytes(canonical(record))
        path.chmod(0o600)
    return ctx,path,write


@pytest.mark.parametrize('independent,account,expected',[
    (73,0,'ACCOUNTING_DISAGREEMENT'),(0,73,'ACCOUNTING_DISAGREEMENT'),(73,73,'MATCHING_UNSUCCESSFUL_TERMINATION'),
    (0,0,'MATCHING_SUCCESSFUL_TERMINATION')])
def test_three_layers(modules,tmp_path,receipt,independent,account,expected):
    _,t = modules
    ctx,_,write = receipt
    write('exited',independent << 8,independent)
    process = t.process_record(tmp_path,ctx)
    result = t.disposition(dict(terminal=True,failed=0,exit_status=account),process)
    assert process['status'] == 'EXITED' and expected in result['findings']
    assert ('PROCESS_NONZERO' in result['findings']) == bool(independent)
    assert result['acceptance'] == 'HELD' and result['scientific']['status'] == 'PENDING'
    failed = t.disposition(dict(terminal=False,failed=1,exit_status=account),process,['OUTCAR/EMPTY'])
    assert 'SCHEDULER_EXECUTION_FAILURE' in failed['findings'] and failed['scientific']['status'] == 'FAILED'


def test_receipt_loss_signal_and_disjoint_identity(modules,tmp_path,receipt):
    _,t = modules
    ctx,path,write = receipt
    assert t.process_record(tmp_path,ctx)['status'] == 'MISSING'
    write('signaled',15,15)
    assert t.process_record(tmp_path,ctx)['status'] == 'SIGNALED'
    write('supervisor_failure',-1,-1)
    assert t.process_record(tmp_path,ctx)['status'] == 'SUPERVISOR_FAILURE'
    for key,value in [('mode','node134_direct_wait_v3'),('token','8'*32),('child_pid',1256),
                      ('shell_sha256','0'*64),('script_sha256','0'*64),('allocation_sha256',[]),('wait_status',73)]:
        write('exited',0,0,**{key:value})
        assert t.process_record(tmp_path,ctx)['status'] == 'INVALID'
    path.rename(tmp_path/(ctx['token']+'.exit.partial'))
    assert t.process_record(tmp_path,ctx)['status'] == 'INTERRUPTED'


def test_scheduler_exit_retained_if_terminal_inventory_is_missing(modules,tmp_path,receipt):
    _,t = modules
    ctx,_,_ = receipt
    files = {'qacct.stdout':summary('123',ctx['owner'],ctx['token'],73),'qacct.stderr':b'',
             'qacct.json':canonical(dict(spawn_status='PROCESS_STARTED',returncode=0))}
    ctx['query_sha256'] = {}
    for name,raw in files.items():
        (tmp_path/name).write_bytes(raw)
        ctx['query_sha256'][name] = sha256(raw)
    result = t.scheduler_record(tmp_path,ctx)
    assert not result['terminal'] and result['exit_status'] == 73
    (tmp_path/'qacct.stdout').write_bytes(b'different')
    assert t.scheduler_record(tmp_path,ctx)['issue'] == 'OPEN_D_EVIDENCE_CHANGED'


def test_archive_change_stops_before_diagnostic_recognition(modules,tmp_path,monkeypatch):
    m,_ = modules
    config = tmp_path/'config'
    config.write_bytes(canonical({'profile':{}}))
    archive = tmp_path/'review'
    archive.write_bytes(canonical(dict(dimensions={'argv':[]},scheduler_records={})))
    monkeypatch.setattr(m.review,'replay',lambda *a: dict(dimensions={'argv':['different']},scheduler_records={}))
    with pytest.raises(InputError,match='OPEN_D_REVIEW_CHANGED'):
        m.diagnostic(tmp_path,config,archive)


def test_build_requires_exact_baseline_and_matching_limits(modules,monkeypatch,tmp_path):
    m,_ = modules
    script = '5'*64
    pin = {'path':os.path.realpath('/bin/bash'),'sha256':'1'*64}
    base = dict(shell=pin,uid=1000,cwd='/old',cwd_keys=['SGE_CWD_PATH'],
                fixed_environment_sha256=sha256(canonical({'SHELL':'/bin/csh','SGE_CWD_PATH':'/old'})),
                bootstrap_files_sha256=sha256(canonical([pin])),wrapper=pin)
    plan = dict(mode=m.MODE,dispatch_allowed=False,scientific_gate='PENDING',host='node134',cwd='/new',
                manifest_sha256='2'*64,script={'sha256':script},job_path=['/bin'],launcher=m.MPI,vasp=m.VASP,
                production_wall_seconds=7200,runtime_walltime='02:00:00',scheduler_walltime='02:00:00',
                diagnostic={'runtime':base})
    policy = dict(mode='single_user_handoff_v1',host='node134',cwd='/new',manifest_sha256='2'*64,
                  script_sha256=script,job_path=['/bin'],fixed_environment={'SHELL':'/bin/csh','SGE_CWD_PATH':'/new'},
                  preload=None,shell=pin,uid=1000,bootstrap_files=[pin],executables={
                    'mpirun':{'path':os.path.realpath(m.MPI),'sha256':'7'*64},'vasp_ncl':{'path':os.path.realpath(m.VASP),'sha256':'8'*64},'rsh':pin})
    monkeypatch.setattr(m,'header',lambda *args:'test base header')
    def header():
        return m.build_header(plan,'3'*64,policy,'4'*64)
    assert 'production_wall_seconds = 7200;' in header()
    policy['fixed_environment']['UNREVIEWED'] = '1'
    with pytest.raises(InputError,match='OPEN_D_ENVIRONMENT'):
        header()
    del policy['fixed_environment']['UNREVIEWED']
    plan['runtime_walltime'] = None
    with pytest.raises(InputError,match='OPEN_D_WALLTIME_UNREVIEWED'):
        header()
    policy['bootstrap_files'] = []
    with pytest.raises(InputError,match='OPEN_D_RELEASE_CHANGED'):
        header()


def test_output_review_is_bound_and_never_approves_science(modules,tmp_path):
    _,t = modules
    (tmp_path/'provenance').mkdir()
    (tmp_path/'provenance/manifest.json').write_bytes(b'synthetic')
    ctx = dict(cwd=str(tmp_path),manifest_sha256=sha256(b'synthetic'))
    (tmp_path/'OUTCAR').touch()
    files,issues = t.output_review(tmp_path,ctx)
    assert len(issues) == 3 and files['OUTCAR']['size_bytes'] == 0
    for name in ('OUTCAR','OSZICAR','vasprun.xml'):
        (tmp_path/name).write_bytes(b'non-empty but no scientific validation')
    (tmp_path/'vasprun.xml').write_bytes(b'<modeling><calculation/>')
    files,issues = t.output_review(tmp_path,ctx)
    assert issues == ['vasprun.xml/OPEN_D_XML_MALFORMED'] and files['vasprun.xml']['size_bytes'] > 0
    (tmp_path/'vasprun.xml').write_bytes(b'<modeling><calculation/></modeling>')
    files,issues = t.output_review(tmp_path,ctx)
    result = t.disposition(dict(terminal=True,failed=0,exit_status=0),dict(status='EXITED',value=0),issues)
    assert len(files) == 3 and result['scientific']['status'] == 'PENDING' and result['acceptance'] == 'HELD'


def test_unbound_output_context_retains_process_status(modules,tmp_path,receipt,monkeypatch,capsys):
    _,t = modules
    ctx,_,write = receipt
    write('exited',73 << 8,73)
    context = tmp_path/'context.json'
    raw = canonical(dict(ctx,mode=t.MODE,cwd=str(tmp_path),query_sha256={}))
    context.write_bytes(raw)
    scheduler = dict(terminal=True,failed=0,exit_status=0)
    monkeypatch.setattr(t,'scheduler_record',lambda audit,context:scheduler)
    monkeypatch.setattr(t.sys,'argv',['review','--context',str(context),'--sha256',sha256(raw),
        '--audit',str(tmp_path),'--logs',str(tmp_path),'--outputs',str(tmp_path)])
    t.main()
    result = loads(capsys.readouterr().out)
    assert result['process']['value'] == 73 and 'ACCOUNTING_DISAGREEMENT' in result['findings']
    assert result['scientific'] == dict(status='PENDING',issues=['FileNotFoundError'],sampled_outputs={})
