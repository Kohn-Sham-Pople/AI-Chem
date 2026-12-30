"""Read-only reconstruction of the consumed Sol turn. No response reconstruction."""
from ai_chem_agent import check, account, persistence
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.provenance import canonical, sha256
import s3_engine
import s3_policy
import s39_policy as p
from s3_book import Book


def snapshot(book):
    """Only descend into known directories. Record file IDs as well as bytes."""
    parts = []
    for folder in (book.root,book.prep,book.log,book.anchor):
        parts.append(persistence.identity(folder,True))
        for path in sorted(folder.iterdir()):
            if path not in (book.log,book.prep):
                ident = persistence.identity(path)
                check(path.stat().st_size<=65536,'INCIDENT_SIZE')
                parts.append([path.name,ident,sha256(path.read_bytes())])
    return digest(parts)


def audit(book):
    check(type(book) is Book and book.root.name==s3_policy.ROOT,'B38_REQUIRED')
    before = snapshot(book)
    auth = book.authority()
    rows = book.rows(auth)
    check([r['kind'] for r in rows]==['reserve','attempt','response','count',
                                      'reserve','attempt','response','hold'],'INCIDENT_ORDER')
    fields = dict(reserve={'seq','model','turn','category','reserved','binding','size','input_count'},
                  attempt={'seq'},response={'seq','status','body'},count={'seq','tokens','receipt'},
                  hold={'reason','detail'})
    prior = auth['issued']
    for row in rows:
        check(set(row)==fields[row['kind']]|{'kind','previous','at'},'INCIDENT_FIELDS')
        check(integer(row['at'],prior,auth['end']),'INCIDENT_TIME')
        prior = row['at']
    check([r['at'] for r in rows[5:]]==[p.SENT,p.SENT+2,p.SENT+2],'INCIDENT_TIME')
    pair = s3_policy.check_files()['matrix'][p.SOL]
    for seq,category in enumerate(('count','generation')):
        reserve,attempt,response = rows[4*seq:4*seq+3]
        check(reserve['binding']==pair['first'] and
              reserve['size']==pair['count_bytes' if not seq else 'create_bytes'] and
              reserve['input_count']==(561 if seq else None) and
              reserve['category']==category and attempt['at']<=auth['end']-31 and
              response['status']==200 and account.pin(response['body']),'INCIDENT_PAIR')
    check(account.pin(rows[3]['receipt']) and rows[3]['tokens']==561 and
          rows[2]['body']!=rows[6]['body'],'INCIDENT_COUNT')
    result = s3_engine.reconcile(book)
    report = 's3-'+digest(result)[:24]+'.json'
    check({f.name for f in book.root.iterdir()}==
          {'preparation','journal','verified-archive.json','offline.json',report},'INCIDENT_FILES')
    check((book.root/report).read_bytes()==canonical(result),'INCIDENT_REPORT')
    check(result['disposition']=='HOLD' and not result['revoked'] and
          result['stop']==dict(reason='TOOL_ECHO',after_attempt=2,
                               detail=dict(stage='billing',field='usage',observed='OBJECT')) and
          all(x['grade']=='UNAVAILABLE' for x in result['models'].values()) and
          (result['http_attempts'],result['tools'],result['settled_nusd'],result['unresolved_nusd'],
           result['combined_nusd'])==(2,0,0,20480000,p.PRIOR),'INCIDENT_SCOPE')
    check(snapshot(book)==before,'INCIDENT_CHANGED')
    return dict(archive=before,report=digest(result),release=book.identity,tip=result['tip'],
                grant=result['grant'],attempt=rows[5]['at'],http=2,tools=0,stop='TOOL_ECHO',
                detail='UNKNOWN',evaluation='UNAVAILABLE',hold=20480000,settled=0,
                s2_settled=6682000,s2_hold=2560000,total_hold=23040000,total_exposure=p.PRIOR,
                spent=True,external_bill='NOT_VERIFIED',disposition='HOLD')
