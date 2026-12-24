"""Atomic graph validation and replay-safe registration with no persistent state."""
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from pathlib import PurePosixPath

from ..config import identifier
from ..errors import InputError, require
from ..monitoring.identity import fingerprint
from ..provenance import canonical
from ..submission.identity import derive_bundle_key, derive_calculation_key, request_digest
from ..submission.models import VerifiedBundle, checked
from .models import (ARTIFACTS, COMPAT, DIMENSIONS, POLICY, approval_scope, check_profile,
                     demand, exact, number, pin, profile_ref)


def identify(node, profile):
    """Use exported metadata only. Neither the bundle nor its research files are opened."""
    request = checked(node['request'], 'request')
    bundle = node['bundle']
    manifest, resolved, path = bundle['manifest'], bundle['resolved'], bundle['path']
    exact(bundle, ('manifest', 'resolved', 'path', 'bundle_ref', 'approved'))
    require(type(bundle['approved']) is bool and path.startswith('/SYNTHETIC/')
            and str(PurePosixPath(path)) == path and '..' not in PurePosixPath(path).parts,
            'BUNDLE_SCOPE')
    for key in ('calculation_id', 'stage_id'):
        require(node[key] == request[key] == manifest['identity'][key], 'REQUEST_IDENTITY')
    require(request['submission_profile'] == profile_ref(profile)
            and request['bundle_ref'] == bundle['bundle_ref']
            and request['expected_manifest_sha256'] == fingerprint(manifest), 'REQUEST_SCOPE')
    require(number(manifest['schema_version']) == number(manifest['hash_schema_version']) == 1
            and canonical(manifest['validation']) == canonical(dict(result='INPUT_VALIDATED', input_only=True, issues=[])),
            'BUNDLE_VALIDATION')
    req = manifest['resource_request']
    expected = dict(queue=profile['queue'], pe=profile['pe'], slots=profile['slots'],
                    quota_static=profile['user_quota_slots'], live_checked=False)
    require(canonical(req) == canonical(expected), 'BUNDLE_RESOURCE')
    science = manifest['science_identity']
    for key in ('configuration_hash', 'method_hash'):
        require(science[key] == node[key], 'BUNDLE_COMPATIBILITY')
    pin(science['stage_input_hash'])
    for key in ('POSCAR', 'KPOINTS', 'POTCAR'):
        pin(manifest['generated_files'][key]['sha256'])
    require(manifest['generated_files']['POSCAR']['sha256'] == node['structure_sha256']
            and manifest['atom_order_sha256'] == node['atom_order_sha256'], 'BUNDLE_COMPATIBILITY')
    view = VerifiedBundle(path, fingerprint(manifest), canonical(manifest), canonical(resolved))
    calculation = derive_calculation_key(view)
    location = derive_bundle_key(view, profile)
    return dict(request_id=request['request_id'], calculation_key=calculation, bundle_key=location,
                request_digest=request_digest(view, profile, calculation, location))


def validate_node(node, profile):
    exact(node, ('node_id', 'calculation_id', 'stage_id', 'configuration_hash', *COMPAT,
                 'priority', 'sequence', 'resources', 'input_state', 'request', 'bundle'))
    for key in ('node_id', 'calculation_id', 'stage_id'):
        identifier(node[key])
    for key in ('configuration_hash', *COMPAT):
        pin(node[key])
    number(node['priority'])
    number(node['sequence'], 1)
    r = node['resources']
    exact(r, ('queue', 'pe', 'slots', 'walltime_seconds', 'storage_bytes'))
    require(all(r[k] == profile[k] for k in ('queue', 'pe', 'slots'))
            and type(r['slots']) is int, 'RESOURCE_MISMATCH')
    demand(node)
    if node['input_state'] == 'READY':
        return identify(node, profile)
    require(node['input_state'] in ('WAIT_INPUT', 'HISTORICAL_SUMMARY')
            and node['request'] is None and node['bundle'] is None, 'INPUT_STATE')
    return {}


