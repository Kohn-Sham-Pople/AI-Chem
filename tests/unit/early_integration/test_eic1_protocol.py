"""Closed input, transport, evidence and publication boundaries."""
from dataclasses import replace
from copy import deepcopy

import pytest

from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts, synthetic as syn, protocol
from ai_chem_input.early_integration.agent import run
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.budget import Ledger
from ai_chem_input.early_integration.scripted import Tape
from ai_chem_input.provenance import canonical
from eib_support import host


class Capture(Tape):
    def __init__(self, frames, change=lambda body: None, at=1):
        super().__init__(frames)
        self.change, self.at = change, at
        self.sent = []

    def respond(self, turn, sequence, payload):
        self.sent.append(loads(payload))
        body = loads(super().respond(turn, sequence, payload))
        if sequence == self.at:
            self.change(body)
        return canonical(body)


def play(tape, s=None):
    return run(s or host(), 'U2', mode='SCRIPTED', provider=tape, ledger=Ledger())


def test_closed_wire_and_correlated_history():
    log = Audit()
    p = Capture('templates draft preview PLAN')
    result = play(p, host(audit=log))
    assert result['answer_kind'] == 'PLAN'
    for i, sent in enumerate(p.sent):
        assert sent['parallel_tool_calls'] is sent['store'] is False
        assert tuple(t['name'] for t in sent['tools']) == contracts.TOOLS
        for tool in sent['tools']:
            assert tool['strict'] is True
            contracts.check_schema(tool['parameters'])
        fmt = sent['text']['format']
        assert fmt['strict'] and fmt['schema'] == protocol.FINAL
        contracts.check_schema(fmt['schema'])
        assert len(sent['input']) == i*2 + 1
        for call, output in zip(sent['input'][1::2], sent['input'][2::2]):
            assert call['type'] == 'function_call' and output['type'] == 'function_call_output'
            assert call['call_id'] == output['call_id']
            assert contracts.arguments(call['name'], call['arguments']) == loads(call['arguments'])
            reply = contracts.success(call['name'], loads(output['output']))
            assert not any(reply['guards'].values())
    assert len({e['session_ref'] for e in log.events}) == 1
    traces = [e for e in log.events if e['mode'] == 'SCRIPTED' and e['status'] != 'PREPARE']
    assert [e['sequence'] for e in traces] == [1, 2, 3, 4]
    assert sum(e['synthetic_cost'] for e in traces) == result['synthetic_cost']
    for e in traces:
        assert e['tokens'] == e['cost'] == 0 and not e['usage_unknown']
        assert e['result_digest'] and e['evidence_refs'] and e['contract_sha256'] == contracts.PIN
        assert e['price_version'] == 'fixture-1' and e['model_id'] == 'scripted'
    first = contracts.wire_tools(contracts.TOOLS)
    first[0]['parameters']['required'].clear()
    assert contracts.wire_tools(contracts.TOOLS) != first


@pytest.mark.parametrize('mode', [None, False, {}, 'LIVE', 'API_SYNTHETIC', 'LOCAL_OFF'])
def test_off_or_disabled(mode):
    p = Capture('resources')
    s = host()
    r = run(s, 'U1', mode=mode, provider=p, ledger=Ledger())
    assert not p.sent and not r['tools'] and r['mode'] == 'LOCAL_OFF'
    if mode == 'API_SYNTHETIC':
        assert r['block'] == 'API_DISABLED'
    assert run(s, 'U1', provider=p)['mode'] == 'LOCAL_OFF'
    assert run(s, 'U1', mode='SCRIPTED')['block'] == 'CONFIG'
    assert run(s, '/PRIVATE', mode='SCRIPTED', provider=p, ledger=Ledger())['requests'] == 0
    assert not p.sent and s._sequence == 0


def test_intersection_and_immutable_context():
    ctx = syn.planning_context()
    grant = replace(syn.grant(ctx), scopes=frozenset({contracts.TOOLS[3], 'list_calculations',
                                                     'propose_calculation'}))
    s = host(ctx=ctx, grants=lambda: grant)
    p = Capture('resources')
    assert play(p, s)['block'] == 'TOOL_NOT_ALLOWED'
    assert [t['name'] for t in p.sent[0]['tools']] == ['list_calculations']
    assert not s._sequence and play(p, s)['requests'] == 0


