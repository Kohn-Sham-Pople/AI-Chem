"""Offline verification of reviewer-selected private records. No evidence writer."""
import datetime
from pathlib import Path
import re

from ..config import loads
from ..errors import InputError, require
from ..paths import inspect, read_small
from ..provenance import digest, sha256
from .admission import inventory_args, check_inventory_defaults, qstat_default_paths
from .sge import PENDING_STATES, cluster_zone, fields, parse_qstat, xml_root, combined_ar_fields, job_path_value, parse_accounting, parse_detail


def pinned_record(pin):
    try:
        data = read_small(pin['path'])
    except (OSError, InputError):
        raise InputError('SOURCE_RECORD_UNAVAILABLE', exit_code=4) from None
    require(data.strip() and sha256(data) == pin['sha256'], 'SOURCE_RECORD_CHANGED', exit_code=4)
    return data


def _cluster_queues(data):
    """Parse the complete, unfiltered stdout of LC_ALL=C qconf -sql."""
    names = data.splitlines()
    require(names and all(re.fullmatch(rb'[A-Za-z0-9_][A-Za-z0-9_.-]*', name) for name in names)
            and len(set(names)) == len(names), 'RQS_QUEUE_LIST_INVALID', exit_code=4)
    return {name.decode('ascii') for name in names}


def check_non_ar_rule(data, owner, queue_listing=None, *, submission_queue=None):
    """Conservative subset of qconf -srqs NAME: one complete enabled set.

    The first applicable rule must give this user 320 slots across queues, hosts,
    projects and PEs. An unfamiliar filter before it cannot safely be skipped.
    """
    queues = None if queue_listing is None else _cluster_queues(queue_listing)
    if queues is not None and submission_queue is not None:
        require(submission_queue in queues, 'RQS_QUEUE_SCOPE_MISMATCH', exit_code=4)
    try:
        lines = [line.strip() for line in data.decode('utf-8').splitlines() if line.strip()]
    except UnicodeError:
        raise InputError('RQS_RULE_UNVERIFIED', exit_code=4) from None
    require(lines[:1] == ['{'] and lines[-1:] == ['}'], 'RQS_RULE_UNVERIFIED', exit_code=4)
    attributes = {}
    rules = []
    for line in lines[1:-1]:
        words = line.split()
        if words[0] == 'limit':
            rules.append(words[1:])
        else:
            require(words[0] in ('name','enabled','description') and words[0] not in attributes
                    and len(words) >= 2, 'RQS_RULE_UNVERIFIED', exit_code=4)
            attributes[words[0]] = ' '.join(words[1:])
    require(attributes.get('name') and attributes.get('enabled','').lower() == 'true',
            'RQS_RULE_UNVERIFIED', exit_code=4)
    for rule in rules:
        if rule[:1] == ['name']:
            rule = rule[2:]
        if rule[:1] == ['users'] and len(rule) > 1:
            users = rule[1]
            if re.fullmatch(r'[A-Za-z0-9_-]+', users) and users != owner:
                continue
            if users in ('{*}', owner, '{'+owner+'}'):
                limit = rule[2:]
                if limit == ['to', 'slots=320']:
                    return
                if (len(limit) == 4 and limit[0] == 'queues' and limit[2] == 'to'
                        and re.fullmatch(r'slots=[1-9][0-9]*', limit[3])):
                    # A literal queue restriction is owner-wide only when that
                    # queue exhausts the independently observed cluster inventory.
                    require(queues is not None, 'RQS_RULE_UNVERIFIED', 'queue_listing', 4)
                    require(queues == {limit[1]}, 'RQS_QUEUE_SCOPE_MISMATCH', exit_code=4)
                    require(limit[3] == 'slots=320', 'RQS_CAP_MISMATCH', exit_code=4)
                    return
        break
    raise InputError('RQS_RULE_UNVERIFIED', exit_code=4)


def admission_record(pin):
    require(isinstance(pin,dict) and set(pin) == {'path','sha256'}
            and isinstance(pin['path'],str) and isinstance(pin['sha256'],str)
            and re.fullmatch(r'[0-9a-f]{64}',pin['sha256']), 'DIALECT_CAPTURE_PIN',exit_code=4)
    raw = read_small(pin['path'],8<<20)
    require(sha256(raw) == pin['sha256'], 'SOURCE_RECORD_CHANGED', exit_code=4)
    return raw


