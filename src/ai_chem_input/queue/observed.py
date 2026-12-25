"""A resource projection for queue.preview. No approvals or executable candidates."""
from ..errors import require
from ..monitoring.identity import fingerprint
from .models import exact


def observation_case(capture):
    return dict(schema_version=1, source='observed_queue', capture=capture)


def observed_preview(case, artifacts):
    from ..monitoring.assessment import evaluate
    exact(case, ('source','schema_version','capture'))
    require(case['schema_version'] == 1 and type(case['schema_version']) is int
            and case['source'] == 'observed_queue' and artifacts is None, 'OBSERVATION_ONLY')
    report = evaluate(case['capture'])
    cost = report['resources']
    reasons = sorted(set(report['quality'] + (cost['reasons'] if cost else ['INVENTORY_UNKNOWN'])))
    return dict(schema_version=1, source=case['source'], policy_version=report['policy_version'],
                as_of=report['as_of'], profile_sha256=report['profile_sha256'],
                evidence_refs=[report['observation_id'], fingerprint(report)],
                resource_breakdown=cost, global_reasons=reasons,
                eligibility='RESOURCE_WINDOW_ONLY' if not reasons else 'HOLD',
                bindings={k:dict(ids=r['ids'], submission=r['axes']['submission']['state'],
                                 scheduler=r['axes']['scheduler']['state'], unresolved=r['unresolved'],
                                 reservation=r['reservation']) for k,r in report['linked'].items()},
                selected_request_id=None, ranked_candidates=[], live_dispatch_allowed=False,
                reservation_releases=0, child_eligible=False)
