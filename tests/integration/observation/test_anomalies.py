import os
import sys

import pytest

from ai_chem_input.monitoring.assessment import evaluate
from ai_chem_input.monitoring.metadata import measure, OUTPUTS
from f1_support import T, INV, DETAIL, ACCT, profile, sample, scenario


def with_hosts(hosts,display=32):
    p, records, _ = scenario()
    raw = records[INV]
    item = raw[raw.index(b'<job_list>'):raw.index(b'</queue_info>')].replace(b'>32<',f'>{display}<'.encode())
    records[INV] = b'<job_info><queue_info>'+b''.join(
        item.replace(b'</job_list>',(f'<queue_name>all.q@{host}</queue_name>'
                    f'<JAT_start_time>{T-50}</JAT_start_time></job_list>').encode()) for host in hosts
    )+b'</queue_info><job_info/></job_info>'
    return p, records


@pytest.mark.parametrize('hosts,allowed,slots,flags',[
    (['a'],['a'],32,[]),(['a','b'],['a','b'],16,[]),(['a','b'],['a','b'],32,[]),
    (['a','b'],['a'],32,['HOST_MISMATCH_1001']),(['b'],['b'],16,['SLOT_MISMATCH_1001'])])
def test_hosts_vs_distributed_pe(hosts,allowed,slots,flags):
    p,r = with_hosts(hosts,slots)
    report = evaluate(sample(p,r,policy={'expected_hosts':{'1001':allowed}}))
    assert report['anomalies']['flags'] == flags
    assert report['jobs']['1001']['state'] == 'RUNNING'
    assert report['resources']['S_seen'] == 32 and report['scientific_gate'] == 'PENDING'


def test_elapsed_and_explicit_threshold_only():
    p, r = with_hosts(['a'])
    no = evaluate(sample(p,r))
    assert 'NO_THRESHOLD_MAX_ELAPSED_SECONDS' in no['anomalies']['not_evaluated']
    assert no['anomalies']['jobs']['1001']['elapsed_seconds'] == 50
    assert evaluate(sample(p,r,policy={'max_elapsed_seconds':49}))['anomalies']['flags'] == ['ELAPSED_LIMIT_1001']
    assert not evaluate(sample(p,r,policy={'max_elapsed_seconds':50}))['anomalies']['flags']


def test_bound_disagreement_does_not_turn_into_success():
    p, r, ledger = scenario('pending')
    case = ledger['cases'][0]
    case['review']['execution']['exit_status'] = 73
    from ai_chem_input.monitoring.identity import fingerprint
    case['review_sha256'] = fingerprint(case['review'])
    result = evaluate(sample(p,r,ledger))
    assert 'ACCOUNTING_DISAGREEMENT_1001' in result['anomalies']['flags']
    assert result['linked']['intent_1001']['axes']['execution']['state'] == 'ACCOUNTING_DISAGREEMENT'
    assert result['linked']['intent_1001']['axes']['scientific_gate']['state'] == 'PENDING'


def local_case(root, mutation=''):
    p = profile()
    p['expected_owner']['uid'] = os.geteuid()
    p['roots'] = dict(output=str(root/'out'),protected=[str(root/'private')],source=[],
                      registry=str(root/'registry'),state=str(root/'state'),lock=str(root/'lock'))
    path = root/'out'/'bundle'
    path.mkdir(parents=True)
    for name in OUTPUTS:
        (path/name).write_bytes(b'sentinel')
        os.utime(path/name,(T-200,T-200))
    if mutation == 'escape':
        path = root/'out'/'..'/'secret'
    if mutation == 'outside':
        path = root/'outside'
    if mutation == 'link':
        path.rename(root/'other')
        path.symlink_to(root/'other')
    if mutation == 'file':
        (path/'OUTCAR').unlink()
        (path/'OUTCAR').symlink_to(root/'private')
    if mutation == 'hardlink':
        os.link(path/'OUTCAR', root/'alias')
    if mutation == 'no_directory':
        path.rename(root/'other')
    if mutation == 'missing':
        (path/'OUTCAR').unlink()
    p,r,ledger = scenario(p=p,bundle=path)
    mapping = {'parent': str(root/'other') if mutation == 'ref' else str(path)}
    config = dict(profile=p,bundle_refs=mapping)
    return config, r, ledger


def read(config,r,ledger,run='run_1001',policy=None):
    def meta(c):
        return measure(config,c,run,evaluate(c),clock=lambda:T)
    return sample(config['profile'],r,ledger,metadata=meta,policy=policy)


