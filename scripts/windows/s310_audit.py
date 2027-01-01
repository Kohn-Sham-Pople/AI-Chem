"""Read-only, two-release reconstruction. No grant issuance, execution or settlement."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from ai_chem_agent import account, check
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.provenance import canonical
import s3_book
import s3_engine
import s3_policy
import s39_acceptance
import s39_engine
import s39_incident
import s39_policy as p

PARENT = '9dafc84751fa723355408237b8d9b64fc5c9f7af'
TREE = '8a8679ed66ba8e4a6e3754ed4bb8cd7ca62af7d9'
ROOT = 'AI-Chem-B4-B3-10'
CSV_ROOT = 'AI-Chem-S3-Astra-exports'
ORDER = ('reserve','attempt','response','count','reserve','attempt','response','reference','hold')
FIELDS = dict(reserve='seq model turn category reserved binding size input_count',attempt='seq',
              response='seq status body',count='seq tokens receipt',reference='seq usage reference_nusd echo reason',
              hold='reason detail')


def require_same(left,right,reason):
    check(canonical(left)==canonical(right),reason)


def times(epoch):
    utc = datetime.fromtimestamp(epoch,timezone.utc)
    return dict(utc=utc.isoformat(),kst=utc.astimezone(timezone(timedelta(hours=9))).isoformat())


def verify_rows(rows,auth):
    check(tuple(r['kind'] for r in rows)==ORDER,'ASTRA_ORDER')
    matrix = s3_policy.check_files()['matrix'][p.ASTRA]
    last = auth['issued']
    for i,r in enumerate(rows):
        check(r.keys()=={'kind','at','previous',*FIELDS[r['kind']].split()},'ASTRA_FIELDS')
        check(integer(r['at'],last,auth['end']),'ASTRA_TIME')
        last = r['at']
        if r['kind']!='hold':
            require_same(r['seq'],i//4,'ASTRA_SEQUENCE')
    for seq,kind in enumerate(('count','generation')):
        reserve,attempt,response = rows[seq*4:seq*4+3]
        expected = dict(model=p.ASTRA,turn=1,category=kind,binding=matrix['first'],
                        size=matrix['create_bytes' if seq else 'count_bytes'],
                        reserved=matrix['reserve_each'] if seq else 0,
                        input_count=rows[3]['tokens'] if seq else None)
        require_same({k:reserve[k] for k in expected},expected,'ASTRA_REQUEST')
        check(attempt['at']<=auth['end']-31 and type(response['status']) is int and
              response['status']==200 and account.pin(response['body']),'ASTRA_HTTP')
    require_same(rows[3]['tokens'],489,'ASTRA_COUNT')
    check(account.pin(rows[3]['receipt']) and rows[2]['body']!=rows[6]['body'],'ASTRA_RECEIPT')
    ref = rows[7]
    check(type(ref['usage']) is dict and ref['usage'].keys()==asdict(Usage(0,0)).keys(),'ASTRA_USAGE')
    usage = Usage(**ref['usage'])
    check((usage.inputs,usage.outputs,usage.reasoning)==(rows[3]['tokens'],15,0),'ASTRA_USAGE')
    cost = usage.cost(p.ASTRA)
    check(cost==usage.inputs*8000+usage.outputs*40000,'ASTRA_RATE')
    require_same(ref['reference_nusd'],cost,'ASTRA_REFERENCE')
    # Compare only the retained diagnostic. No assumption about the lost sixth key.
    problem = dict(field='tools[0].<extra>',reason='TOOL_ECHO_TOOLS_MISMATCH',
                   expected=dict(present=True,kind='OBJECT',count=5),
                   observed=dict(present=True,kind='OBJECT',count=6))
    require_same(ref['echo'],dict(rule=p.RULE,seq=1,turn=1,stage='echo',applied=[],issues=[problem]),
                 'ASTRA_DIAGNOSIS')
    check(rows[8]['reason']==ref['reason']=='TOOL_CHARGE_UNKNOWN' and
          rows[8]['detail']==dict(stage='billing',field='usage',observed='OBJECT'),'ASTRA_STOP')


def unchanged(sol,astra,stamps):
    sol.check_install()
    astra.check_install()
    check(stamps==(s39_incident.snapshot(sol),s39_incident.snapshot(astra)),'READ_CONFLICT')


def replay(sol,astra,report_pin,tip_pin):
    """Pins are supplied locally, independent of the candidates under review."""
    check(type(sol) is s3_book.Book and type(astra) is s39_engine.Followup and
          sol.memory==astra.memory and astra.root.name==p.ROOT and
          sol.root.parent==astra.root.parent,'ARCHIVE_CONTEXT')
    check(all(account.pin(v) for v in (report_pin,tip_pin)),'PIN_FORMAT')
    for book in (sol,astra):
        check(not s3_book.exists(book.stopped),'REVOKED_CONFLICT')
        for folder in (book.root,book.anchor,book.log,book.prep):
            check(s3_book.exists(folder),'MISSING_DIRECTORY')
        for folder in (book.anchor,book.log):
            check(all(s3_book.exists(folder/k) for k in ('claim','grant','started')),'PARTIAL_AUTHORITY')
    stamps = s39_incident.snapshot(sol),s39_incident.snapshot(astra)
    previous = s39_incident.audit(sol)
    require_same(astra.prior,dict(sol.prior,s3=previous),'PRIOR_LINK')
    s39_acceptance.verify(astra.root,astra.binding,astra.guard)
    candidates = list(astra.root.glob('astra-*.json'))
    check(candidates,'REPORT_MISSING')
    check(len(candidates)==1,'REPORT_MULTIPLE')
    report = candidates[0]
    check(report.name=='astra-'+report_pin[:24]+'.json','REPORT_NAME')
    check({x.name for x in astra.root.iterdir()}==
          {report.name,'journal','preparation',*(k for k,_ in s39_acceptance.records(astra.binding))},
          'ASTRA_FILES')
    auth = astra.authority()  # original decision time, never current authority
    rows = astra.rows(auth)
    verify_rows(rows,auth)
    result = s39_engine.reconcile(astra)
    check(result['tip']==digest(rows)==tip_pin and result['grant']==auth['id'] and
          result['release']==astra.identity,'ASTRA_BINDING')
    check(report.read_bytes()==canonical(result) and digest(result)==report_pin,'REPORT_CONTENT')
    view = result['models'][p.ASTRA]
    check(result['disposition']=='HOLD' and not result['revoked'] and
          result['stop']['after_attempt']==result['http_attempts']==2 and
          result['tools']==0 and view['grade']=='UNAVAILABLE' and
          set(view['checks'].values())=={'UNVERIFIED'} and len(view['turns'])==1 and
          result['next_action']=='PRESERVE_AND_CHECK_USAGE' and
          result['external_bill']=='NOT_VERIFIED','ASTRA_OUTCOME')
    check(result['prior_nusd']==previous['total_exposure'] and
          result['previous_unresolved_nusd']==previous['total_hold'] and
          result['previous_settled_nusd']==previous['s2_settled'],'PRIOR_TOTALS')
    original = s3_engine.reconcile(sol)
    check(digest(original)==previous["report"],"SOL_REPORT_CHANGED")
    unchanged(sol,astra,stamps)
    return summarize(original,result,rows),stamps


def summarize(sol,result,rows):
    call = result['models'][p.ASTRA]['turns'][0]['generation']
    paid = sum(r['paid'] for r in sol['prior'])
    pending = sum(r['held'] for r in sol['prior'])
    hold = sol['unresolved_nusd']+result['unresolved_nusd']
    unresolved = pending+hold
    settled = paid+sol['settled_nusd']+result['settled_nusd']
    check(unresolved+settled==result['combined_nusd'],'DOUBLE_COUNT')
    return dict(audit='PASS',report=digest(result),tip=result['tip'],source=PARENT,
        s2=dict(grade=sol['prior_grade'],settled=paid,held=pending),
        sol=dict(http=sol['http_attempts'],tools=sol['tools'],grade=sol['models'][p.SOL]['grade'],reason=sol['stop']['reason'],
                 reference=None,held=sol['unresolved_nusd'],detail='UNKNOWN',external_bill=sol['external_bill']),
        astra=dict(http=result['http_attempts'],tools=result['tools'],grade=result['models'][p.ASTRA]['grade'],
                   checks=result['models'][p.ASTRA]['checks'],reason=call['uncertainty'],echo=call['echo'],
                   reference=call['reference_nusd'],held=result['unresolved_nusd'],usage=call['usage'],
                   attempt=rows[5]['at'],reply=rows[6]['at'],time=times(rows[5]['at']),
                   external_bill=result['external_bill']),
        s3_http=sol['http_attempts']+result['http_attempts'],s3_local_tools=sol['tools']+result['tools'],
        counts=sol['counts']+result['counts'],generations=sol['generations']+result['generations'],
        s3_hold=hold,s3_settled=sol['settled_nusd']+result['settled_nusd'],paid_tool_use='UNVERIFIED',
        combined_unresolved=unresolved,combined_exposure=result['combined_nusd'],
        external_bill=result['external_bill'],ranking='HOLD',s4='HOLD',live_dispatch='HOLD',
        new_real_api_calls=0,operational_budget=0)
