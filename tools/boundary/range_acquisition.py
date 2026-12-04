"""Admission exclusively for the one held probe, during a reviewed exclusive submission window."""
from datetime import datetime, timezone
from pathlib import Path
import os
import re
import time

from ai_chem_input.config import loads
from ai_chem_input.errors import require
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import field
from ai_chem_input.submission.admission import check_admission, check_inventory_defaults, inventory_args, qstat_defaults, successful
from ai_chem_input.submission.evidence import admission_record
from ai_chem_input.submission.models import SchedulerSnapshot
from ai_chem_input.submission.preflight import proof
from ai_chem_input.submission.sge import (PENDING_STATES, bounded_xml_root, cluster_zone, command, command_digest,
                                          fields, reservation_fields, timestamp, upper_slots, xml_root)
from ai_chem_input.submission.store import SubmissionStore


LEGACY_MODE = 'held_range_empty_account_v1'
MODE = 'held_range_verified_inventory_v2'
AR_POLICY = 'explicit_qmaster_JB_ar'


def job_rows(tree):
    require(tree.tag == 'detailed_job_info' and not tree.attrib
            and [n.tag for n in tree] == ['djob_info', 'messages'] and len(tree[0])
            and tree[0][0].tag in ('element','qmaster_response')
            and all(n.tag == tree[0][0].tag for n in tree[0]), 'PROBE_QMASTER_DETAIL')
    return tree[0]


def job_scalar(row, key):
    nodes = row.findall(key)
    require(len(nodes) == 1 and not len(nodes[0]) and not nodes[0].attrib
            and nodes[0].text, 'PROBE_QMASTER_DETAIL')
    return nodes[0].text


def check_qmaster_inventory(raw, owner, text_jobs=None):
    tree = bounded_xml_root(raw)
    xml_jobs = {}
    own = {}
    for row in job_rows(tree):
        jid = job_scalar(row, 'JB_job_number')
        user = job_scalar(row, 'JB_owner')
        uid = job_scalar(row, 'JB_uid')
        require(re.fullmatch('[1-9][0-9]*', jid) and jid not in xml_jobs
                and re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.-]*', user)
                and re.fullmatch('0|[1-9][0-9]*', uid), 'PROBE_QMASTER_DETAIL')
        require((user == owner['name']) == (int(uid) == owner['uid']), 'PROBE_QMASTER_IDENTITY')
        if user == owner['name']:
            own[jid] = master_resources(row)
        xml_jobs[jid] = user
    if text_jobs is not None:
        require(xml_jobs == text_jobs, 'PROBE_INVENTORY_DRIFT')
    return own


def bounds(value):
    high = upper_slots(value)
    return int(value.split('-')[0]), high


def master_resources(row):
    # OGE JOB_TYPE_ARRAY is 0x80. A single displayed array row could stand for many tasks.
    kind = job_scalar(row, 'JB_type')
    require(kind.isascii() and kind.isdigit() and not int(kind) & 0x80, 'ARRAY_UNSUPPORTED')
    ranges = row.findall('JB_pe_range')
    require(len(ranges) == 1 and [n.tag for n in ranges[0]] == ['ranges'], 'PROBE_PE_RANGE')
    item = ranges[0][0]
    require(job_scalar(item, 'RN_step') == '1', 'PROBE_PE_RANGE')
    requested = bounds(job_scalar(item, 'RN_min') + '-' + job_scalar(item, 'RN_max'))
    values = {n.tag:n.text or '' for n in row}
    require(len(values) == len(row) and values.get('JB_ar') == '0' and not len(row.find('JB_ar'))
            and reservation_fields(values)['ar_status'] == 'non_ar', 'FIELD_PROBE_AR_UNVERIFIED')
    tasks = row.findall('JB_ja_tasks')
    status = None
    if tasks:
        require(len(tasks) == 1 and len(tasks[0]) == 1
                and job_scalar(tasks[0][0], 'JAT_task_number') == '1', 'ARRAY_UNSUPPORTED')
        status = job_scalar(tasks[0][0], 'JAT_status')
    version = job_scalar(row, 'JB_version')
    require(re.fullmatch(r'[0-9]+', version), 'PROBE_QMASTER_DETAIL')
    return dict(task_status=status, name=job_scalar(row, 'JB_job_name'), submitted=job_scalar(row, 'JB_submission_time'),
                pe=job_scalar(row, 'JB_pe'), requested=requested, version=version)


