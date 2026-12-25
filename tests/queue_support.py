"""Synthetic M3 exports only. No scheduler client, input generator or operational profile."""
from copy import deepcopy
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


def query(kind, args, stdout, at):
    from ai_chem_input.provenance import sha256
    return dict(kind=kind, args=args, started_at=at-1, finished_at=at, success=True, timeout=False,
                truncated=False, returncode=0, stdout=stdout, stderr='',
                stdout_sha256=sha256(stdout.encode()), stderr_sha256=sha256(b''))


def capture(jobs, at=NOW):
    p = profile()
    owner = p['expected_owner']['name']
    rows, details = [], []
    for job in jobs:
        jid, name = job['job_id'], job['name']
        rows.append(f'<job_list><JB_job_number>{jid}</JB_job_number><JB_name>{name}</JB_name>'
                    f'<JB_owner>{owner}</JB_owner><state>{job["state"]}</state>'
                    f'<slots>{job["slots"]}</slots></job_list>')
        env = ('AI_CHEM_RUN_TOKEN=' + job['token'] + ',AI_CHEM_MANIFEST_SHA256=' + job['manifest']
               if 'token' in job else 'NONE')
        details.append(query('qstat', ['-j', jid],
                             f'job_number: {jid}\njob_name: {name}\nowner: {owner}\n'
                             f'sge_o_workdir: {job["cwd"]}\nenv_list: {env}\n'
                             f'submission_time: {job["submitted"]}\nparallel environment: mpi_32 range: '
                             f'{job.get("range", job["slots"])}\nar_id: 0\n', at))
    xml = '<job_info><queue_info>' + ''.join(rows) + '</queue_info><job_info/></job_info>\n'
    return dict(profile_sha256=h(p), observed_at=at, defaults=dict(cell=None, user=None),
                queries=[query('qstat', ['-xml', '-s', 'a', '-u', owner], xml, at)] + details)


def execution(n, mode='approved', jid='1001'):
    """Export a synthetic attempt. Its IDs are supplied by the fixture, never by the queue."""
    from ai_chem_input.queue.registry import identify
    p = profile()
    ids = identify(n, p)
    token, owner = h(jid)[:32], p['expected_owner']['name']
    row = dict(schema_version=1, intent_id='intent_'+jid, run_instance_id='run_'+jid,
               token=token, cluster_id=p['cluster_id'], cluster_epoch=p['cluster_epoch'], owner=owner,
               profile=p, request=deepcopy(n['request']), manifest_sha256=n['request']['expected_manifest_sha256'],
               bundle_path=n['bundle']['path'], **{k: v for k, v in ids.items() if k != 'request_id'})
    exported = dict(intent=row, armed_at=NOW-101, dispatch_fence=1,
                    fence=dict(intent_id=row['intent_id'], request_digest=ids['request_digest'],
                               state_epoch=p['state_epoch']),
                    binding=dict(intent_id=row['intent_id'], cluster_id=p['cluster_id'],
                                 cluster_epoch=p['cluster_epoch'], owner=owner, job_id=jid, qsub_time=NOW-100))
    job = dict(job_id=jid, name='ac_'+token, state='r', slots=32, token=token, cwd=row['bundle_path'],
               manifest=row['manifest_sha256'], submitted=NOW-100)
    terminal = mode not in ('running', 'absent')
    observation = capture([job] if mode == 'running' else [], NOW-3)
    raw = (f'====\njobnumber {jid}\njobname ac_{token}\nowner {owner}\nqsub_time {NOW-100}\n'
           f'granted_pe mpi_32\nslots 32\nhostname synthetic-node\nend_time {NOW-10}\n'
           'exit_status 0\nfailed 0\narid undefined\n') if terminal else ''
    observation['queries'].append(query('qacct', ['-o', owner, '-j', jid], raw, NOW-3))
    case = dict(schema_version=1, source='synthetic_sge', as_of=NOW, profile=p,
                submission=exported, observations=[observation])
    if terminal:
        ok = mode == 'approved'
        review = dict(ids=dict(request_id=ids['request_id'], intent_id=row['intent_id'],
                               run_instance_id=row['run_instance_id'], job_id=jid),
                      profile_sha256=h(p), qsub_time=NOW-100, manifest_sha256=row['manifest_sha256'],
                      observed_at=NOW-2, execution=dict(status='EXITED', disposition='PASS', exit_status=0,
                      cleanup='FORCED' if mode == 'rejected' else 'REAPED', timeout=False, natural_waits=2,
                      forced_phase=None, supervisor_failure=None), output='VERIFIED', scf='VERIFIED',
                      collector='ACCEPTED' if ok else 'HELD', scientific_gate='APPROVED' if ok else 'PENDING')
        if ok:
            review['official_decision_id'] = 'simulated_'+jid
        case.update(review=review, review_sha256=h(review))
    return case, job


