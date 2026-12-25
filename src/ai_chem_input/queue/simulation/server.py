"""Local durable mock endpoint. Each dispatch is logged, including duplicates.

No process launch, socket, external command or client fallback. The server has
its own SQLite transaction and outlives all Controller objects and processes.
"""
from contextlib import closing
from xml.sax.saxutils import escape

from ...config import loads
from ...errors import require
from ...monitoring.identity import fingerprint
from ...provenance import sha256
from ...submission.admission import inventory_args
from ...submission.models import CommandSpec, DispatchOutcome
from ...submission.sge import command_digest
from ..models import number
from .lab import database, text

SCHEMA = """
PRAGMA application_id=33002;
CREATE TABLE meta(profile TEXT, external INTEGER, fault TEXT);
CREATE TABLE calls(seq INTEGER PRIMARY KEY, intent_id TEXT, identity_json TEXT, mode TEXT,
 job_id TEXT, submitted INTEGER, visibility TEXT, ended INTEGER, duplicate_active INTEGER);
"""
RESPONSES = ('ok', 'before_accept', 'lost', 'timeout', 'delayed', 'timeout_before_accept')
VISIBILITY = ('running', 'absent', 'terminal', 'weak', 'conflict', 'duplicate', 'reused', 'bad_accounting')


def command(row):
    return CommandSpec('mock', 'M3E_ONLY', ('M3E_ONLY', row['intent_id'], row['request_digest'], row['token']),
                       loads(row['record_json'])['bundle_path'], (), 1, 65536)


def query(kind, args, raw, now, fault=''):
    return dict(kind=kind, args=args, started_at=now, finished_at=now, success=fault != 'failure',
                returncode=1 if fault == 'failure' else 0, timeout=fault == 'timeout',
                truncated=fault == 'truncated', stdout=raw, stderr='',
                stdout_sha256=sha256(raw.encode()), stderr_sha256=sha256(b''))


