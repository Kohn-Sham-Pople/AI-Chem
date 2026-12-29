"""B2 journals use separate application IDs, files and scopes from the B1 slot ledger."""
from contextlib import contextmanager
from dataclasses import asdict
import os
import sqlite3
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import check, compatibility
from .profiles import PRICE_VERSION, Usage
from .security import verify, write_new
from .smoke_policy import (REMAINDER_ID, CountGrant, RehearsalGrant, RiskFixture, RISK_LANES, S2Grant, ManagedGrant, CHECK_LANES, PERSONAL_LANES, RESIDUAL_LANES, KEY_LANES, authorized_plan, STAGES, digest, reservation_basis,
                           reservation_amount, integer, schedule)

DDL = 'CREATE TABLE events(seq INTEGER PRIMARY KEY, body BLOB NOT NULL, seal TEXT NOT NULL)'
APPS = {'offline':0x42424658, 'live':0x42424C56, 's2-offline':0x53324658,
        RISK_LANES[0]:0x42344131, RISK_LANES[1]:0x42344132,
        CHECK_LANES[0]:0x42344231, CHECK_LANES[1]:0x42344232,
        PERSONAL_LANES[0]:0x42345031, PERSONAL_LANES[1]:0x42345032, PERSONAL_LANES[2]:0x42345033,
        RESIDUAL_LANES[0]:0x42345231, RESIDUAL_LANES[1]:0x42345232, RESIDUAL_LANES[2]:0x42345233,
        KEY_LANES[0]:0x42344B31, KEY_LANES[1]:0x42344B32, KEY_LANES[2]:0x42344B33}


def day(epoch):
    return (epoch+9*3600)//86400  # Korea (UTC+09), not workstation locale


def exposure(row):
    if row['cost_status']=='SETTLED':
        return row['actual_usage_cost']
    return max(row['reserved_maximum_cost'],row.get('actual_usage_cost') or 0)


def verify_s2_count(row):
    check(row['category']=='count' and row['http']==200 and
          row['count_receipt']==digest(dict(**row['binding'],model=row['model'],
              verified_input_tokens=row['verified_input_tokens'],request=row['request'],
              response=row['response_digest'],evidence=row['tariff'])), 'COUNT_RECEIPT')