def owner_listing(raw, owner, *, resources=False):
    tree = xml_root(raw)
    require(sorted(n.tag for n in tree) == ['job_info','queue_info'] and not (tree.text or '').strip(),
            'PROBE_INVENTORY_UNKNOWN')
    jobs = {}
    for section in tree:
        require(not section.attrib and not (section.text or '').strip() and not (section.tail or '').strip(),
                'PROBE_INVENTORY_UNKNOWN')
        for row in section:
            require(row.tag == 'job_list' and set(row.attrib) == {'state'} and row.find('tasks') is None,
                    'PROBE_INVENTORY_UNKNOWN')
            jid = job_scalar(row, 'JB_job_number')
            state = job_scalar(row, 'state')
            running = section.tag == 'queue_info'
            require((running and row.get('state') == 'running' and state in {'r','s','S','T','Rr','Rs','RS','RT'})
                    or (not running and row.get('state') in {'pending','error'} and state in PENDING_STATES),
                    'PROBE_INVENTORY_UNKNOWN')
            require(jid not in jobs and re.fullmatch('[1-9][0-9]*', jid)
                    and job_scalar(row, 'JB_owner') == owner, 'PROBE_INVENTORY_DRIFT')
            shown = job_scalar(row, 'slots')
            require(re.fullmatch('[1-9][0-9]*', shown), 'PROBE_SLOT_MISMATCH')
            # -r may repeat hard_request/soft_request elements. Only resource request annotations
            # may repeat; duplicate identity, PE or AR fields are ambiguous.
            keys = [n.tag for n in row if n.tag not in ('hard_request','soft_request','def_hard_request',
                                                        'hard_req_queue','soft_req_queue','master_hard_req_queue')]
            require(len(set(keys)) == len(keys), 'PROBE_INVENTORY_UNKNOWN')
            ar = reservation_fields({n.tag:n.text or '' for n in row})['ar_status']
            require(ar in ('absent','non_ar'), 'FIELD_PROBE_AR_UNVERIFIED')
            job = dict(name=job_scalar(row,'JB_name'), owner=owner, job_id=jid, state=state,
                       running=running, queue=row.findtext('queue_name'), slots=int(shown),
                       start=row.findtext('JAT_start_time'), submitted=row.findtext('JB_submission_time'), ar=ar)
            if row.find('full_job_name') is not None:
                require(job_scalar(row, 'full_job_name') == job['name'], 'PROBE_QMASTER_IDENTITY')
            if running:
                require(job['queue'] and '@' in job['queue'], 'PROBE_INVENTORY_UNKNOWN')
            if resources:
                requested = row.find('requested_pe')
                granted = row.find('granted_pe')
                require(requested is not None and requested.get('name') and not len(requested), 'PROBE_PE_RANGE')
                job.update(pe=requested.get('name'), requested=bounds(requested.text))
                require((granted is not None) == running, 'PROBE_SLOT_MISMATCH')
                if running:
                    require(granted.get('name') == job['pe'] and not len(granted)
                            and granted.text == shown, 'PROBE_SLOT_MISMATCH')
            jobs[jid] = job
    return jobs


def validate_detail(raw, p, job, master):
    # Manual VASP jobs need no Controller token or manifest. Their scheduler identity is
    # cluster/epoch, owner/UID, numeric ID, full name and submission time.
    detail = fields(raw)
    identity = (detail.get('job_number'), detail.get('owner'), detail.get('uid'), detail.get('job_name'))
    require(identity == (job['job_id'], job['owner'], str(p['expected_owner']['uid']), master['name'])
            and master['name'] == job['name'] and master['submitted'].isdigit()
            and timestamp(detail.get('submission_time',''), p['cluster_timezone']) == int(master['submitted']),
            'PROBE_QMASTER_IDENTITY')
    require(reservation_fields(detail)['ar_status'] in ('absent','non_ar'), 'FIELD_PROBE_AR_UNVERIFIED')
    pe = re.fullmatch(r'(\S+)\s+range:\s*(\S+)', detail.get('parallel environment',''))
    require(pe and pe[1] == job['pe'] == master['pe']
            and bounds(pe[2]) == job['requested'] == master['requested'], 'PROBE_PE_RANGE')
    if job['submitted'] is not None:
        submitted = datetime.fromtimestamp(int(master['submitted']), cluster_zone(p['cluster_timezone']))
        require(job['submitted'] == submitted.strftime('%Y-%m-%dT%H:%M:%S'), 'PROBE_QMASTER_IDENTITY')
    # OGE task status JRUNNING is 0x80. Pending single tasks are unenrolled or idle.
    require(master['task_status'] == '128' if job['running'] else master['task_status'] in (None,'0'),
            'PROBE_INVENTORY_DRIFT')
    low, high = job['requested']
    require(job['slots'] <= high and (not job['running'] or low <= job['slots']), 'PROBE_SLOT_MISMATCH')
    return dict(job_id=job['job_id'], owner=job['owner'], slots=high)


