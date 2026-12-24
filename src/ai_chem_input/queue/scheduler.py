"""Deterministic ranking after restoration, dependency, input and approval checks."""
from ..errors import InputError
from ..monitoring.identity import fingerprint
from .dependencies import evaluate
from .resources import batch_costs, budget

RECHECK = {
    'GLOBAL_HOLD': 'CONSISTENT_LEDGER_AND_FRESH_INVENTORY',
    'EXISTING': 'OBSERVE_ONLY',
    'RECOVERY_REQUIRED': 'RECONCILE_EXISTING_INTENT',
    'WAIT_PARENT': 'NEW_PARENT_EVIDENCE',
    'BLOCKED_PARENT': 'REVIEW_PARENT_OR_ARTIFACT',
    'WAIT_INPUT': 'APPROVED_BUNDLE',
    'APPROVAL_HOLD': 'CURRENT_UNUSED_APPROVAL',
    'BUDGET_HOLD': 'RECONCILED_USAGE_WITHIN_BUDGET',
    'RESOURCE_HOLD': 'FRESH_CAPACITY_AND_PILOT_CLEAR',
    'WAIT_ORDER': 'NEXT_PREVIEW',
    'SELECTED': 'PREVIEW_ONLY',
}


def approval_status(a, control, as_of):
    if a['status'] != 'APPROVED':
        return 'APPROVAL_' + a['status']
    if a['consumed'] or a['approval_id'] in control['consumed_approvals']:
        return 'APPROVAL_CONSUMED'
    if not a['valid_from'] <= as_of < a['valid_until']:
        return 'APPROVAL_TIME'
    return 'PASS'


def decide(item, state, *reasons):
    item.update(state=state, reasons=list(reasons), reevaluate=RECHECK[state])


def rank(registry, case, bindings, reports, artifacts, out):
    decisions, candidates, costs = out['decisions'], [], {}
    held = bool(out['global_reasons'])
    for bid, entry in sorted(registry.items()):
        batch = entry['batch']
        if not held:
            parents = evaluate(entry, reports, case['validations'], artifacts, case['as_of'])
            try:
                costs[bid] = batch_costs(entry, case['settled'][bid], bindings)
            except (KeyError, TypeError, InputError):
                costs[bid] = None
        for nid, node in entry['nodes'].items():
            keys = entry['identities'][nid]
            prior = bindings.get(nid)
            refs = [batch['approval']['plan_sha256'], fingerprint(batch['approval'])]
            if prior:
                refs.append(prior['evidence_ref'])
            item = dict(node_id=nid, batch_id=bid, calculation_id=node['calculation_id'], stage_id=node['stage_id'],
                        request_id=keys.get('request_id'), calculation_key=keys.get('calculation_key'),
                        bundle_key=keys.get('bundle_key'), request_digest=keys.get('request_digest'),
                        binding=prior, priority=node['priority'], sequence=node['sequence'], rank=None,
                        dependency=None, input_state=node['input_state'], approval=None, resource=None,
                        budget=None, evidence_refs=refs)
            decisions[nid] = item
            if prior:
                pending = prior['state'] == 'SUBMIT_PENDING'
                reason = 'DUPLICATE_REQUEST' if prior.get('alias') and not pending else prior['state']
                decide(item, 'RECOVERY_REQUIRED' if pending else 'EXISTING', reason)
                continue
            if held:
                decide(item, 'GLOBAL_HOLD', *out['global_reasons'])
                continue
            dep = parents[nid]
            item['dependency'] = dep
            item['approval'] = approval_status(batch['approval'], case['control'], case['as_of'])
            if not node['bundle'] or not node['bundle']['approved']:
                item['input_state'] = 'WAIT_INPUT'
            if dep['state'] != 'PASS':
                decide(item, dep['state'] + '_PARENT',
                       *(p['reason'] for p in dep['parents'].values() if p['state'] != 'PASS'))
            elif item['input_state'] == 'WAIT_INPUT':
                decide(item, 'WAIT_INPUT', 'INPUT_NOT_APPROVED')
            elif item['approval'] != 'PASS':
                decide(item, 'APPROVAL_HOLD', item['approval'])
            else:
                candidates.append(item)
    candidates.sort(key=lambda item: (-item['priority'], item['sequence'], item['node_id']))
    for position, item in enumerate(candidates, 1):
        bid, nid = item['batch_id'], item['node_id']
        entry = registry[bid]
        item['rank'] = position
        out['ranked_candidates'].append(nid)
        if costs[bid] is None:
            decide(item, 'BUDGET_HOLD', 'SETTLEMENT_UNKNOWN')
            continue
        details, reasons = budget(entry['nodes'][nid], entry['batch']['budget'], costs[bid])
        item['budget'] = out['budget_breakdown'][nid] = details
        item['resource'] = out['resource_breakdown']
        if reasons:
            decide(item, 'BUDGET_HOLD', *reasons)
        elif item['resource']['reasons']:
            decide(item, 'RESOURCE_HOLD', *item['resource']['reasons'])
        elif out['selected_request_id'] is None:
            out['selected_request_id'] = item['request_id']
            decide(item, 'SELECTED', 'FIRST_ELIGIBLE')
        else:
            decide(item, 'WAIT_ORDER', 'ONE_PER_CYCLE')
    out['blocked'] = {k: v['reasons'] for k, v in decisions.items() if v['state'] != 'SELECTED'}
