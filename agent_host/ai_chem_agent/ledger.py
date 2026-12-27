"""Private Agent database. A slot is claimed once, including across processes."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import os
from pathlib import Path
import re
import sqlite3
import uuid

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import check
from .bounds import Basis, reservation
from .profiles import MODELS, OUTPUT, Usage
from .provider import HOLDS
from .security import create_private, verify

APP = 0x45494332
VERSION = 101  # B1 format. Schema 1 is read only with the C2-A code.
NAME = 'ei-c2-offline.sqlite3'
DDL = (
    'CREATE TABLE policy(id INTEGER PRIMARY KEY CHECK(id=1), limits BLOB NOT NULL)',
    'CREATE TABLE campaigns(id TEXT PRIMARY KEY, manifest BLOB NOT NULL, digest TEXT NOT NULL)',
    '''CREATE TABLE slots(id TEXT PRIMARY KEY, campaign TEXT NOT NULL REFERENCES campaigns,
       model TEXT NOT NULL, round INTEGER NOT NULL, question TEXT NOT NULL,
       session TEXT UNIQUE, attempt TEXT UNIQUE, result BLOB, digest TEXT,
       UNIQUE(campaign,model,round,question))''',
    '''CREATE TABLE charges(id TEXT PRIMARY KEY, slot TEXT NOT NULL REFERENCES slots, seq INTEGER NOT NULL,
       day INTEGER NOT NULL, bound INTEGER NOT NULL, maximum INTEGER NOT NULL, state TEXT NOT NULL,
       amount INTEGER NOT NULL, usage BLOB, response TEXT UNIQUE, request TEXT UNIQUE,
       UNIQUE(slot,seq))''',
    'CREATE TABLE holds(campaign TEXT PRIMARY KEY REFERENCES campaigns, reason TEXT NOT NULL)',
    '''CREATE TABLE pricing(charge TEXT PRIMARY KEY REFERENCES charges, snapshot BLOB NOT NULL,
       digest TEXT NOT NULL, unpriced_usage BLOB)''',
    'CREATE TABLE bindings(call_digest TEXT PRIMARY KEY, slot TEXT NOT NULL REFERENCES slots)',
    '''CREATE TABLE trace(charge TEXT PRIMARY KEY REFERENCES charges, tool TEXT, arguments TEXT,
       result TEXT, evidence BLOB, draft TEXT, call TEXT, turn TEXT, elapsed_ns INTEGER NOT NULL)''',
)
UNCERTAIN = ('DISPATCH_STARTED', 'USAGE_UNKNOWN')


@dataclass(frozen=True)
class Caps:
    total: int = 0
    daily: int = 0
    per_model: tuple = ()
    per_campaign: int = None

    def check(self):
        check(self.per_campaign is None or type(self.per_campaign) is int
              and 0 <= self.per_campaign <= 10**15, 'CAPS')
        check(type(self.per_model) is tuple and len(self.per_model) in (0,len(MODELS))
              and all(type(x) is int and 0 <= x <= 10**15
                      for x in (self.total, self.daily, *self.per_model)), 'CAPS')


def _private(root):
    verify(root, directory=True, root=True)
    for name in (NAME, NAME+'-journal', NAME+'-shm', NAME+'-wal'):
        try:
            verify(root/name)
        except FileNotFoundError:
            # A competing SQLite transaction may have removed its journal.
            if name == NAME:
                raise


class Ledger:
    @classmethod
    def create(cls, root, caps):
        caps.check()
        root = Path(root)
        create_private(root)
        path = root/NAME
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        _private(root)
        db = sqlite3.connect(path)
        try:
            db.execute('BEGIN IMMEDIATE')
            for statement in DDL:
                db.execute(statement)
            db.execute(f'PRAGMA application_id={APP}')
            db.execute(f'PRAGMA user_version={VERSION}')
            db.execute('INSERT INTO policy VALUES(1,?)', (canonical(asdict(caps)),))
            db.commit()
        finally:
            db.close()
        return cls(root, caps)

    def __init__(self, root, caps, timeout=2):
        caps.check()
        self.root, self.caps, self.timeout = Path(root), caps, timeout
        with self.tx() as db:
            check(db.execute('PRAGMA quick_check').fetchall()[0][0] == 'ok'
                  and not db.execute('PRAGMA foreign_key_check').fetchone(), 'CORRUPT')
            for row in db.execute('SELECT * FROM charges JOIN slots ON charges.slot=slots.id'):
                self._pricing(db,row)
                state = row['state']
                check(state in (*UNCERTAIN,'RESERVED','CANCELLED_BEFORE_SEND','SETTLED','OVER_LIMIT'),
                      'CORRUPT')
                if state in ('SETTLED','OVER_LIMIT'):
                    use = Usage(**loads(row['usage']))
                    amount = use.cost(row['model'])
                    check((state == 'OVER_LIMIT') == self._over(row, use, amount), 'CORRUPT')
                else:
                    check(row['usage'] is None, 'CORRUPT')
                    amount = 0 if state == 'CANCELLED_BEFORE_SEND' else row['maximum']
                check(amount == row['amount'], 'CORRUPT')

    @staticmethod
    def _pricing(db,row):
        price = db.execute('SELECT snapshot,digest FROM pricing WHERE charge=?',(row['id'],)).fetchone()
        check(price and sha256(price[0])==price[1], 'CORRUPT')
        basis = Basis(**loads(price[0])['basis'])
        record = reservation(row['model'],basis)
        # A different tariff requires a separate ledger. Never reprice history.
        check(canonical(record)==price[0] and row['bound']==basis.synthetic_byte_count
              and row['maximum']==record['reserved_cost_nusd'], 'PRICE_VERSION')

    @contextmanager
    def tx(self):
        _private(self.root)
        path = self.root/NAME
        with path.open('rb') as source:
            header = source.read(72)
        check(header.startswith(b'SQLite format 3\0') and int.from_bytes(header[68:72], 'big') == APP,
              'SCHEMA')
        db = sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, timeout=self.timeout, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            schema = {r[0] for r in db.execute('SELECT sql FROM sqlite_master WHERE sql IS NOT NULL')}
            check(schema == set(DDL) and db.execute('PRAGMA user_version').fetchone()[0] == VERSION
                  and db.execute('SELECT limits FROM policy').fetchone()[0] == canonical(asdict(self.caps)),
                  'SCHEMA')
            yield db
            _private(self.root)
            db.commit()
        finally:
            db.close()

    def plan(self, campaign, manifest, slots, create=False):
        check(re.fullmatch(r'[a-z][a-z0-9-]{0,39}', campaign), 'CAMPAIGN')
        raw = canonical(manifest)
        with self.tx() as db:
            row = db.execute('SELECT manifest,digest FROM campaigns WHERE id=?', (campaign,)).fetchone()
            if not row:
                check(create, 'NO_PLAN')
                db.execute('INSERT INTO campaigns VALUES(?,?,?)', (campaign, raw, sha256(raw)))
                db.executemany('INSERT INTO slots(id,campaign,model,round,question) VALUES(?,?,?,?,?)',
                               [(key,campaign,*slot) for key,slot in slots.items()])
            else:
                check(tuple(row) == (raw,sha256(raw)), 'MANIFEST')
            stored = db.execute('SELECT id,model,round,question FROM slots WHERE campaign=?', (campaign,))
            check({r[0]:tuple(r)[1:] for r in stored} == slots, 'MANIFEST')

    def held(self, campaign):
        with self.tx() as db:
            row = db.execute('SELECT reason FROM holds WHERE campaign=?',(campaign,)).fetchone()
            return row[0] if row else None

    @staticmethod
    def _hold(db,slot,reason):
        check(reason in HOLDS, 'HOLD_REASON')
        db.execute('INSERT OR IGNORE INTO holds SELECT campaign,? FROM slots WHERE id=?',
                   (reason,slot))

    def hold(self,attempt,reason):
        with self.tx() as db:
            self._hold(db,db.execute('SELECT id FROM slots WHERE attempt=?',(attempt,)).fetchone()[0],reason)

    def claim(self, slot, session):
        attempt = uuid.uuid4().hex
        with self.tx() as db:
            changed = db.execute('UPDATE slots SET attempt=?,session=? WHERE id=? AND attempt IS NULL '
                                 'AND campaign NOT IN (SELECT campaign FROM holds)',
                                 (attempt,session,slot)).rowcount
        return attempt if changed else None

    def reserve(self, attempt, seq, day, bound):
        check(type(day) is int and day >= 0 and type(seq) is int and 1 <= seq <= 7, 'ORDER')
        with self.tx() as db:
            row = db.execute('SELECT id,model,campaign FROM slots WHERE attempt=? AND result IS NULL',
                             (attempt,)).fetchone()
            check(row, 'CLAIM')
            slot, model, campaign = row
            check(not db.execute('SELECT 1 FROM holds WHERE campaign=?',(campaign,)).fetchone(),
                  'CAMPAIGN_HELD')
            prior = db.execute('SELECT state FROM charges WHERE slot=?', (slot,)).fetchall()
            check(len(prior) == seq-1 and all(r[0]=='SETTLED' for r in prior), 'ORDER')
            # Direct offline ledger tests may supply just a synthetic byte count.
            basis = Basis('SYNTHETIC', None, bound) if type(bound) is int else bound
            record = reservation(model,basis)
            bound, amount = basis.synthetic_byte_count, record['reserved_cost_nusd']
            snapshot = canonical(record)
            if self.caps.per_campaign is not None:
                used = db.execute('SELECT coalesce(sum(amount),0) FROM charges JOIN slots '
                                  'ON slots.id=charges.slot WHERE campaign=?',(campaign,)).fetchone()[0]
                check(used + amount <= self.caps.per_campaign, 'BUDGET')
            total, daily, subtotal, over = db.execute('''
                SELECT coalesce(sum(amount),0), sum(CASE WHEN day=? THEN amount ELSE 0 END),
                       sum(CASE WHEN model=? THEN amount ELSE 0 END), max(state='OVER_LIMIT')
                FROM charges JOIN slots ON slots.id=charges.slot''', (day,model)).fetchone()
            check(not over, 'OVER_LIMIT')
            check(total+amount <= self.caps.total and (daily or 0)+amount <= self.caps.daily
                  and (not self.caps.per_model or
                       (subtotal or 0)+amount <= self.caps.per_model[MODELS.index(model)]), 'BUDGET')
            key = uuid.uuid4().hex
            db.execute('INSERT INTO charges(id,slot,seq,day,bound,maximum,state,amount) VALUES(?,?,?,?,?,?,?,?)',
                       (key,slot,seq,day,bound,amount,'RESERVED',amount))
            db.execute('INSERT INTO pricing VALUES(?,?,?,NULL)',(key,snapshot,sha256(snapshot)))
            return key

    def _move(self, key, old, new):
        with self.tx() as db:
            cost = '0' if new == 'CANCELLED_BEFORE_SEND' else 'amount'
            changed = db.execute(f'UPDATE charges SET state=?,amount={cost} WHERE id=? AND state=?',
                                 (new,key,old)).rowcount
            check(changed or db.execute(
                'SELECT 1 FROM charges WHERE id=? AND state=?', (key,new)).fetchone(), 'TRANSITION')

    def start(self, key):
        with self.tx() as db:
            check(not db.execute("SELECT 1 FROM charges WHERE state='OVER_LIMIT'").fetchone(), 'OVER_LIMIT')
            check(not db.execute('SELECT 1 FROM charges c JOIN slots s ON c.slot=s.id '
                                 'JOIN holds h ON h.campaign=s.campaign WHERE c.id=?',(key,)).fetchone(),
                  'CAMPAIGN_HELD')
            changed = db.execute("UPDATE charges SET state='DISPATCH_STARTED' "
                                 "WHERE id=? AND state='RESERVED'", (key,)).rowcount
            check(changed == 1, 'TRANSITION')

    def bind_call(self, key, call_id):
        digest = sha256(call_id.encode())
        with self.tx() as db:
            charge = db.execute("SELECT slot FROM charges WHERE id=? AND state='SETTLED'",(key,)).fetchone()
            check(charge, 'TRANSITION')
            db.execute("INSERT OR IGNORE INTO bindings VALUES(?,?)", (digest,charge[0]))
            bound = db.execute("SELECT slot FROM bindings WHERE call_digest=?", (digest,)).fetchone()
            check(bound[0] == charge[0], 'REPLAY')

    def cancel(self, key):
        self._move(key,'RESERVED','CANCELLED_BEFORE_SEND')

    def unknown(self, key, observed=None, hold=None):
        with self.tx() as db:
            row = db.execute('SELECT slot,state FROM charges WHERE id=?',(key,)).fetchone()
            check(row and row['state'] in UNCERTAIN, 'TRANSITION')
            if hold:
                self._hold(db,row['slot'],hold)
            if observed is not None:
                check(type(observed) is Usage, 'USAGE_UNKNOWN')
                raw = canonical(asdict(observed))
                old = db.execute('SELECT unpriced_usage FROM pricing WHERE charge=?',(key,)).fetchone()
                check(old and old[0] in (None,raw), 'CONFLICT')
                db.execute('UPDATE pricing SET unpriced_usage=? WHERE charge=?',(raw,key))
            db.execute("UPDATE charges SET state='USAGE_UNKNOWN' WHERE id=?",(key,))

    @staticmethod
    def _over(row, usage, amount):
        return amount > row['maximum'] or usage.inputs > row['bound'] or usage.outputs > OUTPUT

    def settle(self, key, usage, response, request, hold=None):
        check(type(usage) is Usage, 'USAGE_UNKNOWN')
        binding = (canonical(asdict(usage)), sha256(response.encode()), sha256(request.encode()))
        with self.tx() as db:
            row = db.execute('SELECT charges.*,model FROM charges JOIN slots ON slots.id=charges.slot '
                             'WHERE charges.id=?', (key,)).fetchone()
            check(row, 'TRANSITION')
            self._pricing(db,row)
            if hold:
                self._hold(db,row['slot'],hold)
            if row['state'] in ('SETTLED','OVER_LIMIT'):
                check(tuple(row[k] for k in ('usage','response','request')) == binding, 'CONFLICT')
                return row['state']
            check(row['state'] in UNCERTAIN, 'TRANSITION')
            amount = usage.cost(row['model'])
            state = 'OVER_LIMIT' if self._over(row, usage, amount) else 'SETTLED'
            db.execute('UPDATE charges SET state=?,amount=?,usage=?,response=?,request=? WHERE id=?',
                       (state,amount,*binding,key))
            return state

    def trace(self, key, turn, elapsed_ns, tool=None, args=None, reply=None, call=None):
        ev = [e['ref'] for e in reply.get('evidence', [])] if reply else []
        draft = reply.get('data', {}).get('draft_ref') if reply else None
        with self.tx() as db:
            db.execute('INSERT INTO trace VALUES(?,?,?,?,?,?,?,?,?)', (
                key, tool, sha256(canonical(args)), sha256(canonical(reply)), canonical(ev),
                draft, sha256(call.encode()) if call else None, turn, elapsed_ns))

    def finish(self, attempt, result):
        raw = canonical(result)
        with self.tx() as db:
            check(db.execute('UPDATE slots SET result=?,digest=? WHERE attempt=? AND result IS NULL',
                             (raw,sha256(raw),attempt)).rowcount == 1, 'DUPLICATE')

    def rows(self, campaign):
        with self.tx() as db:
            data = db.execute('SELECT * FROM slots WHERE campaign=? ORDER BY model,round,question',
                              (campaign,)).fetchall()
            for row in data:
                check(row['digest'] == (sha256(row['result']) if row['result'] else None), 'CORRUPT')
            return data

    def exposure(self):
        with self.tx() as db:
            reserved, settled, unresolved = db.execute('''
                SELECT coalesce(sum(CASE WHEN state='RESERVED' THEN amount ELSE 0 END),0),
                       coalesce(sum(CASE WHEN state IN ('SETTLED','OVER_LIMIT') THEN amount ELSE 0 END),0),
                       coalesce(sum(CASE WHEN state IN ('DISPATCH_STARTED','USAGE_UNKNOWN')
                                         THEN amount ELSE 0 END),0) FROM charges''').fetchone()
        return dict(reserved_cost=reserved, settled_cost=settled, unresolved_cost=unresolved)

    def totals(self, by='state'):
        column = dict(state='state', model='model', campaign='campaign', day='day', question='slot')[by]
        with self.tx() as db:
            return {r[0]:r[1] for r in db.execute(
                f'SELECT {column},sum(amount) FROM charges JOIN slots ON slots.id=charges.slot GROUP BY {column}')}
