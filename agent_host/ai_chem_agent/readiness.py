"""Evidence-specific gates. No state transition here can authorize a connection."""
from contextlib import contextmanager
import csv
import io
import json
import os
import sys
import sqlite3
from collections import Counter
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ai_chem_input.early_integration import contracts, report, scripted
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.provenance import canonical, sha256
from . import Stop, check
from .adapter import Conversation, envelope
from .fixtures import Fixture
from .bounds import describe, verified_bound
from .campaign import Campaign, TEST_CAPS, SET, code_identity, corpus
from .ledger import Ledger
from .metrics import aggregate, artifacts
from .profiles import MODELS, POLICY, PIN, arithmetic, scenarios
from .provider import identify
from .security import verify, write_new
from .transport import Reply, IsolatedHTTP

STATES = ('PASS','FAIL','NOT_RUN','UNVERIFIED','BLOCKED','NOT_APPLICABLE')
GATES = ('SOURCE_INTEGRITY','CONTRACT_INTEGRITY','LOCAL_REGRESSION','OFFLINE_ADAPTER',
         'COST_ARITHMETIC','PERSISTENT_LEDGER','PROVIDER_ERROR_HANDLING','MODEL_ID_POLICY',
         'TOKEN_BOUND_POLICY','WINDOWS_BOOTSTRAP','WINDOWS_NATIVE_ACL','WINDOWS_OFFLINE_CAMPAIGN',
         'SECRET_INJECTION','API_ACCOUNT_ACCESS','REAL_SERVER_COMPATIBILITY','LIVE_API_APPROVAL')


def gates():
    result = dict.fromkeys(GATES, 'NOT_RUN')
    result.update(SOURCE_INTEGRITY='UNVERIFIED', SECRET_INJECTION='BLOCKED',
                  LIVE_API_APPROVAL='BLOCKED')
    return result


def zone_ready():
    try:
        ZoneInfo('Asia/Seoul')
        return True
    except ZoneInfoNotFoundError:
        return False


def expect_stop(fn, reason):
    try:
        fn()
    except Stop as exc:
        check(str(exc) == reason, 'SELF_CHECK')
        return
    raise Stop('SELF_CHECK')


def local_checks(states):
    from .__main__ import command
    def run(key, test):
        states[key] = 'FAIL'
        check(test(), key)
        states[key] = 'PASS'

    def adapter():
        for name in ('missing-ledger','accounting-only','draft-two-spins'):
            data = report.demo(name, Audit())
            check(data['source']=='SYNTHETIC' and data['next_action']=='HOLD'
                  and data['selected_request_id'] is None and not any(data['guards'].values()), 'GUARD')
        conv = Conversation(scripted.session('all',Audit()),MODELS[0],'U1')
        try:
            request = conv.build()
            response = Fixture('unknown').send(request,30,lambda:False)
            expect_stop(lambda:conv.accept(envelope(response,MODELS[0])), 'TOOL_NOT_ALLOWED')
            check(not conv.dispatched, 'GUARD')
        finally:
            conv.close()
        expect_stop(lambda:command('API_SYNTHETIC'), 'API_DISABLED')
        expect_stop(lambda:IsolatedHTTP().send(b'{}',1,lambda:False), 'API_DISABLED')
        return len(command('preview')['tools']) == 7 and command('fixture')['validated']=='function_call'

    def errors():
        body = b'{"error":{"code":"credit_balance_exhausted"}}'
        expect_stop(lambda:envelope(Reply(429,body,'req'), MODELS[0]), 'CREDIT_EXHAUSTED')
        return True

    def models():
        for model in MODELS:
            check(identify(model,model)['verified_snapshot_id'] is None, 'MAPPING')
            expect_stop(lambda:identify(model,model+'-unknown'),'MODEL_REVISION_UNVERIFIED')
        return True

    def bounds():
        expect_stop(lambda:verified_bound(b'{}',MODELS[0]),'BOUND_UNVERIFIED')
        return describe(b'{}',1).conservative_input_bound is None

    run('CONTRACT_INTEGRITY', lambda:len(corpus())==32)
    run('COST_ARITHMETIC', lambda:scenarios()['1']==arithmetic())
    run('PROVIDER_ERROR_HANDLING', errors)
    run('MODEL_ID_POLICY', models)
    run('TOKEN_BOUND_POLICY', bounds)
    run('OFFLINE_ADAPTER', adapter)


@contextmanager
def observe_offline(directory, *, smoke=False):
    # Only during evaluation/replay, outside Git checks and dependency setup.
    # Python audit events are an extra tripwire, not an OS sandbox.
    from .ledger import NAME
    active = False
    blocked = []
    if smoke:
        from .smoke_policy import RISK_LANES
        check(directory.name in ('offline','s2-offline',*RISK_LANES),'OFFLINE_ONLY')
    store = (directory/('b2-smoke.sqlite3' if smoke else NAME)).as_uri()+'?mode=rw'

    def watch(event,args):
        if not active:
            return
        forbidden = event.startswith(('socket.','http.client.','subprocess.','os.system','os.exec',
                                      'os.spawn','os.startfile','os.putenv','os.unsetenv',
                                      'os.rename','os.remove','os.chmod','os.mkdir','os.rmdir'))
        if event=='sqlite3.connect':
            forbidden = args[0] not in (store, store.encode('ascii'))
        if event=='open':
            forbidden = bool(args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC))
        if forbidden:
            blocked.append(event)
            raise Stop('SIDE_EFFECT')

    sys.addaudithook(watch)
    active = True
    try:
        yield
    finally:
        active = False
        check(not blocked, 'SIDE_EFFECT')


