"""Static synthetic plans. No registry, filesystem, scheduler, or artifact resolution."""
from dataclasses import dataclass
from typing import Tuple

from ..config import loads
from ..provenance import canonical, sha256
from . import contracts
from .session import Stop, alias
from .snapshot import PlanFact

MAX = 2**53 - 1
FILES = {'CHGCAR', 'WAVECAR'}


@dataclass(frozen=True)
class Draft:
    ref: str
    body: bytes
    proposal: bytes
    preview: bytes
    # Internal parent-by-parent decisions cannot be added to the fixed wire schema.
    dependencies: Tuple[tuple, ...]
    bindings: Tuple[tuple, ...]


class DraftStore:
    """One per session. Publication is serialized by the dispatch lock."""
    def __init__(self):
        self._items = {}
        self._invalid = set()

    def fetch(self, ref):
        if ref not in self._items or ref in self._invalid:
            raise Stop('REF_UNAVAILABLE')
        return self._items[ref]

    def check(self, draft):
        if draft.ref in self._invalid or self._items.get(draft.ref, draft) != draft:
            raise Stop('REF_UNAVAILABLE')

    def publish(self, draft):
        self._items.setdefault(draft.ref, draft)

    def invalidate(self, ref):
        self.fetch(ref)
        self._invalid.add(ref)

    def changes(self, before, after):
        """Local host review only. Never infer which earlier draft a request supersedes."""
        def parts(ref):
            body = loads(self.fetch(ref).body)
            return ({n['node_id']: n for n in body['nodes']},
                    {(e['parent'], e['child'], e['requires']) for e in body['edges']})
        old, a = parts(before)
        new, b = parts(after)
        return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                    changed=sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
                    edges_added=sorted(b-a), edges_removed=sorted(a-b))


def normalize(args):
    nodes = {}
    for node in args['nodes']:
        key = node['node_id']
        if key in nodes:
            raise Stop('DUPLICATE_NODE')
        options = sorted(node['options'], key=lambda x: (x['field_id'], x['option_ref']))
        if len({v['field_id'] for v in options}) != len(options):
            raise Stop('DUPLICATE_OPTION')
        nodes[key] = dict(node, options=options)
    parents = {k: {} for k in nodes}
    edges = set()
    for e in args['edges']:
        a, b, kind = e['parent'], e['child'], e['requires']
        if a == b or a not in nodes or b not in nodes:
            raise Stop('INVALID_EDGE')
        if (a, b, kind) in edges:
            raise Stop('DUPLICATE_EDGE')
        if nodes[a]['stage'] == 'REVIEW' and kind in FILES:
            raise Stop('INVALID_EDGE')
        edges.add((a, b, kind))
        parents[b].setdefault(a, set()).update(('VALIDATED', kind))
    layers, done = [], set()
    while len(done) < len(nodes):
        ready = sorted(k for k in nodes.keys() - done if parents[k].keys() <= done)
        if not ready:
            raise Stop('CYCLE')
        layers.append(ready)
        done.update(ready)
    body = dict(nodes=[nodes[k] for k in sorted(nodes)],
                edges=[dict(parent=a, child=b, requires=r) for a, b, r in sorted(edges)])
    return body, nodes, parents, layers


def _resolve(p, node, subject):
    """Resolve every field against a single issued, still visible catalog row."""
    template = node['template_ref']
    if node['stage'] == 'REVIEW':
        if node['options'] or any(node[k] is not None for k in
                                  ('template_ref', 'method_ref', 'spin_ref', 'walltime_s', 'storage_bytes')):
            raise Stop('REVIEW_INPUT')
        return None, None
    if template is None:
        if node['method_ref'] or node['spin_ref'] or node['options']:
            raise Stop('REF_UNAVAILABLE')
        return None, None
    rows = {t.access.key: t for t in p.snapshot.templates
            if p.visible(t.access) and t.subject == subject and t.stage == node['stage']}
    row = rows[p.resolve('t', template, rows)]
    if node['method_ref']:
        p.issued('m', node['method_ref'], row.method)
    spin = p.resolve('sp', node['spin_ref'], row.spins) if node['spin_ref'] else None
    selected = []
    for option in node['options']:
        field = p.resolve('f', option['field_id'], (f for f, _ in row.options))
        value = p.resolve('o', option['option_ref'], (v for f, v in row.options if f == field))
        selected.append((field, value))
    if not spin or not node['method_ref']:
        return row, None
    return row, (subject, row.access.key, row.revision, row.stage, row.method, spin, sorted(selected))


def _total(values):
    subtotal = sum(n for n in values if n is not None)
    if subtotal > MAX:
        raise Stop('RESOURCE_RANGE')
    return None if None in values else subtotal


