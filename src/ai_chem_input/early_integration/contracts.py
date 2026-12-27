"""The pinned design is a data contract. Only the dispatcher grants a read operation."""
from pathlib import Path
from copy import deepcopy
import re

from .. import config
from ..errors import InputError, require
from ..provenance import canonical, sha256

VERSION = 'ei_v1'
BASE = '39e2f03531fa0ecf865c3105fc54d88dc3a938a1'
PIN = '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635'
FILE = Path(__file__).with_name('AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json')
READS = ('list_calculations', 'get_job_status', 'inspect_results',
         'get_available_resources', 'list_templates')
PLANS = ('propose_calculation', 'preview_workflow')
TOOLS = READS + PLANS
LIMIT = 65536


def guards():
    return dict(live_dispatch_allowed=False, child_eligible=False, reference_eligible=False,
                reservation_releases=0)


def check_schema(s):
    """Reject unsupported keywords even on branches unused by the examples."""
    require(type(s) is dict, 'CONTRACT')
    if 'anyOf' in s:
        require(set(s) == {'anyOf'} and type(s['anyOf']) is list and s['anyOf'], 'CONTRACT')
        for option in s['anyOf']:
            check_schema(option)
        return
    kind = s.get('type')
    if kind == 'object':
        require(set(s) == {'type', 'properties', 'required', 'additionalProperties'}
                and s['additionalProperties'] is False and list(s['properties']) == s['required'], 'CONTRACT')
        for child in s['properties'].values():
            check_schema(child)
    elif kind == 'array':
        require(set(s) == {'type', 'items', 'minItems', 'maxItems'}
                and type(s['minItems']) is type(s['maxItems']) is int
                and 0 <= s['minItems'] <= s['maxItems'], 'CONTRACT')
        check_schema(s['items'])
    elif kind == 'string':
        if 'enum' in s:
            require(set(s) == {'type', 'enum'} and type(s['enum']) is list and s['enum']
                    and all(type(v) is str for v in s['enum']), 'CONTRACT')
        else:
            require(set(s) == {'type', 'pattern'}, 'CONTRACT')
            re.compile(s['pattern'])
    elif kind == 'integer' and 'const' not in s:
        require(set(s) == {'type', 'minimum', 'maximum'}
                and type(s['minimum']) is type(s['maximum']) is int
                and s['minimum'] <= s['maximum'], 'CONTRACT')
    elif kind == 'boolean' and 'const' not in s:
        require(set(s) == {'type'}, 'CONTRACT')
    elif kind in ('integer', 'boolean'):
        require(set(s) == {'type', 'const'} and type(s['const']) is
                (int if kind == 'integer' else bool), 'CONTRACT')
    else:
        require(s == {'type': 'null'}, 'CONTRACT')


def load_contract(raw):
    require(sha256(raw) == PIN, 'CONTRACT_DIGEST')
    doc = config.loads(raw.decode('utf-8'))
    require(doc['contract_version'] == VERSION and doc['artifact'] == 'DESIGN_ONLY'
            and doc['base_sha'] == BASE and tuple(t['name'] for t in doc['tools']) == TOOLS
            and set(doc['local_success_schemas']) == set(TOOLS)
            and tuple(e['tool'] for e in doc['synthetic_examples']) == TOOLS
            and len(doc['negative_vectors']) == 12, 'CONTRACT')
    for tool in doc['tools']:
        require(tool['type'] == 'function' and tool['strict'] is True, 'CONTRACT')
        check_schema(tool['parameters'])
        out = doc['local_success_schemas'][tool['name']]
        check_schema(out)
        require(out['properties']['tool']['enum'] == [tool['name']], 'CONTRACT')
    check_schema(doc['local_error_schema'])
    return doc


_doc = load_contract(FILE.read_bytes())
_inputs = {t['name']: t['parameters'] for t in _doc['tools']}


def wire_tools(allowed):
    """Detached strict input schemas only. No examples or private output schemas."""
    return [deepcopy(t) for t in _doc['tools'] if t['name'] in allowed]


def _tree(value, depth=0, remaining=LIMIT):
    # Do not let a Python caller coerce keys, tuples or application objects to JSON.
    # Bound work even for a small graph of shared containers that expands into
    # a very large JSON tree. _checked measures the exact encoded size later.
    remaining -= 1
    require(remaining >= 0, 'SCHEMA')
    if type(value) in (dict, list):
        require(depth < 16 and len(value) <= remaining, 'SCHEMA')
        if type(value) is dict:
            for key, v in value.items():
                require(type(key) is str, 'SCHEMA')
                remaining = _tree(v, depth + 1, remaining - len(key))
        else:
            for v in value:
                remaining = _tree(v, depth + 1, remaining)
    else:
        require(type(value) in (type(None), int, bool, str), 'SCHEMA')
        if type(value) is str:
            require(len(value) <= remaining, 'SCHEMA')
            remaining -= len(value)
        elif type(value) is int:
            require(value.bit_length() <= 64, 'SCHEMA')
    return remaining


def _match(value, schema):
    # The project validator also bans "PLACEHOLDER" in all input-factory
    # strings. EI strings instead use the exact pinned enum or full regex.
    if 'anyOf' in schema:
        for option in schema['anyOf']:
            try:
                _match(value, option)
                return
            except InputError:
                continue
        raise InputError('SCHEMA')
    kind = schema['type']
    if kind == 'string':
        require(type(value) is str and (value in schema['enum'] if 'enum' in schema
                                        else re.fullmatch(schema['pattern'], value)), 'SCHEMA')
    elif kind == 'object':
        require(type(value) is dict and value.keys() == schema['properties'].keys(), 'SCHEMA')
        for key, sub in schema['properties'].items():
            _match(value[key], sub)
    elif kind == 'array':
        require(type(value) is list and schema['minItems'] <= len(value) <= schema['maxItems'], 'SCHEMA')
        for item in value:
            _match(item, schema['items'])
    else:
        config.validate(value, schema)


def _checked(value, schema):
    _tree(value)
    _match(value, schema)
    require(len(canonical(value)) <= LIMIT, 'SCHEMA')
    return value


def arguments(tool, body):
    """Syntax only, independent of session privileges. Never dispatch."""
    try:
        require(type(tool) is str and tool in TOOLS, 'SCHEMA')
        if type(body) in (str, bytes):
            require(len(body) <= LIMIT, 'SCHEMA')
            raw = body.encode('utf-8') if type(body) is str else body
            require(len(raw) <= LIMIT, 'SCHEMA')
            body = config.loads(raw.decode('utf-8'))
        return config.loads(canonical(_checked(body, _inputs[tool])))
    except (InputError, ValueError, TypeError, OverflowError, RecursionError):
        raise InputError('SCHEMA') from None


def success(tool, value):
    return _checked(value, _doc['local_success_schemas'][tool])


def error(value):
    return _checked(value, _doc['local_error_schema'])
