"""Collect real persisted before/fault/after evidence even across os._exit()."""
from contextlib import closing
import json
import os
import sqlite3

import pytest

from ai_chem_input.queue.simulation.controller import Controller


@pytest.fixture
def trace(tmp_path, request):
    path = tmp_path/'recovery.jsonl'
    def record(root, point, result=None):
        c = Controller(root)
        lab = c.lab
        m = c.server.metrics()
        calls = c.server.records()
        rows = lab.all_intents()
        reservations = lab.reservations()
        with closing(lab.connect()) as db:
            events = [list(r) for r in db.execute('SELECT new_state,reason FROM submission_events ORDER BY event_id')]
            samples = db.execute('SELECT count(*) FROM samples').fetchone()[0]
        receipts = [p.parent.name for p in (lab.state/'submissions').glob('*/dispatch_result.json')]
        evidence = dict(case=request.node.nodeid, point=point, sha=os.environ.get('M3_TEST_SHA'),
                        sqlite=sqlite3.sqlite_version, server_jobs=[r['job_id'] for r in calls],
                        bindings=[r['job_id'] for r in rows], states=[r['state'] for r in rows],
                        fences=sorted(p.stem for p in lab.ledger.glob('*.json')), receipts=sorted(receipts),
                        events=events, reservations=reservations, samples=samples, result=result, **m)
        with path.open('a') as stream:
            stream.write(json.dumps(evidence, sort_keys=True)+'\n')
        assert m['duplicate_submit_calls'] == m['duplicate_accepted_jobs'] == m['duplicate_active_calculations'] == 0
        assert sum(r['active'] for r in reservations) <= 1
        assert len({r['intent_id'] for r in reservations}) == len(rows) == len(reservations)
        if result is not None:
            assert result['live_dispatch_allowed'] is False
            assert result['scientific_gate'] == 'PENDING'
        return evidence
    return record
