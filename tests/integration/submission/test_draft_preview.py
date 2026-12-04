"""Run the preview CLI on temporary, sealed synthetic bundles."""
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import cli, preview as preview_module
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.preflight import load_config
from submission_support import make_case
from support import tree


def draft_case(root, *, keep_evidence=False, **options):
    request, config_path, config, bundle = make_case(root, live=False, **options)
    profile = config['profile']
    profile['approval'] = dict(reviewer=None, approved_at=None, note=None)
    if not keep_evidence:
        for key in ('scheduler_rqs_evidence', 'dialect_evidence', 'effective_execution_evidence', 'live_authorization'):
            profile[key] = None
    config_path.write_bytes(canonical(config))
    request_path = root/'submit-request.json'
    request_path.write_bytes(canonical(request))
    return request_path, config_path, bundle


def invoke(config, request, capsys):
    code = cli.main(['preview', '--config', str(config), '--request', str(request)])
    report = json.loads(capsys.readouterr().out)
    checked(report, 'preview_result')
    assert report['approval_status'] == 'PENDING' and report['dispatch_allowed'] is False
    return code, report


def test_preview_is_read_only_even_with_pending_evidence(tmp_path, monkeypatch, capsys):
    request, config, _ = draft_case(tmp_path)
    before = tree(tmp_path)
    directories = {p for p in tmp_path.rglob('*') if p.is_dir()}

    def forbidden(*args, **kwargs):
        pytest.fail('preview attempted a state or process operation')

    original_profile = json.loads(config.read_bytes())['profile']
    analyze = preview_module.execution_report

    def check_original_profile(bundle, profile):
        assert profile == original_profile
        return analyze(bundle, profile)

    monkeypatch.setattr(preview_module, 'execution_report', check_original_profile)
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(sqlite3, 'connect', forbidden)
    monkeypatch.setattr(cli.SubmissionStore, '__init__', forbidden)
    monkeypatch.setattr(os, 'system', forbidden)
    monkeypatch.setattr(cli, 'submit', forbidden)
    code, report = invoke(config, request, capsys)

    assert code == 0 and report['state'] == 'DRAFT_PREVIEW_VALID'
    assert all(report[s] == 'PASS' for s in ('draft_schema','request_schema','profile_reference','bundle_verification'))
    assert report['execution_analysis'] == 'COMPLETE'
    assert 'export_all_removed' in report['execution_changes']
    assert report['execution_blockers'] == ['EFFECTIVE_EXECUTION_UNVERIFIED']
    assert not report['issues']
    assert tree(tmp_path) == before
    assert {p for p in tmp_path.rglob('*') if p.is_dir()} == directories
    assert json.loads(config.read_bytes())['profile']['approval'] == dict(reviewer=None, approved_at=None, note=None)
    for contract in ('config','rqs','dialect','effective_execution','live_authorization','request','result'):
        with pytest.raises(InputError):
            checked(report, contract)


@pytest.mark.parametrize('dry_run', [True, False])
def test_preview_inputs_still_fail_production_validation(tmp_path, capsys, dry_run):
    request, config, _ = draft_case(tmp_path)
    with pytest.raises(InputError, match='SCHEMA'):
        load_config(str(config))
    args = ['submit', '--config', str(config), '--request', str(request)]
    assert cli.main(args + (['--dry-run'] if dry_run else [])) == 2
    assert json.loads(capsys.readouterr().out)['state'] == 'INVALID_REQUEST'


@pytest.mark.parametrize('invalid', ['live', 'missing_live', 'partial_review', 'completed_review', 'other_field', 'bad_port'])
def test_preview_requires_explicit_offline_draft(tmp_path, capsys, invalid):
    request, config, _ = draft_case(tmp_path)
    value = json.loads(config.read_bytes())
    profile = value['profile']
    if invalid == 'live':
        profile['live_enabled'] = True
    elif invalid == 'missing_live':
        del profile['live_enabled']
    elif invalid == 'partial_review':
        profile['approval']['note'] = 'in progress'
    elif invalid == 'completed_review':
        profile['approval'] = dict(reviewer='synthetic', approved_at='test', note='synthetic')
    elif invalid == 'other_field':
        profile['slots'] = 33
    else:
        profile['sge_client_env']['SGE_QMASTER_PORT'] = '00000'
    config.write_bytes(canonical(value))
    code, report = invoke(config, request, capsys)
    assert code == 2 and report['state'] == 'DRAFT_PREVIEW_INVALID'
    assert report['draft_schema'] == 'FAIL' and report['request_schema'] == 'PASS'
    assert report['profile_reference'] == report['bundle_verification'] == report['execution_analysis'] == 'NOT_CHECKED'
    assert report['execution_changes'] is None and report['execution_blockers'] is None