def scope(p, capture, digest, spec, token, rqs):
    # External proof pin avoids changing a registered profile to do this diagnostic.
    proof(dict(p, scheduler_rqs_evidence=rqs), 'scheduler_rqs_evidence', 'rqs')
    require(capture.get('state_reference') and admission_record(capture['state_reference']).strip(),
            'DIALECT_STATE_REFERENCE_REQUIRED')
    return dict(operation=MODE, token=token, argv=list(spec.argv), command_digest=command_digest(spec),
                profile_sha256=sha256(canonical(p)), qsub_sha256=inspect(Path(p['qsub_path']).resolve(strict=True))['sha256'],
                owner=p['expected_owner'], cluster=p['cluster_id'],
                cluster_epoch=p['cluster_epoch'], admission_capture_sha256=digest, rqs=rqs,
                inventory_reference=capture['state_reference'], requested_upper_slots=32,
                required_window='complete owner visibility and exclusive control of all submissions through dispatch',
                qmaster_queries=[['-j','*'], ['-xml','-j','*']],
                review_site='complete owner inventory, per-job detail and granted PE visibility, held/no-AR command and site rewrite policy')


def authorization(p, capture, digest, spec, token, path, pin):
    doc = loads(admission_record(dict(path=path, sha256=pin)))
    require(isinstance(doc, dict) and set(doc) == {'scope', 'review'} and isinstance(doc['scope'], dict),
            'PROBE_AUTHORIZATION')
    rqs = doc['scope'].get('rqs')
    require(isinstance(rqs, dict) and set(rqs) == {'path','sha256'}, 'PROBE_AUTHORIZATION')
    expected = scope(p, capture, digest, spec, token, rqs)
    require(canonical(doc['scope']) == canonical(expected), 'PROBE_AUTHORIZATION_SCOPE')
    review = doc['review']
    require(isinstance(review, dict) and set(review) == {'decision','reviewer','basis','start_utc','end_utc'}
            and review['decision'] == 'authorize_one_held_range_probe'
            and all(isinstance(review[k], str) and review[k].strip() for k in ('reviewer','basis','start_utc','end_utc')),
            'PROBE_AUTHORIZATION')
    def utc(value):
        return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp()
    start, end = utc(review['start_utc']), utc(review['end_utc'])
    require(start <= time.time() < end and end - start <= 3600, 'PROBE_AUTHORIZATION_WINDOW')
    return rqs, end


