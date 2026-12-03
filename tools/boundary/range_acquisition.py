"""Admission exclusively for the one held probe, during a reviewed quiescent window."""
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
from ai_chem_input.submission.sge import bounded_xml_root, command, command_digest, reservation_fields, xml_root
from ai_chem_input.submission.store import SubmissionStore


MODE = 'held_range_empty_account_v1'
AR_POLICY = 'explicit_qmaster_JB_ar'


def job_rows(tree):
    require(tree.tag == 'detailed_job_info' and not tree.attrib
            and [n.tag for n in tree] == ['djob_info', 'messages'] and len(tree[0])
            and all(n.tag == 'qmaster_response' for n in tree[0]), 'PROBE_QMASTER_DETAIL')
    return tree[0]


def job_scalar(row, key):
    nodes = row.findall(key)
    require(len(nodes) == 1 and not len(nodes[0]) and not nodes[0].attrib
            and nodes[0].text, 'PROBE_QMASTER_DETAIL')
    return nodes[0].text


def check_qmaster_inventory(raw, owner, text_jobs):
    tree = bounded_xml_root(raw)
    xml_jobs = {}
    for row in job_rows(tree):
        jid = job_scalar(row, 'JB_job_number')
        user = job_scalar(row, 'JB_owner')
        uid = job_scalar(row, 'JB_uid')
        require(re.fullmatch('[1-9][0-9]*', jid) and jid not in xml_jobs
                and re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.-]*', user)
                and re.fullmatch('0|[1-9][0-9]*', uid), 'PROBE_QMASTER_DETAIL')
        require(user != owner['name'] and int(uid) != owner['uid'], 'PROBE_INVENTORY_NOT_EMPTY')
        xml_jobs[jid] = user
    require(xml_jobs == text_jobs, 'PROBE_INVENTORY_DRIFT')
    return len(xml_jobs)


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
                required_window='complete owner visibility, exclusive submission, zero jobs and Controller reservations',
                qmaster_queries=[['-j','*'], ['-xml','-j','*']], review_site='wildcard visibility, held/no-AR command and site rewrite policy')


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
    require(all(row['terminal_observed'] == 1 or row['state'] == 'NOT_DISPATCHED' for row in intents),
            'PROBE_CONTROLLER_OUTSTANDING')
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
    empty_master = False
    text_jobs = {}
    for args in (all_active, ['-j', '*'], ['-xml', '-j', '*'], all_active):
        if empty_master and args == ['-xml', '-j', '*']:
            continue
        spec = command(p, 'qstat', root, args)
        result = runner.query(spec, deadline)
        if args == ['-j', '*']:
            # The XML serializer for an empty job list varies between 6.2 clients.
            # A C-locale no-match message binds the absence result to the submitted wildcard.
            empty_master = (result.spawn_status == 'PROCESS_STARTED' and result.returncode == 1
                            and not result.timed_out and not result.output_overflow and not result.stdout.strip()
                            and re.fullmatch(rb'Following jobs do not exist:\s*\*', result.stderr.strip()) is not None)
        require((empty_master and args == ['-j', '*']) or (successful(result) and not result.stderr.strip()),
                'PROBE_INVENTORY_UNKNOWN')
        record = dict(argv=list(spec.argv), returncode=result.returncode, started_at=result.started_at,
                      finished_at=result.finished_at, stdout_sha256=sha256(result.stdout))
        if args == ['-j', '*']:
            if not empty_master:
                for block in re.split(rb'(?m)^=+$', result.stdout):
                    if not block.strip():
                        continue
                    ids = re.findall(rb'^job_number:[ \t]+([1-9][0-9]*)[ \t]*$', block, re.M)
                    owners = re.findall(rb'^owner:[ \t]+([A-Za-z0-9_][A-Za-z0-9_.-]*)[ \t]*$', block, re.M)
                    require(len(ids) == len(owners) == 1, 'PROBE_QMASTER_DETAIL')
                    jid, user = ids[0].decode('ascii'), owners[0].decode('ascii')
                    require(jid not in text_jobs, 'PROBE_QMASTER_DETAIL')
                    require(user != owner, 'PROBE_INVENTORY_NOT_EMPTY')
                    text_jobs[jid] = user
                require(text_jobs, 'PROBE_QMASTER_DETAIL')
            record['no_matching_jobs'] = empty_master
            if empty_master:
                record['stderr'] = result.stderr.decode('ascii')
        elif '-j' in args:
            # This qmaster response may include other users' environments. Never persist or print it.
            record['other_job_count'] = check_qmaster_inventory(result.stdout, p['expected_owner'], text_jobs)
            record['owner_job_count'] = 0
        else:
            tree = xml_root(result.stdout)
            require(sorted(node.tag for node in tree) == ['job_info','queue_info']
                    and not (tree.text or '').strip(), 'PROBE_INVENTORY_UNKNOWN')
            require(all(not node.attrib and not len(node) and not (node.text or '').strip()
                        and not (node.tail or '').strip() for node in tree), 'PROBE_INVENTORY_NOT_EMPTY')
            record['stdout'] = result.stdout.decode('utf-8')
        raw.append(record)
    snapshot = SchedulerSnapshot(p['cluster_id'], p['cluster_epoch'], owner, started, True, ())
    result = check_admission(snapshot, intents, p)
    require((result['S_seen'], result['S_unseen'], result['S_requested'], result['cap']) == (0,0,32,320),
            'PROBE_QUOTA_UNKNOWN')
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
