import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.queue.registry import Registry
from queue_support import batch, edge, node, profile, seal, h


def test_idempotent_isolated_snapshot_and_order():
    reg = Registry(profile())
    a, b, c = node('a'), node('b'), node('c', state='WAIT_INPUT')
    data = batch(a, b, c, edges=[edge(a, c), edge(b, c)])
    assert reg.register(data) == 'REGISTERED'
    data['nodes'].reverse()
    data['edges'].reverse()
    assert reg.register(data) == 'EXISTING'
    a['priority'] += 1
    with pytest.raises(InputError, match='BATCH_CONFLICT'):
        reg.register(seal(data))
    view = reg.snapshot()
    view.clear()
    assert reg.snapshot()['batch1']['nodes']['a']['priority'] == 10
    assert reg.snapshot()['batch1']['identities']['c'] == {}


@pytest.mark.parametrize('issue', ['self', 'cycle', 'missing', 'duplicate', 'edge', 'request', 'bundle',
                                   'profile', 'unknown', 'extra', 'ar', 'revision', 'policy', 'approval',
                                   'scope', 'resource', 'digest', 'approval_version', 'slots', 'type',
                                   'waiting', 'priority', 'expiry', 'version', 'wrong_file', 'compatibility'])
def test_atomic_refusal_preserves_prior_batch(issue):
    reg = Registry(profile())
    reg.register(batch(node('old'), bid='old'))
    before = reg.snapshot()
    a, b, c = node('a'), node('b'), node('c')
    data = batch(a, b, c, edges=[edge(a, b), edge(b, c)])
    if issue == 'self':
        data['edges'].append(edge(a, a))
    elif issue == 'cycle':
        data['edges'].append(edge(c, a))
    elif issue == 'missing':
        data['edges'].append(edge(node('missing'), b))
    elif issue == 'duplicate':
        data['nodes'].append(a)
    elif issue == 'edge':
        data['edges'].append(edge(a, b))
    elif issue == 'request':
        b['request']['request_id'] = a['request']['request_id']
    elif issue == 'bundle':
        b['bundle']['path'] = a['bundle']['path']
    elif issue == 'profile':
        b['request']['submission_profile']['revision'] = 2
    elif issue == 'unknown':
        b['request']['options'] = '-t 1'
    elif issue == 'extra':
        b['input_state'] = 'UNKNOWN'
    elif issue == 'ar':
        b['resources']['ar'] = 1
    elif issue == 'revision':
        data['revision'] = False
    elif issue == 'policy':
        data['policy_version'] = 'unknown'
    elif issue == 'approval':
        data['approval']['allowed_profiles'] = []
    elif issue == 'scope':
        data['approval']['profile_sha256'] = h('other')
    elif issue == 'resource':
        b['resources']['queue'] = 'other'
    elif issue == 'digest':
        b['request']['expected_manifest_sha256'] = h('wrong')
    elif issue == 'approval_version':
        data['approval']['version'] = 0
    elif issue == 'slots':
        b['resources']['slots'] = 16
    elif issue == 'type':
        b['resources']['walltime_seconds'] = 1.5
    elif issue == 'waiting':
        data['nodes'].append(node('unprepared', state='WAIT_INPUT'))
    elif issue == 'priority':
        b['priority'] = 'invalid'
    elif issue == 'expiry':
        data['approval']['valid_until'] = 1
    elif issue == 'version':
        data['edges'][0]['version'] = -1
    elif issue == 'wrong_file':
        data['edges'][0]['artifacts'] = ['POTCAR']
    elif issue == 'compatibility':
        data['edges'][0]['compatibility']['method_hash'] = h('other')
    with pytest.raises(InputError):
        reg.register(seal(data))
    assert reg.snapshot() == before
    assert reg.register(batch(node('a'))) == 'REGISTERED'


def test_priority_and_budget_bound_to_plan():
    data = batch(node('a'))
    data['nodes'][0]['priority'] += 5
    with pytest.raises(InputError, match='APPROVAL_SCOPE'):
        Registry(profile()).register(data)


def test_renaming_and_moving_cannot_bypass_calculation_key_but_afm_distinct():
    reg = Registry(profile())
    reg.register(batch(node('a', stage='static')))
    with pytest.raises(InputError, match='IDENTITY_CONFLICT'):
        reg.register(batch(node('b', stage='static'), bid='new'))
    assert reg.register(batch(node('b', stage='static', configuration='AFM'), bid='new')) == 'REGISTERED'


@pytest.mark.parametrize('field', ['jobs', 'storage_bytes', 'slot_seconds'])
@pytest.mark.parametrize('value', [-1, False, 1.2, None, 2**64])
def test_invalid_budget(field, value):
    b = batch(node('a'))
    b['budget'][field] = value
    with pytest.raises(InputError):
        Registry(profile()).register(seal(b))


@pytest.mark.parametrize('key,value', [('slots', 16), ('slots', 32.0), ('live_checked', 0),
                                       ('queue', 'unknown'), ('quota_static', 321)])
def test_sealed_manifest_resources_are_independent_of_profile_slots(key, value):
    n = node('a')
    m = n['bundle']['manifest']
    m['resource_request'][key] = value
    n['request']['expected_manifest_sha256'] = h(m)
    with pytest.raises(InputError, match='BUNDLE_RESOURCE'):
        Registry(profile()).register(batch(n))