def admission(p, root, capture, runner, deadline, save_observation):
    require(not os.path.lexists(field.fence_path(p, 'held-range')), 'FIELD_ALREADY_ARMED')
    field.guard_live_admission(p)
    store = SubmissionStore(p)
    store.guard()
    require(p['queue_pending_policy'] == 'single_job_pilot' and p['slots'] == 32
            and p['user_quota_slots'] == 320 and p['live_enabled'] is False, 'FIELD_RANGE_SCOPE')
    intents = store.all_intents()
    for row in intents:
        require(row['terminal_observed'] in (0,1), 'PROBE_CONTROLLER_RESERVATION')
        if row['terminal_observed'] != 1 and row['state'] != 'NOT_DISPATCHED':
            require(type(row.get('slots')) is int and row['slots'] > 0 and row.get('token')
                    and row.get('owner') == p['expected_owner']['name'] and row.get('cluster_id') == p['cluster_id']
                    and row.get('cluster_epoch') == p['cluster_epoch'], 'PROBE_CONTROLLER_RESERVATION')
    defaults = qstat_defaults(p)
    check_inventory_defaults(defaults)
    require(defaults == {k: None if v is None else admission_record(v) for k,v in capture['defaults'].items()},
            'PROBE_DEFAULTS_CHANGED')
    # In particular -xml or -s defaults could alter the plain wildcard detail query.
    require(all(not line.split(b'#', 1)[0].strip() for data in defaults.values()
                for line in (data or b'').splitlines()), 'PROBE_QSTAT_DEFAULTS')
    require(p['max_queries'] >= 4, 'QUERY_LIMIT')
    owner = p['expected_owner']['name']
    started = time.time()
    raw = []
    all_active = inventory_args(owner)
    def query(args, *, wildcard_text=False):
        require(len(raw) < p['max_queries'], 'QUERY_LIMIT')
        spec = command(p, 'qstat', root, args)
        result = runner.query(spec, deadline)
        no_match = (wildcard_text and result.spawn_status == 'PROCESS_STARTED' and result.returncode == 1
                    and not result.timed_out and not result.output_overflow and not result.stdout.strip()
                    and re.fullmatch(rb'Following jobs do not exist:\s*\*', result.stderr.strip()))
        require(no_match or (successful(result) and not result.stderr.strip()), 'PROBE_INVENTORY_UNKNOWN')
        raw.append(dict(argv=list(spec.argv), returncode=result.returncode, started_at=result.started_at,
                        finished_at=result.finished_at, stdout_sha256=sha256(result.stdout)))
        return None if no_match else result.stdout

    before = owner_listing(query(all_active), owner)
    text = query(['-j', '*'], wildcard_text=True)
    text_jobs = {}
    master = {}
    if text is not None:
        for block in re.split(rb'(?m)^=+$', text):
            if not block.strip():
                continue
            ids = re.findall(rb'^job_number:[ \t]+([1-9][0-9]*)[ \t]*$', block, re.M)
            owners = re.findall(rb'^owner:[ \t]+([A-Za-z0-9_][A-Za-z0-9_.-]*)[ \t]*$', block, re.M)
            require(len(ids) == len(owners) == 1, 'PROBE_QMASTER_DETAIL')
            jid = ids[0].decode('ascii')
            require(jid not in text_jobs, 'PROBE_QMASTER_DETAIL')
            text_jobs[jid] = owners[0].decode('ascii')
        require(text_jobs, 'PROBE_QMASTER_DETAIL')
        master = check_qmaster_inventory(query(['-xml','-j','*']), p['expected_owner'], text_jobs)
    require(before.keys() == master.keys(), 'PROBE_INVENTORY_DRIFT')
    charged = []
    if before:
        args = all_active + ['-r']
        resources = owner_listing(query(args), owner, resources=True)
        require(resources.keys() == before.keys(), 'PROBE_INVENTORY_DRIFT')
        for jid, job in resources.items():
            require(all(job[k] == value for k,value in before[jid].items()), 'PROBE_INVENTORY_DRIFT')
            charged.append(validate_detail(query(['-j',jid]), p, job, master[jid]))
        require(master == check_qmaster_inventory(query(['-xml','-j','*']), p['expected_owner'])
                and resources == owner_listing(query(args), owner, resources=True), 'PROBE_INVENTORY_DRIFT')
    require(before == owner_listing(query(all_active), owner), 'PROBE_INVENTORY_DRIFT')
    snapshot = SchedulerSnapshot(p['cluster_id'], p['cluster_epoch'], owner, started, True, tuple(charged))
    # No deduplication based on a manual job name: every outstanding intent is charged
    # independently. The existing single-outstanding-pilot policy is also enforced.
    result = check_admission(snapshot, intents, p)
    if before:
        raw.append(dict(owner_jobs=resources, qmaster_identity=master, charged=charged))
    if save_observation:
        save_observation(canonical(raw))
    return result


def explicit_ar(raw, detail, uid):
    tree = bounded_xml_root(raw)
    rows = job_rows(tree)
    require(len(rows) == 1, 'PROBE_QMASTER_DETAIL')
    row = rows[0]
    values = {}
    for child in row:
        require(child.tag not in values, 'PROBE_QMASTER_DETAIL')
        values[child.tag] = child.text
    expected = dict(JB_job_number=detail['job_id'], JB_owner=detail['owner'], JB_uid=str(uid), JB_job_name=detail['name'],
                    JB_submission_time=str(int(detail['qsub_time'])), JB_ar='0')
    require(all(values.get(k) == value and not len(row.find(k)) for k,value in expected.items())
            and reservation_fields({k:v or '' for k,v in values.items()})['ar_status'] == 'non_ar',
            'FIELD_PROBE_AR_UNVERIFIED')
    return {'ar_status':'non_ar'}