def pending_range_witness(xml, detail, profile):
    owner = profile['expected_owner']['name']
    jobs = parse_qstat(xml, owner)
    info = parse_detail(detail, profile['cluster_timezone'])
    matches = [job for job in jobs if job['job_id'] == info['job_id']]
    require(len(matches) == 1, 'DIALECT_PENDING_IDENTITY', exit_code=4)
    job = matches[0]
    require(job['owner'] == info['owner'] == owner and job['name'] == info['name']
            and job['state'] in PENDING_STATES, 'DIALECT_PENDING_IDENTITY', exit_code=4)
    value = fields(detail)['parallel environment'].split()[-1]
    bounds = value.split('-')
    require(len(bounds) == 2 and int(bounds[0]) < info['slots'] == int(bounds[1]),
            'DIALECT_PENDING_RANGE_UNOBSERVED', exit_code=4)
    rows = [n for group in xml_root(xml) for n in group if n.findtext('JB_job_number') == job['job_id']]
    require(len(rows) == 1 and rows[0].get('state') in (None,'pending','error'),
            'DIALECT_PENDING_IDENTITY', exit_code=4)
    row = rows[0]
    requested = row.find('requested_pe')
    if requested is not None:
        require(requested.get('name') == info['pe'] and requested.text == value,
                'DIALECT_PENDING_RANGE_MISMATCH', exit_code=4)
    when = row.findtext('JB_submission_time')
    if when is not None:
        submitted = datetime.datetime.fromtimestamp(info['qsub_time'],cluster_zone(profile['cluster_timezone']))
        require(when == submitted.strftime('%Y-%m-%dT%H:%M:%S'), 'DIALECT_PENDING_IDENTITY', exit_code=4)
    return dict(job_id=job['job_id'], state=job['state'], xml_slots=row.findtext('slots'),
                requested_range=value, charged_slots=max(job['slots'],info['slots']))


SELECTORS = ('a','p','h','s','r')
VIEW_LABELS = ('default', *SELECTORS)


def inventory_witness(capture, profile):
    owner = profile['expected_owner']['name']
    require(isinstance(capture,dict) and capture.get('scope') == {
        'owner':owner, 'cluster_id':profile['cluster_id'], 'cluster_epoch':profile['cluster_epoch'],
        'qstat':profile['qstat_path']} and isinstance(capture.get('views'),dict)
        and set(capture['views']) == set(VIEW_LABELS), 'DIALECT_INVENTORY_SCOPE', exit_code=4)
    require(capture.get('qstat_sha256') == inspect(Path(profile['qstat_path']).resolve(strict=True))['sha256'],
            'DIALECT_CLIENT_CHANGED', exit_code=4)
    defaults = capture.get('defaults')
    require(isinstance(defaults, dict) and set(defaults) == {str(p) for p in qstat_default_paths(profile)},
            'DIALECT_INVENTORY_SCOPE', exit_code=4)
    check_inventory_defaults({path:None if pin is None else admission_record(pin) for path,pin in defaults.items()})
    views = {}
    states = set()
    for selector in VIEW_LABELS:
        record = capture['views'][selector]
        args = ['-xml','-u',owner] if selector == 'default' else inventory_args(owner,selector)
        require(isinstance(record,dict) and record.get('argv') == [profile['qstat_path'],*args]
                and type(record.get('returncode')) is int and record['returncode'] == 0 and record.get('ok') is True,
                'DIALECT_INVENTORY_COMMAND', exit_code=4)
        require(not admission_record(record.get('stderr')).strip(), 'DIALECT_INVENTORY_COMMAND', exit_code=4)
        jobs = parse_qstat(admission_record(record.get('stdout')), owner, require_full_inventory=True)
        views[selector] = {(j['job_id'],j['name']) for j in jobs}
        if selector == 'a':
            states = {j['state'] for j in jobs}
    require(all(view <= views['a'] for view in views.values()), 'DIALECT_INVENTORY_DRIFT', exit_code=4)
    categories = {'running':bool(states & {'r','Rr'}), 'pending':bool(states & {'qw','Rq','Rqw'}),
                  'held':any('h' in s for s in states), 'error':any('E' in s for s in states),
                  'suspended':any(set(s) & set('sST') for s in states)}
    missing = sorted(k for k,seen in categories.items() if not seen)
    if missing:
        # Empty views are not positive witnesses. The human capability review
        # must explain the missing classes using this installed reference.
        require(capture.get('state_reference'), 'DIALECT_STATE_REFERENCE_REQUIRED', exit_code=4)
        require(admission_record(capture['state_reference']).strip(), 'DIALECT_STATE_REFERENCE_REQUIRED', exit_code=4)
    return dict(observed=sorted(states), classes_requiring_document_review=missing)


