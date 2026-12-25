import os
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_input.queue import preview
from ai_chem_input.queue.__main__ import main
from ai_chem_input.submission import reconcile, service, worker
from queue_support import batch, edge, graph_scene, node, queue_case, scene, write_demo


@pytest.mark.parametrize('index,seen,unseen,active,total,reason', [
    (1, 320, 0, 0, 352, 'QUOTA_EXCEEDED'),
    (2, 288, 0, 0, 320, None),
    (3, 256, 32, 1, 320, 'PILOT_LIMIT'),
    (4, 288, 0, 1, 320, 'PILOT_LIMIT'),
    (5, 256, 0, 0, 288, None),
    (6, None, None, None, None, 'SNAPSHOT_INCOMPLETE'),
])
def test_six_scenes(tmp_path, capsys, index, seen, unseen, active, total, reason):
    write_demo(tmp_path)
    target = tmp_path/f'scene-{index}.json'
    assert main(['preview', '--case', str(target)]) == 0
    report = loads(capsys.readouterr().out)
    assert report == preview(scene(index))
    if total is not None:
        r = report['resource_breakdown']
        assert (r['S_seen'], r['S_unseen'], r['S_requested'], r['active_controller'], r['total']) == (
            seen, unseen, 32, active, total)
    else:
        assert report['resource_breakdown'] is None
    assert report['selected_request_id'] == ('req_independent' if reason is None else None)
    assert not report['live_dispatch_allowed']
    if reason:
        assert reason in report['blocked']['independent']
    if index == 5:
        parent = report['observations']['ledger']['intent_1001']
        assert parent['release_eligible'] and not parent['child_eligible']
        assert parent['axes']['scientific_gate']['state'] == 'PENDING'
        assert report['decisions']['child']['state'] == 'WAIT_PARENT'


@pytest.mark.parametrize('active', [True, False])
def test_integrated_graph(active):
    case, files = graph_scene(active)
    report = preview(case, files)
    assert not report['global_reasons']
    decisions = report['decisions']
    for key in ('multi', 'sibling', 'independent'):
        assert decisions[key]['dependency']['state'] == 'PASS'
    assert all(v['state'] == 'PASS' for v in decisions['multi']['dependency']['parents'].values())
    assert decisions['planned']['state'] == 'WAIT_INPUT'
    assert decisions['waiting']['state'] == 'WAIT_PARENT'
    for key in ('failed', 'broken', 'descendant'):
        assert decisions[key]['state'] == 'BLOCKED_PARENT'
    assert report['blocked']['broken'] == ['ARTIFACT_INTEGRITY']
    assert report['selected_request_id'] == (None if active else 'req_independent')
    assert decisions['multi']['state'] == ('RESOURCE_HOLD' if active else 'WAIT_ORDER')
    assert sum(d['state'] == 'SELECTED' for d in decisions.values()) == int(not active)


def test_graph_enumeration_stability_and_immutable_inputs():
    case, files = graph_scene(False)
    saved = deepcopy(case)
    result = preview(case, files)
    assert case == saved
    case['artifact_refs'].reverse()
    case['batches'][0]['nodes'].reverse()
    case['batches'][0]['edges'].reverse()
    case['ledger'] = dict(reversed(list(case['ledger'].items())))
    assert preview(case, dict(reversed(list(files.items())))) == result
    files.clear()
    changed = preview(case, files)
    assert changed['cycle_id'] != result['cycle_id']
    assert changed['decisions']['multi']['state'] == 'BLOCKED_PARENT'
    assert changed['selected_request_id'] == 'req_independent'


@pytest.mark.parametrize('job,execution,child', [
    ('39682', 'ACCOUNTING_DISAGREEMENT', 'BLOCKED_PARENT'),
    ('40052', 'REJECTED', 'BLOCKED_PARENT'),
    ('40058', 'REJECTED', 'BLOCKED_PARENT'),
    ('40093', 'PASS', 'WAIT_PARENT')
])
def test_historical_summaries_are_not_active_reservations(job, execution, child):
    parent, dependent = node('history', state='HISTORICAL_SUMMARY'), node('dependent')
    case = queue_case(batch(parent, dependent, node('sibling'), edges=[edge(parent, dependent)]))
    case['summaries']['history'] = loads(Path('tests/fixtures/monitoring', job+'.json').read_bytes())
    result = preview(case)
    report = result['observations']['summaries']['history']
    assert report['axes']['execution']['state'] == execution
    assert not report['child_eligible'] and not report['reference_eligible']
    assert result['resource_breakdown']['active_controller'] == 0
    assert result['decisions']['dependent']['state'] == child
    assert result['selected_request_id'] == 'req_sibling'


