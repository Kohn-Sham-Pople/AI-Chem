"""One bounded, sequential inspection. Only the field entry point supplies a real runner."""
from base64 import b64decode, b64encode
from copy import deepcopy
import re
import time

from ..config import identifier
from ..errors import InputError, require
from ..provenance import sha256
from ..queue.models import check_profile, exact, number
from ..queue.observations import pending
from ..submission import admission, sge
from ..submission.identity import derive_bundle_key, request_digest
from ..submission.models import VerifiedBundle, checked
from .identity import fingerprint, instant, job_number, submission
from .replay import POLICY as REPLAY_POLICY

POLICY = 'm3-f1-v1'
FIELD = 'field_sge'
SYNTHETIC = 'synthetic_capture'
SOURCES = (FIELD, SYNTHETIC)
LIMIT = 8 * 1024 * 1024
TOTAL = 32 * 1024 * 1024
INVALID = (InputError, TypeError, KeyError, ValueError, IndexError, AttributeError, OverflowError)


def scope(p):
    return dict(cluster_id=p['cluster_id'], cluster_epoch=p['cluster_epoch'], owner=p['expected_owner']['name'],
                revision=p['revision'])


def profile_check(p):
    # Keep the exact original profile digest even if the optional AR policy is absent.
    check_profile({'advance_reservation_policy': 'disabled', **p})
    require(p['dialect'] == 'sge_xml_v1', 'DIALECT_UNVERIFIED')
    number(p['worker_budget_seconds'], 20, 300)
    number(p['query_timeout_seconds'], 1, 5)
    sge.cluster_zone(p['cluster_timezone'])


def targets(profile, source, ids, ledger, now):
    """Only existing numeric IDs and identity-derived, full token selectors."""
    require(source in SOURCES and isinstance(ids, list), 'CAPTURE_SOURCE')
    selectors = {job_number(i) for i in ids}
    require(len(selectors) == len(ids), 'DUPLICATE_TARGET')
    if ledger is None:
        require(len(selectors) <= profile['max_queries'], 'QUERY_LIMIT')
        return sorted(selectors)
    exact(ledger, ('schema_version','source','profile_sha256','observed_at','complete','cases','pending'))
    require(number(ledger['schema_version']) == 1 and ledger['source'] == source
            and type(ledger['complete']) is bool and ledger['profile_sha256'] == fingerprint(profile)
            and instant(ledger['observed_at']) <= now
            and all(isinstance(ledger[k], list) for k in ('cases','pending')), 'LEDGER_SCOPE')
    keys = set()
    require(len(ledger['cases']) <= profile['max_queries'], 'QUERY_LIMIT')
    for i, entry in enumerate(ledger['cases'] + ledger['pending']):
        if i >= len(ledger['cases']):
            require(entry['state'] == 'SUBMIT_PENDING', 'PENDING_INVALID')
            row = pending(entry, profile)[0]
            request = checked(row['request'], 'request')
            require(number(row['schema_version']) == 1
                    and request['submission_profile'] == dict(id=profile['id'], revision=profile['revision'])
                    and request['expected_manifest_sha256'] == row['manifest_sha256']
                    and re.fullmatch('[a-f0-9]{64}', row['calculation_key'])
                    and row['bundle_path'].startswith('/'), 'PENDING_INVALID')
            bundle = VerifiedBundle(row['bundle_path'], row['manifest_sha256'], b'', b'')
            require(derive_bundle_key(bundle, profile) == row['bundle_key']
                    and request_digest(bundle, profile, row['calculation_key'], row['bundle_key'])
                    == row['request_digest'], 'INTENT_DIGEST')
        else:
            expected = 'archived_sge' if source == FIELD else 'synthetic_sge'
            require(entry['source'] == expected and number(entry['schema_version']) == 1
                    and fingerprint(entry['profile']) == fingerprint(profile)
                    and instant(entry['as_of']) <= ledger['observed_at']
                    and all(instant(b['observed_at']) <= entry['as_of'] for b in entry['observations']),
                    'LEDGER_SCOPE')
            row, _, known, _ = submission(entry)
            selectors.add(known or 'ac_'+row['token'])
            if known:
                require(('job', known) not in keys, 'DUPLICATE_BINDING')
                keys.add(('job', known))
        if source == FIELD:
            require(row.get('execution_report',{}).get('mock') is not True
                    and not row['bundle_path'].startswith('/SYNTHETIC/'), 'MOCK_IDENTITY')
        require(fingerprint(row['profile']) == fingerprint(profile), 'INTENT_SCOPE')
        request_key = ('request', identifier(row['request']['request_id']))
        require(request_key not in keys, 'LEDGER_CONFLICT')
        keys.add(request_key)
        for k in ('intent_id','run_instance_id','token','request_digest','calculation_key','bundle_key'):
            v = identifier(row[k])
            require((k,v) not in keys, 'LEDGER_CONFLICT')
            keys.add((k,v))
    require(len(selectors) <= profile['max_queries'], 'QUERY_LIMIT')
    return sorted(selectors)