class History:
    """Append-only events. An interrupted claim is a hold, never a lease."""
    def __init__(self, events):
        self.steps, self.calls, self.tools = [], [], []
        self.ids = set()
        self.results = {}
        self.claims = []
        self.manifest = None
        self.plan = None
        self.last_time = 0
        for event in events:
            self.apply(event)

    @property
    def held(self):
        return bool(self.steps and self.steps[-1]['status'] not in ('PASS','GRADED_PASS','GRADED_FAIL'))

    def apply(self,e):
        kind = e['event']
        if kind=='CLAIM':
            check(not any(s['attempt']==e['attempt'] for s in self.steps),'DUPLICATE')
            check(not self.held and (not self.manifest or self.manifest==e['manifest']), 'CAMPAIGN_HELD')
            check(self.manifest is None or digest(self.plan)==digest(e['plan']), 'APPROVAL_CHANGED')
            self.claims.append(e)
            self.manifest = e['manifest']
            self.plan = e['plan']
            if self.plan.get('policy_id')==REMAINDER_ID:
                from .smoke_policy import REMAINDER_MODELS
                check(tuple(self.plan['models'])==REMAINDER_MODELS and tuple(self.plan['stages'])==('S2',)
                      and len(self.calls)==2*len(self.steps),'RESUME_SCOPE')
            ordered = schedule(self.plan['models'],self.plan['stages'])
            check(len(self.steps)<len(ordered) and ordered[len(self.steps)]==(e['model'],e['stage']),
                  'CAMPAIGN_HELD')
            self.steps.append(dict(model=e['model'],stage=e['stage'],attempt=e['attempt'],
                                   started=e['at'],status='INTERRUPTED_OR_RUNNING'))
        else:
            step = self.steps[-1]
            check(step['attempt']==e['attempt'] and step['status']=='INTERRUPTED_OR_RUNNING','ORDER')
            if kind=='RESERVE':
                check(not self.calls or (self.calls[-1]['cost_status']=='SETTLED'
                                         and not self.calls[-1].get('failure')),'UNSETTLED')
                check(not any(all(row[k]==e[k] for k in ('attempt','key','turn','category'))
                              for row in self.calls), 'DUPLICATE')
                self.calls.append(dict(e,model=step['model'],stage=step['stage'],
                                       reserved_at=e['at'],cost_status='RESERVED',dispatch='NOT_STARTED'))
            elif kind in ('SENDING','RESULT'):
                r = self.calls[-1]
                check(r['attempt']==e['attempt'] and r['seq']==e['seq'], 'ORDER')
                if kind=='SENDING':
                    check(r['cost_status']=='RESERVED','ORDER')
                    r.update(cost_status='USAGE_UNKNOWN',dispatch='POSSIBLE')
                else:
                    check(r['cost_status']=='USAGE_UNKNOWN' and r['dispatch']=='POSSIBLE'
                          and e['seq'] not in self.results, 'ORDER')
                    if e['cost_status']=='SETTLED':
                        amount = e['actual_usage_cost']
                        check(integer(amount,0,r['reserved_maximum_cost']) and
                              amount-r['reserved_maximum_cost']==e['settlement_difference'],'COST')
                        if r['category']=='generation':
                            check(e['usage']['inputs']==r['counted_input_tokens']
                                  and e['usage']['outputs']<=r['bound']['output_ceiling'],'COST')
                        else:
                            check(amount==r['reserved_maximum_cost'] and e['count_receipt'],'COST')
                    else:
                        check(e['cost_status'] in ('USAGE_UNKNOWN','OVER_LIMIT'),'COST')
                        if e['cost_status']=='OVER_LIMIT':
                            check(r['category']=='generation' and e.get('failure') and
                                  (e['actual_usage_cost']>r['reserved_maximum_cost'] or
                                   e['usage']['inputs']>r['bound']['input_ceiling'] or
                                   e['usage']['outputs']>r['bound']['output_ceiling']), 'COST')
                    if 'diagnostic' in e:
                        check(e.get('failure')=='INCOMPATIBLE' and r['category']=='generation','DIAGNOSTIC')
                        compatibility.validate(e['diagnostic'])
                    self.results[e['seq']] = e
                    for key in ('request','response_id','call_id'):
                        value = e.get(key)
                        if value:
                            check((key,value) not in self.ids,'REPLAY')
                            self.ids.add((key,value))
                    r.update(e)
                    if 'usage' in r:
                        check(Usage(**r['usage']).cost(r['model'])==r['actual_usage_cost'],'COST')
            elif kind=='TOOL':
                check(e['call_id']==self.calls[-1].get('call_id'),'CALL_ID')
                self.tools.append(e)
            else:
                if self.plan.get('policy_id')==REMAINDER_ID:
                    check(kind in ('STOP','GRADED_PASS','GRADED_FAIL'),'ORDER')
                    if kind!='STOP' or 'verdict' in e:
                        from .g4_review import replay
                        self.verify_grade(step,e,replay)
                else:
                    check(kind in ('STOP','PASS') and 'verdict' not in e,'ORDER')
                if kind=='PASS':
                    check(self.calls and self.calls[-1]['attempt']==e['attempt']
                          and self.calls[-1]['cost_status']=='SETTLED'
                          and not self.calls[-1].get('failure'),'UNSETTLED')
                step.update(status=kind,reason=e.get('reason'))
        self.last_time = max(self.last_time,e['at'])

    def verify_grade(self,step,event,replay):
        check(len(self.calls)==2*len(self.steps) and not self.tools,'ORDER')
        count,gen = self.calls[-2:]
        verify_s2_count(count)
        check(all(r['attempt']==step['attempt'] and r['dispatch']=='REPLIED' and
                  r['cost_status']=='SETTLED' and not r.get('failure') and r['http']==200
                  and r['binding']==count['binding'] for r in (count,gen)) and
              gen['category']=='generation' and gen['response_status']=='completed'
              and not gen.get('call_id') and not gen['input_difference'] and
              gen['bound']['receipt']==count['count_receipt'],'UNSETTLED')
        v = event['verdict']
        replay(v,gen['binding'])
        check((event['event']==v['evaluation'] and not v['stop_reasons']) or (event['event']=='STOP' and
              v['stop_reasons'] and event['reason']==v['stop_reasons'][0]),'GRADE_CHANGED')
        step['verdict'] = v

    def budget(self, grant, model, category, maximum, now):
        checks = ((grant.total_limit,self.calls),
                  (grant.daily_limit,[r for r in self.calls if day(r['reserved_at'])==day(now)]),
                  (grant.model_limits[grant.models.index(model)],[r for r in self.calls if r['model']==model]))
        from .smoke_policy import CAPACITY_ID
        if type(grant) is ManagedGrant and grant.policy_id in (CAPACITY_ID,REMAINDER_ID):
            from .risk import ESTIMATE
            i = grant.models.index(model)
            from .profiles import MODELS
            pending = tuple(ESTIMATE[MODELS.index(m)] for m in grant.models[i:])
            # Called before reservation and again with the current reservation popped.
            check(len(self.calls)==2*i+(category!='count') and
                  maximum==(0 if category=='count' else pending[0]) and
                  all(cost<=min(cap,grant.request_limit) for cost,cap in zip(pending,grant.model_limits[i:]))
                  and sum(map(exposure,self.calls))+sum(pending)<=min(
                      grant.total_limit,grant.stage_limit,grant.daily_limit),'CAPACITY_BUDGET')
        if type(grant) is RiskFixture:
            carry = (grant.prior_nusd, grant.prior_daily_nusd if day(now)==grant.prior_day else 0,
                     grant.prior_models[grant.models.index(model)])
            checks = tuple((cap-used,rows) for (cap,rows),used in zip(checks,carry))
        if type(grant) in (S2Grant,RiskFixture,ManagedGrant):
            checks += ((grant.stage_limit,self.calls),)
        if type(grant) is RehearsalGrant:
            stage = self.steps[-1]['stage']
            position = grant.stages.index(stage)
            stage_calls = [r for r in self.calls if r['stage']==stage]
            checks += ((grant.stage_limits[position],stage_calls),)
            check(len(stage_calls)<grant.stage_requests[position]
                  and len(checks[1][1])<grant.daily_requests
                  and len(checks[2][1])<grant.requests_per_model, 'REQUEST_LIMIT')
        check(integer(maximum,0,grant.request_limit) and
              all(sum(map(exposure,rows))+maximum<=cap for cap,rows in checks),'BUDGET')
        cap = grant.max_counts if category=='count' else grant.max_generations
        check(len(self.calls)<grant.max_requests and
              sum(r['category']==category for r in self.calls)<cap,'REQUEST_LIMIT')


