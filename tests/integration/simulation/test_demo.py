from pathlib import Path
import json
import os
import sys
import tempfile
from urllib.parse import urlsplit, unquote

import pytest

from ai_chem_input.queue.__main__ import main
from ai_chem_input.submission import runner, service, worker

FIXTURE = Path('tests/fixtures/queue/m3-e.json')


def test_demo_twice_with_process_database_and_file_audit(capsys, monkeypatch):
    forbidden, databases = [], set()
    base = Path(tempfile.gettempdir()).resolve()
    active = False

    def violation(*args, **kwargs):
        forbidden.append(str(args[:1]))
        raise AssertionError('operational call')

    def audit(event, args):
        if not active:
            return
        if event.startswith(('socket.', 'os.fork', 'os.system', 'subprocess.', 'os.exec', 'os.posix_spawn')):
            violation(event)
        if event == 'sqlite3.connect':
            path = Path(unquote(urlsplit(os.fsdecode(args[0])).path))
            if (path.parent.parent != base or not path.parent.name.startswith('ai-chem-m3e-')
                    or path.name not in ('controller.sqlite3', 'server.sqlite3')):
                violation(event)
            databases.add(path)
        if event == 'open':
            file, _, flags = args
            if isinstance(file, int):
                return
            if flags & (os.O_RDWR | os.O_WRONLY | os.O_CREAT | os.O_TRUNC):
                if base not in Path(file).resolve().parents:
                    violation(event)
        if event in ('os.mkdir','os.rename','os.rmdir','os.remove','os.link','os.symlink','os.chmod','os.truncate'):
            for path in args[:2] if event in ('os.rename','os.link','os.symlink') else args[:1]:
                if os.path.isabs(path) and base not in Path(path).parents:
                    violation(event)

    for obj, name in [(service,'submit'), (worker,'once'), (runner.BoundedRunner,'query'),
                      (runner.BoundedRunner,'dispatch'), (runner.BoundedRunner,'_run')]:
        monkeypatch.setattr(obj, name, violation)
    sys.addaudithook(audit)
    original = FIXTURE.read_bytes()
    outputs = []
    for _ in range(2):
        active = True
        try:
            assert main(['simulate','--case',str(FIXTURE)]) == 0
        finally:
            active = False
        outputs.append(capsys.readouterr().out)
    assert not forbidden and len(databases) == 4 and not any(p.exists() for p in databases)
    assert FIXTURE.read_bytes() == original and outputs[0] == outputs[1]
    assert str(base) not in outputs[0] and 'AI_CHEM_RUN_TOKEN' not in outputs[0]
    result = json.loads(outputs[0])
    assert result['mock_submit_calls'] == result['mock_accepted_jobs'] == 1
    assert result['duplicate_submit_calls'] == result['duplicate_accepted_jobs'] == 0
    assert result['duplicate_active_calculations'] == 0 and not result['live_dispatch_allowed']
    cycles = result['cycles']
    assert [c['cycle_id'] for c in cycles] == ['c1','c2','c3','c4','c5','c6']
    assert [c['selected_request_id'] for c in cycles] == [None,'req_parent',None,None,None,'req_independent']
    assert [c['new_calls'] for c in cycles] == [0,1,0,0,0,0]
    assert [c['S_seen'] for c in cycles] == [320,288,320,320,288,288]
    assert [c['S_unseen'] for c in cycles] == [0,0,0,0,32,0]
    assert [c['active_controller_jobs'] for c in cycles] == [0,1,1,1,1,0]
    assert [c['scheduler_job_id'] for c in cycles] == [None,None]+['90001']*4
    assert len({c['intent_id'] for c in cycles[1:]}) == 1
    assert cycles[1]['submission_state'] == 'SUBMISSION_UNCERTAIN'
    assert cycles[2]['recovered_bindings'] == 1 and 'RECOVER_BINDING' in cycles[2]['recovery_action']
    assert 'PILOT_LIMIT' in cycles[3]['blocked']['independent']
    assert 'NO_ACCOUNTING_YET' in cycles[4]['recovery_action']
    assert cycles[-1]['blocked']['child'] == ['PARENT_UNVERIFIED']
    assert cycles[-1]['reservations'][0]['budget_reserved'] and 'TERMINAL' in cycles[-1]['recovery_action']
    for i, c in enumerate(cycles):
        assert not c['live_dispatch_allowed'] and c['scientific_gate'] == 'PENDING'
        assert c['dispatch_fence'] == bool(i) and c['S_requested'] == 32
        assert c['S_seen'] + c['S_unseen'] + c['new_calls'] * c['S_requested'] <= 320
        assert c['mock_submit_calls'] == c['mock_accepted_jobs'] == int(bool(i))
        assert c['duplicate_submit_calls'] == c['duplicate_accepted_jobs'] == 0


@pytest.mark.parametrize('bad', ['db','backend','ar','live','scope','replay','hook','production'])
def test_cli_cannot_select_operational_paths_or_engine(tmp_path, capsys, bad):
    data = json.loads(FIXTURE.read_bytes())
    if bad == 'ar':
        data['case']['profile']['advance_reservation_policy'] = 'enabled'
    elif bad == 'live':
        data['case']['profile']['live_enabled'] = True
    elif bad == 'replay':
        data['cycles'][1]['cycle_id'] = 'c1'
    elif bad == 'scope':
        data['case']['batches'][0]['nodes'][0]['bundle']['path'] = '/outside'
    elif bad == 'hook':
        data['cycles'][0]['hook'] = 'E04'
    elif bad == 'production':
        data['source'] = 'sge'
    else:
        data[bad] = str(tmp_path/'should_not_exist')
    path = tmp_path/'case.json'
    path.write_text(json.dumps(data))
    assert main(['simulate','--case',str(path)]) == 2
    assert not json.loads(capsys.readouterr().out)['live_dispatch_allowed']
    assert list(tmp_path.iterdir()) == [path]
