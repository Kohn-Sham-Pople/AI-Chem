"""Finite synthetic event stream. No path, scheduler or credential options."""
import shutil

from ...config import identifier
from ...errors import require
from ...monitoring.identity import fingerprint
from ..models import exact, number
from .controller import Controller, create
from .server import RESPONSES, VISIBILITY


def simulate(spec):
    exact(spec, ('schema_version','source','case','cycles'))
    require(spec['source'] == 'synthetic_m3e' and number(spec['schema_version']) == 1, 'SIMULATION_SCHEMA')
    case = spec['case']
    exact(case, ('schema_version','source','as_of','policy_version','profile','batches','summaries',
                 'ledger','control','validations','settled','policy_evidence'))
    require(isinstance(spec['cycles'], list) and 1 <= len(spec['cycles']) <= 128, 'CYCLE_LIMIT')
    previous, seen = number(case['as_of'])-1, set()
    for tick in spec['cycles']:
        exact(tick, ('cycle_id','as_of','external','mode','handoff','visibility','fault'))
        require(identifier(tick['cycle_id']) not in seen and number(tick['as_of']) > previous
                and tick['mode'] in RESPONSES and tick['visibility'] in (None, *VISIBILITY)
                and type(tick['handoff']) is bool, 'CYCLE_INVALID')
        seen.add(tick['cycle_id'])
        previous = tick['as_of']
    root = create(case)
    results = []
    try:
        for tick in spec['cycles']:
            controller = Controller(root)
            server = controller.server
            server.configure(tick['external'], tick['fault'])
            if tick['visibility']:
                jobs = [r['job_id'] for r in server.records() if r['job_id']]
                require(jobs, 'MOCK_JOB')
                server.show(jobs[-1], tick['visibility'], tick['as_of'])
            before = server.metrics()['mock_submit_calls']
            result = controller.cycle(tick['cycle_id'], tick['as_of'], mode=tick['mode'], handoff=tick['handoff'])
            result.update(external=tick['external'], new_calls=server.metrics()['mock_submit_calls']-before)
            results.append(result)
            if 'HOLD_FOR_REVIEW' in result['recovery_action']:
                break
        return dict(source='synthetic_m3e', schema_version=1, input_digest=fingerprint(spec), cycles=results,
                    live_dispatch_allowed=False, scientific_gate='PENDING', **server.metrics())
    finally:
        shutil.rmtree(root)
