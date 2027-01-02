"""B3.14. Closed transport, synthetic exports and disposable Windows layout."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
import sys

import pytest
import test_b4_s3_schema as retained
import test_b4_s3_adoption as previous
from test_b4_s3_adoption import operator
from ai_chem_agent import Stop, boundary_check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical

sys.path.insert(0,str(previous.SCRIPTS))
try:
    import s314_archive as archive
    import s314_cli as cli
    import s314_engine as engine
    import s314_policy as p
    import s314_week as week
finally:
    sys.path.pop(0)

data = previous.parent
NOW = data.NOW
SENT = week.LAST+60000


@pytest.fixture(autouse=True)
def offline():
    with boundary_check.no_external_io():
        yield


def exports():
    u,c = data.tables()
    fields = dict(zip(week.base.TIME,[str(week.END),str(week.END+86400),
                  data.utc(week.END),data.utc(week.END+86400)]))
    u,c = u[1:]+[fields.copy()],c[1:]+[fields.copy()]
    u.append(dict(u[-2],model=p.SOL,input_tokens=561,input_text_tokens=561,input_uncached_tokens=561))
    c[-2]['amount_value'] = '0.005784000'
    return u,c


def scope():
    return dict(data.scope(),evidence='PROVIDER_USAGE',sample=dict(attempt=SENT,reply=SENT+1,
                spent=True,pending=125440000,exposure=132122000,reference=1272000,
                comparison='ARITHMETIC_MATCH_ONLY'))


def test_both_weeks():
    u,c = exports()
    row = week.compare(scope(),data.encode(*data.tables()),data.encode(u[::-1],c[::-1]))
    assert row['status']=='ARITHMETIC_MATCH_ONLY' and row['released']==0
    assert row['usage_rows']==[8,9] and row['requests']==[6,7] and row['http_delta']==2
    assert row['total_nusd']==[12572900,13844900] and row['reference']==1272000
    assert row['attribution']==row['adjustments']=='UNVERIFIED' and row['external_bill']=='NOT_VERIFIED'


@pytest.mark.parametrize('fault',['gap','edge','repeat','epoch','iso','key','project','user',
    'tokens','cached','calls','model','corrected','currency','attribution','line','rounding',
    'subunit','offset','overlap','duplicate','day'])
def test_shift_rejection(fault):
    u,c = exports()
    if fault=='gap':
        u.pop(0)
    elif fault=='edge':
        c[-1]['amount_value']='0.00000000'
    elif fault=='repeat':
        c.append(c[-1])
    elif fault=='day':
        u[-1].update({k:u[0][k] for k in week.base.TIME})
    elif fault=='overlap':
        u[1]['service_tier']='other'
    elif fault=='duplicate':
        u.append(u[-1])
    elif fault=='offset':
        c[1]['amount_value']='0.000106800'
        c[2]['amount_value']='0.000604100'
    elif fault in ('currency','attribution','line','rounding','subunit'):
        k,v={'currency':('amount_currency','eur'),'attribution':('project_id','other'),
             'line':('line_item','extra'),'rounding':('amount_value','0.00578'),
             'subunit':('amount_value','0.0057840001')}[fault]
        c[-2][k]=v
    else:
        k,v={'epoch':('start_time',str(week.LAST+1)),'iso':('end_time_iso',data.utc(week.LAST)),
             'key':('api_key_id','other'),'project':('project_id','other'),'user':('user_id','other'),
             'tokens':('input_tokens',562),'cached':('input_cached_tokens',1),
             'calls':('num_model_requests',2),'model':('model',data.A),
             'corrected':('output_tokens',16)}[fault]
        u[-1][k]=v
    with pytest.raises(Stop):
        week.compare(scope(),data.encode(*data.tables()),data.encode(u,c))


def write_pair(folder):
    for name,raw in zip(week.NAMES,data.encode(*exports())):
        (folder/name).write_bytes(raw)


def test_select_and_seal(tmp_path,monkeypatch):
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    folder=tmp_path/'Downloads'
    folder.mkdir()
    write_pair(folder)
    for name,raw in zip(week.old.NAMES,data.encode(*data.tables())):
        (folder/name).write_bytes(raw)
    for prefix in ('WEEK','SHIFT'):
        for suffix in ('USAGE','COST'):
            monkeypatch.delenv('AICHEM_'+prefix+'_'+suffix,raising=False)
    r,stable=week.inspect(scope())
    assert len(set(r['pins']))==4
    path=folder/week.NAMES[0]
    extra=path.with_name(path.stem+' (1).csv')
    extra.write_bytes(path.read_bytes())
    stable()
    extra.write_bytes(b'other')
    with pytest.raises(Stop,match='MULTIPLE_EXPORTS'):
        stable()
    monkeypatch.setenv('AICHEM_SHIFT_USAGE',str(path))
    with pytest.raises(Stop,match='EXPLICIT_PAIR_REQUIRED'):
        week.inspect(scope())
    monkeypatch.setenv('AICHEM_SHIFT_COST',str(folder/week.NAMES[1]))
    _,stable=week.inspect(scope())
    path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(Stop,match='CSV_CHANGED'):
        stable()


@pytest.mark.parametrize('name',['request','model','stage','campaign','daily','month'])
@pytest.mark.parametrize('delta',[-1,0,1])
def test_integer_thresholds(name,delta):
    caps = p.limits()
    for limit in ([90000000,124006000] if name=='model' else [caps[name]]):
        c = dict(caps,**{name:limit})
        result=p.deficits(dict(c,**{name:limit+delta}),c)
        assert result==({'LIMIT_'+name.upper():1} if delta==1 else {})
    with pytest.raises(Stop,match='LIMIT_SCOPE'):
        p.deficits(dict(caps,**{name:True}),caps)


def observe(at=NOW,value='ENFORCED 202701 0.50 REMAINING 0.494216'):
    return p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',value)


def test_fixed_amounts():
    policy=p.policy()
    assert policy['active'] is False and policy['limits']==p.previous.policy()['limits']
    assert policy['request']==p.parent.policy()['request'] and policy['rule']=='U2-SOL-4'
    v=p.budget(scope(),observe(),NOW)
    assert v['shortfalls']=={'LIMIT_MODEL':34006000} and v['model_remaining']==6954000
    assert v['previous_model']==83046000 and v['observed']==5784000
    assert v['available']==295200000 and v['margin']==254240000
    assert v['values']==dict(request=20480000,model=124006000,stage=450560000,
                             campaign=734720000,daily=40960000,month=245760000)
    assert v['pending']==125440000 and v['exposure']==132122000 and v['combined_risk']==173082000
    assert v['released']==0 and v['reference_only']==1272000
    assert p.projection(scope(),week.END)['values']['daily']==81920000
    feb=p.projection(scope(),NOW+31*86400)
    assert feb['prior_month']==0 and feb['shortfalls']==v['shortfalls']
    assert feb['values']['campaign']==v['values']['campaign']
    assert 'MONTH_WINDOW' in p.projection(scope(),p.base.key.month_window('202701')[1])['shortfalls']


@pytest.mark.parametrize('value',['?','ERROR','CONFLICT','ENFORCED 202701 0.50 REMAINING 0.494216001',
    'ENFORCED 202701 0.50 REMAINING 0.494215999','ENFORCED 202701 0.50 REMAINING 0.040959999',
    'ENFORCED 202701 0.51 NOT_DISPLAYED','ENFORCED 202702 0.50 NOT_DISPLAYED'])
def test_nonmatching_balance(value):
    with pytest.raises(Stop):
        p.budget(scope(),observe(value=value),NOW)


@pytest.fixture
def lane(operator):
    root=operator.root.parent/p.ROOT
    security.create_private(root)
    ctx=archive.binding(root,'operator','head','tree','owner',scope())
    operator.io.balance='ENFORCED 202701 0.50 REMAINING 0.494216'
    operator.io.peer=engine.sol.Witness()
    book=engine.Sample(root,ctx,lambda:None,operator.clock)
    return SimpleNamespace(io=operator.io,book=book,clock=operator.clock,
                           call=lambda action:cli.dispatch(book,action))


def ready(op):
    previous.prepare(op)
    op.call('Adopt')
    op.call('Issue')


def test_separate_decisions(lane):
    # A cold Preflight also requires the independently compared shift report.
    shift=week.compare(scope(),data.encode(*data.tables()),data.encode(*exports()))
    root=lane.book.root
    ctx=archive.binding(root,"operator","head","tree","owner",dict(scope(),shift=shift))
    lane.book=engine.Sample(root,ctx,lambda:None,lane.clock)
    lane.call=lambda action:cli.dispatch(lane.book,action)
    state=lane.call('Preflight')
    assert not list(lane.book.root.iterdir()) and not lane.io.prompts
    assert {'OWNER_AUTHORITY','LIMIT_MODEL','FOUR_HOLDS','KEY_BALANCE'}<=set(state['blockers'])
    previous.prepare(lane)
    with pytest.raises(Stop,match='ADOPTION_REQUIRED'):
        lane.call('Issue')
    assert not lane.book.anchor.exists()
    lane.call('Adopt')
    assert 'LIMIT_MODEL' not in lane.call('Preflight')['blockers']
    assert not lane.book.anchor.exists() and not lane.io.key_reads
    with pytest.raises(Stop,match='ISSUE_REQUIRED'):
        lane.call('Run')
    lane.call('Refresh')
    lane.call('Review')
    lane.call('Practice')
    with pytest.raises(Stop,match='ADOPTION_REQUIRED'):
        lane.call('Issue')


@pytest.mark.parametrize('name',list(p.AMEND)+['claim','budget','issue','provider_bound','final'])
def test_refusal(lane,name):
    lane.io.decline=name
    previous.prepare(lane)
    if name in p.AMEND:
        with pytest.raises(Stop,match='DECLINED'):
            lane.call('Adopt')
    else:
        lane.call('Adopt')
        if name=='final':
            lane.call('Issue')
            assert lane.call('Run')['disposition']=='HOLD'
            assert lane.book.used.exists()
        else:
            with pytest.raises(Stop,match='DECLINED'):
                lane.call('Issue')
    assert lane.book.anchor.exists()==(name in ('issue','provider_bound','budget','final'))
    assert not lane.io.key_reads and not lane.io.peer.sent


@pytest.mark.parametrize('change',['limit','binding','model','count','text','copy'])
def test_adoption_scope(lane,change):
    previous.prepare(lane)
    lane.call('Adopt')
    book=lane.book
    path=book.decision_path(book.latest()[1])
    row=cli.s3_book.read(path)
    if change in ('limit','model','count'):
        row['scope'][{'limit':3,'model':0,'count':2}[change]]=0
    elif change=='binding':
        row['release']=digest('another')
    elif change=='text':
        row['choices'][1][2]=digest('another')
    else:
        row['policy']=p.previous.PIN
    path.write_bytes(canonical(dict(body=row,seal=digest(row))))
    with pytest.raises(Stop,match='AMENDMENT_INVALID'):
        lane.call('Issue')
    assert not book.anchor.exists()


@pytest.mark.parametrize('fault',['race','partial','replacement','revoked','reverse','expired'])
def test_one_use(lane,fault):
    book=lane.book
    previous.prepare(lane)
    lane.call('Adopt')
    if fault=='race':
        start=Barrier(2)
        def issue(_):
            start.wait(timeout=10)
            try:
                return lane.call('Issue')['permission']
            except FileExistsError:
                return 'RACE'
            except Stop as exc:
                assert str(exc)=='ALREADY_CLAIMED'
                return 'RACE'
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(issue,range(2)))==['ISSUED','RACE']
    elif fault=='partial':
        security.create_private(book.anchor)
    else:
        lane.call('Issue')
        if fault=='replacement':
            old=book.root.rename(book.root.with_name('earlier'))
            security.create_private(book.root)
            assert old.exists()
            with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
                book.check_install()
            with pytest.raises(Stop,match='ALREADY_CLAIMED'):
                engine.Sample(book.root,archive.binding(book.root,'operator','head','tree','owner',
                    scope()),lambda:None,lane.clock).vacant()
            return
        if fault=='revoked':
            book.revoke()
        else:
            lane.clock.at+=-1 if fault=='reverse' else 900
        with pytest.raises(Stop,match='REVOKED|CLOCK_CHANGED|DECISION_TIME|GRANT|TIME_SHORT|OBSERVATION_EXPIRED|RELEASE_CHANGED'):
            lane.call('Run')
        lane.clock.at=NOW
        with pytest.raises(Stop,match='ALREADY_USED'):
            lane.call('Run')
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        lane.call('Issue')
    assert not lane.io.peer.sent


@pytest.mark.parametrize('fault,reason',[
    ('null',None),('absent',None),('object','UNSUPPORTED_OUTPUT_SCHEMA'),('unknown','UNKNOWN_FIELD'),
    ('call','CALL_ID_REUSE'),('extra','DECLARATION_CHANGED'),('late','TURN_TWO_TOOL'),
    ('hosted','HOSTED_WEB_NONZERO'),('usage','USAGE_MISSING'),('lost','DISCONNECT'),
    ('over','OVER_LIMIT'),('ttl','CACHE_TTL'),('timeout','TIMEOUT'),('429','RATE_LIMIT')])
def test_real_adapter_closed_pipe(lane,fault,reason,monkeypatch):
    send=engine.sol.Witness.send
    def send_fixture(self,*args):
        reply=send(self,*args)
        if len(self.sent)!=(4 if fault=='late' else 2):
            return reply
        body=loads(reply.raw)
        if fault=='absent':
            del body['tools'][0]['output_schema']
        elif fault=='object':
            body['tools'][0]['output_schema']={}
        elif fault=='unknown':
            del body['tools'][0]['output_schema']
            body['tools'][0]['untrusted']=False
        elif fault=='extra':
            body['tools'].append(dict(type='web_search'))
        elif fault=='late':
            body['output']=[data.turn()[1]['output'][0]]
        elif fault=='hosted':
            body['tool_usage']['web_search']['num_requests']=1
        elif fault=='call':
            body['output'][0]['call_id']=body['id']
        elif fault=='usage':
            del body['usage']
        elif fault=='over':
            body['usage'].update(output_tokens=2000,total_tokens=2561)
        elif fault=='ttl':
            body['prompt_cache_options']=dict(ttl='12h')
        elif fault=='lost':
            raise Stop('DISCONNECT')
        elif fault=='timeout':
            raise TimeoutError
        elif fault=='429':
            return replace(reply,status=429,raw=b'{}')
        return replace(reply,raw=canonical(body))
    monkeypatch.setattr(engine.sol.Witness,'send',send_fixture)
    ready(lane)
    with pytest.raises(Stop,match='LANE'):
        engine.run(lane.book,lane.io.peer)
    assert not lane.book.used.exists()
    result=lane.call('Run')
    assert result==lane.call('Reconcile')==lane.call('Export')
    assert result['ranking']==result['s4']==result['live_dispatch']=='HOLD'
    assert lane.io.key_reads==1 and result['http_attempts']==len(lane.io.peer.sent)
    if reason:
        assert result['stop']['reason']==reason and result['disposition']=='HOLD'
        assert result['tools']==int(fault=='late')
        if fault=='usage':
            assert result['combined_unresolved']==145920000 and result['combined_nusd']==152602000
        if fault=='object':
            assert result['stop']['detail']['field']=='tools[0].output_schema'
    else:
        assert result['models'][p.SOL]['grade']=='GRADED_PASS'
        assert result['http_attempts']==4 and result['tools']==1
        assert result['settled_nusd']==6648000 and result['combined_unresolved']==125440000
    with pytest.raises(Stop,match='ALREADY_USED'):
        lane.call('Run')


def test_revocation_at_intent(lane,monkeypatch):
    ready(lane)
    append=engine.ledger.Writer.add
    def revoke(writer,kind,**fields):
        append(writer,kind,**fields)
        if kind=='attempt' and fields['seq']==1:
            lane.book.revoke()
    monkeypatch.setattr(engine.ledger.Writer,'add',revoke)
    result=lane.call('Run')
    assert result['stop']['reason']=='REVOKED' and len(lane.io.peer.sent)==1
    assert result['combined_unresolved']==145920000


def test_windows_sequence(operator,monkeypatch,capsys):
    op = operator
    local = op.root.parent
    args = previous.previous_install(op,monkeypatch)
    folder,owner,proof,history,stable,pair = args
    op.release['inherited'] = archive.source.inherited(*args)[1]
    op.clock.at = SENT
    old = retained.seed(op)
    op.clock.at = NOW
    root13 = local/p.parent.ROOT
    security.create_private(root13)
    report = archive.s313_replay.review(old,root13,dict(head=p.PARENT,tree=p.TREE))
    for name in ('Audit','Export'):
        archive.s313_cli.publish(root13,name,report,lambda:None)
    before = archive.s39_incident.snapshot(old)
    op.io.key_reads = 0
    op.io.prompts.clear()
    op.io.balance = 'ENFORCED 202701 0.50 REMAINING 0.494216'
    op.io.peer = engine.sol.Witness()
    monkeypatch.syspath_prepend(str(previous.SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    monkeypatch.setattr(cli,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setattr(cli.s3_book,'Clock',lambda:op.clock)
    parent = archive.source.parent
    monkeypatch.setattr(parent.history,'historical',lambda home,pin:(proof,history,stable))
    write_pair(local)
    for key,value in zip(('AICHEM_WEEK_USAGE','AICHEM_WEEK_COST','AICHEM_USAGE_CSV','AICHEM_COST_CSV',
                          'AICHEM_SHIFT_USAGE','AICHEM_SHIFT_COST'),
                         (*pair,local/'old-usage',local/'old-cost',*(local/k for k in week.NAMES))):
        monkeypatch.setenv(key,str(value))
    head,tree,pin = 'a'*40,'b'*40,digest('fixture')
    refs = {}
    for mod,name,ref in [(cli,p.ROOT,(head,p.PARENT,tree)),
                         (archive.s313_cli,p.parent.ROOT,(p.PARENT,p.parent.PARENT,p.TREE)),
                         (cli.s312_cli,p.previous.ROOT,(p.parent.PARENT,p.previous.SOURCE_PARENT,p.parent.TREE)),
                         (parent,p.old.ROOT,(p.previous.PARENT,p.old.PARENT,p.previous.TREE))]:
        monkeypatch.setattr(mod,'REPO',local/(name+'-src'))
        refs[mod.REPO]=ref
    def git(command,**kwargs):
        ref = refs[Path(command[command.index('-C')+1])]
        return b'' if 'status' in command else ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    capsys.readouterr()
    stamps=set()
    for name in ('Audit','Verify','Preflight','Audit'):
        cli.execute(name,head,tree,pin)
        output=capsys.readouterr().out
        assert ('LIMIT_MODEL' if name=='Preflight' else 'REAL_CALLS=0') in output
        stamps.add(output.split('SHA256=')[-1].strip())
    assert len(stamps)==1 and not (local/p.ANCHOR).exists() and not op.io.key_reads
    for name in cli.ACTIONS[1:]:
        cli.execute(name,head,tree,pin)
    assert len(op.io.peer.sent)==4 and op.io.key_reads==1 and 'COMPLETE' in capsys.readouterr().out
    assert len(list((local/p.ROOT).glob('result-*.json')))==1
    assert before==archive.s39_incident.snapshot(old) and archive.source.stamp(folder)
    (root13/'receipt.json').write_bytes(b'changed')
    with pytest.raises(Stop,match='RECEIPT_CHANGED'):
        cli.execute('Audit',head,tree,pin)


def test_powershell_offline_and_acl():
    ps=(previous.SCRIPTS/'Invoke-B4B314.ps1').read_text(encoding='ascii')
    assert all(v in ps for v in (p.PIN,p.TEXT,p.PARENT,"$Action = 'Offline'",
               "@('Audit','Verify','Preflight')",'WaitForExit(15000)','REPORT_CHANGED'))
    assert 'AICHEM_SHIFT_USAGE' in ps and 'AICHEM_WEEK_USAGE' in ps
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('me','me',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