class Journal:
    def __init__(self, root, context, create=False, *, readonly=False):
        check(not (readonly and create),'READ_ONLY')
        self.readonly = readonly
        self.root, self.context = root, context
        self.app = APPS[root.name]
        self.simulated = root.name in ('offline','s2-offline',*RISK_LANES)
        self.path = root/'b2-smoke.sqlite3'
        verify(root,directory=True,root=True)
        if create:
            write_new(self.path,b'')
            with self.tx(init=True) as db:
                db.execute(DDL)
                db.execute(f'PRAGMA application_id={self.app}')
                db.execute('PRAGMA user_version=1')
                self.append(db,dict(event='INIT',context=context,installation=uuid4().hex,
                                    lane=root.name,sentinel=uuid4().hex))
        self.read()

    def private(self, *, before_lock=False):
        verify(self.root,directory=True,root=True)
        verify(self.path)
        for suffix in ('-journal','-wal','-shm'):
            file = self.path.with_name(self.path.name+suffix)
            if os.path.lexists(file):
                try:
                    verify(file)
                except FileNotFoundError:
                    # A competing SQLite COMMIT unlinks its rollback journal.
                    # Only tolerate confirmed disappearance before the write lock.
                    if (not before_lock or self.readonly or suffix!='-journal'
                            or os.path.lexists(file)):
                        raise

    @contextmanager
    def tx(self,init=False):
        self.private(before_lock=True)
        if self.readonly:
            check(not init and not any(os.path.lexists(str(self.path)+s)
                                       for s in ('-journal','-wal','-shm')), 'BUSY')
        mode = 'ro' if self.readonly else 'rw'
        db = sqlite3.connect(self.path.as_uri()+'?mode='+mode,uri=True,timeout=1,isolation_level=None)
        try:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA synchronous=FULL')
            if self.readonly:
                db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN')
            else:
                db.execute('BEGIN IMMEDIATE')
                self.private()
            if not init:
                check(db.execute('PRAGMA application_id').fetchone()==(self.app,) and
                      db.execute('PRAGMA user_version').fetchone()==(1,) and
                      db.execute('SELECT sql FROM sqlite_master').fetchall()==[(DDL,)] and
                      db.execute('PRAGMA quick_check').fetchall()==[('ok',)], 'CORRUPT')
            yield db
            self.private()
            db.commit()
        finally:
            db.close()

    def append(self, db, event):
        last = db.execute('SELECT seq,seal FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        seq,prev = last or (0,'')
        raw = canonical(event)
        db.execute('INSERT INTO events VALUES(?,?,?)',(seq+1,raw,sha256(prev.encode()+raw)))

    def replay(self, db):
        events,prev = [],''
        for seq,raw,seal in db.execute('SELECT * FROM events ORDER BY seq'):
            check(seq==len(events)+1 and sha256(prev.encode()+raw)==seal, 'CORRUPT')
            events.append(loads(raw))
            prev=seal
        check(events and events[0]['event']=='INIT' and events[0]['context']==self.context
              and events[0]['lane']==self.root.name,'JOURNAL_SCOPE')
        sentinel = events[0].get('sentinel')
        check(type(sentinel) is str and len(sentinel)==32 and
              all(c in '0123456789abcdef' for c in sentinel),'SENTINEL')
        h = History(events[1:])
        h.sentinel = digest(events[0])
        h.installation = events[0]['installation']
        h.tip = prev
        return h

    def read(self):
        with self.tx() as db:
            return self.replay(db)

    def record(self, event, attempt, now, *, grant=None, **values):
        check(not self.readonly, 'READ_ONLY')
        with self.tx() as db:
            h = self.replay(db)
            if event=='RESULT' and values['seq'] in h.results:
                # Only an identical redelivery is a no-op. Never replace a hold.
                prior = h.results[values['seq']]
                check(canonical(prior)==canonical(dict(event=event,attempt=attempt,
                                                       at=prior['at'],**values)), 'REPLAY')
                return prior
            if grant is not None:
                tariffs = grant.verify(self.context,now,self.simulated)
                if type(grant) in (S2Grant,RiskFixture,ManagedGrant):
                    lane = grant.lane if type(grant) in (RiskFixture,ManagedGrant) else ('s2-offline' if self.simulated else 'live')
                    check(self.root.name==lane,'PILOT_SCOPE')
                    if not h.steps:
                        check(h.tip==grant.initial_tip,'AUDIT_CHANGED')
                    if event=='CLAIM':
                        check(not h.held,'CAMPAIGN_HELD')
                        check(len(h.calls)==2*len(h.steps),'ORDER')
                    elif event in ('PASS','GRADED_PASS','GRADED_FAIL'):
                        check(len(h.calls)==2*len(h.steps) and not h.tools,'ORDER')
                else:
                    check(self.root.name not in ('s2-offline',*RISK_LANES,*CHECK_LANES,*PERSONAL_LANES,*RESIDUAL_LANES,*KEY_LANES),'PILOT_SCOPE')
                if type(grant) in (CountGrant,RehearsalGrant,S2Grant,RiskFixture,ManagedGrant):
                    check(grant.journal_id==h.installation, 'INSTALLATION_CHANGED')
                manifest = digest([asdict(grant),[asdict(t) for t in tariffs]])
                check(now>=h.last_time and (not h.steps or
                      now<h.steps[0]['started']+grant.duration),'EXPIRED')
                if event=='CLAIM':
                    todo = schedule(grant.models,grant.stages)
                    check(not h.held and len(h.steps)<len(todo) and
                          (values['model'],values['stage'])==todo[len(h.steps)],'CAMPAIGN_HELD')
                    # No approval file or identifier in the journal, just its digest and public limits.
                    limits = asdict(grant)
                    del limits['approval_id']
                    values.update(manifest=manifest,approval=grant.fingerprint,plan=limits)
                else:
                    check(h.manifest==manifest,'APPROVAL_CHANGED')
                    if event=='RESERVE':
                        current = h.steps[-1]
                        grant.permits(values['category'],current['stage'])
                        if type(grant) in (S2Grant,RiskFixture,ManagedGrant):
                            check(len(h.calls)<grant.max_requests,'REQUEST_LIMIT')
                            expected_request = authorized_plan(grant)[len(h.calls)]
                            check(current['stage']=='S2' and expected_request['model']==current['model']
                                  and expected_request['case']==values['key']
                                  and expected_request['category']==values['category']
                                  and values['turn']==1 and expected_request['binding']==values['binding'],
                                  'COUNT_BINDING')
                        if type(grant) is CountGrant:
                            from .smoke_wire import reviewed_binding
                            check(values['turn']==1 and values['key']=='G4'
                                  and values['binding']==reviewed_binding(current['model']),
                                  'COUNT_BINDING')
                        row = tariffs[grant.models.index(current['model'])]
                        check(values['tariff']==digest(asdict(row)) and values['price_version']==PRICE_VERSION
                              and values['key'] in STAGES[current['stage']] and
                              integer(values['turn'],1,7) and values['binding'].get('common'),'COUNT_BINDING')
                        bound = values['bound']
                        expected = row.count_fee
                        if values['category']=='generation':
                            n = values['counted_input_tokens']
                            check(integer(n,1,grant.input_limit),'INPUT_LIMIT')
                            basis,cap = reservation_basis(grant,row,n,self.simulated,now)
                            check(bound['basis']==basis
                                  and cap==bound['input_ceiling'] and grant.output_limit==bound['output_ceiling'],
                                  'BOUND_UNVERIFIED')
                            expected = reservation_amount(grant,current['model'],cap,grant.output_limit,self.simulated)
                        check(integer(values['reserved_maximum_cost'],expected,expected)
                              and bound['maximum']==expected,'COST')
                        h.budget(grant,h.steps[-1]['model'],values['category'],
                                 values['reserved_maximum_cost'],now)
                        if values['category']=='generation':
                            check(h.calls and h.calls[-1]['category']=='count','COUNT_BINDING')
                            prev = h.calls[-1]
                            if type(grant) in (S2Grant,RiskFixture,ManagedGrant):
                                verify_s2_count(prev)
                            check(prev['input_count_source']==('SYNTHETIC' if self.simulated else
                                                               'RESPONSE_INPUT_TOKENS')
                                  and prev['attempt']==attempt and prev['cost_status']=='SETTLED'
                                  and prev['count_receipt']==values['bound']['receipt']
                                  and prev['verified_input_tokens']==values['counted_input_tokens']
                                  and all(prev[k]==values[k] for k in ('key','turn','binding','tariff')),
                                  'COUNT_BINDING')
                        values['seq'] = len(h.calls)+1
                    if event=='SENDING':
                        grant.permits(h.calls[-1]['category'],h.steps[-1]['stage'])
                        check(day(h.calls[-1]['at'])==day(now),'DAY_CHANGED')
                        if type(grant) in (S2Grant,RiskFixture,ManagedGrant) and h.calls[-1]['category']=='generation':
                            verify_s2_count(h.calls[-2])
            else:
                check(event in ('RESULT','TOOL','STOP'), 'APPROVAL_REQUIRED')
            entry = dict(event=event,attempt=attempt,at=now,**values)
            h.apply(entry)
            self.append(db,entry)
            return entry