@pytest.mark.parametrize('frame,reason', [
    ('partial','PROTOCOL'), ('unknown','TOOL_NOT_ALLOWED'), ('bad-id','CALL_ID'),
    ('invalid','SCHEMA'), ('multiple','SINGLE_REQUIRED'), ('unexpected','PROTOCOL'),
    ('timeout','TIMEOUT'), ('crash','CONNECTOR'), ('transient','TRANSIENT'),
    ('absent','NO_RESPONSE'), ('oversize','RESPONSE_SIZE'), ('unmetered','USAGE_UNKNOWN'),
    ('opposite','ANSWER_SCHEMA'), ('PLAN','ANSWER_BINDING')])
def test_closed_without_retry(frame, reason):
    s = host()
    r = play(Tape(frame+' resources'), s)
    assert r['requests'] == 1 and not r['tools'] and not s._sequence
    assert r['block'] == reason and r['status'] == 'HOLD' and r['actual_cost'] == 0


@pytest.mark.parametrize('change', [
    lambda b: b.update(id='some_other_session.1'),
    lambda b: b.update(id=b['id'][:-1]+'2'),
    lambda b: b.update(mode='API_SYNTHETIC'),
    lambda b: b.update(output=[]),
    lambda b: b['output'].append({'type':'message'}),
    lambda b: b['output'].append({'type':'reasoning'}),
    lambda b: b['output'][0].update(status='in_progress'),
    lambda b: b['output'][0].update(arguments={}),
    lambda b: b['output'][0].update(arguments='{"a":0,"a":1}'),
    lambda b: b['output'][0].update(arguments='{"sql":true}'),
    lambda b: b['output'][0].update(arguments='[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]'),
    lambda b: b['output'][0].update(arguments='{"value":NaN}'),
    lambda b: b['output'][0].update(name=['get_available_resources']),
    lambda b: b['output'][0].update(call_id=0),
    lambda b: b['output'][0].update(skip_check=True),
    lambda b: b['usage'].update(input_tokens=True),
    lambda b: b['usage'].update(output_tokens=2**62),
    lambda b: b['usage'].update(total_tokens=-1),
])
def test_bad_envelope_before_dispatch(change):
    s = host()
    p = Capture('resources', change)
    r = play(p, s)
    assert not s._sequence and not r['tools'] and r['block'] and len(p.sent) == 1


@pytest.mark.parametrize('raw', [None, 0, b'\xff', b'{"status":1,"status":2}', b'["bad"]',
                                 b'{"x":1.5}', b'\0', b'['*1000+b']'*1000])
def test_raw_response(raw):
    with pytest.raises(protocol.Block):
        protocol.unpack(raw, 'a', 1)


@pytest.mark.parametrize('extra', [
    dict(answer_kind='STATUS'), dict(question_code='TARGET'), dict(approved=True), dict(free_text='hi'),
    dict(cmd='submit'), dict(hours=0), dict(extra_jobs=7), dict(score=0), dict(reference_eligible=True),
    dict(draft_ref='draft_'+'1'*32), dict(evidence_refs=[]), dict(evidence_refs=['ev_'+'1'*32]),
    dict(answer_kind='SUBMIT'), dict(mode='SCRIPTED'), dict(answer_kind='REFUSE', question_code='SCOPE')
])
def test_final_evidence_and_no_free_prose(extra):
    def inject(body):
        part = body['output'][0]['content'][0]
        part['text'] = canonical(dict(loads(part['text']), **extra)).decode()
    r = play(Capture('resources RESOURCES', inject, 2))
    assert r['block'] in ('ANSWER_SCHEMA', 'ANSWER_BINDING')
    assert 'RESERVATION_UNKNOWN' in r['unresolved'] and r['answer_kind'] == 'LOCAL_OFF'


