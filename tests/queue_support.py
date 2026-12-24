"""Synthetic M3 exports only. No scheduler client, input generator or operational profile."""
from ai_chem_input.monitoring.identity import fingerprint as h
from ai_chem_input.queue.models import POLICY, COMPAT, plan_digest, profile_ref

NOW = 1800000001


def profile():
    return dict(id='demo', revision=1, cluster_id='synthetic_cluster', cluster_epoch='epoch1',
                state_epoch=h('ledger1'), expected_owner=dict(name='synthetic_owner', uid=123),
                cluster_timezone='UTC', max_queries=64, reconcile_grace_seconds=60,
                reconcile_max_observations=3, live_enabled=False, snapshot_max_age_seconds=5,
                max_outstanding_controller_runs=1, max_new_submissions=1,
                queue='all.q', pe='mpi_32', slots=32, user_quota_slots=320,
                controller_admission_policy='conservative_all_active_v1',
                advance_reservation_policy='disabled', queue_pending_policy='single_job_pilot')


def node(name, priority=10, sequence=1, state='READY', configuration='FM', stage=None):
    n = dict(node_id=name, calculation_id='calc_'+name, stage_id=stage or name,
             configuration_hash=h(configuration), method_hash=h('method'), structure_sha256=h('POSCAR'),
             atom_order_sha256=h('order'), priority=priority, sequence=sequence,
             resources=dict(queue='all.q', pe='mpi_32', slots=32, walltime_seconds=100, storage_bytes=200),
             input_state=state, request=None, bundle=None)
    if state == 'READY':
        m = dict(schema_version=1, hash_schema_version=1, generator_version='0.1.0',
                 identity=dict(calculation_id=n['calculation_id'], stage_id=n['stage_id']),
                 resolved_refs=dict(structure_id='demo', template='synthetic', protocol='synthetic'),
                 generated_files={k: dict(sha256=h(k)) for k in ('POSCAR', 'KPOINTS', 'POTCAR')},
                 atom_order_sha256=n['atom_order_sha256'],
                 science_identity=dict(method_hash=h('method'), configuration_hash=h(configuration),
                                       stage_input_hash=h([configuration, n['stage_id']])),
                 resource_request=dict(queue='all.q', pe='mpi_32', slots=32, quota_static=320, live_checked=False),
                 validation=dict(result='INPUT_VALIDATED', input_only=True, issues=[]))
        n['bundle'] = dict(manifest=m, resolved=dict(profile=dict(vasp=dict(version='5.4.4'))),
                           path='/SYNTHETIC/'+name, bundle_ref=name, approved=True)
        n['request'] = dict(schema_version=1, request_id='req_'+name, **m['identity'], bundle_ref=name,
                            expected_manifest_sha256=h(m), submission_profile=profile_ref(profile()))
    return n


def edge(p, c, *kinds):
    return dict(parent_node_id=p['node_id'], child_node_id=c['node_id'],
                protocol='static', version=1, artifacts=list(kinds),
                compatibility={k: c[k] for k in COMPAT})


def seal(b):
    b['approval']['plan_sha256'] = plan_digest(b)
    return b


def batch(*nodes, bid='batch1', edges=()):
    return seal(dict(batch_id=bid, revision=1, policy_version=POLICY, nodes=list(nodes), edges=list(edges),
                     budget=dict(jobs=20, slot_seconds=64000, storage_bytes=4000),
                     approval=dict(approval_id='sim_'+bid, approver='synthetic_reviewer', source='synthetic',
                                   version=1, status='APPROVED', valid_from=NOW-100, valid_until=NOW+100,
                                   consumed=False, allowed_profiles=[profile_ref(profile())],
                                   profile_sha256=h(profile()))))
