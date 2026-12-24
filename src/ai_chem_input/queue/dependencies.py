"""AND dependencies over M3-A reports, separate simulated decisions and immutable bytes."""
from ..errors import InputError, require
from ..monitoring.identity import fingerprint
from ..provenance import sha256
from .models import COMPAT, number


def artifact_checks(parent, edge, approval, artifacts):
    required = sorted(edge['artifacts'])
    if not required:
        return
    compat = edge['compatibility']
    require(all(parent[k] == compat[k] for k in COMPAT), 'PARENT_INCOMPATIBLE')
    for kind in required:
        item = approval['artifacts'].get(kind)
        require(item and item['type'] == kind, 'ARTIFACT_MISSING_OR_TYPE')
        require(item['run_instance_id'] == approval['ids']['run_instance_id'], 'ARTIFACT_RUN')
        require(number(item['version'], 1) == edge['version']
                and item['protocol'] == edge['protocol'], 'ARTIFACT_VERSION')
        require(item['compatibility'] == compat, 'ARTIFACT_INCOMPATIBLE')
        data = artifacts.get(item['ref'])
        require(isinstance(data, bytes) and data, 'ARTIFACT_MISSING_OR_EMPTY')
        require(len(data) == number(item['size_bytes'], 1) and sha256(data) == item['sha256'],
                'ARTIFACT_INTEGRITY')


def parent_result(parent, identity, edge, report, validation, artifacts, as_of):
    if not report:
        return 'WAIT', 'PARENT_PENDING'
    axes = report['axes']
    if axes['execution']['state'] in ('REJECTED', 'ACCOUNTING_DISAGREEMENT'):
        return 'BLOCKED', 'PARENT_EXECUTION_REJECTED'
    if (axes['output']['state'] in ('INVALID', 'REJECTED')
            or axes['scf']['state'] in ('NOT_CONVERGED', 'REJECTED')
            or axes['collector']['state'] == 'REJECTED' or axes['scientific_gate']['state'] == 'REJECTED'):
        return 'BLOCKED', 'PARENT_RESULT_REJECTED'
    if axes['submission']['state'] in ('REVIEW_REQUIRED', 'IDENTITY_CONFLICT', 'NOT_DISPATCHED'):
        return 'BLOCKED', 'PARENT_IDENTITY'
    if axes['scheduler']['state'] != 'TERMINAL':
        return 'WAIT', 'PARENT_ACTIVE_OR_UNKNOWN'
    if axes['collector']['state'] == 'HELD' or axes['scientific_gate']['state'] == 'PENDING':
        return 'WAIT', 'PARENT_HELD_OR_PENDING'
    expected = dict(submission='SUBMITTED', execution='PASS', output='VERIFIED', scf='VERIFIED',
                    collector='ACCEPTED', scientific_gate='APPROVED')
    if (report['source'] != 'synthetic_sge' or report['as_of'] != as_of
            or not report['release_eligible'] or report['review_required']
            or any(axes[k]['state'] != v for k, v in expected.items())):
        return 'WAIT', 'PARENT_UNVERIFIED'
    if not validation:
        return 'WAIT', 'VALIDATION_MISSING'
    require(validation['source'] == 'synthetic' and validation['status'] == 'VALIDATED'
            and validation['revoked'] is False, 'VALIDATION_INACTIVE')
    require(report['review_at'] <= number(validation['valid_from']) <= as_of
            < number(validation['valid_until']), 'VALIDATION_TIME')
    require(validation['ids'] == report['ids'] and all(report['ids'].values())
            and validation['ids']['request_id'] == identity['request_id']
            and validation['calculation_key'] == identity['calculation_key']
            and 'review:' + validation['review_sha256'] in report['evidence_refs']
            and validation['profile_sha256'] == report['profile_sha256']
            and 'decision:' + validation['decision_id'] in report['evidence_refs'], 'VALIDATION_BINDING')
    require(validation['protocol'] == edge['protocol'] and number(validation['version'], 1) == edge['version'],
            'VALIDATION_VERSION')
    artifact_checks(parent, edge, validation, artifacts)
    return 'PASS', 'VALIDATED_PARENT'


def evaluate(entry, reports, validations, artifacts, as_of):
    """Walk the DAG once. Retain every direct parent's reason, including inherited holds."""
    result = {}
    for node_id in entry['order']:
        parents = {}
        for key, edge in sorted(entry['parents'][node_id].items()):
            report, proof = reports.get(key), validations.get(key)
            refs = list(report['evidence_refs']) if report else []
            if proof is not None:
                refs.append('validation:' + fingerprint(proof))
            inherited = result[key]['state']
            try:
                state, reason = parent_result(entry['nodes'][key], entry['identities'][key],
                                              edge, report, proof, artifacts, as_of)
            except (InputError, TypeError, KeyError, AttributeError) as exc:
                state, reason = 'BLOCKED', getattr(exc, 'code', 'INVALID_VALIDATION')
            if inherited != 'PASS' and state != 'BLOCKED':
                state, reason = inherited, 'ANCESTOR_' + inherited
            parents[key] = dict(state=state, reason=reason, evidence_refs=sorted(refs))
        states = {p['state'] for p in parents.values()}
        status = 'BLOCKED' if 'BLOCKED' in states else 'WAIT' if 'WAIT' in states else 'PASS'
        result[node_id] = dict(state=status, parents=parents)
    return result
