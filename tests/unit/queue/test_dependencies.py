from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.monitoring import replay
from ai_chem_input.queue.dependencies import evaluate
from ai_chem_input.queue.registry import Registry
from queue_support import NOW, batch, edge, execution, h, node, profile, validation


def graph():
    a, b, c, d, e = [node(n) for n in 'abcde']
    reg = Registry(profile())
    reg.register(batch(a, b, c, d, e, edges=[edge(a, c, 'CHGCAR'), edge(b, c), edge(c, d), edge(a, e)]))
    return reg.snapshot()['batch1']


def evidence(mode='approved'):
    a = execution(node('a'))[0]
    b = execution(node('b'), mode, '1002')[0]
    proof, files = validation(a, 'CHGCAR')
    proofs = dict(a=proof)
    if mode == 'approved':
        proofs['b'] = validation(b)[0]
    return dict(a=replay(a), b=replay(b)), proofs, files


@pytest.mark.parametrize('mode,state', [('approved', 'PASS'), ('running', 'WAIT'),
                                        ('pending', 'WAIT'), ('rejected', 'BLOCKED')])
def test_and_preserves_sibling(mode, state):
    reports, proofs, files = evidence(mode)
    before = h(reports)
    result = evaluate(graph(), reports, proofs, files, NOW)
    assert result['c']['state'] == state and result['e']['state'] == 'PASS'
    assert result['d']['state'] == ('BLOCKED' if state == 'BLOCKED' else 'WAIT')
    assert not reports['a']['child_eligible'] and h(reports) == before


@pytest.mark.parametrize('issue', ['missing', 'empty', 'hash', 'size', 'run', 'type', 'version',
                                   'atom_order_sha256', 'structure_sha256', 'method_hash', 'ref'])
def test_transfer_integrity_and_branch_isolation(issue):
    reports, proofs, files = evidence()
    item = proofs['a']['artifacts']['CHGCAR']
    key = item['ref']
    if issue == 'missing':
        files.clear()
    elif issue == 'empty':
        files[key] = b''
    elif issue == 'hash':
        files[key] = b'x'*len(files[key])
    elif issue == 'size':
        item['size_bytes'] += 1
    elif issue == 'run':
        item['run_instance_id'] = 'run_old'
    elif issue in ('type', 'version', 'ref'):
        item[issue] = 'other'
    else:
        item['compatibility'][issue] = h('different')
    result = evaluate(graph(), reports, proofs, files, NOW)
    assert result['c']['state'] == result['d']['state'] == 'BLOCKED'
    assert result['e']['state'] == 'PASS'


@pytest.mark.parametrize('key,value', [('revoked', True), ('source', 'live'), ('ids', {}),
                                       ('status', 'PENDING'), ('status', 'HELD'), ('valid_until', NOW),
                                       ('decision_id', 'stale'), ('version', 2), ('protocol', 'other'),
                                       ('calculation_key', 'other'), ('review_sha256', 'stale'), ('profile_sha256', 'wrong')])
def test_validation_must_be_separate_exact_and_current(key, value):
    reports, proofs, files = evidence()
    assert evaluate(graph(), reports, {}, files, NOW)['c']['state'] == 'WAIT'
    proofs['a'][key] = value
    assert evaluate(graph(), reports, proofs, files, NOW)['c']['state'] == 'BLOCKED'


@pytest.mark.parametrize('job,state', [('39682', 'BLOCKED'), ('40052', 'BLOCKED'),
                                       ('40058', 'BLOCKED'), ('40093', 'WAIT')])
def test_public_summary_has_no_dependents_or_reference_grant(job, state):
    case = loads(Path('tests/fixtures/monitoring', job+'.json').read_bytes())
    reports, proofs, files = evidence()
    reports['a'] = report = replay(case)
    assert not report['reference_eligible'] and not report['child_eligible']
    result = evaluate(graph(), reports, proofs, files, NOW)
    assert result['e']['state'] == result['c']['state'] == state


def test_later_evaluation_is_bound_to_stable_review_not_replay_clock():
    parent, _ = execution(node('a'))
    proof, files = validation(parent, 'CHGCAR')
    parent['as_of'] += 1
    result = evaluate(graph(), {'a': replay(parent)}, {'a': proof}, files, NOW+1)
    assert result['e']['state'] == 'PASS'


def test_direct_rejection_precedes_a_waiting_ancestor():
    reports, proofs, files = evidence('running')
    reports['c'] = replay(execution(node('c'), 'rejected', '1003')[0])
    result = evaluate(graph(), reports, proofs, files, NOW)
    assert result['c']['state'] == 'WAIT' and result['d']['state'] == 'BLOCKED'