@pytest.mark.parametrize('issue', ['timeout', 'truncated', 'failed', 'hash', 'receipt'])
def test_invalid_m3a_query_or_receipt_blocks_shared_state(issue):
    case = scene(5)
    export = case['ledger']['intent_1001']
    q = export['observations'][0]['queries'][-1]
    if issue in ('timeout', 'truncated'):
        q[issue] = True
    elif issue == 'failed':
        q['returncode'] = 1
    elif issue == 'hash':
        q['stdout_sha256'] = '0'*64
    else:
        export['submission']['receipt'] = {}
    result = preview(case)
    assert result['selected_request_id'] is None and result['global_reasons']
    assert result['observations']['ledger']['intent_1001']['axes']['execution']['state'] == 'UNKNOWN'


def test_symlink_and_missing_file_block_only_consumers(tmp_path, capsys):
    write_demo(tmp_path)
    data = tmp_path/'synthetic-artifacts'/'CHGCAR_run_1001.fixture'
    link = tmp_path/'other'
    data.rename(link)
    for symlink in (False, True):
        if symlink:
            data.symlink_to(link)
        assert main(['preview', '--case', str(tmp_path/'graph-terminal.json')]) == 0
        report = loads(capsys.readouterr().out)
        assert report['blocked']['multi'] == ['ARTIFACT_MISSING_OR_EMPTY']
        assert report['selected_request_id'] == 'req_independent'


@pytest.mark.parametrize('raw', [b'{}', b'{"schema_version":1,"source":"archived_sge"}',
                                 b'{"a":1,"a":2}', b'{"source":"synthetic_queue","artifact_refs":["../x"]}'])
def test_cli_errors(tmp_path, capsys, raw):
    path = tmp_path/'case.json'
    path.write_bytes(raw)
    assert main(['preview', '--case', str(path)]) == 2
    assert loads(capsys.readouterr().out)['live_dispatch_allowed'] is False


def test_preview_has_no_io_side_effects(tmp_path, monkeypatch, capsys):
    write_demo(tmp_path)
    for name in ('dispatch-fence', 'approval', 'raw-data', 'state.sqlite3'):
        (tmp_path/name).write_bytes(b'unchanged')

    def snapshot():
        return {p: (p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns)
                for p in tmp_path.rglob('*') if p.is_file()}

    before, violations = snapshot(), []

    def forbidden(*args, **kwargs):
        violations.append('forbidden')
        raise AssertionError('queue crossed the preview boundary')

    for obj, name in [(worker, 'once'), (service, 'submit'), (worker, 'submit'), (service, 'reconcile'),
                      (reconcile, 'reconcile_submission'), (service, 'reconcile_submission')]:
        monkeypatch.setattr(obj, name, forbidden)
    active = False

    def guard(event, args):
        if not active:
            return
        if event == 'open':
            path, mode, flags = args
            if (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
                    or str(path).endswith(('.sqlite3', '.sqlite', '.db', 'POTCAR'))):
                forbidden()
        if event.startswith(('socket.', 'subprocess.', 'sqlite3.', 'os.system', 'os.exec',
                             'os.posix_spawn', 'os.spawn', 'os.fork', 'os.mkdir', 'os.rmdir', 'os.link',
                             'os.remove', 'os.rename', 'os.symlink', 'os.chmod', 'os.utime', 'os.truncate')):
            forbidden()

    sys.addaudithook(guard)
    for path in sorted(tmp_path.glob('*.json')):
        try:
            active = True
            rc = main(['preview', '--case', str(path)])
        finally:
            active = False
        assert rc == 0
        output = capsys.readouterr().out
        assert '/SYNTHETIC/' not in output and 'AI_CHEM_RUN_TOKEN' not in output
        assert not loads(output)['live_dispatch_allowed']
    assert not violations and before == snapshot()


def test_published_case_is_the_integrated_fixture():
    assert loads(Path('tests/fixtures/queue/scene-5.json').read_bytes()) == scene(5)


def test_delayed_accounting_arrives_on_the_same_bound_run():
    before, after = scene(3), scene(5)
    key = 'intent_1001'
    early = before['ledger'][key]
    late = after['ledger'][key]
    assert early['submission'] == late['submission']
    delay = early['observations'][0]
    delay['observed_at'] -= 2
    for q in delay['queries']:
        q['started_at'] -= 2
        q['finished_at'] -= 2
    late['observations'].extend([delay, deepcopy(delay)])
    first, last = preview(before), preview(after)
    assert first['resource_breakdown']['S_unseen'] == 32
    assert last['resource_breakdown']['S_unseen'] == 0
    assert [s['state'] for s in last['observations']['ledger'][key]['history']] == [
        'AWAITING_ACCOUNTING', 'TERMINAL']
    assert last['decisions']['child']['state'] == 'WAIT_PARENT'


def test_orphan_controller_name_cannot_be_treated_as_an_external_job():
    from queue_support import manual
    job = manual(123)
    job['name'] = 'ac_' + 'b'*32
    result = preview(queue_case(batch(node('new')), jobs=[job]))
    assert result['global_reasons'] == ['ORPHAN_CONTROLLER_TOKEN']
    assert result['selected_request_id'] is None
