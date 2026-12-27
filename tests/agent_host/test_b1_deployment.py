"""Portable checks. These are not a Windows execution receipt."""
from argparse import Namespace
import csv
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path

import pytest

from ai_chem_agent import Stop
from ai_chem_agent.readiness import GATES, gates, local_checks, STATES
from ai_chem_agent.security import create_private
from ai_chem_agent.campaign import SET
from ai_chem_input.early_integration import contracts

ROOT=Path(__file__).resolve().parents[2]
SCRIPTS=ROOT/'scripts'/'windows'


def script(name):
    spec=spec_from_file_location('check_'+name,SCRIPTS/(name+'.py'))
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scripts_offline_defaults_and_isolation():
    ps=(SCRIPTS/'Invoke-AIChem.ps1').read_text('ascii')
    assert "'Test','Initialize','Validate','Readiness'" in ps
    assert "if ($PythonExecutable)" in ps and "@('python','py')" in ps
    assert "Get-Acl -LiteralPath" in ps and '$PSScriptRoot' in ps and '$LASTEXITCODE' in ps
    assert 'if ($DownloadTzdata)' in ps
    for word in ['Invoke-Expression','Set-ExecutionPolicy','SetEnvironmentVariable',
                 'Remove-Item','-Verb RunAs','pip install','Invoke-WebRequest']:
        assert word.casefold() not in ps.casefold()
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    module=script('prepare')
    assert module.DIGEST in (SCRIPTS/'requirements-offline.txt').read_text()


def test_bad_wheel_and_implicit_download_denied(tmp_path):
    module=script('prepare')
    local=tmp_path/'Agent 자리'
    create_private(local)
    with pytest.raises(Stop,match='TZDATA_REQUIRED'):
        module.provision(local,None,False)
    invalid=tmp_path/'wheel'
    invalid.write_bytes(b'bad')
    with pytest.raises(Stop,match='TZDATA_HASH'):
        module.provision(local,invalid,False)
    assert not list(local.iterdir())


def test_private_runtime_is_never_adopted_or_in_source(tmp_path):
    driver=script('agent')
    with pytest.raises(Stop,match='RUNTIME_LOCATION'):
        driver.confined(ROOT/'offline')
    other=tmp_path/'other'
    create_private(other)
    (other/'existing').write_bytes(b'opaque')
    with pytest.raises(FileNotFoundError):
        driver.runtime(other,True)
    assert list(other.iterdir())==[other/'existing']


def test_readiness_cannot_grant_live_or_native():
    states=gates()
    local_checks(states)
    assert set(states)==set(GATES) and set(states.values())<=set(STATES)
    for name in ('LIVE_API_APPROVAL','SECRET_INJECTION'):
        assert states[name]=='BLOCKED'
    for name in ('REAL_SERVER_COMPATIBILITY','API_ACCOUNT_ACCESS','LOCAL_REGRESSION',
                 'WINDOWS_BOOTSTRAP','WINDOWS_NATIVE_ACL','WINDOWS_OFFLINE_CAMPAIGN'):
        assert states[name]=='NOT_RUN'
    assert states['TOKEN_BOUND_POLICY']=='PASS'


def test_portable_validation_resume_and_reports(tmp_path,monkeypatch):
    driver=script('agent')
    monkeypatch.setattr(driver,'source',lambda expected:('synthetic_commit','test'))
    monkeypatch.setattr(driver,'WIN',False)
    root=tmp_path/'한글 공백 private'
    monkeypatch.chdir(tmp_path)
    def act(action):
        args=Namespace(action=action,runtime=str(root),download=False,wheel=None,expected=None)
        out={}
        driver.main(args,out)
        assert out['gates']['WINDOWS_OFFLINE_CAMPAIGN']=='NOT_RUN'
        return out
    assert not act('Test')['runtime_exists'] and not root.exists()
    assert act('Initialize')['ledger']['unclaimed']==384
    assert act('Initialize')['ledger']['recorded']==0
    out=act('Validate')
    assert out['offline_validation']=='PASS' and out['campaign']['virtual_requests']==816
    reports=root/'reports'
    prior={f.name:(f.stat().st_mtime_ns,f.read_bytes()) for f in reports.iterdir()}
    for action in ('Validate','Readiness'):
        assert act(action)['ledger']['recorded']==384
    assert prior=={f.name:(f.stat().st_mtime_ns,f.read_bytes()) for f in reports.iterdir()}
    for name in ('environment_report.json','readiness_report.json','offline_campaign_summary.json'):
        data=json.loads(prior[name][1])
        assert data['contract']==contracts.PIN and data['evaluation_set']==SET
        assert data['campaign']['sessions']==384 and data['live_api_approval'] is False
        assert data['actual_api_requests']==data['actual_cost_usd']==0
    rows=json.loads(prior['fixture-report.json'][1])['fixtures']
    assert len(rows)==len({r['attempt_id'] for r in rows})==384
    assert len(list(csv.DictReader(prior['offline_campaign_results.csv'][1].decode('utf-8-sig').splitlines())))==384
    assert all(str(root).encode() not in raw and b'SYNTHETIC_' not in raw for _,raw in prior.values())
    (reports/'readiness_report.json').write_text('{}')
    with pytest.raises(Stop,match='REPORT_CHANGED'):
        act('Readiness')
    assert (reports/'readiness_report.json').read_text()=='{}'


def test_offline_observer_rejects_writes_before_creation(tmp_path):
    from ai_chem_agent.readiness import observe_offline
    target = tmp_path/'unexpected'
    with pytest.raises(Stop,match='SIDE_EFFECT'):
        with observe_offline(tmp_path):
            target.write_bytes(b'test')
    assert not target.exists()


def test_db_guard_for_both_python_audit_types(tmp_path):
    import sys
    from ai_chem_agent.readiness import observe_offline
    from ai_chem_agent.ledger import NAME
    expected=(tmp_path/NAME).as_uri()+'?mode=rw'
    with observe_offline(tmp_path):
        for value in (expected,expected.encode('ascii')):
            sys.audit('sqlite3.connect', value)
    for value in (expected+'c',expected.encode('ascii')+b'c'):
        with pytest.raises(Stop,match='SIDE_EFFECT'):
            with observe_offline(tmp_path):
                sys.audit('sqlite3.connect',value)
