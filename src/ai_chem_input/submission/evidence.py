"""Offline verification of reviewer-selected private records. No evidence writer."""
import re

from ..config import loads
from ..errors import InputError, require
from ..paths import read_small
from ..provenance import digest, sha256
from .sge import combined_ar_fields, job_path_value, parse_accounting, parse_detail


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
    else:
        check_environment(records, evidence, profile)
