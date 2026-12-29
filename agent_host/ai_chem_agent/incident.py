"""Read the consumed B3.1 chain without loading a grant, invoking the old code or writing to it."""
from dataclasses import asdict
import os
from types import SimpleNamespace

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from . import account, check, key_limit, operations as ops, personal, s2
from .profiles import MODELS, PRICE_VERSION, maximum
from .security import verify, write_new
from .smoke_policy import digest, integer, scope, tariff
from .smoke_store import Journal

TREE = '73975fa7986faa4166d07bcebc7dc60b3d5ebdf8'
REPORT = 's2-66f6e5442cda81c351fd5324.json'
CODE = 'e6d8f6980626976dadd64547961931447ad3bb6d70b2613dedb8a60960d71808'
REASON = 'LEGACY_INCOMPATIBLE_UNRESOLVED'
EVENTS = ['INIT','CLAIM','RESERVE','SENDING','RESULT','RESERVE','SENDING','RESULT','STOP']


def context():
    ctx = scope(ops.B32_PARENT)
    ctx.update(policy='ei-c2-b4-b31-1',code=CODE)
    check(digest(ctx)=='9a0585baec7fc8a66e730ec31dfd59b92623daa1cc31d2d0556f0e2e7008724c',
          'PRIOR_RELEASE')
    return ctx


class Archive:
    """Only the read interface used by the decision and observation verifiers."""
    residual = True
    choice_policy = key_limit

    def __init__(self,state,realm,at):
        self.state,self.io,self.at = state,SimpleNamespace(realm=realm),at
        self.cache = {}

    def now(self):
        return self.at

    def exists(self,name):
        return os.path.lexists(self.state/('s2-'+name))

    def load(self,name):
        if name not in self.cache:
            check(self.exists(name),'PRIOR_DECISION_MISSING')
            self.cache[name] = ops.read_record(self.state/('s2-'+name))
        return self.cache[name]


def consumed(db,h,b,state,realm,details=None):
    """Historical validity at claim time, never validity for a future send."""
    at = h.steps[0]['started']
    archive = Archive(state,realm,at)
    release = archive.load('release')
    policy = key_limit.policy()
    lane = db.root.name
    binding = ops.release_binding(db.context,b,h,realm,lane,True,True,True)
    check(set(release)=={'binding','at'} and integer(release['at'],account.MIN_TIME,at)
          and release['binding']==binding,'PRIOR_BINDING')
    ticket = archive.load('issue')
    check(integer(ticket['start'],release['at'],at),'PRIOR_ISSUE')
    archive.at = ticket['start']
    count,revision,record = personal.current(archive)
    form,facts = key_limit.assess(record,binding,archive.at,())
    check(facts['reviewable'] and facts['account_eligible'],'PRIOR_OBSERVATION')
    key_limit.check_history(archive,count,record['values'])
    form['revision'] = revision
    _,fingerprint = ops.verify_chain(archive,ticket,form,facts,policy,6,at)
    fields = ops.managed_plan(db.context,b,h,ticket,policy,lane,fingerprint,at)
    check(canonical(fields)==canonical(h.plan),'PRIOR_PLAN')
    original = dict(fields,approval_id=ticket['id'])
    rows = [asdict(tariff(model,at,False)) for model in MODELS]
    check(not archive.exists('decision-7') and h.manifest==digest([original,rows]) and h.claims[0]['approval']==digest(original)
          and archive.load('consumed')==dict(run=digest(original)),'PRIOR_CONSUMPTION')
    if details is not None:
        values = record['values']
        details.update(target={k:values[k] for k in personal.TARGET},month=values['key_limit']['month'])
    return digest(archive.cache)


