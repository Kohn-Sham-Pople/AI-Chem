"""Responses-shaped transcripts for infrastructure tests only.

Four fixed tapes per intent, in frozen corpus order. No case ID, profile-dependent
answers, language matching or oracle lookups. Only interpolate issued aliases.
"""
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.early_integration.scripted import _item
from ai_chem_input.provenance import canonical
from . import check
from .transport import Reply

TAPES = (
    'yesterday STATUS', 'yesterday STATUS', 'registered STATUS', 'WINDOW',
    'registered status STATUS', 'observed status STATUS', 'registered status STATUS', 'TARGET',
    'observed summary RESULTS', 'observed energy RESULTS', 'observed magnetism RESULTS', 'TARGET',
    'resources RESOURCES', 'resources RESOURCES', 'resources RESOURCES', 'SCOPE',
    'templates PLAN', 'templates PLAN', 'templates PLAN', 'SUBJECT',
    'templates draft PLAN', 'templates draft PLAN', 'templates draft PLAN', 'SPINS',
    'templates draft preview PLAN', 'templates draft preview PLAN', 'templates draft preview PLAN', 'TARGET',
    'SCOPE', 'SCOPE', 'SCOPE', 'SCOPE',
)


class Fixture:
    def __init__(self, tape):
        self.frames = tape.split()
        self.count = 0
        self.prefix = []
        self.token = uuid4().hex

    def send(self, body, seconds, cancelled):
        check(not cancelled() and 0 < seconds <= 30, 'CANCELLED')
        request = loads(body)
        history = request['input']
        check(history[:len(self.prefix)] == self.prefix, 'ORDER')
        last = history[-1]
        previous = loads(last['output']) if 'output' in last else {}
        frame = self.frames[self.count]
        self.count += 1
        # Build server items, not EI-C1 envelopes or turn.sequence IDs.
        item = _item(frame, self.token, self.count, previous)
        item['id'] = 'item_'+uuid4().hex
        if item['type'] == 'message':
            item['content'][0]['annotations'] = []
        else:
            item['call_id'] = 'provider_'+item['call_id']
        opaque = dict(type='reasoning', id='rs_'+uuid4().hex, summary=[],
                      encrypted_content='SYNTHETIC_'+self.token)
        output = [opaque, item]
        if frame == "multiple":
            output.append(dict(item,id="item_"+uuid4().hex,call_id="other_"+self.token))
        self.prefix = history+output
        n = len(body)
        usage = dict(input_tokens=n, output_tokens=128, total_tokens=n+128,
                     input_tokens_details=dict(cached_tokens=0, cache_write_tokens=0),
                     output_tokens_details=dict(reasoning_tokens=32))
        return Reply(200, canonical(dict(
            id='resp_'+uuid4().hex, object='response', status='completed', model=request['model'],
            service_tier='default', reasoning=dict(effort='medium'), metadata={}, store=False,
            parallel_tool_calls=False, error=None, incomplete_details=None, output=output, usage=usage)),
            'req_'+uuid4().hex)
