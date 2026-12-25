"""Opt-in stat-only observation and offline anomaly assessment."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import time

from ..errors import InputError, require
from ..paths import overlaps
from ..queue.models import exact, number
from ..submission import sge
from .capture import raw_stream
from .identity import fingerprint, instant

OUTPUTS = ('OSZICAR','OUTCAR','vasprun.xml')


def linked_run(capture, reports, run_id):
    matches = [e for e in (capture['ledger'] or {}).get('cases', [])
               if e['submission']['intent']['run_instance_id'] == run_id]
    require(len(matches) == 1, 'METADATA_RUN')
    export = matches[0]['submission']
    row = export['intent']
    r = reports.get(row['intent_id'])
    require(r and r['ids']['run_instance_id'] == run_id and r['ids']['job_id']
            and export.get('binding',{}).get('job_id') == r['ids']['job_id']
            and r['axes']['submission']['state'] == 'SUBMITTED'
            and r['axes']['scheduler']['state'] in ('RUNNING','TERMINAL')
            and r['history'] and r['history'][-1]['observed_at'] == capture['finished_at']
            and r['history'][-1]['reason'] in ('EXACT_ACTIVE_JOB','EXACT_MASTER'), 'METADATA_IDENTITY')
    return row


@contextmanager
def directory(config, row):
    """Bind the path before any filesystem access. Never open a payload or list a directory."""
    p = config['profile']
    base = Path(p['roots']['output'])
    path = Path(row['bundle_path'])
    require(base.anchor == '/' and base != Path('/') and base in path.parents and '..' not in path.parts
            and str(path) == row['bundle_path'] == config['bundle_refs'].get(row['request']['bundle_ref'])
            and fingerprint(row['profile']) == fingerprint(p), 'METADATA_PATH')
    for forbidden in [*p['roots']['protected'], *p['roots']['source'], p['roots']['state'],
                      p['roots']['lock'], p['roots']['registry']]:
        require(Path(forbidden).anchor == '/' and '..' not in Path(forbidden).parts
                and not overlaps(path, forbidden), 'METADATA_PATH')
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        require(os.fstat(fd).st_uid == p['expected_owner']['uid'], 'METADATA_OWNER')
        yield fd
    finally:
        os.close(fd)


def measure(config, capture, run_id, report, clock=time.time):
    result = dict(run_instance_id=run_id, files={}, storage=None, issues=[])
    try:
        require(not report['quality'] and fingerprint(config['profile']) == capture['profile_sha256'],
                'METADATA_SCOPE')
        row = linked_run(capture, report['linked'], run_id)
        with directory(config, row) as fd:
            for name in OUTPUTS:
                item = result['files'][name] = dict(exists=None, kind=None, size_bytes=None, mtime=None)
                try:
                    st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                        item.update(exists=True, kind='regular', size_bytes=st.st_size, mtime=st.st_mtime)
                    else:
                        item.update(exists=True, kind='symlink' if stat.S_ISLNK(st.st_mode) else 'unsupported')
                        result['issues'].append('UNSAFE_FILE_TYPE')
                except FileNotFoundError:
                    item['exists'] = False
                except PermissionError:
                    result['issues'].append('PERMISSION_DENIED')
                except OSError:
                    result['issues'].append('FILE_STAT_FAILED')
                item['observed_at'] = clock()
            try:
                fs = os.fstatvfs(fd)
                require(fs.f_frsize > 0 and 0 <= fs.f_bavail <= fs.f_blocks, 'FILESYSTEM_INVALID')
                result['storage'] = dict(total_bytes=fs.f_frsize*fs.f_blocks,
                                         available_bytes=fs.f_frsize*fs.f_bavail, observed_at=clock())
            except OSError:
                result['issues'].append('FILESYSTEM_QUERY_FAILED')
    except PermissionError:
        result['issues'].append('PERMISSION_DENIED')
    except OSError:
        result['issues'].append('DIRECTORY_UNAVAILABLE')
    except InputError as exc:
        result['issues'].append(exc.code)
    result['issues'] = sorted(set(result['issues']))
    return result


def file_findings(c, reports, findings, issues):
    meta = c['metadata']
    if meta is None:
        findings['not_evaluated'].append('METADATA_NOT_REQUESTED')
        return
    require(all(re.fullmatch('[A-Z0-9_]+', x) for x in meta['issues']), 'METADATA_INVALID')
    issues.update(meta['issues'])
    if not meta['files']:
        require(meta['issues'] and meta['storage'] is None, 'METADATA_INVALID')
        return
    linked_run(c, reports, meta['run_instance_id'])
    exact(meta['files'], OUTPUTS)
    for name, item in meta['files'].items():
        exact(item, ('observed_at','exists','kind','size_bytes','mtime'))
        t = instant(item['observed_at'])
        require(c['started_at'] <= t <= c['finished_at'], 'METADATA_TIME')
        if item['exists'] is False:
            findings['flags'].append('OUTPUT_MISSING_'+name)
        elif item['kind'] == 'regular':
            require(item['exists'] is True, 'METADATA_INVALID')
            age = t-instant(item['mtime'])
            findings['files'][name] = dict(size_bytes=number(item['size_bytes']), age_seconds=age)
            if age < 0:
                findings['flags'].append('FILE_TIME_FUTURE_'+name)
            elif age > c['policy'].get('max_output_age_seconds', age):
                findings['flags'].append('OUTPUT_DELAY_'+name)
        else:
            issues.add('FILE_UNVERIFIED')
    storage = meta['storage']
    if storage is None:
        issues.add('FILESYSTEM_QUERY_FAILED')
    else:
        exact(storage, ('observed_at','total_bytes','available_bytes'))
        require(c['started_at'] <= instant(storage['observed_at']) <= c['finished_at']
                and number(storage['available_bytes']) <= number(storage['total_bytes']), 'FILESYSTEM_INVALID')
        findings['storage'] = dict(storage)
        if storage['available_bytes'] < c['policy'].get('min_free_bytes',0):
            findings['flags'].append('LOW_STORAGE')


def anomalies(c, jobs, reports, account, issues):
    policy = c['policy']
    flags, unknown = [], []
    result = dict(flags=flags, not_evaluated=unknown, jobs={}, files={}, storage=None)
    for limit in ('max_elapsed_seconds','max_output_age_seconds','min_free_bytes','max_accounting_delay_seconds'):
        if limit not in policy:
            unknown.append('NO_THRESHOLD_'+limit.upper())
    live = {}
    if jobs:
        for n in sge.xml_root(raw_stream(c['queries'][0],'stdout')).iter('job_list'):
            key = n.findtext('JB_job_number')
            if key in jobs:
                live.setdefault(key, set()).add((n.findtext('queue_name'), n.findtext('JAT_start_time')))
    for key, job in jobs.items():
        hosts, starts = set(), set()
        for queue, raw in live.get(key, set()):
            if queue and '@' in queue:
                hosts.add(queue.split('@',1)[1])
            if raw:
                try:
                    starts.add(sge.timestamp(raw,c['timezone']))
                except InputError:
                    unknown.append('START_TIME_UNKNOWN_'+key)
        info = result['jobs'][key] = dict(host_count=len(hosts), elapsed_seconds=None)
        expected = policy.get('expected_hosts',{}).get(key)
        if not expected or not hosts:
            unknown.append('HOST_SCOPE_UNKNOWN_'+key)
        elif not hosts <= set(expected):
            flags.append('HOST_MISMATCH_'+key)
        if len(hosts) > 1:
            info['allocation'] = 'MULTI_HOST_PE'
        if job['state'] not in ('QUEUED','HELD','ERROR'):
            if not starts:
                unknown.append('START_TIME_UNKNOWN_'+key)
            elif len(starts) != 1 or max(starts) > c['as_of']:
                flags.append('START_TIME_CONFLICT_'+key)
            else:
                elapsed = c['as_of']-min(starts)
                info['elapsed_seconds'] = elapsed
                if elapsed > policy.get('max_elapsed_seconds', elapsed):
                    flags.append('ELAPSED_LIMIT_'+key)
            shown = job['displayed_slots']
            if job['requested_upper'] != c['profile']['slots'] or (shown != job['requested_upper']
                    and shown*len(hosts) != job['requested_upper']):
                flags.append('SLOT_MISMATCH_'+key)
    for key, item in account.items():
        if item['state'] == 'AWAITING_ACCOUNTING' and key not in jobs:
            unknown.append('ACCOUNTING_PENDING_'+key)
        if item.get('reason') == 'SLOT_MISMATCH':
            flags.append('SLOT_MISMATCH_'+key)
    for report in reports.values():
        axes = report['axes']
        key = report['ids']['job_id'] or 'UNBOUND'
        if 'ACCOUNTING_DISAGREEMENT' in axes['execution']['reasons']:
            flags.append('ACCOUNTING_DISAGREEMENT_'+key)
        if axes['scheduler']['state'] == 'AWAITING_ACCOUNTING':
            since = c['as_of']
            for event in reversed(report['history']):
                if event['state'] != 'AWAITING_ACCOUNTING':
                    break
                since = event['observed_at']
            delay = c['as_of']-since
            result['jobs'].setdefault(key,{})['accounting_wait_seconds'] = delay
            if delay > policy.get('max_accounting_delay_seconds',delay):
                flags.append('ACCOUNTING_DELAY_'+key)
    # Include PE task hosts only after the master, tasks and identity have passed.
    terminal = {k for k, a in account.items() if a['state'] == 'TERMINAL'}
    terminal.update(r['ids']['job_id'] for r in reports.values() if r['release_eligible'])
    for q in c['queries']:
        if not terminal or q['role'] != 'accounting' or not q['complete']:
            continue
        hosts = {}
        for part in re.split(rb'(?m)^=+\s*$',raw_stream(q,'stdout')):
            if part.strip():
                try:
                    fields = sge.fields(part)
                    key = fields['jobnumber']
                    if key in terminal:
                        hosts.setdefault(key,set()).add(fields['hostname'])
                except (InputError, KeyError):
                    issues.add('ACCOUNTING_INVALID')
        for key, observed in hosts.items():
            expected = policy.get('expected_hosts',{}).get(key)
            result['jobs'].setdefault(key,{})['accounting_host_count'] = len(observed)
            if not expected:
                unknown.append('HOST_SCOPE_UNKNOWN_'+key)
            elif not observed <= set(expected):
                flags.append('HOST_MISMATCH_'+key)
    if not reports and c['metadata'] and c['metadata']['files'] and issues:
        unknown.append('METADATA_SCOPE_UNVERIFIED')
    else:
        file_findings(c, reports, result, issues)
    result['flags'], result['not_evaluated'] = sorted(set(flags)), sorted(set(unknown))
    return result
