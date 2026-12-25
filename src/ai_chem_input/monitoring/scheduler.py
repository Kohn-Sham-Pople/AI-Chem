"""Replay a complete owner inventory and one scoped accounting response."""
import re

from ..errors import require
from ..provenance import sha256
from ..submission import admission, sge
from ..submission.reconcile import strong_candidate
from .identity import instant, fingerprint


def responses(batch, profile):
    require(batch['profile_sha256'] == fingerprint(profile), 'QUERY_SCOPE')
    queries = batch['queries']
    require(isinstance(queries, list) and len(queries) <= profile['max_queries'], 'QUERY_LIMIT')
    records = {}
    for query in queries:
        require(isinstance(query['args'], list), 'QUERY_SCOPE')
        key = (query['kind'], tuple(query['args']))
        require(key not in records, 'DUPLICATE_QUERY')
        require(instant(query['started_at']) <= instant(query['finished_at']) <= batch['observed_at'],
                'QUERY_TIME')
        for stream in ('stdout', 'stderr'):
            raw = query[stream].encode('utf-8')
            require(len(raw) <= 8 * 1024 * 1024 and sha256(raw) == query[stream + '_sha256'],
                    'QUERY_INTEGRITY')
        require(query['success'] is True and type(query['returncode']) is int
                and query['returncode'] == 0 and query['timeout'] is False
                and query['truncated'] is False and not query['stderr'].strip(), 'QUERY_FAILED')
        records[key] = query['stdout'].encode('utf-8')
    return records


def take(records, kind, args):
    raw = records.pop((kind, tuple(args)), None)
    require(raw is not None, 'QUERY_MISSING_OR_WRONG_SCOPE')
    return raw


def inventory(records, profile, defaults):
    require(set(defaults) == {'cell', 'user'}, 'DEFAULTS_UNKNOWN')
    admission.check_inventory_defaults({k: v.encode() if v is not None else None
                                        for k, v in defaults.items()})
    owner = profile['expected_owner']
    raw = take(records, 'qstat', admission.inventory_args(owner['name']))
    jobs = sge.parse_qstat(raw, owner['name'], require_full_inventory=True)
    # parse_qstat can fold PE rows. Do not let the last row mask conflicting states.
    states = {}
    for node in sge.xml_root(raw).iter('job_list'):
        require(all(not len(child) for child in node), 'SGE_XML_INVALID')
        number, state = node.findtext('JB_job_number'), node.findtext('state')
        category = node.get('state')
        if category in ('running', 'pending', 'error'):
            require((state in sge.PENDING_STATES) == (category != 'running'), 'LIVE_STATE_CONFLICT')
        require(states.setdefault(number, state) == state, 'LIVE_STATE_CONFLICT')
    result = []
    for job in jobs:
        number = job['job_id']
        detail = take(records, 'qstat', ['-j', number])
        info = sge.parse_detail(detail, profile['cluster_timezone'])
        require(all(info[k] == job[k] for k in ('job_id', 'name', 'owner')), 'DETAIL_CONFLICT')
        ar = sge.combined_ar_fields(job, info)
        key = ('qstat', ('-xml', '-j', number))
        if ar['ar_status'] == 'absent' or key in records:
            aux = take(records, key[0], key[1])
            ar = sge.combined_ar_fields(job, info, admission.qmaster_ar_observation(aux, info, owner))
        require(ar['ar_status'] == 'non_ar', 'AR_STATUS_UNKNOWN')
        info.update(ar, state=job['state'], displayed_slots=job['slots'],
                    pe_request=sge.fields(detail)['parallel environment'])
        result.append(info)
    return result


def termination(fields, zone, observed_at):
    require({'failed', 'exit_status', 'hostname', 'end_time'} <= fields.keys(), 'END_FIELDS_MISSING')
    require(all(re.fullmatch('[0-9]{1,3}', fields[k]) and int(fields[k]) <= 255
                for k in ('failed', 'exit_status'))
            and re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]*', fields['hostname'])
            and fields['hostname'].lower() not in ('none', 'unknown', 'undefined'), 'END_FIELDS_INVALID')
    end = sge.timestamp(fields['end_time'], zone)
    start = sge.timestamp(fields.get('start_time', fields['qsub_time']), zone)
    require(sge.timestamp(fields['qsub_time'], zone) <= start <= end <= observed_at, 'END_TIME_INVALID')
    return dict(failed=int(fields['failed']), exit_status=int(fields['exit_status']),
                hostname=fields['hostname'], end_time=end,
                start_time=start if 'start_time' in fields else None)