def policy_check(policy):
    require(isinstance(policy, dict) and set(policy) <= {
        'expected_hosts','min_free_bytes','max_output_age_seconds','max_elapsed_seconds',
        'max_accounting_delay_seconds'}, 'MONITOR_POLICY')
    for k, value in policy.items():
        if k != 'expected_hosts':
            number(value)
            continue
        require(isinstance(value, dict), 'EXPECTED_HOSTS')
        for job, hosts in value.items():
            job_number(job)
            require(isinstance(hosts, list) and hosts and len(set(hosts)) == len(hosts)
                    and all(re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]*', h) for h in hosts), 'EXPECTED_HOSTS')


def spec_for(p, role, selector=None):
    owner = p['expected_owner']['name']
    if role in ('opening','closing'):
        require(selector is None, 'COMMAND_SCOPE')
        return sge.command(p, 'qstat', '/', admission.inventory_args(owner))
    if role in ('detail','ar'):
        job_number(selector)
        return sge.command(p, 'qstat', '/', (['-xml'] if role == 'ar' else []) + ['-j',selector])
    require(role == 'accounting' and re.fullmatch(r'(?:[1-9][0-9]*|ac_[a-f0-9]{32})', selector),
            'COMMAND_SCOPE')
    return sge.command(p, 'qacct', '/', ['-o', owner, '-j', selector])


def encode_query(role, selector, spec, outcome):
    q = dict(role=role, selector=selector, kind=spec.kind, args=list(spec.argv[1:]),
             command_sha256=sge.command_digest(spec), started_at=outcome.started_at, finished_at=outcome.finished_at,
             spawn_status=outcome.spawn_status, returncode=outcome.returncode, timeout=outcome.timed_out,
             truncated=outcome.output_overflow, success=admission.successful(outcome))
    for name in ('stdout','stderr'):
        raw = getattr(outcome, name)
        require(len(raw) <= spec.output_limit, 'SGE_OUTPUT_LIMIT')
        q[name+'_b64'] = b64encode(raw).decode('ascii')
        q[name+'_sha256'] = sha256(raw)
    q['complete'] = q['success'] and not outcome.stderr.strip()
    return q


def raw_stream(query, key):
    raw = b64decode(query[key+'_b64'], validate=True)
    require(len(raw) <= LIMIT and sha256(raw) == query[key+'_sha256'], 'QUERY_INTEGRITY')
    return raw


def validate_query(q, p):
    spec = spec_for(p, q['role'], q['selector'])
    require(q['kind'] == spec.kind and q['args'] == list(spec.argv[1:])
            and q['command_sha256'] == sge.command_digest(spec), 'COMMAND_SCOPE')
    rc = q['returncode']
    require((rc is None or type(rc) is int) and type(q['timeout']) is type(q['truncated']) is bool
            and q['spawn_status'] in ('PROCESS_STARTED','SPAWN_FAILED','SPAWN_UNKNOWN'), 'QUERY_STATUS')
    success = rc == 0 and q['spawn_status'] == 'PROCESS_STARTED' and not q['timeout'] and not q['truncated']
    error = raw_stream(q, 'stderr')
    require(q['success'] is success and q['complete'] is (success and not error.strip()), 'QUERY_STATUS')
    return len(error) + len(raw_stream(q, 'stdout'))


def seal(data):
    return dict(data, observation_id=fingerprint(data))


def acquire(p, source, query, defaults, *, ids=(), ledger=None, policy=None, clock=time.time,
            monotonic=time.monotonic, metadata=None):
    """query takes a fixed CommandSpec and an overall monotonic deadline."""
    profile_check(p)
    policy = {} if policy is None else policy
    policy_check(policy)
    start = clock()
    selectors = targets(p, source, list(ids), ledger, start)
    end = monotonic() + p['worker_budget_seconds']
    queries, issues = [], []
    size = 0

    def ask(role, selector=None):
        nonlocal size
        require(len(queries) < p['max_queries'], 'QUERY_LIMIT')
        require(monotonic() < end, 'BUDGET_EXHAUSTED')
        require(size < TOTAL, 'CAPTURE_LIMIT')
        spec = spec_for(p, role, selector)
        result = query(spec, end)
        q = encode_query(role, selector, spec, result)
        size += len(result.stdout) + len(result.stderr)
        queries.append(q)
        return result.stdout if q['complete'] else None

    default_state = {}
    try:
        default_state = defaults()
        exact(default_state, ('user','cell'))
        admission.check_inventory_defaults({k:v.encode() if v is not None else None
                                            for k,v in default_state.items()})
        raw = ask('opening')
        if raw is not None:
            jobs = sge.parse_qstat(raw, p['expected_owner']['name'], require_full_inventory=True)
            for job in jobs:
                key = job['job_id']
                detail = ask('detail', key)
                if detail is None:
                    continue
                try:
                    info = sge.parse_detail(detail, p['cluster_timezone'])
                    if sge.combined_ar_fields(job, info)['ar_status'] == 'absent':
                        ask('ar', key)
                except InputError as exc:
                    issues.append(exc.code)
            for selector in selectors:
                ask('accounting', selector)
            ask('closing')
            require(defaults() == default_state, 'DEFAULTS_CHANGED')
        if monotonic() > end:
            issues.append('BUDGET_EXHAUSTED')
    except InputError as exc:
        issues.append(exc.code)
    except PermissionError:
        issues.append('PERMISSION_DENIED')
    except (OSError, UnicodeError):
        issues.append('OBSERVATION_IO')
    data = dict(schema_version=1, source=source, policy_version=POLICY, replay_version=REPLAY_POLICY,
                scope=scope(p), profile_id=p['id'], profile_sha256=fingerprint(p), profile=deepcopy(p),
                timezone=p['cluster_timezone'], started_at=start, finished_at=clock(), defaults=default_state,
                queries=queries, requested_ids=sorted(ids), ledger=deepcopy(ledger), policy=deepcopy(policy),
                metadata=None, issues=sorted(set(issues)), sequential=True)
    data['as_of'] = data['finished_at']
    if metadata is not None and not issues:
        data['metadata'] = metadata(seal(data))
        data['as_of'] = data['finished_at'] = clock()
    return seal(data)