def test_only_stat_never_open_outputs(tmp_path):
    config, r, ledger = local_case(tmp_path)
    forbidden = []
    active = False
    def audit(event,args):
        if active and (event in ('os.listdir','os.scandir') or
                (event == 'open' and not args[2] & os.O_DIRECTORY and
                 (str(tmp_path) in str(args[0]) or args[0] in OUTPUTS))):
            forbidden.append(event)
            raise AssertionError(event)
    sys.addaudithook(audit)
    try:
        active = True
        c = read(config,r,ledger,policy={'min_free_bytes':2**63-1,'max_output_age_seconds':100})
    finally:
        active = False
    assert not forbidden and set(c['metadata']['files']) == set(OUTPUTS)
    assert c['metadata']['files']['OUTCAR']['size_bytes'] == 8
    assert c['metadata']['storage']['total_bytes'] > 0
    report = evaluate(c)
    assert {'OUTPUT_DELAY_OUTCAR','LOW_STORAGE'} <= set(report['anomalies']['flags'])
    assert report['linked']['intent_1001']['axes']['execution']['state'] == 'UNKNOWN'
    assert report['jobs']['1001']['state'] == 'RUNNING'
    other = evaluate(read(config,r,ledger))
    assert not other['anomalies']['flags'] and 'NO_THRESHOLD_MIN_FREE_BYTES' in other['anomalies']['not_evaluated']


@pytest.mark.parametrize('mutation,code',[
    ('escape','METADATA_PATH'),('outside','METADATA_PATH'),('link','DIRECTORY_UNAVAILABLE'),
    ('file','UNSAFE_FILE_TYPE'),('hardlink','UNSAFE_FILE_TYPE'),('ref','METADATA_PATH'),
    ('no_directory','DIRECTORY_UNAVAILABLE'),('run','METADATA_RUN'),('unbound','METADATA_IDENTITY')])
def test_denied_paths_and_unbound(tmp_path,mutation,code):
    config,r,ledger = local_case(tmp_path,mutation)
    if mutation == 'unbound':
        ledger['cases'][0]['submission'].pop('binding')
        r[('-o','synthetic_owner','-j',r[DETAIL].split(b'job_name: ')[1].splitlines()[0].decode())] = b''
    c = read(config,r,ledger,'wrong' if mutation == 'run' else 'run_1001')
    assert code in c['metadata']['issues'] and code in evaluate(c)['quality']
    assert evaluate(c)['exit_code'] == 4
    assert 'sentinel' not in str(c)


def test_missing_output(tmp_path):
    c = read(*local_case(tmp_path,'missing'))
    assert c['metadata']['files']['OUTCAR']['exists'] is False
    report = evaluate(c)
    assert 'OUTPUT_MISSING_OUTCAR' in report['anomalies']['flags']
    assert report['linked']['intent_1001']['axes']['output']['state'] == 'UNKNOWN'


def test_unavailable_filesystem(tmp_path,monkeypatch):
    def fail(_):
        raise OSError('statfs unavailable')
    monkeypatch.setattr(os,'fstatvfs',fail)
    c = read(*local_case(tmp_path))
    assert 'FILESYSTEM_QUERY_FAILED' in evaluate(c)['quality']
    assert c['metadata']['storage'] is None


def test_metadata_never_opens_directory_after_disappearance(tmp_path):
    config,r,ledger = local_case(tmp_path)
    r[INV] = b'<job_info><queue_info/><job_info/></job_info>'
    r[ACCT] = b''
    c = read(config,r,ledger)
    assert c['metadata']['issues'] == ['METADATA_IDENTITY'] and c['metadata']['files'] == {}


@pytest.mark.parametrize('scope,mismatch', [(['synthetic-node','second'], False), (['synthetic-node'], True)])
def test_accounting_pe_hosts_are_measured_separately(scope,mismatch):
    p, records, _ = scenario('pending')
    task = records[ACCT].replace(b'synthetic-node', b'second') + b'pe_taskid 1.second\n'
    records[ACCT] += task
    report = evaluate(sample(p,records,ids=['1001'],policy={'expected_hosts':{'1001':scope}}))
    assert report['accounting']['1001']['task_count'] == 1
    assert report['anomalies']['jobs']['1001']['accounting_host_count'] == 2
    assert ('HOST_MISMATCH_1001' in report['anomalies']['flags']) == mismatch
    assert report['accounting']['1001']['execution'] == 'UNKNOWN'
