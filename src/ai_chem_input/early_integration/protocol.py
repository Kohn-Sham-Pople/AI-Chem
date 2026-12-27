"""A deliberately small Responses-shaped local protocol, without a server or SDK."""
from copy import deepcopy
from typing import Protocol
import json
import re

from ..config import loads
from ..provenance import canonical
from . import contracts
from .budget import Block

KINDS = dict(list_calculations='STATUS', get_job_status='STATUS', inspect_results='RESULTS',
             get_available_resources='RESOURCES', list_templates='PLAN',
             propose_calculation='PLAN', preview_workflow='PLAN')
QUESTIONS = ('TARGET', 'SUBJECT', 'SPINS', 'WINDOW', 'SCOPE')
_FIELDS = dict(
    answer_kind={'type': 'string', 'enum': list(dict.fromkeys((*KINDS.values(), 'CLARIFY', 'REFUSE')))},
    evidence_refs=dict(type='array', minItems=0, maxItems=64,
                       items=dict(type='string', pattern='^ev_[0-9a-f]{32}$')),
    draft_ref={'anyOf': [dict(type='string', pattern='^draft_[0-9a-f]{32}$'), dict(type='null')]},
    question_code={'anyOf': [dict(type='string', enum=list(QUESTIONS)), dict(type='null')]})
FINAL = dict(type='object', properties=_FIELDS, required=list(_FIELDS), additionalProperties=False)
contracts.check_schema(FINAL)


class Provider(Protocol):
    def respond(self, turn: str, sequence: int, payload: bytes) -> bytes:
        """Local binding metadata is separate from the candidate payload."""
        ...


def request(messages, allowed, rows, profile):
    """Reconstruct the transcript exclusively from the issued, rechecked receipts."""
    history = [dict(role='user', content=m) for m in messages]
    for key, name, arguments, reply in rows:
        contracts.arguments(name, arguments)
        contracts.success(name, reply)
        if (reply['tool'] != name or reply['guards'] != contracts.guards()
                or reply['source'] != 'SYNTHETIC'):
            raise Block('OUTPUT_INVALID')
        history.extend((dict(type='function_call', call_id=key, name=name, arguments=arguments),
                        dict(type='function_call_output', call_id=key, output=canonical(reply).decode())))
    tools = contracts.wire_tools(allowed)
    for tool in tools:
        if tool['strict'] is not True:
            raise Block('PROTOCOL')
        contracts.check_schema(tool['parameters'])
    fmt = dict(type='json_schema', name='ei_answer', strict=True, schema=deepcopy(FINAL))
    body = dict(model='scripted-1', reasoning=dict(effort=profile.effort),
                max_output_tokens=profile.output_limit, input=history, tools=tools,
                text=dict(format=fmt), store=False, parallel_tool_calls=False)
    # Keep the contract's property order in sync with its required arrays.
    payload = json.dumps(body, separators=(',', ':'), allow_nan=False).encode('ascii')
    if len(payload) > contracts.LIMIT:
        raise Block('INPUT_LIMIT')
    return payload


def unpack(raw, turn, sequence):
    if type(raw) is not bytes or not 0 < len(raw) <= contracts.LIMIT:
        raise Block('RESPONSE_SIZE')
    try:
        body = loads(raw.decode('utf-8'))
        contracts._tree(body)
    except Exception:
        raise Block('PROTOCOL') from None
    if (type(body) is not dict or body.get('id') != f'{turn}.{sequence}'
            or body.get('status') != 'completed'
            or set(body) - {'id', 'status', 'output', 'usage'}):
        raise Block('PROTOCOL')
    return body


def single(body):
    output = body.get('output')
    if type(output) is not list or len(output) != 1 or type(output[0]) is not dict:
        raise Block('SINGLE_REQUIRED')
    item = output[0]
    if item.get('status') != 'completed':
        raise Block('PROTOCOL')
    if item.get('type') == 'function_call':
        if item.keys() != {'type', 'status', 'name', 'call_id', 'arguments'}:
            raise Block('PROTOCOL')
    elif (item.get('type') != 'message' or item.get('role') != 'assistant'
          or item.keys() != {'type', 'status', 'role', 'content'}):
        raise Block('PROTOCOL')
    return item


def call(item, allowed):
    name, key, body = item['name'], item['call_id'], item['arguments']
    if not allowed:
        raise Block('CALL_LIMIT')
    if type(name) is not str or name not in allowed:
        raise Block('TOOL_NOT_ALLOWED')
    if type(key) is not str or not re.fullmatch('call_[a-f0-9]{32}_[1-6]', key):
        raise Block('CALL_ID')
    try:
        if type(body) is not str:
            raise ValueError
        args = contracts.arguments(name, body)
        if name == 'propose_calculation':
            labels = [n['node_id'] for n in args['nodes']]
            labels.extend(e[k] for e in args['edges'] for k in ('parent', 'child'))
            if not all(re.fullmatch('n[1-9][0-9]?', s) for s in labels):
                raise ValueError
        return name, key, args
    except Exception:
        raise Block('SCHEMA') from None


def answer(item, rows):
    try:
        (part,) = item['content']
        if (part.keys() != {'type', 'text'} or part['type'] != 'output_text'
                or type(part['text']) is not str):
            raise ValueError
        value = contracts._checked(loads(part['text']), FINAL)
    except Exception:
        raise Block('ANSWER_SCHEMA') from None
    kind, refs = value['answer_kind'], value['evidence_refs']
    draft, code = value['draft_ref'], value['question_code']
    if kind in ('CLARIFY', 'REFUSE'):
        if refs or draft or not code or (code == 'SCOPE') != (kind == 'REFUSE'):
            raise Block('ANSWER_BINDING')
    else:
        if not rows or code or not refs or len(refs) != len(set(refs)):
            raise Block('ANSWER_BINDING')
        _, name, _, result = rows[-1]
        if (kind != KINDS[name] or draft != result['data'].get('draft_ref')
                or not set(refs) <= {e['ref'] for e in result['evidence']}):
            raise Block('ANSWER_BINDING')
    return value
