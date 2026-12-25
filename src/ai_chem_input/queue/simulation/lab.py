"""One private temporary lab. Only submission_intents can authorize a mock attempt."""
import os
import re
import sqlite3
import stat
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from ...config import loads
from ...errors import require
from ...monitoring.identity import fingerprint
from ...paths import safe_path, read_small, write_new, fsync_dir, inspect
from ...provenance import canonical, digest
from ...state import global_lock
from ...submission.store import SubmissionStore, SQL
from ..models import POLICY, demand, check_profile
from ..registry import Registry

QUEUE_SQL = """
CREATE TABLE batches(batch_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, policy TEXT NOT NULL,
 approval_id TEXT NOT NULL UNIQUE, plan_digest TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE nodes(node_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES batches,
 request_id TEXT UNIQUE, calculation_key TEXT UNIQUE, bundle_key TEXT UNIQUE,
 request_digest TEXT UNIQUE, slot_seconds INTEGER NOT NULL, storage_bytes INTEGER NOT NULL);
CREATE TABLE edges(parent TEXT REFERENCES nodes, child TEXT REFERENCES nodes, body TEXT NOT NULL,
 PRIMARY KEY(parent,child), CHECK(parent<>child));
CREATE TABLE cycles(cycle_id TEXT PRIMARY KEY, as_of INTEGER NOT NULL, policy TEXT NOT NULL,
 input_digest TEXT NOT NULL, decision TEXT NOT NULL, intent_id TEXT REFERENCES submission_intents,
 result TEXT);
CREATE TABLE samples(digest TEXT PRIMARY KEY REFERENCES scheduler_observations, raw TEXT NOT NULL);
CREATE TABLE settlements(intent_id TEXT PRIMARY KEY REFERENCES submission_intents, amount TEXT NOT NULL);
CREATE TABLE audit(seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL);
CREATE UNIQUE INDEX unique_job ON scheduler_bindings(cluster_id,cluster_epoch,owner,job_id);
CREATE VIEW reservations AS
 SELECT i.intent_id, i.run_instance_id, n.batch_id, n.node_id, i.slots, n.slot_seconds, n.storage_bytes,
        i.terminal_observed=0 AND i.state!='NOT_DISPATCHED' AS active,
        s.intent_id IS NULL AND i.state!='NOT_DISPATCHED' AS budget_reserved
 FROM submission_intents i JOIN nodes n ON i.request_digest=n.request_digest
 LEFT JOIN settlements s USING(intent_id);
CREATE TRIGGER require_node BEFORE INSERT ON submission_intents
 WHEN NOT EXISTS(SELECT 1 FROM nodes WHERE calculation_key=NEW.calculation_key
 AND bundle_key=NEW.bundle_key AND request_digest=NEW.request_digest)
 BEGIN SELECT RAISE(ABORT,'unregistered intent'); END;
CREATE TRIGGER fence_once BEFORE UPDATE OF dispatch_fence ON submission_intents
 WHEN OLD.dispatch_fence=1 BEGIN SELECT RAISE(ABORT,'permanent fence'); END;
PRAGMA user_version=1;
PRAGMA application_id=33001;
"""


def text(value):
    return canonical(value).decode('ascii')


def database(path, create=False):
    safe_path(path)
    for candidate in (path, Path(str(path)+'-journal'), Path(str(path)+'-wal'), Path(str(path)+'-shm')):
        if candidate.exists() or candidate.is_symlink():
            st = candidate.lstat()
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid(), 'LAB_PATH')
    if create:
        write_new(path, b'')
    con = sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, timeout=0.15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA synchronous=FULL')
    con.execute('PRAGMA trusted_schema=OFF')
    return con


def audit(db, now, event, detail):
    db.execute('INSERT INTO audit VALUES(NULL,?,?,?)', (now, event, text(detail)))


