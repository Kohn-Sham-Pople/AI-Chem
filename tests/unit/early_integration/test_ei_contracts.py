"""Validate the actual published bytes, including future wire shapes without activating them."""
from copy import deepcopy
import hashlib
import json

import pytest

from ai_chem_input.early_integration import contracts as c
from ai_chem_input.errors import InputError
from ei_support import session

RAW = c.FILE.read_bytes()
DOC = json.loads(RAW)
POSITIVE = DOC['synthetic_examples']
NEGATIVE = DOC['negative_vectors']


def test_external_pin_and_headers():
    assert hashlib.sha256(RAW).hexdigest() == '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635'
    assert c.load_contract(RAW) == DOC
    assert DOC['base_sha'] == '39e2f03531fa0ecf865c3105fc54d88dc3a938a1'
    assert list(DOC['local_success_schemas']) == [t['name'] for t in DOC['tools']] == list(c.TOOLS)
    assert len(c.READS) == 5 and len(POSITIVE) == 7 and len(NEGATIVE) == 12
    with pytest.raises(InputError, match='CONTRACT_DIGEST'):
        c.load_contract(RAW.replace(b'DESIGN_ONLY', b'ALLOW'))


@pytest.mark.parametrize('example', POSITIVE, ids=lambda row: row['tool'])
def test_original_contract(example):
    name, body, expected = example['tool'], example['arguments'], example['expected']
    assert c.arguments(name, body) == c.arguments(name, json.dumps(body).encode()) == body
    assert c.success(name, expected) == expected
    for data, validate in ((body, lambda x:c.arguments(name, x)), (expected, lambda x:c.success(name, x))):
        for k in data:
            with pytest.raises(InputError):
                validate({a:b for a,b in data.items() if a != k})
        with pytest.raises(InputError):
            validate(dict(data, extra='field'))


@pytest.mark.parametrize('idx', range(12))
def test_negative_vectors(idx):
    case = NEGATIVE[idx]
    name, args, expected = case['tool'], case['arguments'], case['expected']
    assert c.error(expected) == expected
    if name in c.TOOLS[5:]:
        if expected['reason'] == 'SCHEMA':
            with pytest.raises(InputError):
                c.arguments(name, args)
        else:
            assert c.arguments(name, args) == args
            if expected['reason'] == 'CYCLE':
                # The fixture is well formed and contains a two-edge cycle.
                # Graph validation belongs to EI-B.
                a, b = args['edges']
                assert (a['parent'],a['child']) == (b['child'],b['parent'])
            else:
                assert expected['reason'] == 'REF_UNAVAILABLE'
                assert args['draft_ref'] != POSITIVE[6]['expected']['data']['draft_ref']
    actual = session().dispatch(name, args)
    assert c.error(actual) == actual
    if name in c.TOOLS[5:]:
        assert (actual['status'], actual['reason']) == ('DENIED', 'TOOL_NOT_ALLOWED')
    else:
        assert dict(actual, trace_ref='trace_demo') == expected


@pytest.mark.parametrize('name', c.TOOLS)
def test_unknown_keyword_on_each_schema(name):
    schema = deepcopy(DOC['local_success_schemas'][name])
    schema['properties']['evidence']['items']['properties']['ref']['format'] = 'uri'
    with pytest.raises(InputError):
        c.check_schema(schema)


@pytest.mark.parametrize('key,bad',[
    ('limit', 0), ('limit', 26), ('limit', False), ('limit', True), ('limit', '1'), ('limit', 1.0),
    ('limit', None), ('cursor', ''), ('cursor', 'a'*65), ('cursor', '/secret'), ('cursor', 'key\n'),
    ('view', 'ANY'), ('window','TODAY'), ('window',None)])
def test_types_and_lengths(key,bad):
    with pytest.raises(InputError):
        c.arguments('list_calculations', dict(POSITIVE[0]['arguments'], **{key:bad}))


@pytest.mark.parametrize('raw',[b'\xff',b'{} \xff', '{}'.encode('utf-16'), '{"a":1,"a":2}',
                                '{"x":NaN}', '{"x":Infinity}', '[]', 'null', '{}{}',
                                '{', '['*17+']'*17, b'{}'+b' '*65535, {'x':(1,)}, {1:'x'}])
def test_malformed_wire(raw):
    assert session().dispatch('get_available_resources',raw)['reason'] == 'SCHEMA'


def test_inclusive_size_and_reference_limits():
    assert c.arguments('get_available_resources',b'{}'+b' '*65534) == {}
    assert c.arguments('list_calculations', dict(POSITIVE[0]['arguments'], cursor='a'*64, limit=25))
    nested = {}
    for _ in range(15):
        nested = [nested]
    c._tree(nested)
    with pytest.raises(InputError):
        c._tree([nested])


def test_shared_python_objects_count_each_occurrence_before_serialization():
    row = {'key': 'x' * 1024}
    with pytest.raises(InputError, match='SCHEMA'):
        c._tree([row] * 64)


@pytest.mark.parametrize('kind,n,ok',[('nodes',0,False),('nodes',32,True),('nodes',33,False),
                                      ('edges',96,True),('edges',97,False),('options',12,True),('options',13,False)])
def test_future_shape_only(kind,n,ok):
    body = deepcopy(POSITIVE[5]['arguments'])
    if kind == 'options':
        body['nodes'][0][kind] = [dict(field_id='a',option_ref='b')]*n
    else:
        body[kind] = body[kind][:1]*n
    if ok:
        assert c.arguments('propose_calculation',body) == body
    else:
        with pytest.raises(InputError):
            c.arguments('propose_calculation',body)


@pytest.mark.parametrize('field,value,ok',[('storage_bytes',None,True),('storage_bytes',2**53-1,True),
    ('storage_bytes',2**53,False),('walltime_s',31536000,True),('walltime_s',31536001,False),
    ('walltime_s',0,False),('walltime_s',True,False),('approved',True,False)])
def test_future_nested_fields(field,value,ok):
    body = deepcopy(POSITIVE[5]['arguments'])
    body['nodes'][0][field] = value
    if ok:
        assert c.arguments('propose_calculation', body) == body
    else:
        with pytest.raises(InputError):
            c.arguments('propose_calculation', body)


@pytest.mark.parametrize('field,bad',[('child_eligible',0),('live_dispatch_allowed',True),
                                      ('reservation_releases',False),('reference_eligible',True)])
def test_const_types_in_both_replies(field,bad):
    for example in POSITIVE:
        reply = deepcopy(example['expected'])
        reply['guards'][field] = bad
        with pytest.raises(InputError):
            c.success(example['tool'],reply)
    error = deepcopy(NEGATIVE[0]['expected'])
    error['guards'][field] = bad
    with pytest.raises(InputError):
        c.error(error)


@pytest.mark.parametrize('bad',[{'reason':'private detail'}, {'trace_ref':'../other'}, {'status':'OK'},
                              {'extra':True}, {'reason':None}])
def test_bad_error(bad):
    with pytest.raises(InputError):
        c.error(dict(NEGATIVE[0]['expected'], **bad))


def test_schema_compatible_but_oversize_reply_rejected():
    reply = deepcopy(POSITIVE[4]['expected'])
    item = reply['data']['items'][0]
    item['spin_refs'] = ['s'*64]*64
    reply['data']['items'] *= 25
    assert len(json.dumps(reply)) > c.LIMIT
    with pytest.raises(InputError):
        c.success(reply['tool'],reply)