def accounting(raw, zone, observed_at):
    """Compare raw rows *before* the identity parser merges PE summaries."""
    if not raw.strip():
        return None, {}
    require(raw.endswith(b'\n'), 'ACCOUNTING_INCOMPLETE')
    master, tasks, identities = None, {}, set()
    for chunk in re.split(rb'(?m)^=+\s*$', raw):
        if not chunk.strip():
            continue
        fields = sge.fields(chunk)
        identities.add((fields['jobnumber'], fields['jobname'], fields['owner'],
                        sge.timestamp(fields['qsub_time'], zone)))
        require(len(identities) == 1, 'IDENTITY_CONFLICT')
        require(re.fullmatch('[1-9][0-9]*', fields['slots']) and fields['granted_pe'] == 'mpi_32',
                'WEAK_IDENTITY')
        end = termination(fields, zone, observed_at)
        task = fields.get('pe_taskid', 'NONE')
        if task in ('NONE', 'undefined', '0'):
            require(master is None or master == end, 'MASTER_CONFLICT')
            master = end
        else:
            require(re.fullmatch('[1-9][0-9]*(?:[.][A-Za-z0-9_-]+)?', task)
                    and tasks.setdefault(task, end) == end, 'TASK_CONFLICT')
    require(master is not None, 'MASTER_MISSING')
    jobs = sge.parse_accounting(raw, cluster_timezone=zone)
    require(len(jobs) == 1, 'IDENTITY_CONFLICT')
    require(jobs[0]['ar_status'] == 'non_ar', 'AR_STATUS_UNKNOWN')
    return jobs[0], dict(master, task_count=len(tasks),
                         task_failure=any(t['failed'] or t['exit_status'] for t in tasks.values()))


def observe(batch, profile, row, known, bound_time, previous):
    captured = batch['observed_at']
    records = responses(batch, profile)
    require(all(q['started_at'] >= row['armed_at'] for q in batch['queries']), 'QUERY_TIME')
    name = 'ac_' + row['token']
    live = inventory(records, profile, batch['defaults'])
    relevant = [j for j in live if j['job_id'] == previous or j['name'].startswith(name[:15])
                or j['token'] == row['token']]
    # An initially unbound timeline may switch from the token name to a recovered ID.
    selector = known or name
    if previous and ('qacct', ('-o', row['owner'], '-j', previous)) in records:
        selector = previous
    raw = take(records, 'qacct', ['-o', row['owner'], '-j', selector])
    require(not records, 'UNEXPECTED_QUERY')
    master, end = accounting(raw, profile['cluster_timezone'], captured)
    require(not (relevant and master), 'LIVE_TERMINAL_CONFLICT')
    require(len(relevant) <= 1, 'IDENTITY_CONFLICT')
    candidate = master or (relevant[0] if relevant else None)
    if not candidate:
        return None, 'AWAITING_ACCOUNTING', {}
    require(previous in (None, candidate['job_id']) and bound_time in (None, candidate['qsub_time']),
            'IDENTITY_CONFLICT')
    require(strong_candidate(candidate, row, captured), 'WEAK_IDENTITY')
    if master:
        return candidate, 'TERMINAL', end
    displayed = candidate['displayed_slots']
    pending = candidate['state'] in sge.PENDING_STATES
    require((displayed == 32 or (pending and displayed < 32))
            and re.fullmatch(r'mpi_32\s+range:\s*32', candidate['pe_request']), 'WEAK_IDENTITY')
    return candidate, live_state(candidate['state']), dict(sge_state=candidate['state'])


def live_state(state):
    require(state in sge.ACTIVE, 'LIVE_STATE_CONFLICT')
    if state in sge.PENDING_STATES:
        label = 'ERROR' if 'E' in state else 'HELD' if 'h' in state else 'QUEUED'
    elif state.startswith('d'):
        label = 'DELETING'
    elif any(c in state for c in 'sST'):
        label = 'SUSPENDED'
    else:
        label = 'RUNNING' if 'r' in state else 'TRANSFERRING'
    return label