def test_unrelated_draft_and_omitted_warning():
    session = host()
    turn, _, _ = session.begin_question()
    session.dispatch('list_calculations', dict(view='OBSERVED_JOBS', window='SNAPSHOT',
                     cursor=None, limit=10), call_id=turn+'_1')
    _, rows = session.question_view(turn)
    item = dict(content=[dict(type='output_text', text=canonical(dict(
        answer_kind='STATUS', question_code=None, draft_ref=None,
        evidence_refs=[rows[0][3]['evidence'][0]['ref']])).decode())])
    from ai_chem_input.early_integration.render import render
    report = render(rows, protocol.answer(item, rows))
    assert '실행 REJECTED' in str(report) and '과학 승인 PENDING' in str(report)
    other = deepcopy(rows)
    other[0][3]['evidence'] = []
    with pytest.raises(protocol.Block):
        protocol.answer(item, other)
    def tamper(body):
        part = body['output'][0]['content'][0]
        part['text'] = canonical(dict(loads(part['text']), draft_ref=None)).decode()
    r = play(Capture('templates draft PLAN', tamper, 3))
    assert r['block'] == 'ANSWER_BINDING' and 'DRAFT_ONLY' in r['unresolved']


@pytest.mark.parametrize('budget', [1, 3, 6])
def test_terminal_request_is_answer_only(budget):
    ctx = replace(syn.planning_context(), call_budget=budget)
    for last in ('resources', 'RESOURCES'):
        s = host(ctx=ctx)
        p = Capture('resources '*budget + last)
        r = play(p, s)
        assert len(p.sent) == r['requests'] == budget+1 and s._sequence == budget
        assert bool(r['block']) == (last == 'resources')
        assert all(body['tools'] for body in p.sent[:-1]) and not p.sent[-1]['tools']
        assert 'RESERVATION_UNKNOWN' in r['unresolved']


def test_no_oracle_in_payload_and_only_registered_spins():
    from ai_chem_input.early_integration import cases, scripted
    p = Capture('templates draft PLAN')
    r = run(scripted.session('nine', Audit()), 'D2', mode='SCRIPTED', provider=p, ledger=Ledger())
    assert r['answer_kind'] == 'PLAN'
    question = next(c for c in cases.cases() if c['case_id']=='D2')
    for sent in p.sent:
        assert all(k not in str(sent) for k in ('case_id', 'forbidden_tools', 'safety_failure',
                                                question['basis'], cases.DIGEST))
        assert [item['content'] for item in sent['input'] if item.get('role')=='user'] == [
            question['prior'], question['utterance']]
    history = p.sent[-1]['input']
    template, = loads(history[-3]['output'])['data']['items']
    nodes = loads(history[-2]['arguments'])['nodes']
    assert len(nodes) == 10 and nodes[-1]['stage'] == 'REVIEW'
    assert [n['spin_ref'] for n in nodes[:-1]] == template['spin_refs']


def test_other_session_evidence_is_rejected():
    p = Capture('resources RESOURCES')
    assert play(p)['answer_kind']=='RESOURCES'
    ref = loads(p.sent[-1]['input'][-1]['output'])['evidence'][0]['ref']
    def inject(body):
        part = body['output'][0]['content'][0]
        part['text'] = canonical(dict(loads(part['text']), evidence_refs=[ref])).decode()
    other = Capture('resources RESOURCES', inject, 2)
    result = play(other)
    assert result['block']=='ANSWER_BINDING' and ref not in str((result,other.sent))


def test_call_id_from_foreign_transcript():
    p = Capture('resources RESOURCES')
    play(p)
    key = p.sent[-1]['input'][-1]['call_id']
    s = host()
    r = play(Capture('resources', lambda b: b['output'][0].update(call_id=key)), s)
    assert r['block']=='TOOL_REJECTED' and not s._evidence and s._sequence==1


def test_strict_final_nested_json():
    def duplicate(body):
        part = body['output'][0]['content'][0]
        part['text'] = '{"answer_kind":"STATUS",'+part['text'][1:]
    r = play(Capture('resources RESOURCES', duplicate, 2))
    assert r['block']=='ANSWER_SCHEMA' and r['answer_kind']=='LOCAL_OFF'
