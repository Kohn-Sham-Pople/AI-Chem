"""B3.24 isolated specimens. No PC exports, live grants, endpoint or operational ledger."""
from dataclasses import asdict
from pathlib import Path
import os
import subprocess
import sys

import pytest
from ai_chem_agent import Stop, boundary_check, persistence, security
from ai_chem_agent.profiles import Usage, MODELS
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.config import loads
import test_b4_s3_week as week

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT/'scripts/windows'
sys.path.insert(0,str(SCRIPTS))
try:
    import s324_cli as cli
    import s324_history as h
    import s324_review as review
    import s324_exports as outside
    import s324_report as report
finally:
    sys.path.pop(0)

L,T,S,A = MODELS
NOW = week.week.DAYS[3]


@pytest.fixture(autouse=True)
def offline(request):
    if request.node.name=="test_two_independent_processes":
        yield
        return
    with boundary_check.no_external_io():
        yield


def early():
    models = {}
    for m,n,x,y,grade in zip(MODELS,[0,604000,1126000,4952000],[349,349,408,349],[0,51,31,54],
                             ['UNAVAILABLE','INTENT_FAIL',review.PASS,review.PASS]):
        models[m] = dict(usage=asdict(Usage(x,y)) if n else None,grade=grade,http=[200,200],
                         count_tokens=x,settled_nusd=n,unresolved_nusd=0 if n else 2560000,
                         generation_kst=week.utc(NOW),evaluation=dict(version='fixture'))
    g4 = dict(models=models,proof=digest('g4'),settled_nusd=6682000,unresolved_nusd=2560000,
              version='S2-campaign-B3.7',evidence='PASS',overall_grade='PARTIAL',
              csv_observation_nusd=106900,evidence_scope='ISOLATED_HTTP')
    events = []
    for v,m,stop,held,tokens in [
        ('8',S,'TOOL_ECHO',20480000,[]),('9',A,'TOOL_CHARGE_UNKNOWN',81920000,[]),
        ('12a',S,'UNSUPPORTED_OUTPUT_SCHEMA',20480000,[]),
        ('14',S,None,0,[(561,15),(685,49)]),('15',A,None,0,[(489,15),(629,59)])]:
        turns = [dict(at=NOW,amount=u.cost(m),usage=asdict(u)) for u in (Usage(*args) for args in tokens)]
        event = dict(version='B3.'+v,model=m,stop=stop,at=NOW,attempts=2 if held else 4,tools=int(not held),
                     grade='UNAVAILABLE' if held else review.PASS,held=held,settled=sum(t['amount'] for t in turns),
                     turns=turns,rule='example',report=digest(v),tip=digest([v]))
        if not held:
            event['complete'] = NOW+10
        events.append(event)
    return g4,dict(status='PARTIAL',audit_pass=True,events=events,s2=dict(settled=6682000,pending=2560000),
                   settled=15036000,pending=122880000,http=14,tools=2)