def verify_calls(h,report):
    check(len(h.steps)==len(h.claims)==1 and h.steps[0]['status']=='STOP'
          and h.steps[0]['reason']=='INCOMPATIBLE' and h.held and len(h.calls)==2
          and report['disposition']=='HOLD','PRIOR_SEQUENCE')
    count,gen = h.calls
    model = MODELS[0]
    for seq,(row,ms) in enumerate(((count,3469),(gen,4140)),1):
        check(row['seq']==seq and row['model']==model and row['dispatch']=='REPLIED'
              and row['http']==200 and row['latency_ms']==ms and account.pin(row['request'])
              and account.pin(row['response_digest']) and row['price_version']==PRICE_VERSION
              and row['tariff']==digest(asdict(tariff(model,row['reserved_at'],False))),
              'PRIOR_EXCHANGE')
    check(count['input_count_source']=='RESPONSE_INPUT_TOKENS' and count['verified_input_tokens']==349
          and count['cost_status']=='SETTLED' and not count.get('failure')
          and count['bound']==dict(basis='COUNT_TARIFF',maximum=0)
          and count['reserved_maximum_cost']==count['actual_usage_cost']==0,'PRIOR_COUNT')
    amount = maximum(model,8192,1024)
    check(gen['bound']==dict(basis='MANAGED_G_ESTIMATE',maximum=amount,input_ceiling=8192,
                             output_ceiling=1024,receipt=count['count_receipt'])
          and gen['counted_input_tokens']==349 and gen['cost_status']=='USAGE_UNKNOWN'
          and gen['failure']=='INCOMPATIBLE' and gen['reserved_maximum_cost']==amount==2560000
          and not {'response_status','usage','actual_usage_cost','diagnostic','response_id',
                   'service_tier','billed_input_tokens','settlement_difference'} & gen.keys(),
          'PRIOR_GENERATION')
    totals = report['totals']
    check(totals['external_bill']=='NOT_VERIFIED' and totals['unresolved']==1
          and totals['settled_nusd']==0 and totals['reserved_nusd']==totals['pending_nusd']
          ==totals['exposure_nusd']==totals['unknown_exposure_nusd']==amount,'PRIOR_EXPOSURE')
    return dict(disposition='HOLD',failure='INCOMPATIBLE',diagnosis=REASON,
                cost_status='USAGE_UNKNOWN',accounting='UNKNOWN_EXPOSURE',unresolved=1,
                exposure_nusd=amount,settled_nusd=0,external_bill='NOT_VERIFIED',
                previous_requests=2,verified_input_tokens=349,automatic_retry=False)


def replay(db,b,state,before,report_digest,*,details=None):
    check(type(db) is Journal and db.readonly and db.root.name=='live'
          and db.context==context() and b.tree==TREE and state==db.root.parent/'state','PRIOR_SCOPE')
    return _verify(db,b,state,before,report_digest,'WINDOWS',details)


def _verify(db,b,state,before,report_digest,realm,details=None):
    check(db.readonly,'READ_ONLY')
    check((realm=='WINDOWS' and db.root.name=='live') or
          (realm=='ISOLATED' and db.root.name in ops.KEY_LANES),'PRIOR_SCOPE')
    with db.tx() as connection:
        h = db.replay(connection)
        events = [loads(body) for body, in connection.execute('SELECT body FROM events ORDER BY seq')]
    check(before['audit_tip']==h.sentinel and before['lane']==db.root.name
          and not before['steps'] and not before['requests']
          and before['totals']['total_provider_requests']==before['totals']['unresolved']==0,
          'PRIOR_INITIAL_TIP')
    check(h.steps and h.tip!=h.sentinel,'PRIOR_LIVE_EMPTY')
    check([e['event'] for e in events]==EVENTS and
          all(e['attempt']==h.steps[0]['attempt'] for e in events[1:]),'PRIOR_SEQUENCE')
    report = s2.review(db)
    check(h.tip==report['audit_tip'],'AUDIT_CHANGED')
    summary = verify_calls(h,report)
    authority = consumed(db,h,b,state,realm,details)
    check(not any('diagnostic' in e for e in events),'PRIOR_SEQUENCE')
    check(all(integer(e['at'],h.plan['not_before'],h.plan['expires']-1)
              for e in events[1:] if e['event'] in ('CLAIM','RESERVE','SENDING'))
          and all(a['at']<=z['at'] for a,z in zip(events[1:],events[2:])), 'PRIOR_TIME')
    if details is not None:
        check(events[6]['seq']==events[7]['seq']==2,'PRIOR_SEQUENCE')
        details.update(sent=events[6]['at'],reply=events[7]['at'],request=h.calls[1]['request'],
                       inputs=summary['verified_input_tokens'],reserved=summary['exposure_nusd'],
                       tariff=h.calls[1]['tariff'],tip=h.tip)
    return dict(summary,offline_report='VERIFIED',consumption='VERIFIED',
                source_digest=digest([report_digest,b.receipts,h.sentinel,h.tip,authority]))


def attach(root,prior,create=False):
    """One sealed view, never a balance increment or a new live journal entry."""
    check(root.name==ops.RECOVERY_ROOT and prior['release']==ops.B32_PARENT
          and prior['report']==REPORT and prior['incident']['diagnosis']==REASON,'PRIOR_SCOPE')
    state = root/'state'
    verify(state,directory=True,root=True)
    path = state/'s2-incident.json'
    body = dict(release=prior['release'],report=REPORT,source=prior['evidence_digest'],
                incident=prior['incident'])
    if not os.path.lexists(path):
        check(create,'INCIDENT_LINK_MISSING')
        write_new(path,canonical(body))
    verify(path)
    check(path.read_bytes()==canonical(body),'INCIDENT_LINK_CHANGED')
