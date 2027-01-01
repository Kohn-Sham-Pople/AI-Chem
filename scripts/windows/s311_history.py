"""B3.10 receipt plus the original, spent S2 and S3 contexts. No current authority."""
from datetime import datetime

from ai_chem_agent import check, persistence, security
from ai_chem_agent.profiles import MODELS, Usage
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import campaign_offline
import s3_cli
import s310_audit as audit
import s310_cli
import s310_response
import s39_policy
import s311_week as week

PARENT = '6dca870596a51fba063d9d9f46ca478f7bca92fe'
TREE = '256b0e800481828306d93b7b8a9e3015b7eb4f3d'


def g4(report,history):
    result = {}
    for model,row,expected in zip(MODELS,history,((349,144),(349,51),(408,31),(349,54))):
        record = report['models'][model]
        at = int(datetime.fromisoformat(record['generation_kst']).timestamp())
        check((row['model'],row['sent'])==(model,at) and record['count_tokens']==expected[0],
              'S2_COUNT')
        if model==MODELS[0]:
            check(record['usage'] is None and report['csv_observation_nusd']==106900,'LUNA_SCOPE')
            # Only the original arithmetic reference is available for Luna.
            amount = report['csv_observation_nusd']
        else:
            usage = Usage(**record['usage'])
            check((usage.inputs,usage.outputs)==expected and
                  not (usage.cached or usage.write30 or usage.write12),'S2_USAGE')
            amount = row['paid']
        check(Usage(*expected).cost(model)==amount,'S2_AMOUNT')
        result[model] = dict(inputs=expected[0],outputs=expected[1],amount=amount,
                             day=at//week.DAY*week.DAY)
    check(len(history)==len(result)==4,'S2_HISTORY')
    return result


def sealed(folder,pin):
    ident = persistence.identity(folder,True)
    check({x.name for x in folder.iterdir()}=={'s3-audit.json','receipt.json'},'B310_FILES')
    report = folder/'s3-audit.json'
    security.verify(report)
    check(report.stat().st_size<=65536,'B310_SIZE')
    raw = report.read_bytes()
    check(sha256(raw)==pin,'B310_PIN')
    body = loads(raw)
    version = dict(head=PARENT,tree=TREE)
    check(raw==canonical(body) and body['installation']==ident and body['release']==version,
          'B310_INSTALLATION')
    receipt = folder/'receipt.json'
    s3_cli.verify_file(receipt,dict(report=pin,release=version,live_dispatch='HOLD'))
    return body,digest([persistence.identity(report),persistence.identity(receipt),pin])


def reconstruct(local,pin,sol,astra):
    folder = local/audit.ROOT
    body,stamp = sealed(folder,pin)
    result,stamps = audit.replay(sol,astra,body['report'],body['tip'])
    result.update(compatibility=s310_response.self_check(),installation=body['installation'],
                  release=body['release'])
    audit.require_same(result,body,'B310_REPLAY')
    check(result['s2']==dict(grade='PARTIAL',settled=6682000,held=2560000)
          and result['counts']==result['generations']==2 and result['s3_http']==4
          and result['s3_settled']==result['s3_local_tools']==0
          and result['combined_unresolved']==104960000 and result['combined_exposure']==111642000
          and result['external_bill']=='NOT_VERIFIED','ARCHIVE_TOTALS')
    path = local/campaign_offline.ROOT/campaign_offline.REPORT
    security.verify(path)
    old = path.read_bytes()
    report = loads(old)
    check(canonical(report)==old,'S2_REPORT')
    prior = dict(astra.prior,astra=result['astra'],sol_count=sol.rows(sol.authority())[3]['tokens'],
                 g4=g4(report,sol.prior['history']),audit=stamp,archives=stamps)

    def stable():
        audit.unchanged(sol,astra,stamps)
        security.verify(path)
        check(path.read_bytes()==old and sealed(folder,pin)==(body,stamp),'ARCHIVE_CHANGED')
    stable()
    return result,prior,stable


def historical(local,pin):
    # The isolated launcher verifies and loads the previous checkout first.
    check(s310_cli.REPO==local/(audit.ROOT+'-src'),'HISTORICAL_SOURCE')
    sol,astra = s310_cli.historical(local,PARENT,TREE)
    check(not sol.memory and not astra.memory,'ARCHIVE_CONTEXT')
    return reconstruct(local,pin,sol,astra)