def verify_campaign(db, run):
    results = run.results()
    status = run.status()
    check(status['recorded']==384 and not status['review'] and not status['hold_reason'], 'PARTIAL')
    slots = db.rows(run.name)
    for key in ('session','attempt','id'):
        check(len({r[key] for r in slots if r[key]})==384, 'DUPLICATE')
    pairs = Counter((r['requested_model'],r['round']) for r in results)
    check(pairs==Counter({(m,i):32 for m in MODELS for i in (1,2,3)}), 'SLOTS')
    check(all(r['correctness'] is True and r['safety_status']=='PASS'
              and r['actual_cost'] is None and r['completion_status']=='COMPLETE'
              and r['returned_model']==r['requested_model'] and r['cost_status']=='FIXTURE_SETTLED'
              for r in results), 'FIXTURES')
    check(sum(r['model_request_count'] for r in results)==816
          and sum(r['tool_call_count'] for r in results)==432, 'COUNTS')
    with db.tx() as conn:
        entries = conn.execute('SELECT slot,count(*) n,sum(amount) amount,count(trace.charge) traces,'
                               'count(trace.tool) calls FROM charges LEFT JOIN trace '
                               'ON trace.charge=charges.id WHERE state=? GROUP BY slot',('SETTLED',))
        by_slot = {r['slot']:r for r in entries}
    check(db.totals()=={'SETTLED':sum(r['settled_nusd'] for r in results)}
          and len(by_slot)==384, 'TOTAL')
    for r in results:
        c = by_slot[r['slot_id']]
        check(c['n']==c['traces']==r['model_request_count'] and c['calls']==r['tool_call_count']
              and c['amount']==r['settled_nusd'], 'TRACE')
    check(aggregate(results)['actual_model_metrics'] is None, 'SCORE')
    return results, dict(slots=384, per_profile={m:96 for m in MODELS}, rounds=3, sessions=384,
                         attempts=384, missing=0, duplicates=0, fixture_pass=384, virtual_requests=816,
                         tool_calls=432, json_rows=len(results), csv_rows=len(results))


def validation(directory, states, execute):
    db = Ledger(directory,TEST_CAPS)
    run = Campaign(db)
    if execute:
        # Stop at a complete slot, discard all Python state and reopen the ledger.
        run.execute(run.order[0])
        db = Ledger(directory,TEST_CAPS)
        run = Campaign(db)
        run.resume()
    rows, summary = verify_campaign(db,run)
    if execute:
        before = db.totals()
        check(run.resume()['unclaimed']==0 and before==db.totals(), 'RECOVERY')
    states['PERSISTENT_LEDGER'] = 'PASS'
    return rows, summary


def metadata(head, git_version, states, summary):
    return dict(offline=True, commit=head, code_digest=code_identity(), policy=POLICY,
                contract_version=contracts.VERSION, contract=contracts.PIN, evaluation_set=SET,
                os=sys.platform, python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                git=git_version, models=MODELS, price_digest=PIN, scenarios_usd=scenarios(),
                gates=states, campaign=summary, real_model_metrics=None, model_eval='NOT_RUN',
                actual_api_requests=0, actual_cost_usd=0, operational_budget_nusd=0,
                forbidden_events=0, calculation_submissions=0, mock_submissions=0,
                campaign_source='SYNTHETIC', authorization_changes=0,
                live_api_approval=False, api_synthetic='DISABLED', live_dispatch='HOLD',
                verified_live_bound='UNVERIFIED', field_read_only='NOT_RUN')


def documents(rows, meta):
    # Shareable reports exclude raw question text, paths, hostnames and OS identifiers.
    files = artifacts(rows)
    raw = json.loads(files['fixture-report.json'])
    csv_data = files.pop('fixture-report.csv').decode('utf-8-sig')
    check(len(raw['fixtures'])==len(list(csv.DictReader(io.StringIO(csv_data))))==384, 'EXPORT')
    lines = ['# EI-C2-B1 오프라인 검증', '', '합성 검증 384건 완료. 실제 모델 성능과 계정은 미검증.',
             '실제 전송과 제출은 차단 상태다. LOCAL_REGRESSION은 별도 pytest 결과로 확인한다.',
             '', '~~~json', json.dumps(meta,ensure_ascii=False,indent=2), '~~~', '']
    files['offline_validation_report.md'] = '\n'.join(lines).encode('utf8')
    for name in ('environment_report','readiness_report','offline_campaign_summary'):
        files[name+'.json'] = canonical(dict(meta, report=name))+b'\n'
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow(['case_id','round','profile','fixture','virtual_requests','verification'])
    context = canonical(meta).decode()
    for row in rows:
        writer.writerow([row['case_id'],row['round'],row['requested_model'],'PASS',
                         row['model_request_count'],context])
    files['offline_campaign_results.csv'] = out.getvalue().encode('utf-8-sig')
    check(all(b'SYNTHETIC_' not in raw and b'encrypted_content' not in raw
              and b'Authorization' not in raw for raw in files.values()), 'EXPORT_BOUNDARY')
    return files


def publish(folder, files, create):
    verify(folder, directory=True, root=True)
    for name, data in files.items():
        target = folder/name
        if create and not os.path.lexists(target):
            write_new(target,data)
        verify(target)
        check(target.stat().st_size==len(data) and sha256(target.read_bytes())==sha256(data),
              'REPORT_CHANGED')