def range_witness(capture, profile):
    pair = capture.get('pending_range')
    require(isinstance(pair,dict) and set(pair) == {'xml','detail'}, 'DIALECT_PENDING_RANGE_UNOBSERVED', exit_code=4)
    return pending_range_witness(admission_record(pair['xml']), admission_record(pair['detail']), profile)


def check_admission_capture(raw, profile):
    capture = loads(raw)
    inventory_witness(capture, profile)
    return range_witness(capture, profile)


def check_dialect(records, evidence, profile, *, for_reconciliation=False):
    zone = profile['cluster_timezone']
    detail = parse_detail(records['detail'], zone)
    accounting = parse_accounting(records['accounting'], zone)
    fields = ('job_id','owner','name','qsub_time','pe','slots')
    require(len(accounting) == 1 and all(detail[k] == accounting[0][k] for k in fields)
            and detail['owner'] == evidence['owner'] and detail['pe'] == 'mpi_32'
            and detail['slots'] == 32 and re.fullmatch(r'ac_[0-9a-f]{32}', detail['name'])
            and detail['token'] == detail['name'][3:] and re.fullmatch(r'[0-9a-f]{64}', detail['manifest'] or ''),
            'DIALECT_CAPTURE_MISMATCH', exit_code=4)
    status = combined_ar_fields(detail, accounting[0])['ar_status']
    require(status != 'ar', 'DIALECT_AR_JOB', exit_code=4)
    # A historic pilot with no AR fields can still validate the identity
    # dialect for fenced recovery; it cannot establish a new non-AR proof.
    require(status == 'non_ar' or (for_reconciliation and status == 'absent'),
            'AR_STATUS_UNKNOWN', exit_code=4)
    paths = {k:profile[k+'_path'] for k in ('qsub','qstat','qacct')}
    require(re.search(r'(?<![\w.])6\.2u7(?![\w.])', evidence['client_version'])
            and evidence['client_paths_sha256'] == digest('sge-paths-v1', paths)
            and evidence['qmaster_aliases'] == profile['qmaster_aliases'], 'DIALECT_UNVERIFIED', exit_code=4)


def check_environment(records, evidence, profile):
    # Read the independently retained measurement extracts; never replace a
    # mismatch by the configured job PATH or a freshly computed expected hash.
    require(records['baseline_environment'] != records['candidate_environment'],
            'EXECUTION_CAPTURE_ALIAS', exit_code=4)
    baseline = loads(records['baseline_environment'])
    candidate = loads(records['candidate_environment'])
    require(isinstance(baseline, dict) and isinstance(candidate, dict), 'EXECUTION_CAPTURE_INVALID', exit_code=4)
    for key in ('PATH_sha256','LD_LIBRARY_PATH_sha256'):
        original = baseline.get(key)
        require(isinstance(original, str) and re.fullmatch(r'[0-9a-f]{64}', original)
                and candidate.get(key) == original, 'EXECUTION_ENV_MISMATCH', exit_code=4)
    require(candidate.get('command_policy_sha256') == evidence['command_policy_sha256']
            and sha256(records['execution_review']) == evidence['evidence_digest'],
            'EXECUTION_CAPTURE_MISMATCH', exit_code=4)
    if 'job_path' in profile:
        require(candidate.get('job_entry_PATH_sha256') == sha256(job_path_value(profile).encode()),
                'JOB_PATH_EXPORT_UNVERIFIED', exit_code=4)


def verify_source_records(evidence, profile, *, for_reconciliation=False):
    records = {role:pinned_record(pin) for role,pin in evidence['source_records'].items()}
    if evidence['kind'] == 'rqs':
        check_non_ar_rule(records['rule_listing'], evidence['owner'], records.get('queue_listing'),
                          submission_queue=profile['queue'])
    elif evidence['kind'] == 'dialect':
        check_dialect(records, evidence, profile, for_reconciliation=for_reconciliation)
        if not for_reconciliation and evidence.get('requested_upper_slots') is True:
            require('admission_capture' in records, 'DIALECT_ADMISSION_CAPTURE_REQUIRED', exit_code=4)
            check_admission_capture(records['admission_capture'], profile)
    else:
        check_environment(records, evidence, profile)