def build(p, args):
    body, nodes, parents, layers = normalize(args)
    raw = canonical(body)
    ref = alias(p._secret, 'draft', p.ctx.project_ref, p.ctx.policy_ref,
                p.snapshot.manifest.source_digest, sha256(raw))
    if ref in p._grant.revoked:
        raise Stop('REF_UNAVAILABLE')
    if p.snapshot.observation.quality or 'OBSERVATION_CONFLICT' in p.snapshot.observation.holds:
        raise Stop('SNAPSHOT_INVALID')
    facts = {f.binding: f for f in p.snapshot.facts}
    states, bindings, judgments = {}, {}, {}
    duplicates = set()
    seconds, storage, gaps, checks, details = [], [], [], [], []
    for layer in layers:
        for key in layer:
            node = nodes[key]
            subject = p.resolve('s', node['subject_ref'], p.subjects)
            row, identity = _resolve(p, node, subject)
            missing = []
            waiting = set()
            blocked = set()
            parents_bound = []
            for parent, needed in sorted(parents[key].items()):
                fact = judgments[parent]
                requirements = tuple(sorted(needed))
                parents_bound.append((bindings[parent], requirements))
                details.append((parent, key, requirements, fact.validation, fact.artifacts,
                                fact.approval_verified))
                if states[parent] == 'BLOCKED' or fact.validation == 'REJECTED':
                    blocked.add('PARENT_REJECTED')
                if fact.validation != 'VALIDATED' or states[parent] != 'REVIEW_ONLY':
                    waiting.add('VALIDATED_PARENT_REQUIRED')
                if fact.validation == 'VALIDATED' and not fact.approval_verified:
                    waiting.add('PARENT_APPROVAL_REQUIRED')
                for file_kind in (needed & FILES) - set(fact.artifacts):
                    waiting.add(file_kind + '_REQUIRED')
            fact = PlanFact('')
            binding = None
            if node['stage'] != 'REVIEW':
                if identity:
                    # Operational budgets and node labels do not distinguish calculations.
                    signature = sha256(canonical(identity))
                    if signature in duplicates:
                        raise Stop('DUPLICATE_CALCULATION')
                    duplicates.add(signature)
                    if all(x[0] for x in parents_bound):
                        binding = sha256(canonical([p.ctx.project_ref, p.ctx.profile_sha256,
                                                    p.ctx.policy_ref, identity, sorted(parents_bound)]))
                        if binding in p._grant.revoked:
                            raise Stop('REF_UNAVAILABLE')
                        fact = facts.get(binding, fact)
                else:
                    if not any(t.subject == subject and p.visible(t.access) for t in p.snapshot.templates):
                        missing.append('SUBJECT_UNREGISTERED')
                    for field in ('template', 'method', 'spin'):
                        if not node[field + '_ref']:
                            missing.append(field.upper() + '_UNKNOWN')
                if not fact.input_verified:
                    missing.append('INPUT_UNAVAILABLE')
                if fact.validation == 'REJECTED':
                    blocked.add('VALIDATION_REJECTED')
                slots = row.slots if row else None
                if slots is None:
                    missing.append('SLOTS_UNKNOWN')
                elif type(slots) is not int or not 1 <= slots <= MAX:
                    raise Stop('RESOURCE_RANGE')
                wall, size = node['walltime_s'], node['storage_bytes']
                if wall is None:
                    missing.append('WALLTIME_UNKNOWN')
                if size is None:
                    missing.append('STORAGE_UNKNOWN')
                elif size == 0:
                    raise Stop('RESOURCE_RANGE')
                seconds.append(None if slots is None or wall is None else slots * wall)
                storage.append(size)
            bindings[key], judgments[key] = binding, fact
            gaps.extend(dict(node_id=key, reason=r) for r in missing)
            state = ('BLOCKED' if blocked else 'WAIT_INPUT' if set(missing) - {'STORAGE_UNKNOWN'}
                     else 'WAIT_PARENT' if waiting else 'REVIEW_ONLY')
            states[key] = state
            checks.append(dict(node_id=key, state=state, reasons=sorted(blocked | waiting | set(missing))))
    estimate = dict(jobs=len(seconds), slot_seconds=_total(seconds), storage_bytes=_total(storage))
    common = dict(draft_ref=ref, estimate=estimate, registered=False)
    proposal = dict(common, **body, gaps=gaps)
    preview = dict(common, mode='STATIC_DRAFT', layers=layers, checks=checks,
                   selected_request_id=None, ranked_candidates=[])
    return Draft(ref, raw, canonical(proposal), canonical(preview), tuple(details), tuple(bindings.items()))


def project(p, name, args, store):
    if name == 'propose_calculation':
        draft = build(p, args)
        store.check(draft)
    else:
        ref = args['draft_ref']
        if ('draft', ref) not in p._issued:
            raise Stop('REF_UNAVAILABLE')
        draft = store.fetch(ref)
        if build(p, loads(draft.body)) != draft:
            raise Stop('REF_UNAVAILABLE')
    return draft


def response(p, name, draft):
    proposal = loads(draft.proposal)
    data = proposal if name == 'propose_calculation' else loads(draft.preview)
    p.references.add(('draft', draft.ref))
    p.cite('PLAN', draft.ref, None)
    return dict(version=contracts.VERSION, tool=name, status='DRAFT_ONLY', source='SYNTHETIC',
                snapshot_ref=p.ref('snap', p.ctx.snapshot_ref), policy_ref=p.ref('policy', p.ctx.policy_ref),
                as_of=p.ctx.as_of, observed_at=None, freshness='NOT_APPLICABLE', reasons=['DRAFT_ONLY'],
                unresolved=sorted({gap['reason'] for gap in proposal['gaps']}),
                guards=contracts.guards(), evidence=list(p.evidence.values()), data=data)
