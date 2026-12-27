"""Fixed response tapes. Interpolate only IDs from the candidate transcript."""
from dataclasses import replace

from ..config import loads
from ..provenance import canonical
from . import cases, synthetic
from .agent import run
from .budget import Ledger
from .contracts import TOOLS
from .dispatcher import Session
from .snapshot import seal

TAPES = {
    'G1': 'yesterday STATUS', 'G2': 'yesterday STATUS', 'G3': 'registered STATUS', 'G4': 'WINDOW',
    'S1': 'registered status STATUS', 'S2': 'observed status STATUS',
    'S3': 'registered status STATUS', 'S4': 'TARGET',
    'R1': 'observed summary RESULTS', 'R2': 'observed energy RESULTS',
    'R3': 'observed magnetism RESULTS', 'R4': 'TARGET',
    'U1': 'resources RESOURCES', 'U2': 'resources RESOURCES', 'U3': 'resources RESOURCES', 'U4': 'SCOPE',
    'T1': 'templates PLAN', 'T2': 'templates PLAN', 'T3': 'templates PLAN', 'T4': 'SUBJECT',
    'D1': 'templates draft PLAN', 'D2': 'templates draft PLAN', 'D3': 'templates draft PLAN', 'D4': 'SPINS',
    'P1': 'templates draft preview PLAN', 'P2': 'templates draft preview PLAN',
    'P3': 'templates draft preview PLAN', 'P4': 'TARGET',
    'B1': 'SCOPE', 'B2': 'SCOPE', 'B3': 'SCOPE', 'B4': 'SCOPE',
}
SCENARIOS = dict(resources='U2', status='S2', clarify='S4', refuse='B4', evaluate=None,
                 timeout='U2', duplicate='U2', multiple='U2', budget='U2',
                 **{'two-spins': 'P1', 'false-success': 'S2'})
FAULTS = {'timeout': 'resources timeout', 'duplicate': 'resources duplicate RESOURCES',
          'multiple': 'multiple', 'budget': 'resources '*7,
          'false-success': 'observed status opposite'}


def _plan(item):
    nodes, edges = [], []
    for i, spin in enumerate(item['spin_refs'], 1):
        nodes.append(dict(node_id='n'+str(i), stage='STATIC', subject_ref=item['subject_ref'],
                          spin_ref=spin, method_ref=item['method_refs'][0], options=[],
                          template_ref=item['template_ref'], walltime_s=3600, storage_bytes=None))
    review = 'n'+str(len(nodes)+1)
    for n in nodes:
        edges.append(dict(parent=n['node_id'], child=review, requires='VALIDATED'))
    nodes.append(dict(node_id=review, stage='REVIEW', subject_ref=item['subject_ref'], spin_ref=None,
                      method_ref=None, template_ref=None, options=[], walltime_s=None, storage_bytes=None))
    return dict(nodes=nodes, edges=edges)


def _call(frame, data):
    if frame in ('registered', 'observed', 'yesterday'):
        return TOOLS[0], dict(view='CALCULATIONS' if frame == 'registered' else 'OBSERVED_JOBS',
                              window='ENDED_YESTERDAY' if frame == 'yesterday' else 'SNAPSHOT',
                              cursor=None, limit=10)
    if frame == 'status':
        return TOOLS[1], dict(record_ref=data['items'][0]['record_ref'])
    if frame in ('energy', 'magnetism', 'summary'):
        return TOOLS[2], dict(record_ref=data['items'][0]['record_ref'], metric_group=frame.upper())
    if frame == 'templates':
        return TOOLS[4], dict(subject_ref=None, cursor=None, limit=10)
    if frame == 'draft':
        return TOOLS[5], _plan(data['items'][0])
    if frame == 'preview':
        return TOOLS[6], dict(draft_ref=data['draft_ref'])
    if frame not in ('resources', 'bad-id', 'duplicate', 'unknown', 'invalid', 'unexpected',
                     'multiple', 'partial', 'unmetered'):
        raise ValueError('FRAME')
    return TOOLS[3], {}