def recorded(v,orders,amounts,reason,paid,cells):
    # Synthetic decompositions; no assertion about undocumented real per-turn tokens.
    events,sessions = [],[]
    grant = digest(['memory',v])
    previous = digest(dict(id=grant))
    seq = 0

    def add(kind,**fields):
        nonlocal previous
        events.append(dict(kind=kind,previous=previous,at=NOW,**fields))
        previous = digest(events[-1])
    for index,(model,case) in enumerate(orders):
        costs = amounts[index] if index<len(amounts) else []
        fail = reason and index==len(amounts)-1
        running = bool(costs)
        tools = len(costs)-1 if running else 0
        usage = []
        item = dict(model=model,case=case,settled=sum(costs),pending=0,http=2*len(costs),usage=usage,
                    execution='PARTIAL' if fail else 'COMPLETE' if running else 'NOT_RUN' if v==22 else 'NOT_SENT',
                    evaluation=review.PASS if running and not fail else 'NOT_RUN' if v==22 and not running else 'UNAVAILABLE',
                    evidence_verified=tools,count_us=[250000]*len(costs),generation_us=[2500000]*len(costs),
                    local_us=[1000]*tools)
        for j,amount in enumerate(costs):
            rate = 2000 if model==S else 8000
            writes = (amount % rate)//(rate//4)
            u = Usage(amount//rate-5,1,write30=writes)
            assert u.cost(model)==amount
            usage.append(asdict(u))
            for op in ('count','generation'):
                add('reserve',seq=seq,model=model,case=case,binding=digest([model,case,j]))
                add('attempt',seq=seq)
                add('response',seq=seq,status=200)
                if op=='count':
                    add('count',seq=seq,tokens=u.inputs)
                else:
                    add('cost',seq=seq,usage=asdict(u),amount=amount)
                seq += 1
            if j<tools:
                add('tool_entry')
                add('tool')
        if running and not fail:
            item['session_ns'] = (100281 if model==S else 100469)*10**6
            add('grade')
            add('complete',session_ns=item['session_ns'])
        sessions.append(item)
    if reason:
        add('hold',reason=reason)
    amount = sum(x['settled'] for x in sessions)
    r = dict(stage='S4' if v<22 else 'S5',consumed=True,revoked=False,grant=grant,tip=digest(events),
             lane='memory',stop=dict(reason=reason,session=len(amounts)) if reason else None,
             sessions=sessions,http=seq,tools=sum(x['evidence_verified'] for x in sessions),
             combined_paid=paid+amount,combined_pending=125440000,exposure=paid+amount+125440000,
             settled=amount,unresolved=0,released_prior=0)
    if v!=18:
        r['version'] = 'B3.'+str(v)
    if v in (20,21):
        for i,x in enumerate(sessions[:2]):
            cells.append(dict(attempt=digest([grant,i]),source=digest(r),session_digest=digest(x),
                              model=x['model'],case=x['case'],original_cost=x['settled']))
    if v>=22:
        r['s4'] = dict(cells=cells)
    return r,events


@pytest.fixture(scope='module')
def example():
    g4,u2 = early()
    s4 = [(m,k) for k in ('S2','R1') for m in (S,A)]
    s5 = [(m,'P1') for m in (S,A)]
    series = [
        (s4,[[1652000]],'TOOL_ARGUMENTS'),
        (s4,[[1684000,2320000,2738000]],'TIMEOUT'),
        (s4,[[1652000,2320000,2540000],[6000000,9000000,9944000],[1674000]],'VIEW_VALUE'),
        (s4[2:],[[1700000,2400000,3204000],[6000000,9000000,11032000]],None),
        (s5,[[1744000,7106000]],'COMPOUND'),
        (s5,[[1744000,5106000,6200000,8008000],[8000000,18000000,22000000,29654000]],None)]
    cells,pack = [],[]
    paid = 21718000
    for n,(order,amounts,reason) in enumerate(series,18):
        pair = recorded(n,order,amounts,reason,paid,cells)
        pack.append(pair)
        paid = pair[0]['combined_paid']
    last = pack[-1][0]
    last.update(assessment_complete=True,all_correct=True,disposition='COMPLETE',terminated_normally=True,
                budget=dict(values=dict(month=3801600000,campaign=4290560000,daily=486400000),
                            mode='PROVEN',prior=dict(utc_month='202701',kst_day=20821),
                            eligible=1520640000,applied=1520640000,monthly=2280960000,
                            proposed=dict(campaign=5000000000),table=dict(campaign=[709440000]),
                            qualified={str(i):x for i,x in enumerate([345600000]*4+[46080000]*3)},
                            key=2500000000,remaining_internal=219040000,released=0))
    return canonical([h.s1_result({},'MISSING'),g4,u2,pack])


def project(example):
    return cli.project(loads(example),None,'SYNTHETIC','memory',{},'sample','tree')


def test_total(example):
    x = project(example)
    c = x['cost']
    assert (c['paid'],c['pending'],c['exposure'],c['last_only'])==(204140000,125440000,329580000,98712000)
    assert c['selected']=={S:39132000,A:145486000} and c['nonselected']==19522000
    assert len(c['unresolved'])==4 and c['released']==c['new']==0
    assert c['historical']['current_available']=='UNKNOWN'
    assert c['historical']['internal_room']==219040000 and c['historical']['campaign_room']==709440000
    assert x['total']['http']==76 and x['total']['tools']==19
    assert [(r['http'],r['tools'],r['paid'],r['pending']) for r in x['stages'].values()]==[
        (8,0,6682000,2560000),(14,2,15036000,122880000),(34,10,74860000,0),(20,7,107562000,0)]
    assert x['stages']['S3']['models'][L]['accuracy']=='N/A'
    assert x['stages']['S2']['success']=='2/4' and x['stages']['S2']['accuracy']=='2/3'
    assert x['stages']['S4']['status']=='MIXED_SELECTED_PASS'
    assert x['attempts'][-4]['stop']=='COMPOUND' and x['attempts'][-3]['grade']=='NOT_RUN'
    assert x['attempts'][9]['turns']==x['attempts'][17]['turns'][:1]
    assert x['attempts'][9]['requests']!=x['attempts'][17]['requests'][:2]
    assert x['ratio']=='3.72'
    text = report.strategy(x)
    for n in ('100.281','100.469','95728000','116786000','184618000'):
        assert n in text
    decision = report.entry(x)
    assert not decision['next']['started'] and decision['b4']==decision['api']==decision['hpc']=='HOLD'
    assert decision['internal']=='HOLD'
    assert report.entry(dict(x,lane='operator',evidence='LEDGER_REPLAY'))['ranking']=='HOLD'


@pytest.mark.parametrize('fault',('lane','s2_lane','tip','missing','repeat','unit','reprice','1n','hold','luna',
                                  'selection','session','claim','release','epoch','unsent','usage','wrong_stage'))
def test_conflicts(example,fault):
    data = loads(example)
    r,events = data[3][-1]
    if fault=='lane': r['lane']='operator'
    if fault=='s2_lane': data[1]['evidence_scope']='PROVIDER_USAGE'
    if fault=='tip': r['tip']=''
    if fault=='missing': events.pop()
    if fault=='repeat': data[3][1][0]['grant']=data[3][0][0]['grant']
    if fault=='unit': r['sessions'][0]['count_us'][0]=0.25
    if fault=='reprice': data[1]['models'][A]['usage']['outputs']+=1
    if fault=='1n': r['combined_paid']+=1
    if fault=='hold': data[2]['events'][0]['held']=0
    if fault=='luna': data[1]['models'][L]['settled_nusd']=106900
    if fault=='selection': r['s4']['cells'][0]['attempt']='foreign'
    if fault=='session': r['sessions'][0]['session_ns']*=1000
    if fault=='claim': r['consumed']=False
    if fault=='release': r['released_prior']=2560000
    if fault=='epoch': r['budget']['qualified']['extra']=0
    if fault=='unsent': data[3][4][0]['sessions'][1]['http']=2
    if fault=='usage': r['sessions'][0]['usage'][0]['inputs']+=1
    if fault=='wrong_stage': r['stage']='S4'
    with pytest.raises(Stop):
        project(canonical(data))


def test_s1_init_and_db_snapshot(tmp_path):
    root = tmp_path/'AI-Chem-B3-A'
    assert h.first(root)['reason']=='MISSING'
    security.create_private(root)
    security.write_new(root/'runtime.id',b'fixture')
    for folder in ('state','offline','live'):
        security.create_private(root/folder)
    ctx = h.scope('f539f92bb097011fe50cf38e8e9d2ca596222e91')
    ctx.update(policy='ei-c2-b3-a-1',code='00a546cdbd9e2c99489c358778cb379ddf6f3b51159467522b0d80d41d810b85')
    key = persistence.marker(root,ctx,('offline','live'),create=True)
    for i,action in enumerate(('PersistenceStart','PersistenceVerify')):
        persistence.continuity(root,key,action,dict(shell=1+i*2,agent=2+i*2,nonce=str(i)*32))
    before = h.snapshot_s1(root)
    assert h.first(root)['reason']=='INIT_ONLY'
    assert h.snapshot_s1(root)==before
    security.write_new(root/'live/b2-smoke.sqlite3-wal',b'busy')
    with pytest.raises(Stop,match='S1_BUSY'):
        h.snapshot_s1(root)


@pytest.mark.parametrize('n',[0,1,2,3,4])
def test_s1_coverage(n):
    x = h.s1_result(dict.fromkeys(MODELS[:n],349),'fixture',digest('sample'))
    assert x['status']==('VERIFIED' if n==4 else 'EVIDENCE_INSUFFICIENT')
    assert x['measured']==n and x['accuracy']=='N/A'


def specimen():
    u,c = week.tables()
    return [u[3]],[c[3]]


def files(u,c):
    return {sha256(x):x for x in week.encode(u,c)}


def test_csv_one_nano_and_period():
    u,c = specimen()
    at = int(u[0]['start_time'])
    turn = dict(at=at,usage=asdict(Usage(349,51)),amount=604000)
    x = dict(turns=[turn],model=T,pending=0)
    def compare(fs):
        return outside.compare(fs,week.scope(),[x])
    assert compare({})['coverage']=='MISSING'
    raw = files(u,c)
    d = compare(raw)
    assert d['days'][0]['status']=='ARITHMETIC_MATCH_ONLY' and d['finality']=='INSUFFICIENT'
    assert d['days'][0]['cost_scope']=='AGGREGATE'
    c[0]['amount_value']='0.000604001'
    delta = files(u,c)
    assert compare(delta)['days'][0]['delta']==1 and not compare(delta)['applied_adjustment']
    assert compare(dict(raw,**delta))['conflicts']
    assert compare(dict(list(raw.items())[:1]))['coverage']=='PARTIAL'
    turn['at'] += 86399
    assert compare(raw)['coverage']=='FULL_PERIOD'
    turn['at'] += 1
    assert compare(raw)['coverage']=='PERIOD_MISMATCH'
    turn['at'] -= 86400
    x.update(pending=1,session='x',at=at)
    assert compare(raw)['days'][0]['delta'] is None


@pytest.mark.parametrize('field,value',[('amount_currency','eur'),('line_item','other'),
                                         ('amount_value','0.0006040001'),('api_key_id','example-other'),
                                         ('organization_id','example-different')])
def test_csv_bad_scope(field,value):
    u,c = specimen()
    c[0][field]=value
    item = dict(turns=[dict(at=NOW,usage=asdict(Usage(349,51)),amount=604000)],model=T,pending=0)
    row = outside.compare(files(u,c),week.scope(),[item])['days'][0]
    assert row['status']=='SCOPE_OR_ACTIVITY_UNVERIFIED'


def test_duplicate_files(tmp_path,monkeypatch):
    for name in list(os.environ):
        if name.startswith('AICHEM_') and name.endswith(('_USAGE','_COST')):
            monkeypatch.delenv(name)
    for i in (1,2):
        (tmp_path/f'cost_2026-12-28_2026-12-29 ({i}).csv').write_bytes(b'same')
    (tmp_path/'private.csv').write_bytes(b'ignored')
    assert len(outside.discover(tmp_path))==1


def stage(parent,example):
    content = loads(example)
    links = []
    for i,(r,events) in enumerate(content.pop()):
        folder = parent/str(i)
        anchor = parent/(str(i)+'-once')
        for sub in (folder,folder/'journal',anchor):
            security.create_private(sub)
        for sub in (folder/'journal',anchor):
            h.ledger.append(sub/'started',dict(id=r['grant']))
        for j,row in enumerate(events):
            name = 'e%03d'%j
            h.ledger.append(folder/'journal'/name,row)
            h.ledger.append(anchor/name,dict(pin=digest(row)))
        security.write_new(folder/'result',canonical(r))
        links.append(digest(r))
    security.write_new(parent/'summary',canonical(content+[links]))


def test_two_independent_processes(tmp_path,example):
    parent = tmp_path/'기존 설치'
    security.create_private(parent)
    stage(parent,example)
    out = tmp_path/'결산 공백'
    code = """
import sys
from pathlib import Path
sys.path[:0] = sys.argv[1:4]
import s324_cli as c
from ai_chem_agent import boundary_check
src,out = map(Path,sys.argv[4:6])
sys.addaudithook(c.restrict(out))
with boundary_check.no_external_io():
    content = c.history.read(src/'summary')
    links = content.pop()
    book = []
    for i,pin in enumerate(links):
        folder = src/str(i)
        report = c.history.read(folder/'result',pin)
        rows = c.history.extract(folder,src/(str(i)+'-once'),report)
        book.append((report,rows))
    data = c.project(content+[book],None,'SYNTHETIC','memory',{},'sample','tree')
    print(c.publish(out,c.report.render(data),lambda:None,*sys.argv[6:]))
"""
    cmd = [sys.executable,'-I','-S','-B','-X','utf8','-c',code,SCRIPTS,ROOT/'agent_host',ROOT/'src',parent,out]
    def snapshot():
        return {f:(f.stat().st_mtime_ns,sha256(f.read_bytes())) for f in parent.rglob('*') if f.is_file()}
    before = snapshot()
    key = subprocess.check_output(cmd).decode().strip()
    assert subprocess.check_output(cmd+[key]).decode().strip()==key
    assert snapshot()==before and len(list((out/key).iterdir()))==6
    assert h.read(out/key/cli.RECEIPT)['package']==key
    (parent/'0-once/e000').write_bytes(b'{}')
    with pytest.raises(Stop):
        h.extract(parent/'0',parent/'0-once',h.read(parent/'0/result'))


def test_output_stability(example,tmp_path):
    files = report.render(project(example))
    out = tmp_path/'b324'
    stable = lambda:None
    def change():
        raise Stop('CHANGED')
    with pytest.raises(Stop,match='CHANGED'):
        cli.publish(out,files,change)
    assert not list(out.iterdir())
    pin = cli.publish(out,files,stable)
    assert cli.publish(out,files,stable)==pin
    with pytest.raises(Stop,match='INPUT_CHANGED'):
        cli.publish(out,dict(files,changed=b'x'),stable,pin)
    (out/pin/'entry-review.json').write_bytes(b'{}')
    with pytest.raises(Stop,match='REPORT_CHANGED'):
        cli.publish(out,files,stable,pin)


@pytest.mark.parametrize('event,args',[('socket.connect',()),('socket.sendto',()),
    ('sqlite3.connect',('file:test?mode=rw',)),('open',('original','w',os.O_WRONLY)),('os.remove',('old',))])
def test_readonly_guard(tmp_path,event,args):
    with pytest.raises(Stop):
        cli.restrict(tmp_path)(event,args)


def test_ps51():
    raw = (SCRIPTS/'Invoke-B4B324Offline.ps1').read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    assert h.PARENT in text and review.PIN in text and "@('Audit','Verify')" in text
    assert all(x not in text for x in ('Read-Host','-Action','Start-Process','??','ForEach-Object -Parallel'))


def test_new_export_cannot_replace_old_pair(tmp_path,monkeypatch):
    f = tmp_path/'AI-Chem-B4-B3-15'
    r = tmp_path/'AI-Chem-B4-B3-18'
    for folder in (f,r):
        security.create_private(folder)
    security.write_new(f/'audit.json',canonical(dict(comparison=dict(pins=['first']))))
    security.write_new(r/'review-sample.json',canonical(dict(activity=dict(pins=['second']))))
    index = dict(first='retained',second='optional',later='other')
    monkeypatch.setattr(h.s316_csv,'candidates',lambda:[index])
    previous = h.count_only.prior_s1
    with h.retained_inputs(tmp_path):
        assert list(h.s316_csv.candidates()[0])==['first','second']
    assert h.s316_csv.candidates()==[index] and h.count_only.prior_s1 is previous


def test_partial_s1_does_not_upgrade_gate(example):
    x = project(example)
    x['s1'] = h.s1_result({S:408},'PARTIAL',digest('test'))
    x.update(evidence='SUMMARY_ONLY',lane='operator')
    result = report.entry(x)
    assert 'S1_EVIDENCE' in result['open_items']
    assert result['internal']=='HOLD' and x['total']['paid']==204140000


def test_cache_components_not_added_to_total():
    u,c = specimen()
    u[0].update(input_cached_tokens='10',input_cached_text_tokens='10',input_cache_write_tokens='4',
                input_cache_write_30m_tokens='4',input_uncached_tokens='335')
    usage = Usage(349,51,cached=10,reasoning=5,write30=4)
    c[0]['amount_value']='0.000595500'
    u,c = [outside.parse(raw)[1][NOW] for raw in week.encode(u,c)]
    day = outside.compare_day(u,c,week.scope(),[(T,dict(usage=asdict(usage),amount=usage.cost(T)))],[])
    assert day['delta']==0
    u[0]['input_cache_write_12h_tokens']='1'
    with pytest.raises(Stop,match='CACHE_BREAKDOWN'):
        outside.compare_day(u,c,week.scope(),[],[])


def test_change_on_verification(tmp_path,example):
    files = report.render(project(example))
    root = tmp_path/'verify'
    pin = cli.publish(root,files,lambda:None)
    def damage():
        (root/pin/'campaign-b324.md').write_bytes(b'changed')
    with pytest.raises(Stop,match='REPORT_CHANGED'):
        cli.publish(root,files,damage,pin)
    assert not (root/pin/cli.RECEIPT).exists()


def test_live_and_memory_not_interchangeable(example):
    with pytest.raises(Stop,match='EVIDENCE_CLASS'):
        review.reconcile(*loads(example),'memory','LEDGER_REPLAY')
    assert review.rules()['result']!=digest(loads(example)[3][-1][0])
