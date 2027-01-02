"""B3.19 operator lane. Replace OS and the worker pipe, never the cost or approval logic."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import sys
from uuid import uuid4

import pytest
import test_b4_s4_pair as old
from test_b4_s4_pair import lane, operator
from ai_chem_agent import Stop, boundary_check, resume_check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import canonical
from ai_chem_input.config import loads

sys.path.insert(0,str(old.prev.previous.SCRIPTS))
try:
    import s319_cli as cli
    import s319_policy as p
    import s319_archive as archive
    import s319_book as books
    import s319_flow as wizard
    import s319_output as diag
    import s319_session as session
    import s319_ui as ui
finally:
    sys.path.pop(0)

AT = old.AT
PUBLIC = dict(resume_check.TARGET,tracking=resume_check.KEY)
ANSWERS = dict(org='NOT_VISIBLE',project='NOT_VISIBLE',balance='NOT_DISPLAYED',wrong='STOP')


@pytest.fixture(autouse=True)
def isolated():
    with boundary_check.no_external_io():
        yield


def target():
    return dict(old.archive.archive.fixture(),target=old.last.scope()['target'],
                tracking=old.last.scope()['tracking'],evidence='PROVIDER_USAGE')


def history():
    return archive.extend(target(),AT,AT,AT,dict(spent=True,detail='UNKNOWN'))


class Control:
    def __init__(self,value):
        self.value = value

    def get(self):
        return self.value


class View:
    def clear_key(self):
        self.secret.value = ''

    def prepare(self):
        f = self.flow
        ticket = f.page()
        self.boxes = {k:Control(1) for k in f.names()}
        self.entries = {k:Control(v) for k,v in self.answers.items()} if f.stage=='Refresh' else {}
        if f.stage=='Run':
            self.secret = Control('synthetic_'+uuid4().hex)
            self.io.key_reads+=1
        return ticket

    def click(self):
        self.flow.capture(self,self.prepare())
        return self.flow.advance()

    def through(self,name):
        for stage in wizard.STEPS:
            if stage==name:
                return
            self.click()


@pytest.fixture
def view(operator,monkeypatch):
    monkeypatch.setattr(ui,'Window',View)
    root = operator.root.parent/p.ROOT
    security.create_private(root)
    ctx = books.binding(root,history(),'owner','head','tree','operator')
    operator.clock.at = AT
    v = View()
    v.io = operator.io
    v.io.peer = session.Witness()
    v.answers = dict(ANSWERS)
    def reopen():
        book = books.Campaign(root,ctx,lambda:None,operator.clock)
        book.activity = dict(status='NO_NEW_EXPORT')
        return book
    v.reopen = reopen
    v.book = reopen()
    v.flow = wizard.Flow(v.book,v,PUBLIC)
    return v


def mutate(peer,fn):
    send = peer.send
    def post(path,body,cancelled):
        r = send(path,body,cancelled)
        data = loads(r.raw)
        slot = len(peer.sent)
        status = fn(slot,data)
        return replace(r,raw=canonical(data),status=status or r.status)
    peer.send = post


def test_predecessor(lane,monkeypatch):
    pair = p.wire.Question('S4','S2',p.MODELS[0],1024).build()
    assert len(pair.create)==3493
    assert pair.binding['count']=='77e60f771a9a456c8353f574eab51e7fcf5367423104ac77c61575c67aa0db5d'
    assert pair.binding['create']=='c7c2a495111fb41746e759fc96e65eb6af466890da56409a1a13873da7497281'
    body = loads(pair.create)
    assert 'limit=10' not in body['instructions']
    assert body['tools'][0]['parameters']['properties']['limit']['maximum']==25
    def legacy(slot,data):
        if slot==1:
            data['input_tokens']=641
        else:
            data['usage'].update(input_tokens=641,output_tokens=37,total_tokens=678)
            item = data['output'][-1]
            item['arguments']=canonical(dict(loads(item['arguments']),limit=25)).decode()
    mutate(lane.io.peer,legacy)
    old.prepare(lane)
    report = lane.call('Run')
    assert report['stop']['reason']=='TOOL_ARGUMENTS' and report['tools']==0
    lane.call('Export')
    assert lane.book.authority()['id']!=cli.ledger.read(lane.book.anchor/'claim')['id']
    with pytest.raises(Stop,match='B318_RESULT'):
        archive.consumed(lane.book)
    before = archive.snapshot(lane.book)
    monkeypatch.setattr(p,'RESULT',digest(report))
    verified = archive.consumed(lane.book)
    assert verified['incident']['detail']=='UNKNOWN' and verified['ledger'][-1][1]==691200000
    assert before==archive.snapshot(lane.book)
    (lane.book.log/'e008').write_bytes(b'{}')
    with pytest.raises(Stop):
        archive.consumed(lane.book)


@pytest.mark.parametrize('model,case',p.ORDER)
def test_wire(model,case):
    pair = p.Question('S4',case,model,1024).build()
    old_pair = p.wire.Question('S4',case,model,1024).build()
    for attr in ('count','create'):
        expected = loads(getattr(old_pair,attr))
        expected['instructions']+=p.PAGE
        assert p.wire.wire(expected)==getattr(pair,attr)
    assert pair.binding!=old_pair.binding


@pytest.mark.parametrize('name',list(p.limits(True)))
@pytest.mark.parametrize('delta',[-1,0,1])
def test_caps(name,delta):
    caps = p.limits(True)
    assert p.gaps(dict(caps,**{name:caps[name]+delta}),caps)==({name:1} if delta>0 else {})


def test_totals():
    now = p.projection(history(),AT)
    assert now['values']==dict(request=102400000,stage=1382400000,sol=400486000,
                              astra=1602392000,daily=1628160000,month=1792000000,campaign=2280960000)
    assert now['combined_risk']==840010000 and now['remaining_internal']==208000000
    assert now['shortfalls']['daily']==628160000 and p.PRIOR==148810000
    tomorrow = p.projection(history(),AT+86400)
    assert 'daily' not in tomorrow['shortfalls'] and tomorrow['proposed']['daily']==1000000000
    assert 'daily' not in p.amendments(dict(costs=tomorrow))
    end = p.base.key.month_window(now['prior']['utc_month'])[1]
    assert p.projection(history(),end-3599)['after_amendment']['MONTH_WINDOW'] is None


@pytest.mark.parametrize('value',['REMAINING 0.691199999','REMAINING 2.0','REMAINING 0.01','ZERO_USAGE 2.00'])
def test_balance(view,value):
    view.answers['balance'] = value
    with pytest.raises(Stop):
        view.click()
    assert not view.io.peer.sent


def test_current_route():
    data = {k:[v,v] for k,v in PUBLIC.items()}
    assert archive.resolve(target(),data)==PUBLIC
    data.pop('key_label')
    assert set(archive.resolve(target(),data))==set(PUBLIC)-{'key_label'}
    data['project'].append(PUBLIC['project']+'x')
    with pytest.raises(Stop):
        archive.resolve(target(),data)


@pytest.mark.parametrize('name',archive.PUBLIC)
def test_public_boundary(name):
    with pytest.raises(Stop):
        archive.match(target(),name,'sk-'+'placeholder')
    with pytest.raises(Stop):
        archive.match(target(),name,PUBLIC[name]+'x')


def test_success(view):
    view.answers['balance']='REMAINING 1.977528'
    view.through('Run')
    assert not view.io.peer.sent and view.io.key_reads==0
    result = view.click()
    assert result['disposition']=='COMPLETE' and result['tools']==8
    assert result['http']==24 and result['settled']==192000000 and result['unresolved']==0
    assert result['combined_pending']==125440000 and result['exposure']==340810000
    assert result['full_four_model']=='NOT_RUN' and result['ranking']==result['s5']=='HOLD'
    assert result['predecessor']['detail']=='UNKNOWN'
    assert [r['selected'][1] for r in result['sessions']]==['get_job_status']*2+['inspect_results']*2
    assert view.secret.get()=='' and view.flow.secret is None and view.io.key_reads==1
    assert cli.publish(view.book,True)==cli.publish(view.reopen(),False)==result
    assert 'GRADED_PASS' in ui.summary(result)
    for root in (view.book.root,view.book.anchor):
        for path in root.rglob('*'):
            if path.is_file():
                assert b'synthetic_' not in path.read_bytes()
    with pytest.raises(Stop):
        wizard.Flow(view.reopen(),view,PUBLIC)
    with pytest.raises(Stop):
        session.run(view.book)
    assert len(view.io.peer.sent)==24


@pytest.mark.parametrize('code',[
    'LIMIT_VALUE','VIEW_VALUE','WINDOW_VALUE','CURSOR_TYPE','FUNCTION_NAME','ARGUMENT_STRING',
    'DUPLICATE_KEY','NONFINITE','ARGUMENT_JSON','ARGUMENT_OBJECT','LIMIT_TYPE','MISSING_KEY',
    'EXTRA_KEY','CALL_COUNT','OUTPUT_POSITION','ITEM_TYPE','EXTRA_OUTPUT','REPLY_STRUCTURE',
    'RECORD_REF_VALUE','METRIC_GROUP_VALUE','REPLY_REFUSAL'])
def test_wire_rejection(view,code):
    slot = {'RECORD_REF_VALUE':4,'METRIC_GROUP_VALUE':16,'REPLY_REFUSAL':6}.get(code,2)
    def inject(n,data):
        if n!=slot:
            return
        items = data['output']
        item = items[-1]
        if code=='REPLY_REFUSAL':
            item['content'][0]['type']='refusal'
            return
        args = loads(item['arguments'])
        if code=='MISSING_KEY':
            del args['cursor']
        else:
            args.update({'LIMIT_TYPE':dict(limit=True),'LIMIT_VALUE':dict(limit=25),
                         'VIEW_VALUE':dict(view='CALCULATIONS'),'WINDOW_VALUE':dict(window='ENDED_YESTERDAY'),
                         'CURSOR_TYPE':dict(cursor=''),'EXTRA_KEY':dict(redacted='private'),
                         'RECORD_REF_VALUE':dict(record_ref='private'),
                         'METRIC_GROUP_VALUE':dict(metric_group='private')}.get(code,{}))
        item['arguments'] = {'ARGUMENT_STRING':args,'ARGUMENT_JSON':'{','DUPLICATE_KEY':'{"x":0,"x":1}',
                             'NONFINITE':'{"x":NaN}','ARGUMENT_OBJECT':'[]'}.get(code,canonical(args).decode())
        if code=='CALL_COUNT':
            items.append(item)
        if code=='OUTPUT_POSITION':
            items.reverse()
        if code=='EXTRA_OUTPUT':
            items.insert(0,dict(type='message'))
        if code=='ITEM_TYPE':
            item['type']='private'
        if code=='FUNCTION_NAME':
            item['name']='private'
        if code=='REPLY_STRUCTURE':
            item['extra']='private'
    mutate(view.io.peer,inject)
    view.through('Run')
    report = view.click()
    assert report['stop']['reason']==code and report['http']==slot
    assert report['tools']==slot//6*2+(slot%6==4) and bool(report['unresolved'])==(code=='ITEM_TYPE')
    row = report['sessions'][(slot-1)//6]
    assert row['diagnostic']['code']==code and b'private' not in canonical(report)
    assert session.reconcile(view.reopen())==report


def test_continue_only_safe(view):
    view.answers['wrong']='CONTINUE'
    peer = view.io.peer
    original = peer.send
    def first(path,body,cancelled):
        response = original(path,body,cancelled)
        if len(peer.sent)==2:
            data = loads(response.raw)
            item = data['output'][-1]
            item['arguments']=canonical(dict(loads(item['arguments']),limit=25)).decode()
            # Independent provider begins the next context without four unused HTTP calls.
            peer.sent.extend([None]*4)
            return replace(response,raw=canonical(data))
        return response
    peer.send = first
    view.through('Run')
    result = view.click()
    assert result['disposition']=='GRADED_FAIL' and result['http']==20 and result['tools']==6
    assert result['sessions'][0]['evaluation']=='GRADED_FAIL'
    assert all(r['evaluation']=='GRADED_PASS' for r in result['sessions'][1:])
    assert session.reconcile(view.reopen())==result


@pytest.mark.parametrize('fault',['cross','unknown','timeout','overspent','429','revoke','clock','excess'])
def test_abort(view,fault):
    view.answers['wrong']='CONTINUE'
    record = []
    def change(n,data):
        if n==4:
            record.append(data['output'][-1]['arguments'])
        if n==10:
            item = data['output'][-1]
            if fault=='cross':
                item['arguments']=record[0]
            if fault=='unknown':
                del data['usage']
            if fault=='timeout':
                raise TimeoutError
            if fault=='429':
                return 429
            if fault=='overspent':
                data['usage'].update(input_tokens=50000,total_tokens=50128)
            if fault=='revoke':
                view.book.revoke()
            if fault=='clock':
                view.book.clock.at-=1
            if fault=='excess':
                data['usage'].update(input_tokens=2561,total_tokens=2689)
    mutate(view.io.peer,change)
    view.through('Run')
    if fault=='clock':
        with pytest.raises(Stop):
            view.click()
    else:
        result = view.click()
        assert result['disposition']=='HOLD'
        if fault in ('unknown','timeout','429','overspent','excess'):
            assert result['unresolved']>=92160000
        if fault=='cross':
            assert result['stop']['reason']=='RECORD_REF_VALUE'
    assert len(view.io.peer.sent)==10


def test_double_event(view):
    f = view.flow
    ticket = view.prepare()
    with pytest.raises(Stop):
        f.capture(object(),ticket)
    view.boxes['custody'].value = 0
    with pytest.raises(Stop):
        f.capture(view,ticket)
    view.boxes['custody'].value = 1
    f.capture(view,ticket)
    with pytest.raises(Stop):
        f.capture(view,ticket)
    f.advance()
    with pytest.raises(Stop):
        f.advance()
    f.stop()
    assert not view.io.peer.sent and not view.book.anchor.exists()


@pytest.mark.parametrize('point',['Refresh','Practice','Issue','Run'])
def test_close(view,point):
    view.through(point)
    view.flow.stop()
    assert view.book.anchor.exists()==(point=='Run')
    if point=='Run':
        assert session.reconcile(view.reopen())['revoked']
        with pytest.raises(Stop):
            wizard.Flow(view.reopen(),view,PUBLIC)
    assert not view.io.peer.sent


def test_competing_window(view):
    view.through('Issue')
    rival = View()
    rival.answers = dict(ANSWERS)
    rival.flow = wizard.Flow(view.reopen(),rival,PUBLIC)
    rival.click()
    with pytest.raises(Stop):
        view.click()
    assert not view.book.anchor.exists()


@pytest.mark.parametrize('kind',['grant','partial','started','expired','tamper','report'])
def test_interrupt(view,monkeypatch,kind):
    view.through('Run')
    b = view.book
    if kind=='grant':
        assert not session.reconcile(view.reopen())['consumed']
    if kind=='expired':
        b.clock.at+=1801
        with pytest.raises(Stop):
            view.click()
    if kind=='partial':
        (b.log/'grant').unlink()
        with pytest.raises(Stop,match='PARTIAL_CLAIM'):
            session.reconcile(view.reopen())
    if kind in ('report','tamper','started'):
        def stop(*args):
            raise OSError
        monkeypatch.setattr(view.io.peer,'send',stop)
        result = view.click()
        assert result['http']==1 and result['disposition']=='HOLD'
        if kind=='tamper':
            (b.log/'e000').write_bytes(b'{}')
            with pytest.raises(Stop):
                session.reconcile(view.reopen())
        elif kind=='report':
            with pytest.raises(FileNotFoundError):
                cli.publish(view.reopen(),False)
            assert result==cli.publish(view.reopen(),True)==cli.publish(view.reopen(),False)
    with pytest.raises(Stop):
        wizard.Flow(view.reopen(),view,PUBLIC)


def test_approval_injection(view):
    with pytest.raises(Stop):
        view.flow.rehearse()
    with pytest.raises(Stop):
        view.flow.advance()
    with pytest.raises(Stop):
        # Unsupported command must fail before importing Windows runtime modules.
        cli.execute('Run','x','y','z')
    assert not view.io.peer.sent


def test_stale_close(view):
    f = view.flow
    token = view.prepare()
    f.stop()
    with pytest.raises(Stop):
        f.capture(view,token)


def test_spacing_and_null():
    q = p.Question('S4','S2',p.MODELS[0],1024)
    peer = session.Witness()
    pair = q.build()
    peer.send(session.COUNT,pair.count,lambda:False)
    data = loads(peer.send(session.PATH,pair.create,lambda:False).raw)
    item = data['output'][-1]
    item['arguments']=' { "limit":10 , "cursor":null, "window":"SNAPSHOT", "view":"OBSERVED_JOBS" } '
    assert diag.inspect(data,p.MODELS[0],'S2',1,None)==item
    q.conv.close()


def test_failed_diagnostic_write(view,monkeypatch):
    view.through('Run')
    def fault(slot,data):
        if slot==2:
            data['output'][-1]['arguments']='{}'
    mutate(view.io.peer,fault)
    append = cli.ledger.append
    def write(path,row):
        if row.get('kind')=='hold':
            raise OSError
        append(path,row)
    monkeypatch.setattr(cli.ledger,'append',write)
    with pytest.raises(OSError):
        view.click()
    result = session.reconcile(view.reopen())
    assert result['http']==2 and result['settled']>0 and result['disposition']=='HOLD'


def test_memory_install(tmp_path):
    assert archive.simulate(tmp_path)['http']==24


def test_csv_discovery(tmp_path,monkeypatch):
    data = old.prev.data
    for suffix,raw in zip(('USAGE','COST'),data.encode(*data.tables())):
        path = tmp_path/(suffix+'.csv')
        path.write_bytes(raw)
        monkeypatch.setenv('AICHEM_WEEK_'+suffix,str(path))
    assert archive.public(target())=={k:v for k,v in PUBLIC.items() if k!='key_label'}
    monkeypatch.delenv('AICHEM_WEEK_COST')
    with pytest.raises(Stop,match='EXPLICIT_PAIR_REQUIRED'):
        archive.public(target())


def test_windows_surface():
    source = cli.REPO
    ps = (source/'scripts/windows/Invoke-B4B319.ps1').read_text('ascii')
    cmd = (source/'Start-AIChem.cmd').read_text('ascii')
    assert '-STA' in cmd and '-Action Wizard' in cmd and '%*' not in cmd
    assert all(k in ps for k in (p.PIN,p.TEXT,p.MATRIX,p.PARENT))
    assert "ValidateSet('Offline','Wizard')" in ps and "('Audit','Verify')" in ps
    assert 'EnvironmentVariables.Clear()' in ps and '$launchPin' in ps
    assert '-I -S -B -X utf8' in ps and 'REPORT_CHANGED' in ps


def test_replay_bound_install(operator,monkeypatch):
    home = operator.root.parent
    path = home/p.old.ROOT
    security.create_private(path)
    prior = target()
    prior['archive'] = digest('fixture')
    activity = dict(status='NO_NEW_EXPORT')
    ctx = old.books.binding(path,prior,'owner',p.PARENT,p.TREE,'operator')
    monkeypatch.setattr(old.archive,'simulate',lambda path:old.archive.SYNTHETIC)
    guard,stamp = old.cli.install(path,ctx,lambda:None,True)
    operator.clock.at = AT
    book = old.books.Campaign(path,ctx,guard,operator.clock)
    book.activity = activity
    def save(name,body):
        cli.campaign_offline.publish(path/name,body,guard)
    save('verified.json',dict(receipt=stamp,release=book.identity,authorization=False))
    original = dict(receipt=stamp,activity=activity,projection=p.old.projection(prior,AT),
                    alternatives=p.old.followup(prior,AT))
    save('review-'+digest(original)+'.json',original)
    operator.io.peer = old.session.Witness()
    operator.io.balance = old.BALANCE
    def wrong(slot,data):
        if slot==1:
            data['input_tokens']=641
        else:
            data['usage'].update(input_tokens=641,output_tokens=37,total_tokens=678)
            data['output'][-1]['arguments']='{}'
    mutate(operator.io.peer,wrong)
    for name in ('Refresh','Review','Practice','Adopt','Issue','Run','Export'):
        report = old.cli.dispatch(book,name)
    monkeypatch.setattr(p,'RESULT',digest(report))
    monkeypatch.setattr(old.archive,'historical',lambda *a:(dict(prior,csv=activity),lambda:None))
    before = archive.snapshot(book)
    current,_,stable = archive.historical(home,'owner','fixture',operator.clock)
    assert current['incident']['result']==digest(report)
    assert current['reference'][-1][1]==1652000 and archive.snapshot(book)==before
    stable()
    (path/'verified.json').write_bytes(b'{}')
    with pytest.raises(Stop):
        stable()


def test_selected_before_pin(view):
    view.through('Issue')
    view.flow.capture(view,view.prepare())
    view.flow.stop()
    with pytest.raises(Stop):
        view.flow.advance()
    assert not view.io.peer.sent and not view.book.anchor.exists()


def test_forbidden_promotion(view):
    view.through('Run')
    with pytest.raises(Stop,match='LANE'):
        session.run(view.book,session.Witness())
    assert not view.io.peer.sent and not view.book.used.exists()


def test_duplicate_anchor(view):
    view.through('Issue')
    security.create_private(view.book.anchor)
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        view.click()
    assert not view.io.peer.sent and not view.book.log.exists()