def graph(nodes, edges):
    parents = {key: {} for key in sorted(nodes)}
    for edge in edges:
        exact(edge, ('parent_node_id', 'child_node_id', 'protocol', 'version', 'artifacts', 'compatibility'))
        p, c = edge['parent_node_id'], edge['child_node_id']
        require(p in nodes and c in nodes and p != c and p not in parents[c], 'INVALID_EDGE')
        identifier(edge['protocol'])
        number(edge['version'], 1)
        kinds = edge['artifacts']
        require(isinstance(kinds, list) and len(set(kinds)) == len(kinds)
                and set(kinds) <= set(ARTIFACTS), 'ARTIFACT_TYPE')
        exact(edge['compatibility'], COMPAT)
        for key in COMPAT:
            require(pin(edge['compatibility'][key]) == nodes[c][key], 'TARGET_INCOMPATIBLE')
        parents[c][p] = edge
    try:
        order = tuple(TopologicalSorter({c: sorted(ps) for c, ps in parents.items()}).static_order())
    except CycleError:
        raise InputError('DEPENDENCY_CYCLE') from None
    for key, n in nodes.items():
        if n['input_state'] == 'WAIT_INPUT':
            require(parents[key], 'UNPREPARED_ROOT')
        if n['input_state'] == 'HISTORICAL_SUMMARY':
            require(not parents[key], 'HISTORICAL_ROOT')
    return parents, order


class Registry:
    """A failed registration never publishes a partial batch or uniqueness key."""
    def __init__(self, profile):
        check_profile(profile)
        self._profile = deepcopy(profile)
        self._batches = {}
        self._keys = set()

    def snapshot(self):
        return deepcopy(self._batches)

    def register(self, batch):
        try:
            return self._register(deepcopy(batch))
        except (KeyError, TypeError, AttributeError, ValueError, IndexError):
            raise InputError('INVALID_BATCH') from None

    def _register(self, batch):
        exact(batch, ('batch_id', 'revision', 'policy_version', 'approval', 'budget', 'nodes', 'edges'))
        bid = identifier(batch['batch_id'])
        number(batch['revision'], 1)
        require(batch['policy_version'] == POLICY, 'POLICY_VERSION')
        exact(batch['budget'], DIMENSIONS)
        for k in DIMENSIONS:
            number(batch['budget'][k])
        require(isinstance(batch['nodes'], list) and batch['nodes'] and isinstance(batch['edges'], list),
                'INVALID_BATCH')
        batch['nodes'].sort(key=lambda n: n['node_id'])
        batch['edges'].sort(key=lambda e: (e['parent_node_id'], e['child_node_id']))
        for edge in batch['edges']:
            edge['artifacts'].sort()
        existing = self._batches.get(bid)
        if existing:
            require(canonical(existing['batch']) == canonical(batch), 'BATCH_CONFLICT')
            return 'EXISTING'
        nodes, keys, identities = {}, set(), {}
        for n in batch['nodes']:
            ids = validate_node(n, self._profile)
            nid = n['node_id']
            require(nid not in nodes, 'DUPLICATE_NODE')
            nodes[nid], identities[nid] = n, ids
            unique = {('node_id', nid), ('stage', n['calculation_id'], n['stage_id']), *ids.items()}
            require(not (unique & keys or unique & self._keys), 'IDENTITY_CONFLICT')
            keys.update(unique)
        parents, order = graph(nodes, batch['edges'])
        approval_scope(batch, self._profile)
        approval = ('approval', batch['approval']['approval_id'])
        require(approval not in self._keys, 'APPROVAL_CONFLICT')
        self._batches[bid] = dict(batch=batch, nodes=nodes, identities=identities,
                                  parents=parents, order=order)
        self._keys.update(keys | {approval})
        return 'REGISTERED'