def validation(case, *kinds):
    from ai_chem_input.provenance import sha256
    review = case['review']
    intent = case['submission']['intent']
    proof = dict(source='synthetic', status='VALIDATED', revoked=False, valid_from=NOW-1,
                 valid_until=NOW+10, ids=dict(review['ids']), decision_id=review['official_decision_id'],
                 calculation_key=intent['calculation_key'], review_sha256=case['review_sha256'],
                 profile_sha256=h(case['profile']), protocol='static',
                 version=1, artifacts={})
    files = {}
    for kind in kinds:
        ref = kind+'_'+intent['run_instance_id']
        data = ('synthetic '+ref).encode()
        files[ref] = data
        proof['artifacts'][kind] = dict(ref=ref, run_instance_id=intent['run_instance_id'], type=kind,
                                      size_bytes=len(data), sha256=sha256(data), version=1, protocol='static',
                                      compatibility={k: node('any')[k] for k in COMPAT})
    return proof, files


def manual(jid, slots=32, state='r'):
    return dict(job_id=str(jid), name='external_'+str(jid), state=state, slots=slots,
                cwd='/SYNTHETIC/manual', submitted=NOW-120)


def queue_case(*batches, jobs=()):
    p = profile()
    inv = capture(jobs)
    inv.update(complete=True, scope=dict(cluster_id=p['cluster_id'], cluster_epoch=p['cluster_epoch'],
                                       owner=p['expected_owner']['name'], revision=p['revision']))
    return dict(schema_version=1, source='synthetic_queue', policy_version=POLICY, as_of=NOW,
                profile=p, inventory=inv, batches=list(batches), ledger={}, validations={}, summaries={},
                control=dict(paused=False, paused_restore=False, ledger_complete=True, ledger_consistent=True,
                             receipts_consistent=True, consumed_approvals=[]),
                settled={b['batch_id']: {} for b in batches},
                policy_evidence=dict(source='synthetic', profile_sha256=h(p), hard_cap=p['user_quota_slots'],
                                     all_active_states=True, requested_upper_slots=True, coverage_reviewed=True,
                                     queues='all.q\n', rqs='{\n name synthetic\n enabled TRUE\n'
                                     ' limit users {*} queues all.q to slots=320\n}\n'))


def attach(case, n, export):
    row = export['submission']['intent']
    case['ledger'][row['intent_id']] = export
    if 'review' in export:
        bid = next(b['batch_id'] for b in case['batches'] if n in b['nodes'])
        case['settled'][bid][row['run_instance_id']] = dict(jobs=1, slot_seconds=2880, storage_bytes=125)


def scene(index):
    n = node('independent')
    jobs = [manual(2000+i) for i in range({1: 10, 2: 9, 3: 8, 4: 8, 5: 8, 6: 8}[index])]
    batches = [batch(n)]
    if index in (3, 4, 5):
        parent, child = node('parent'), node('child', priority=50)
        batches.append(batch(parent, child, bid='related', edges=[edge(parent, child)]))
        export, job = execution(parent, {3: 'absent', 4: 'running', 5: 'pending'}[index])
        if index == 4:
            jobs.append(job)
    case = queue_case(*batches, jobs=jobs)
    if index in (3, 4, 5):
        attach(case, parent, export)
    if index == 6:
        case['inventory']['complete'] = False
    return case


def graph_scene(active):
    good, second, running, rejected = [node(name) for name in ('good', 'second', 'running', 'rejected')]
    multi, waiting, failed, broken, descendant, sibling = [
        node(name) for name in ('multi', 'waiting', 'failed', 'broken', 'descendant', 'sibling')]
    planned = node('planned', state='WAIT_INPUT')
    nodes = [good, second, running, rejected, multi, waiting, failed, broken, descendant, sibling, planned]
    edges = [edge(good, multi, 'CHGCAR'), edge(second, multi), edge(good, waiting), edge(running, waiting),
             edge(rejected, failed), edge(good, broken, 'WAVECAR'), edge(broken, descendant),
             edge(good, sibling, 'CHGCAR'), edge(good, planned)]
    current, job = execution(running, 'running' if active else 'pending', '1003')
    case = queue_case(batch(*nodes, edges=edges), batch(node('independent', 50), bid='other'),
                      jobs=[job] if active else [])
    files = {}
    for parent, export in [(good, execution(good)[0]), (second, execution(second, jid='1002')[0]),
                           (running, current), (rejected, execution(rejected, 'rejected', '1004')[0])]:
        attach(case, parent, export)
        if parent in (good, second):
            kinds = ['CHGCAR', 'WAVECAR'] if parent is good else []
            proof, contents = validation(export, *kinds)
            case['validations'][parent['node_id']] = proof
            files.update(contents)
    bad = 'WAVECAR_run_1001'
    files[bad] = b'x'*len(files[bad])
    case['artifact_refs'] = sorted(files)
    return case, files


def write_demo(directory):
    """Test fixture builder only. Exclusive creation under an empty temporary directory."""
    import json
    assert not list(directory.iterdir())
    target = directory/'synthetic-artifacts'
    target.mkdir(mode=0o700)
    for index in range(1, 7):
        with (directory/f'scene-{index}.json').open('x') as stream:
            json.dump(scene(index), stream, sort_keys=True, indent=2)
    for active, name in [(True, 'graph-active'), (False, 'graph-terminal')]:
        case, files = graph_scene(active)
        with (directory/(name+'.json')).open('x') as stream:
            json.dump(case, stream, sort_keys=True, indent=2)
    for ref, data in files.items():
        with (target/(ref+'.fixture')).open('xb') as stream:
            stream.write(data)
