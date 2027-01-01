"""Verify the consumed B3.12a installation without using it as a sender."""
from dataclasses import asdict
import re

from ai_chem_agent import account, check, persistence
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer
import s3_book as ledger
import s3_cli
import s39_incident
from s310_audit import FIELDS, ORDER, require_same
import s312_archive as archive
import s312_engine as old
import s313_policy as p
import s313_sol as sol

ERROR = 'UNSUPPORTED_OUTPUT_SCHEMA'
DETAIL = dict(stage='billing',field='usage',observed='OBJECT')


def verify_rows(rows,auth):
    check(tuple(r['kind'] for r in rows)==ORDER,'SOL_ORDER')
    last = auth['issued']
    for i,r in enumerate(rows):
        check(r.keys()=={'kind','at','previous',*FIELDS[r['kind']].split()},'SOL_FIELDS')
        check(integer(r['at'],last,auth['end']),'SOL_TIME')
        last = r['at']
        if i<8:
            require_same(r['seq'],i//4,'SOL_SEQUENCE')
    matrix = p.prior.check_files()['request']
    for seq,category in enumerate(('count','generation')):
        reserve,attempt,response = rows[seq*4:seq*4+3]
        wanted = dict(model=sol.SOL,turn=1,category=category,binding=matrix['first'],
                      size=matrix['create_bytes' if seq else 'count_bytes'],
                      reserved=20480000 if seq else 0,input_count=561 if seq else None)
        require_same({k:reserve[k] for k in wanted},wanted,'SOL_REQUEST')
        check(attempt['at']<=auth['end']-31 and type(response['status']) is int and
              response['status']==200 and account.pin(response['body']),'SOL_HTTP')
    check(account.pin(rows[3]['receipt']) and rows[2]['body']!=rows[6]['body'],'SOL_RECEIPT')
    require_same(rows[3]['tokens'],561,'SOL_COUNT')
    ref = rows[7]
    usage = Usage(561,15)
    require_same(ref['usage'],asdict(usage),'SOL_USAGE')
    check(usage.cost(sol.SOL)==1272000,'SOL_RATE')
    require_same(ref['reference_nusd'],1272000,'SOL_REFERENCE')
    check(ref['reason']==rows[8]['reason']==ERROR and rows[8]['detail']==DETAIL,'SOL_STOP')
    # Construct only the retained summary, never an answer or a provider response.
    null = dict(present=True,kind='NULL',count=None)
    absent = dict(present=False,kind='MISSING',count=None,accepted_default=False)
    one = dict(present=True,kind='ARRAY',count=1)
    require_same(ref['echo'],dict(rule='U2-SOL-3',seq=1,turn=1,applied=[],
        fields=dict(OUTPUT_SCHEMA=dict(null,accepted_default=False),ASYNC=absent,
                    DEFER_LOADING=absent,ALLOWED_CALLERS=absent),
        tools=one,definition=dict(present=True,kind='OBJECT',count=6),
        mode=dict(present=True,kind='STRING',count=None),choice_match=True,
        issues=[dict(path='tools[0].<extra>',code=ERROR,observed=null)],hosted='ZERO',
        output=one,usage=dict(present=True,kind='OBJECT',count=5),
        billing_faults=[ERROR],evaluation_faults=[]),'SOL_ECHO')


def accounting(result):
    before = result['previous_unresolved_nusd']
    added = result['unresolved_nusd']
    paid = result['previous_settled_nusd']
    settled = result['settled_nusd']
    total = before+added+paid+settled
    require_same([before,added,paid,settled,result['prior_nusd'],result['combined_unresolved'],
                  result['combined_nusd'],total],
                 [104960000,20480000,6682000,0,111642000,125440000,132122000,132122000],
                 'SOL_TOTALS')
    return dict(previous_pending=before,new_pending=added,pending=before+added,
                previous_settled=paid,new_settled=settled,settled=paid+settled,exposure=total,
                reference_only=1272000,released=0,external_bill='NOT_VERIFIED')


def consumed(book):
    check(type(book) is old.Independent and not book.memory and book.root.name==p.prior.ROOT
          and book.binding['head']==p.PARENT and book.binding['tree']==p.TREE,'SOL_INSTALLATION')
    check(not ledger.exists(book.stopped),'REVOKED_CONFLICT')
    check(ledger.exists(book.used) and ledger.exists(book.log/'started'),'SOL_CONSUMPTION_MISSING')
    before = s39_incident.snapshot(book)
    archive.acceptance(book.root,book.binding,book.guard,False)
    auth = book.authority()
    rows = book.rows(auth)
    verify_rows(rows,auth)
    claim = ledger.read(book.anchor/'claim')
    check(set(claim)=={'id','release','form','start','end','anchor','amendment'}
          and re.fullmatch('[0-9a-f]{32}',claim['id']),'SOL_CLAIM')
    check(set(ledger.read(book.anchor/'grant'))=={'claim','choices'},'SOL_GRANT')
    for name in ('claim','grant','started'):
        require_same(ledger.read(book.log/name),ledger.read(book.anchor/name),'SOL_MIRROR')
    require_same(ledger.read(book.used),auth,'SOL_USED')
    for path in book.prep.iterdir():
        record = ledger.read(path)
        book.validate(record,record['at'])
    result = old.reconcile(book)
    report = 'result-'+digest(result)[:24]+'.json'
    decision = book.decision_path(book.latest()[1])
    check({f.name for f in book.root.iterdir()}==
          {'audit.json','receipt.json','preparation','journal',decision.name,report},'SOL_FILES')
    s3_cli.verify_file(book.root/report,result)
    model = result['models'][sol.SOL]
    check(result['tip']==digest(rows) and result['release']==book.identity and
          result['grant']==auth['id'] and result['lane']=='operator' and not result['revoked']
          and result['external_bill']=='NOT_VERIFIED' and result['provider_bound']=='UNVERIFIED'
          and result['disposition']==result['live_dispatch']==result['ranking']==result['s4']=='HOLD'
          and (result['http_attempts'],result['counts'],result['generations'],result['tools'],
               len(model['turns']),model['grade'])==(2,1,1,0,1,'UNAVAILABLE')
          and result['stop']==dict(reason=ERROR,detail=DETAIL,after_attempt=2),'SOL_REPLAY')
    require_same(model['turns'][0]['generation']['echo'],rows[7]['echo'],'SOL_REPORT_ECHO')
    seal = digest([before,digest(result),result['tip'],book.identity])
    check(before==s39_incident.snapshot(book),'SOL_CHANGED')
    return dict(archive=seal,report=digest(result),tip=result['tip'],spent=True,
                http=2,counts=1,generations=1,tools=0,turns=1,grade='UNAVAILABLE',
                echo=rows[7]['echo'],usage=rows[7]['usage'],original_stop=result['stop'],
                disposition='HOLD',nusd=accounting(result))


def review(book,root,release):
    rule = p.policy()
    ident = persistence.identity(root,True)
    check(root==book.root.parent/p.ROOT,'AUDIT_LOCATION')
    record = consumed(book)
    synthetic,rows = sol.rehearsal(root)
    require_same(rows[7]['echo'],record['echo'],'SOL_REPRODUCTION')
    derived = dict(stage='declaration',field=sol.SCHEMA,observed='NULL',code=ERROR,
                   rule=p.RULE,compatibility='RECORDED_DEFAULT_ONLY',
                   original_response='NOT_REEVALUABLE')
    return dict(version='B3.13',release=release,installation=ident,policy=p.PIN,text=p.TEXT,
                historical=record,derived=derived,synthetic=synthetic,
                previous_csv='ARITHMETIC_ONLY_BEFORE_NEW_SOL',new_activity='NOT_RECONCILED',
                outstanding=['VERIFY_USAGE_COST_ATTRIBUTION_AND_ADJUSTMENTS',
                             'RETAIN_HOLDS_UNTIL_INDEPENDENT_REVIEW',
                             'NEW_SCOPE_ACCOUNT_PRICE_FUNDS_AND_SEPARATE_AUTHORITY_REQUIRED'],
                prior_rights='SPENT',automatic_release=False,authorization=False,
                ranking='HOLD',s4='HOLD',live_dispatch='HOLD',real_calls=0,
                operational_budget=0,provider_bound=rule['provider_bound'])