@pytest.mark.parametrize('bad_request', ['schema', 'malformed_both', 'profile_id', 'revision'])
def test_preview_separates_schema_and_reference_failures(tmp_path, capsys, bad_request):
    request, config, _ = draft_case(tmp_path)
    value = json.loads(request.read_bytes())
    if bad_request == 'schema':
        del value['calculation_id']
    elif bad_request == 'malformed_both':
        config.write_bytes(b'{')
        request.write_bytes(b'[')
    elif bad_request == 'profile_id':
        value['submission_profile']['id'] = 'different'
    else:
        value['submission_profile']['revision'] += 1
    if bad_request != 'malformed_both':
        request.write_bytes(canonical(value))
    code, report = invoke(config, request, capsys)
    assert code == 2 and report['bundle_verification'] == 'NOT_CHECKED'
    if bad_request == 'malformed_both':
        assert report['draft_schema'] == report['request_schema'] == 'FAIL'
        assert len(report['issues']) == 2
    elif bad_request == 'schema':
        assert report['draft_schema'] == 'PASS' and report['request_schema'] == 'FAIL'
        assert report['profile_reference'] == 'NOT_CHECKED'
    else:
        assert report['profile_reference'] == 'FAIL'
        assert report['issues'][0]['code'] == 'PROFILE_REF'


@pytest.mark.parametrize('fault', ['unknown_ref', 'missing', 'changed_manifest', 'changed_payload', 'stage', 'used'])
def test_preview_bundle_failure_stops_execution_analysis(tmp_path, capsys, fault):
    request, config, bundle = draft_case(tmp_path)
    value = json.loads(request.read_bytes())
    if fault == 'unknown_ref':
        value['bundle_ref'] = 'other'
    elif fault == 'missing':
        (bundle/'READY.json').unlink()
    elif fault == 'changed_manifest':
        value['expected_manifest_sha256'] = '0'*64
    elif fault == 'changed_payload':
        (bundle/'run.sh').write_bytes(b'changed')
    elif fault == 'stage':
        value['stage_id'] = 'other'
    else:
        (bundle/'vasp.stdout').write_bytes(b'synthetic output')
    request.write_bytes(canonical(value))
    code, report = invoke(config, request, capsys)
    assert code == 3 and report['state'] == 'DRAFT_PREVIEW_INVALID'
    assert report['profile_reference'] == 'PASS' and report['bundle_verification'] == 'FAIL'
    assert report['execution_analysis'] == 'NOT_CHECKED' and report['execution_blockers'] is None


def test_preview_keeps_ar_and_pinned_path_blockers(tmp_path, capsys):
    request, config, _ = draft_case(tmp_path, keep_evidence=True, extra_directive=b'#$ -ar 42')
    profile = json.loads(config.read_bytes())['profile']
    pin = profile['effective_execution_evidence']
    proof = json.loads(Path(pin['path']).read_bytes())
    candidate = proof['source_records']['candidate_environment']
    capture = json.loads(Path(candidate['path']).read_bytes())
    capture['PATH_sha256'] = sha256(b'/tmp/102.1.all.q:/usr/bin:/bin')
    data = canonical(capture)
    Path(candidate['path']).write_bytes(data)
    candidate['sha256'] = sha256(data)
    data = canonical(proof)
    Path(pin['path']).write_bytes(data)
    pin['sha256'] = sha256(data)
    value = json.loads(config.read_bytes())
    value['profile'] = profile
    config.write_bytes(canonical(value))
    code, report = invoke(config, request, capsys)
    assert code == 0 and report['state'] == 'DRAFT_PREVIEW_VALID'
    assert {'AR_SUBMISSION_FORBIDDEN', 'EXECUTION_ENV_MISMATCH'} <= set(report['execution_blockers'])


def test_preview_module_entrypoint(tmp_path):
    import sys

    request, config, _ = draft_case(tmp_path)
    before = tree(tmp_path)
    pythonpath = [str(Path('src').resolve())]
    pythonpath.extend(path for path in os.environ.get('PYTHONPATH', '').split(os.pathsep) if path)
    completed = subprocess.run([sys.executable, '-B', '-m', 'ai_chem_input.submission', 'preview',
                                '--config', str(config), '--request', str(request)],
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join(pythonpath)),
                               capture_output=True, check=True)
    report = checked(json.loads(completed.stdout), 'preview_result')
    assert report['state'] == 'DRAFT_PREVIEW_VALID' and not completed.stderr
    assert tree(tmp_path) == before
