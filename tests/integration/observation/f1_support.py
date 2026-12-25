"""Hand-authored synthetic SGE responses. There is no executable client."""
from copy import deepcopy
from unittest.mock import patch

import queue_support as q
from ai_chem_input.monitoring.capture import acquire, SYNTHETIC
from ai_chem_input.monitoring.identity import fingerprint
from ai_chem_input.submission.models import DispatchOutcome
from ai_chem_input.submission.identity import derive_bundle_key, request_digest
from ai_chem_input.submission.models import VerifiedBundle

T = q.NOW


def profile():
    return dict(q.profile(), query_timeout_seconds=2, worker_budget_seconds=30,
                qstat_path='/SYNTHETIC/qstat', qacct_path='/SYNTHETIC/qacct',
                dialect='sge_xml_v1', sge_client_env={})


def scenario(mode='running', p=None, bundle=None):
    p = p or profile()
    with patch.object(q,'profile',return_value=p):
        case, job = q.execution(q.node('parent'),mode)
    row = case['submission']['intent']
    if bundle:
        row['bundle_path'] = job['cwd'] = str(bundle)
        v = VerifiedBundle(str(bundle),row['manifest_sha256'],b'',b'')
        k = row['bundle_key'] = derive_bundle_key(v,p)
        row['request_digest'] = request_digest(v,p,row['calculation_key'],k)
        case['submission']['fence']['request_digest'] = row['request_digest']
    raw = q.capture([job] if mode == 'running' else [])['queries']
    account = case['observations'][0]['queries'][-1]
    records = {tuple(i['args']): i['stdout'].encode() for i in raw+[account]}
    case['observations'] = []
    ledger = dict(schema_version=1,source=SYNTHETIC,profile_sha256=fingerprint(p),observed_at=T,
                  complete=True,cases=[case],pending=[])
    return p, records, ledger


def sample(p, records, ledger=None, *, source=SYNTHETIC, ids=(), policy=None, clock=lambda:T,
           at=T, metadata=None, seen=None, defaults=None):
    def query(spec, deadline):
        if seen is not None:
            seen.append(spec)
        assert spec.kind in ('qstat','qacct') and spec.argv[0] == p[spec.kind+'_path']
        assert spec.cwd == '/' and spec.timeout == p['query_timeout_seconds']
        assert spec.output_limit == 8*1024**2 and deadline == 30
        key = spec.argv[1:]
        record = records[key]
        if isinstance(record,list):
            record = record.pop(0)
        if isinstance(record, DispatchOutcome):
            return record
        return DispatchOutcome('PROCESS_STARTED', 0, stdout=record, started_at=at, finished_at=at)
    return acquire(p,source,query,defaults or (lambda:dict(user=None,cell=None)),ids=ids,ledger=ledger,
                   clock=clock,monotonic=lambda:0,policy=policy,metadata=metadata)


def revise(c, **kwargs):
    data = dict(deepcopy(c),**kwargs)
    data.pop('observation_id')
    data['observation_id'] = fingerprint(data)
    return data


INV = ('-xml','-s','a','-u','synthetic_owner')
DETAIL = ('-j','1001')
ACCT = ('-o','synthetic_owner','-j','1001')
EMPTY = b'<job_info><queue_info/><job_info/></job_info>\n'