class Lab(SubmissionStore):
    """The SQLite schema, CAS, permit and transitions are shared with Step 1-3.

    Isolate path selection from all input profiles. A checkpoint outside the
    SQLite file detects rollback. An interrupted checkpoint requires review.
    """
    @classmethod
    def create(cls, profile):
        check_profile(profile)
        root = Path(tempfile.mkdtemp(prefix='ai-chem-m3e-')).absolute()
        write_new(root/'lab.json', canonical(dict(kind='synthetic-m3e', profile=profile)))
        lab = cls(root)
        with closing(database(lab.path, True)) as db:
            db.executescript(SQL + QUEUE_SQL)
            with db:
                db.execute('INSERT INTO submission_schema_meta VALUES(1,?,?,?,?,0,?)',
                           (*[profile[k] for k in ('cluster_id','cluster_epoch','state_epoch')],
                            profile['expected_owner']['name'], 'step1_3_v1'))
                db.execute('INSERT INTO submission_profiles VALUES(?,?,?)',
                           (profile['id'], profile['revision'], digest('submission-profile-v1', profile)))
        lab.checkpoint()
        return lab

    def __init__(self, root):
        self.root = safe_path(Path(root).absolute())
        st = self.root.stat()
        require(self.root.parent == Path(tempfile.gettempdir()).absolute()
                and re.fullmatch(r'ai-chem-m3e-[a-z0-9_]{8}', self.root.name)
                and st.st_uid == os.getuid() and not st.st_mode & 0o077, 'NOT_SIMULATION_ROOT')
        marker = loads(read_small(self.root/'lab.json'))
        require(marker['kind'] == 'synthetic-m3e', 'NOT_SIMULATION_ROOT')
        self.profile = marker['profile']
        check_profile(self.profile)
        self.state = self.root/'state'
        self.lock = self.root/'lock'
        self.ledger = self.lock/'dispatch_fences'
        self.path = self.root/'controller.sqlite3'
        self.anchor = self.root/'checkpoint'
        self.now = 0

    def _now(self):
        return self.now

    def _new_identity(self, plan):
        return tuple(digest('m3e-'+key, plan.request_digest)[:32] for key in ('intent','run','token'))

    def connect(self, write=False):
        return database(self.path)

    def initialize(self):
        # Never implicitly replace a missing or stale DB.
        self.guard()

    def checkpoint(self):
        temp = self.root/'checkpoint.new'
        write_new(temp, canonical(dict(profile=fingerprint(self.profile), db=inspect(self.path))))
        os.replace(temp, self.anchor)
        fsync_dir(self.root)

    @contextmanager
    def transaction(self):
        with closing(self.connect(True)) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db
        self.checkpoint()

    def guard(self, allow_paused=False):
        p = self.profile
        require(read_small(self.root/'lab.json') == canonical(dict(kind='synthetic-m3e', profile=p)),
                'LAB_PROFILE_CHANGED')
        with closing(self.connect()) as db:
            require(db.execute('PRAGMA application_id').fetchone()[0] == 33001
                    and db.execute('PRAGMA user_version').fetchone()[0] == 1, 'LAB_SCHEMA')
            require(db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
                    and not db.execute('PRAGMA foreign_key_check').fetchall(), 'DB_INTEGRITY')
            meta = db.execute('SELECT * FROM submission_schema_meta').fetchall()
            require(len(meta) == 1 and meta[0]['version'] == 1
                    and all(meta[0][k] == p[k] for k in ('cluster_id','cluster_epoch','state_epoch'))
                    and meta[0]['owner'] == p['expected_owner']['name'], 'STORE_EPOCH_MISMATCH')
            require(db.execute('SELECT sha256 FROM submission_profiles WHERE id=? AND revision=?',
                               (p['id'], p['revision'])).fetchone()[0] == digest('submission-profile-v1', p),
                    'PROFILE_REVISION_CONFLICT')
        require(loads(read_small(self.anchor)) == dict(profile=fingerprint(p), db=inspect(self.path))
                and not (self.root/'checkpoint.new').exists(), 'STALE_CONTROLLER_DB')

    @contextmanager
    def locked(self):
        with global_lock(self.lock):
            self.guard()
            yield

    def batches(self):
        with closing(self.connect()) as db:
            return [loads(r[0]) for r in db.execute('SELECT body FROM batches ORDER BY batch_id')]

    def register(self, batches, hook=None):
        with self.locked():
            reg = Registry(self.profile)
            for b in self.batches():
                reg.register(b)
            new = []
            for batch in batches:
                if reg.register(batch) == 'REGISTERED':
                    new.append(batch['batch_id'])
            if not new:
                return 'EXISTING'
            entries = reg.snapshot()
            with self.transaction() as db:
                for bid in sorted(new):
                    entry = entries[bid]
                    b = entry['batch']
                    db.execute('INSERT INTO batches VALUES(?,?,?,?,?,?)',
                               (bid, b['revision'], POLICY, b['approval']['approval_id'],
                                b['approval']['plan_sha256'], text(b)))
                    for nid, n in entry['nodes'].items():
                        ids = entry['identities'][nid]
                        cost = demand(n)
                        db.execute('INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?)',
                                   (nid, bid, ids.get('request_id'), ids.get('calculation_key'),
                                    ids.get('bundle_key'), ids.get('request_digest'),
                                    cost['slot_seconds'], cost['storage_bytes']))
                        if hook:
                            hook('registration')
                    for e in b['edges']:
                        db.execute('INSERT INTO edges VALUES(?,?,?)',
                                   (e['parent_node_id'], e['child_node_id'], text(e)))
                    audit(db, self.now, 'REGISTERED', bid)
            return 'REGISTERED'

    def reservations(self):
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute('SELECT * FROM reservations ORDER BY intent_id')]