class Server:
    def __init__(self, lab, create=False):
        self.path = lab.root/'server.sqlite3'
        self.profile = lab.profile
        if create:
            with closing(database(self.path, True)) as db, db:
                db.executescript(SCHEMA)
                db.execute('INSERT INTO meta VALUES(?,0,?)', (fingerprint(self.profile), ''))

    def connect(self):
        db = database(self.path)
        try:
            require(db.execute('PRAGMA application_id').fetchone()[0] == 33002
                    and db.execute('SELECT profile FROM meta').fetchone()[0] == fingerprint(self.profile),
                    'SERVER_SCOPE')
        except BaseException:
            db.close()
            raise
        return db

    def configure(self, external, fault=''):
        number(external, 0, 1000000)
        require(fault in ('', 'failure', 'timeout', 'truncated', 'ar', 'incomplete', 'accounting'),
                'MOCK_FAULT')
        with closing(self.connect()) as db, db:
            db.execute('UPDATE meta SET external=?,fault=?', (external, fault))

    def show(self, job, visibility, now):
        require(visibility in VISIBILITY, 'MOCK_VISIBILITY')
        end = number(now) if visibility in ('terminal', 'bad_accounting') else None
        with closing(self.connect()) as db, db:
            changed = db.execute('UPDATE calls SET visibility=?, ended=coalesce(ended,?) '
                                 'WHERE job_id=? AND submitted<=?', (visibility, end, job, now))
            require(changed.rowcount == 1, 'MOCK_JOB')

    def records(self):
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute('SELECT * FROM calls ORDER BY seq')]

    def metrics(self):
        rows = self.records()
        accepted = [r for r in rows if r['job_id']]
        return dict(mock_submit_calls=len(rows), mock_accepted_jobs=len(accepted),
                    duplicate_submit_calls=len(rows)-len({r['intent_id'] for r in rows}),
                    duplicate_accepted_jobs=len(accepted)-len({r['intent_id'] for r in accepted}),
                    duplicate_active_calculations=sum(r['duplicate_active'] for r in accepted))

    def dispatch(self, permit, spec, row, now, mode='ok', hook=None):
        require(mode in RESPONSES and command(row) == spec and permit.intent_id == row['intent_id']
                and permit.command_digest == command_digest(spec), 'MOCK_PERMIT')
        permit.consume()
        # No unique constraint on intent_id, calculation or token. A controller
        # defect must be observable as another call and another job.
        accepted = mode not in ('before_accept', 'timeout_before_accept')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            seq = db.execute('SELECT coalesce(max(seq),0)+1 FROM calls').fetchone()[0]
            job = str(90000+seq) if accepted else None
            active = any(loads(r[0])['calculation_key'] == row['calculation_key'] for r in db.execute(
                'SELECT identity_json FROM calls WHERE job_id IS NOT NULL AND ended IS NULL'))
            db.execute('INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?)',
                       (seq, row['intent_id'], row['record_json'], mode, job, now, 'running', None, int(active)))
        if hook and accepted:
            hook('E04')
        if mode == 'before_accept':
            return DispatchOutcome('SPAWN_FAILED', None, started_at=now, finished_at=now)
        if mode in ('lost', 'timeout', 'timeout_before_accept'):
            return DispatchOutcome('PROCESS_STARTED', None, timed_out=mode != 'lost',
                                   started_at=now, finished_at=now)
        return DispatchOutcome('PROCESS_STARTED', 0, stdout=(job+'\n').encode(),
                               started_at=now, finished_at=now + (0.5 if mode == 'delayed' else 0))

    def capture(self, now):
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            _, external, fault = db.execute('SELECT * FROM meta').fetchone()
            calls = [dict(r) for r in db.execute('SELECT * FROM calls ORDER BY seq')]
        p = self.profile
        owner = p['expected_owner']['name']
        rows, details = [], []
        def add(job, name, slots, cwd, env, submitted, duplicate=False):
            xml = (f'<job_list><JB_job_number>{job}</JB_job_number><JB_name>{name}</JB_name>'
                   f'<JB_owner>{escape(owner)}</JB_owner><state>r</state><slots>{slots}</slots></job_list>')
            rows.extend([xml] * (2 if duplicate else 1))
            raw = (f'job_number: {job}\njob_name: {name}\nowner: {owner}\nsge_o_workdir: {cwd}\n'
                   f'env_list: {env}\nsubmission_time: {submitted}\nparallel environment: mpi_32 range: {slots}\n'
                   f'ar_id: {1 if fault == "ar" else 0}\n')
            details.append(query('qstat', ['-j', job], raw, now))

        for i, offset in enumerate(range(0, external, p['slots'])):
            add(str(1000+i), 'external_'+str(i), min(p['slots'], external-offset),
                '/SYNTHETIC/external', 'NONE', now)
            require(len(details) < p['max_queries'], 'QUERY_LIMIT')
        for r in calls:
            job, mode = r['job_id'], r['visibility']
            if not job or mode in ('absent', 'terminal', 'bad_accounting'):
                continue
            data = loads(r['identity_json'])
            token = data['token']
            name = 'foreign' if mode == 'reused' else 'ac_'+token
            env = 'NONE' if mode in ('weak','reused') else (
                'AI_CHEM_RUN_TOKEN='+token+',AI_CHEM_MANIFEST_SHA256='+data['manifest_sha256'])
            add(job, name, p['slots'], data['bundle_path'], env, r['submitted'], mode == 'duplicate')
            if mode == 'conflict':
                add('1'+job, name, p['slots'], data['bundle_path'], env, r['submitted'])
        raw = '<job_info><queue_info>'+''.join(rows)+'</queue_info><job_info/></job_info>\n'
        batch = dict(profile_sha256=fingerprint(p), observed_at=now, defaults=dict(cell=None, user=None),
                     scope=dict(cluster_id=p['cluster_id'], cluster_epoch=p['cluster_epoch'], owner=owner,
                                revision=p['revision']), complete=fault != 'incomplete',
                     queries=[query('qstat', inventory_args(owner), raw, now, fault)] + details)
        return batch, calls, fault

    def observe(self, captured, row, known):
        batch, calls, fault = captured
        raw = ''
        owner = self.profile['expected_owner']['name']
        for call in calls:
            if call['intent_id'] != row['intent_id'] or call['visibility'] not in ('terminal','bad_accounting'):
                continue
            job, end = call['job_id'], call['ended']
            token = loads(call['identity_json'])['token']
            raw += (f'====\njobnumber {job}\njobname ac_{token}\nowner {owner}\nqsub_time {call["submitted"]}\n'
                    f'granted_pe mpi_32\nslots {self.profile["slots"]}\nhostname synthetic-node\n'
                    f'end_time {end}\nexit_status 0\nfailed 0\narid undefined\n')
            if call['visibility'] == 'bad_accounting':
                raw += raw.replace('exit_status 0', 'exit_status 73')
        args = ['-o', owner, '-j', known or 'ac_'+row['token']]
        q = query('qacct', args, raw, batch['observed_at'], 'failure' if fault == 'accounting' else '')
        return dict(batch, queries=batch['queries']+[q])
