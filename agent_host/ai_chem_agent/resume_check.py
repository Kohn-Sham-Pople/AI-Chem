"""Disposable B3.3 acceptance inputs. No operating files or Windows authority."""
import csv
from datetime import datetime, timezone
import io
from pathlib import Path
from tempfile import TemporaryDirectory

from ai_chem_input.provenance import canonical, sha256
from . import (boundary_check as bench, check, incident, operations as ops,
               personal, reconciliation as csvs, resume, settlement)
from .security import create_private, write_new
from .smoke_policy import KEY_LANES, MODELS, digest
from .smoke_store import Journal

DATA = 1798416000
TARGET = dict(organization='org-offline',project='proj_isolated',key_label='연구용1')
KEY = 'key-example'
EVENT = dict(sent=DATA+60000,reply=DATA+60004,month='202612',inputs=349,reserved=2560000,
             request=sha256(b'fixture-request'),target={k:personal.parse(k,v) for k,v in TARGET.items()})
PRIOR = dict(event=EVENT,evidence_digest=digest('prior'),release=ops.B33_PARENT,report=settlement.REPORT,
             incident=dict(diagnosis=incident.REASON,unresolved=1))
USAGE = 'completions_usage_2026-12-23_2026-12-29.csv'
COST = 'cost_2026-12-23_2026-12-29.csv'


def export(cost=False,mutate=None):
    fields = ('start_time,end_time,start_time_iso,end_time_iso,amount_value,amount_currency,quantity,quantity_unit,line_item,user_id,api_key_id,project_id,organization_id,project_name,organization_name,user_email,api_source'
              if cost else 'start_time,end_time,start_time_iso,end_time_iso,project_id,num_model_requests,user_id,api_key_id,model,batch,service_tier,input_tokens,output_tokens,input_cached_tokens,input_cache_write_tokens,input_cache_write_30m_tokens,input_cache_write_12h_tokens,input_uncached_tokens,input_text_tokens,output_text_tokens,input_cached_text_tokens,input_audio_tokens,input_cached_audio_tokens,output_audio_tokens,input_image_tokens,input_cached_image_tokens,output_image_tokens,api_source').split(',')
    rows = [fields]
    for index in range(-5,2):
        start = DATA+index*86400
        stamps = [start,start+86400]
        r = dict(zip(csvs.TIME,[*map(str,stamps),*(datetime.fromtimestamp(n,timezone.utc)
                     .isoformat().replace('+00:00','' if cost else '+00:00') for n in stamps)]))
        if not index:
            if cost:
                r.update(amount_currency='usd',amount_value='0.0001069000000000000000000000000',
                         organization_id=TARGET['organization'],organization_name='Example, Lab')
            else:
                r.update(dict.fromkeys(csvs.TOKENS,'0.0'))
                r.update(project_id=TARGET['project'],user_id='user-example',api_key_id=KEY,
                         model='gpt-6-luna',num_model_requests='1.0',batch='False',service_tier='default',
                         input_tokens='349.0',input_uncached_tokens='349.0',input_text_tokens='349.0',
                         output_tokens='144.0',output_text_tokens='144.0')
        rows.append([r.get(k,'') for k in fields])
    if mutate:
        mutate(rows)
    out = io.StringIO(newline='')
    csv.writer(out,quoting=csv.QUOTE_ALL).writerows(rows)
    return out.getvalue().encode('utf-8-sig')


def pair(folder):
    write_new(folder/USAGE,export())
    write_new(folder/COST,export(True))


def supplement(folder,basis='UNIQUE_ORGANIZATION',fault=None):
    create_private(folder)
    target = EVENT['target']
    period = dict(start=DATA,end=DATA+86400,organization=target['organization'])
    key = dict(project=target['project'],key=csvs.identifier('key_id',KEY))
    request = dict(request=EVENT['request']) if basis=='DIRECT_REQUEST' else {}
    records = dict(key=dict(**period,**key,label=target['key_label'],binding='REQUEST_KEY_CUSTODY_VERIFIED'),
        activity=dict(**period,**key,**request,basis=basis,model=MODELS[0],requests=1,inputs=349,
                      outputs=144,tier='default',input_rate=100,output_rate=500,cache='NONE',
                      filter='REQUEST' if request else 'ALL_PROJECTS_ALL_ENDPOINTS',other_billable_items=0),
        billing=dict(**period,**request,**(key if request else {}),basis=basis,finalized=DATA+86400,
                     amount_nusd=106900,currency='usd',adjustments_nusd=0,other_charges_nusd=0,
                     status='FINAL_COST'))
    if fault:
        part,k,v = fault
        records[part][k] = v
    for part,record in records.items():
        raw = ('Synthetic independent '+part).encode()
        write_new(folder/(part+'.source'),raw)
        write_new(folder/(part+'.json'),canonical(dict(record,sha256=sha256(raw))))


def exercise(root,context,tree):
    """The two incompatible options never share an incident or a live port."""
    result = {}
    with bench.no_external_io():
        for choice,models in (('A',MODELS[1:]),('B',MODELS)):
            with TemporaryDirectory(dir=root/'temp') as folder:
                sandbox = Path(folder)/ops.RESUME_ROOT
                create_private(sandbox)
                lane = sandbox/KEY_LANES[0]
                create_private(lane)
                db = Journal(lane,context,create=True)
                binding = ops.Binding(tree,digest('memory only'),digest('sandbox'),digest(choice),())
                peer = bench.IsolatedIO(db,binding.installation,tree)
                peer.answers.update(history=resume.HISTORY,key_id=KEY,
                                    key_limit='ENFORCED 202612 0.50 REMAINING 0.4998931')
                peer.plan = resume.resume_matrix(models)[1]
                ask = peer.ask
                peer.ask = lambda message: choice if message.startswith('정산 사건') else ask(message)
                pair(sandbox)
                files = dict(folder=sandbox)
                book = settlement.Book(db,lambda:binding,peer,PRIOR,isolated_files=files)
                row = book.summary(binding)
                check(row['historical_unresolved']==row['effective_unresolved']==1
                      and row['exposure_nusd']==2560000 and row['cost_attribution']=='INSUFFICIENT'
                      and row['calculated_nusd']==row['reported_nusd']==106900
                      and not peer.sent and not book.state.exists(),'OFFLINE_ONLY')
                files['support'] = sandbox/'review'
                supplement(files['support'])
                book.settle()
                resume.select(book)
                desk = ops.Desk(db,book.local,peer,key=True,book=book)
                personal.interview(desk,store=True)
                desk.review_release()
                desk.issue()
                report = desk.run()
                check(report['disposition']=='COMPLETE' and not report['actual_api_requests']
                      and report['settlement']=='ISOLATED_HTTP' and report['selection']==choice
                      and report['previous_settled_nusd']==106900 and not report['totals']['unresolved']
                      and report['totals']['reserved_nusd']==(281600000 if choice=='A' else 284160000)
                      and [m for _,m in peer.sent]==[m for m in models for _ in range(2)],'OFFLINE_ONLY')
                result[choice] = len(peer.sent)
    return dict(transport='MEMORY_ONLY',requests=result,real_calls=0)