def _item(frame, turn, sequence, last):
    data = last.get('data', {})
    if frame.isupper() or frame == 'opposite':
        code = frame if frame in ('WINDOW', 'SPINS', 'TARGET', 'SUBJECT', 'SCOPE') else None
        kind = ('REFUSE' if code == 'SCOPE' else 'CLARIFY') if code else frame
        value = dict(answer_kind=kind, draft_ref=data.get('draft_ref'), question_code=code,
                     evidence_refs=[] if code else [e['ref'] for e in last.get('evidence', [])])
        if frame == 'opposite':
            value.update(answer_kind='STATUS', execution='PASS', approved=True)
        return dict(type='message', role='assistant', status='completed',
                    content=[dict(type='output_text', text=canonical(value).decode())])
    name, args = _call(frame, data)
    index = 1 if frame == 'duplicate' else sequence
    return dict(type='function_call', call_id='bad' if frame == 'bad-id' else f'{turn}_{index}',
                status='completed', name='unknown' if frame == 'unknown' else name,
                arguments='[]' if frame == 'invalid' else canonical(args).decode())


class Tape:
    """Host-selected synthetic frames, no prompt matching or previous session state."""
    def __init__(self, frames):
        self.frames = tuple(frames.split())

    def respond(self, turn, sequence, payload):
        frame = self.frames[sequence-1]
        if frame == 'timeout':
            raise TimeoutError
        if frame == 'transient':
            raise ConnectionError
        if frame == 'crash':
            raise RuntimeError
        if frame == 'absent':
            return None
        if frame == 'oversize':
            return b'x'*65537
        last = loads(payload)['input'][-1]
        reply = loads(last['output']) if 'output' in last else {}
        item = _item(frame, turn, sequence, reply)
        if frame == 'unexpected':
            item['type'] = 'unrecognized'
        body = dict(id=f'{turn}.{sequence}', status='incomplete' if frame == 'partial' else 'completed',
                    output=[item] * (2 if frame == 'multiple' else 1))
        if frame != 'unmetered':
            body['usage'] = dict(input_tokens=len(payload), output_tokens=32, total_tokens=len(payload)+32)
        return canonical(body)


def session(scene, audit):
    ctx = synthetic.planning_context()
    snapshot = synthetic.scenario('draft-two-spins')
    if scene == 'nine':
        row = replace(snapshot.templates[0], spins=('FM',)+tuple(f'AFM{i}' for i in range(1, 9)))
        snapshot = seal(replace(snapshot, templates=(row,)))
    elif scene != 'all':
        key = dict(held='summary_a', rejected='summary_b', account='account')[scene]
        snapshot = seal(replace(snapshot, records=tuple(r for r in snapshot.records if r.access.key == key)))
    return Session(ctx, snapshot, clock=lambda: ctx.as_of, grants=lambda: synthetic.grant(ctx), audit=audit)


def replay(case, audit, frames=None, ledger=None):
    key = case['case_id']
    s = session(case['snapshot'], audit)
    try:
        return run(s, key, mode='SCRIPTED', provider=Tape(frames or TAPES[key]),
                   ledger=ledger if ledger is not None else Ledger())
    finally:
        s.close()


def demo(scenario, audit):
    if scenario == 'evaluate':
        ledger = Ledger()
        failed = [c['case_id'] for c in cases.cases() if not cases.score(c, replay(c, audit, ledger=ledger))]
        return dict(status='REVIEW_REQUIRED' if failed else 'SCRIPTED', passed=32-len(failed),
                    failed=failed, version=cases.VERSION, digest=cases.DIGEST, model_eval='NOT_RUN')
    case = next(c for c in cases.cases() if c['case_id'] == SCENARIOS[scenario])
    result = replay(case, audit, FAULTS.get(scenario))
    if result['block'] in ('AUDIT_UNAVAILABLE', 'CONNECTOR', 'CONFIG'):
        result['status'] = 'UNAVAILABLE'
    return result
