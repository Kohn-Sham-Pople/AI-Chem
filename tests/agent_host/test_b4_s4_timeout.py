"""Console and session integration. Replace only Windows terminal, platform and HTTPS boundary."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from ai_chem_agent import Stop, boundary_check, security, smoke_secret
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
import test_b4_s4_resume as legacy
from test_b4_s4_resume import view, operator, AT, PUBLIC, mutate

sys.path.insert(0,str(legacy.old.prev.previous.SCRIPTS))
try:
    import s320_archive as archive
    import s320_policy as p
    import s320_console as console
    import s320_session as session
    import s320_book as books
    import s320_cli as cli
    import s320_transport as transport
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def closed():
    with boundary_check.no_external_io():
        yield


READ_KEY = smoke_secret._console


def history():
    prior = legacy.history()
    prior.update(target=dict(prior['target']),archive=digest('archive'))
    return archive.extend(prior,AT,[AT]*3,AT,dict(spent=True,grade='UNAVAILABLE'))


@pytest.fixture
def desk(operator,monkeypatch):
    path = operator.root.parent/p.ROOT
    security.create_private(path)
    ctx = books.binding(path,history(),'owner','head','tree','operator')
    operator.clock.at = AT
    def reopen():
        return books.Campaign(path,ctx,lambda:None,operator.clock)
    book = reopen()
    panel = console.Console(book,PUBLIC)
    fake = 'synthetic_'+uuid4().hex
    state = SimpleNamespace(book=book,open=reopen,panel=panel,clock=operator.clock,secret=fake,
                            answers=['승인',fake,'실행'],prompts=[],peer=session.Witness())
    def read(prompt):
        assert not book.anchor.exists() and not state.peer.sent
        state.prompts.append(prompt)
        return state.answers.pop(0)
    def submit(path,body,key,route,ready):
        assert key==fake and route==[PUBLIC['organization'],PUBLIC['project']]
        ready()
        return state.peer.send(path,body,book.revoked)
    monkeypatch.setattr(console,'interactive',lambda:None)
    monkeypatch.setattr(smoke_secret,'hidden',read)
    monkeypatch.setattr(smoke_secret,'_console',READ_KEY)
    monkeypatch.setattr(session,'exchange',submit)
    return state


def test_three_responses(desk,capsys):
    desc = desk.panel.run()
    assert len(desk.prompts)==3 and not desk.answers and desk.panel.secret is None
    assert desc['disposition']=='COMPLETE' and desc['http']==len(desk.peer.sent)==24 and desc['tools']==8
    assert desc['settled']==192000000 and desc['combined_pending']==125440000
    assert all(i['evaluation']=='GRADED_PASS' and i['grade_source']=='RECORDED' for i in desc['sessions'])
    assert desc['sessions'][-1]['metrics_cumulative']['permit'][0]==24
    assert desc['sessions'][-1]['metrics_cumulative']['check'][0]==32
    assert desc==cli.publish(desk.book,True)==cli.publish(desk.open(),False)
    cli.summary(desc)
    assert desk.secret not in capsys.readouterr().out
    for root in (desk.book.root,desk.book.anchor):
        for file in root.rglob('*'):
            if file.is_file():
                data = file.read_bytes()
                assert all(value.encode() not in data for value in [desk.secret,*PUBLIC.values()])
    with pytest.raises(Stop):
        console.Console(desk.open(),PUBLIC).run()
    assert len(desk.peer.sent)==24


@pytest.mark.parametrize('when',['before','key','escape','final','time','revoke','blank','short'])
def test_cancel(desk,when,monkeypatch):
    if when in ('before','blank'):
        desk.answers[0] = '' if when=='blank' else '취소'
    elif when=='key':
        desk.answers[1] = PUBLIC['tracking']
    elif when=='escape':
        def abort():
            raise KeyboardInterrupt
        monkeypatch.setattr(smoke_secret,'_console',abort)
    elif when=='final':
        desk.answers[-1]=''
    elif when=='time':
        desk.clock.at = (p.gate.day(AT)+1)*86400-9*3600-p.MIN_ISSUE+1
    elif when=='revoke':
        (desk.book.root.parent/(p.ROOT+'-revoked')).touch()
    else:
        desk.answers[:0]=['수정','key','2.00']
    with pytest.raises(Stop):
        desk.panel.run()
    assert not desk.peer.sent and not desk.book.anchor.exists() and desk.panel.secret is None


@pytest.mark.parametrize('field',p.limits(True))
@pytest.mark.parametrize('delta',[-1,0,1])
def test_ceiling(field,delta):
    limits = p.limits(True)
    assert p.gaps(dict(limits,**{field:limits[field]+delta}),limits)==({field:1} if delta>0 else {})


def test_commitments():
    state = history()
    form = p.offer(state,AT,{})
    v = p.budget(state,AT,form)
    assert v['values']==dict(request=102400000,sol=538726000,astra=2155352000,campaign=2972160000,
                             stage=2073600000,month=2483200000,daily=2319360000)
    assert p.PAID==30112000 and p.PRIOR==155552000 and v['remaining_internal']==16800000
    assert v['shortfalls']['month']==483200000 and v['combined_risk']==846752000
    assert v['net'] is None
    assert p.projection(state,AT+86400)['proposed']['daily']==1000000000
    end = p.base.key.month_window(v['prior']['utc_month'])[1]
    assert p.projection(state,end-3599)['after_amendment']['MONTH_WINDOW'] is None
    assert p.offer(state,end+27*3600,{})['key']=='2.00'
    assert p.budget(state,end+27*3600,dict(form,key='2.00'))['remaining_internal']==1308800000
    with pytest.raises(Stop,match='LIMIT_MONTH'):
        p.budget(state,AT,dict(form,key='2.00'))
    with pytest.raises(Stop,match='REMAINING'):
        p.budget(state,AT,dict(form,balance='REMAINING 0.691199999'))
    with pytest.raises(Stop,match='BALANCE_CONFLICT'):
        p.budget(state,AT,dict(form,balance='REMAINING 2.50'))


def timeline(monkeypatch,book,peer,module,mode):
    """Replay the observed event offsets, without sleeping or using any real answer."""
    clock = book.clock
    original = books.ledger.Writer.add
    def add(self,kind,**kw):
        i = len(self.rows)
        if i<28:
            clock.at = AT+archive.OFFSETS[i]
        if kind=='response' and i<28:
            kw['us'] = (archive.COUNT_US if kw['seq']%2==0 else archive.GEN_US)[kw['seq']//2]
        original(self,kind,**kw)
        if i==27:
            clock.at = AT+({'early':89,'boundary':90,'late':241,'expired':1801}.get(mode,97))
            if mode=='revoked':
                book.revoke()
            if mode=='crash':
                raise SystemExit
    def usage(n,data):
        if n<=6:
            i=(n-1)//2
            tokens = [657,950,1099][i]
            if n%2:
                data['input_tokens']=tokens
            else:
                out = [37,42,54][i]
                data['usage'].update(input_tokens=tokens,output_tokens=out,total_tokens=tokens+out)
                if n==6 and mode=='wrong':
                    data['output'][-1]['content'][0]['text']=canonical(dict(
                        answer_kind='CLARIFY',evidence_refs=[],draft_ref=None,question_code='TARGET')).decode()
        if n==7:
            return 429
    mutate(peer,usage)
    fake = SimpleNamespace(monotonic=lambda:clock.at-AT,monotonic_ns=lambda:(clock.at-AT)*10**9)
    monkeypatch.setattr(module,'time',fake)
    if module is session:
        monkeypatch.setattr(session,'elapsed',lambda start:int((fake.monotonic()-start)*1000000))
        monkeypatch.setattr(books.Writer,'send_left',lambda w:w.deadline-fake.monotonic())
    monkeypatch.setattr(books.ledger.Writer,'add',add)


def test_legacy_timeout(view,monkeypatch):
    view.through('Run')
    timeline(monkeypatch,view.book,view.io.peer,legacy.session,'incident')
    meter = books.Meter()
    with meter.sample():
        r = view.click()
    print('old',meter.report())
    assert r['stop']==dict(field='grade',reason='TIMEOUT',session=1,turn=3)
    assert r['settled']==6742000 and r['sessions'][0]['evaluation']=='UNAVAILABLE'
    assert len(view.io.peer.sent)==6
    legacy.cli.publish(view.book,True)
    rows=view.book.rows(view.book.authority())
    assert [e['at']-AT for e in rows]==archive.OFFSETS and 'grade' not in [e['kind'] for e in rows]
    assert archive.extend(legacy.history(),AT,[AT]*3,AT,{})['reference'][-1][1]==2738000
    with pytest.raises(Stop,match='B319_RESULT'):
        archive.consumed(view.book)
    monkeypatch.setattr(p,'TIP',digest(rows))
    monkeypatch.setattr(p,'RESULT',digest(r))
    frozen = legacy.archive.snapshot(view.book)
    assert archive.consumed(view.book)['incident']['http_us']==34219998
    assert legacy.archive.snapshot(view.book)==frozen


@pytest.mark.parametrize('mode',['incident','wrong','early','boundary','late','expired','revoked','crash'])
def test_final_received(desk,mode,monkeypatch):
    timeline(monkeypatch,desk.book,desk.peer,session,mode)
    if mode=='crash':
        with pytest.raises(SystemExit):
            desk.panel.run()
        r=cli.publish(desk.open(),True)
        assert r['sessions'][0]['grade_source']=='LOCAL_REPLAY'
        assert r==cli.publish(desk.open(),False)
    elif mode=='incident':
        with desk.book.meter.sample():
            r=desk.panel.run()
        print('new',desk.book.meter.report())
    else:
        r=desk.panel.run()
    sol = r['sessions'][0]
    assert sol['evaluation']==('GRADED_FAIL' if mode=='wrong' else 'GRADED_PASS'),r['stop']
    assert sol['settled']==6742000 and sol['http']==6 and not sol['pending']
    assert r['disposition']=='HOLD'
    if mode in ('early','boundary','incident'):
        assert sol['execution']=='COMPLETE' and len(desk.peer.sent)==7
    else:
        assert len(desk.peer.sent)==6 and sol['execution']=='PARTIAL'
    if mode in ('late','expired'):
        assert sol['late_local']
    assert session.reconcile(desk.open())==r


@pytest.mark.parametrize('fault',['lost','missing','429','cross','over','wrong','revoke','integrity','time'])
def test_cutoff(desk,fault):
    saved = []
    def change(n,data):
        if n==4:
            saved.append(data['output'][-1]['arguments'])
        at = 10 if fault=='cross' else 2
        if n==at:
            if fault=='lost':
                raise TimeoutError
            if fault=='missing':
                del data['usage']
            if fault=='429':
                return 429
            if fault=='cross':
                data['output'][-1]['arguments']=saved[0]
            if fault=='over':
                data['usage'].update(input_tokens=50000,total_tokens=50128)
            if fault=='wrong':
                item = data['output'][-1]
                item['arguments']=canonical(dict(loads(item['arguments']),limit=25)).decode()
            if fault=='revoke':
                desk.book.revoke()
            if fault=='time':
                desk.clock.at+=1801
            if fault=='integrity':
                (desk.book.log/'grant').write_bytes(b'{}')
    mutate(desk.peer,change)
    if fault=='integrity':
        with pytest.raises(Stop):
            desk.panel.run()
        assert len(desk.peer.sent)==2 and desk.book.anchor.exists()
        return
    report=desk.panel.run()
    assert report['disposition']=='HOLD'
    if fault=='cross':
        assert report['stop']['reason']=='RECORD_REF_VALUE' and report['tools']==3
    else:
        assert report['tools']==0 and len(desk.peer.sent)==2
    if fault in ('lost','missing','429','over'):
        assert report['unresolved']>=20480000 and report['settled']==0
    if fault=='over':
        assert report['unresolved']>20480000
    if fault=='lost':
        assert report['stop']['reason']=='NETWORK_TIMEOUT'
    if fault=='wrong':
        assert report['stop']['reason']=='LIMIT_VALUE' and report['settled']>0


def test_wrong_and_continue(desk):
    desk.answers[:0] = ['수정','wrong','CONTINUE']
    peer=desk.peer
    post=peer.send
    def send(*args):
        r=post(*args)
        if len(peer.sent)==2:
            data=loads(r.raw)
            item=data['output'][-1]
            item['arguments']=canonical(dict(loads(item['arguments']),limit=25)).decode()
            peer.sent.extend([None]*4)
            return replace(r,raw=canonical(data))
        return r
    peer.send=send
    r=desk.panel.run()
    assert len(desk.prompts)==6 and r['http']==20 and r['tools']==6
    assert r['disposition']=='GRADED_FAIL' and r['sessions'][0]['evaluation']=='GRADED_FAIL'
    assert all(s['evaluation']=='GRADED_PASS' for s in r['sessions'][1:])


@pytest.mark.parametrize('part',['grant','started','claim','e000'])
def test_partial_and_tamper(desk,part):
    def stop(*args):
        raise TimeoutError
    desk.peer.send=stop
    assert desk.panel.run()['disposition']=='HOLD'
    (desk.book.anchor/part).unlink()
    with pytest.raises(Stop):
        session.reconcile(desk.open())
    with pytest.raises(Stop):
        console.Console(desk.open(),PUBLIC).run()
    assert desk.book.anchor.exists() and len(desk.prompts)==3


def test_competing(desk):
    other=console.Console(desk.open(),PUBLIC)
    def fail(*args):
        raise TimeoutError
    desk.peer.send=fail
    desk.panel.run()
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        other.run()
    with pytest.raises(Stop):
        session.run(desk.book)
    assert len(desk.prompts)==3


def test_offline(desk,tmp_path):
    ctx=desk.book.binding
    root=tmp_path/'isolated'
    security.create_private(root)
    books.ledger.append(root/'installation',dict(test=True))
    _,stamp=cli.install(root,ctx,lambda:None,'Audit',True)
    assert not desk.prompts and not desk.peer.sent
    assert cli.install(root,ctx,lambda:None,'Verify',False)[1]==stamp
    assert not desk.book.anchor.exists()
    with pytest.raises(Stop):
        desk.panel.simulate()


def test_console_only(monkeypatch):
    monkeypatch.setattr(console,'os',SimpleNamespace(name='nt'))
    monkeypatch.setattr(console,'sys',SimpleNamespace(stdin=None,stderr=None,stdout=None))
    with pytest.raises(Stop,match='CONSOLE_REQUIRED'):
        console.interactive()
    with pytest.raises(Stop,match='ENTRY'):
        cli.execute('승인','x','y',books.Meter())
    def read(name):
        return (cli.REPO/'scripts/windows'/name).read_text()
    ps=read('Invoke-B4B320.ps1')
    assert "ValidateSet('Offline','Start')" in ps and 'IsInputRedirected' in ps
    assert all(k in ps for k in (p.PIN,p.TEXT,p.MATRIX,p.PARENT,'-I -S -B -X utf8'))
    for key in ['tkinter','WinForms','Wizard','Read-Host','_pipe(','Clipboard']:
        assert key not in ps+''.join(f.read_text() for f in (cli.REPO/'scripts/windows').glob('s320*.py'))


def test_label_bound(monkeypatch):
    prior=history()
    monkeypatch.setattr(archive.old.archive,'public',lambda prior:{})
    assert archive.public(prior)=={}
    prior['target']['key_label']=digest(['key_label',p.LABEL])
    assert archive.public(prior)==dict(key_label=p.LABEL)


def test_local_tls(monkeypatch):
    from ai_chem_agent.transport import Reply
    got=[]
    def local(body,credential,connect,remaining,path,route):
        assert credential()=='fixture' and 0<remaining()<=30
        got.append(path)
        return Reply(200,b'{}','fixture')
    monkeypatch.setattr(transport.transport,'_post',local)
    assert transport.exchange(session.COUNT,b'{}','fixture',[],lambda:None).status==200
    assert got==[session.COUNT]


def test_decision_change(desk,monkeypatch):
    original=desk.book.issue
    def issue(panel):
        panel.form['fields']['wrong']='CONTINUE'
        original(panel)
    monkeypatch.setattr(desk.book,'issue',issue)
    with pytest.raises(Stop,match='DECISION_CHANGED'):
        desk.panel.run()
    assert not desk.book.anchor.exists() and not desk.peer.sent


def test_normalized_result():
    plan=p.check_files()
    assert plan['default']=='STRICT' and plan['operational_budget']==0 and not plan['active']
    row=loads(p.artifact('matrix.json',p.MATRIX))['sessions'][0]['rows']
    ev=digest('anonymous')
    proof=dict(kind='STATUS',matched=True,evidence=ev,scope=row[1]['observations'],
               validator=session.validator(),question=None)
    assert session.outcome(proof,row,ev)=='GRADED_PASS'
    assert session.outcome(None,row,ev)=='UNAVAILABLE'
    for k,v in [('kind','RESULTS'),('validator',digest('other')),('evidence',digest('foreign')),('scope',{})]:
        with pytest.raises(Stop):
            session.outcome(dict(proof,**{k:v}),row,ev)


def test_tls_changed_grant(desk,monkeypatch):
    def submit(path,body,key,route,ready):
        (desk.book.log/'grant').write_bytes(b'{}')
        ready()
        pytest.fail('untrusted send')
    monkeypatch.setattr(session,'exchange',submit)
    with pytest.raises(Stop):
        desk.panel.run()
    assert not desk.peer.sent and desk.book.anchor.exists()


def test_same_process_no_pipe(monkeypatch):
    written=[]
    class Socket:
        def __init__(self,host,timeout,context):
            assert host=='api.openai.com' and 0<timeout<=30
        def set_debuglevel(self,value):
            assert value==0
        def connect(self):
            self.sock=self
        def settimeout(self,timeout):
            assert 0<timeout<=30
        def request(self,method,path,body,headers):
            assert method=='POST' and path==session.COUNT and body==b'{}'
            assert headers['Authorization']=='Bearer fixture'
            written.append('post')
        def getresponse(self):
            return self
        status=200
        def getheader(self,name,default=None):
            return default
        def read(self,n):
            return b'{}'
        def close(self):
            pass
    monkeypatch.setattr(transport.http.client,'HTTPSConnection',Socket)
    monkeypatch.setattr(transport.ssl,'create_default_context',lambda:SimpleNamespace(
        check_hostname=True,verify_mode=transport.ssl.CERT_REQUIRED))
    monkeypatch.setattr(smoke_secret,'_pipe',lambda *a,**kw:pytest.fail('pipe'))
    assert transport.exchange(session.COUNT,b'{}','fixture',None,
                              lambda:written.append('ready')).status==200
    assert written==['ready','post']
    monkeypatch.setenv('SSLKEYLOGFILE','forbidden')
    with pytest.raises(Stop,match='TLS'):
        transport.exchange(session.COUNT,b'{}','fixture',None,lambda:None)


def test_archive_installation(view,monkeypatch):
    # Bind real release formats to a newly derived synthetic result and tip.
    root=view.book.root
    prior=view.book.prior
    prior['archive']=digest('synthetic')
    home=root.parent
    books.ledger.append(root/'installation',dict(head=p.PARENT,tree=p.TREE,audit='archive'))
    monkeypatch.setattr(legacy.archive,'simulate',lambda root:dict(scope='MEMORY_ONLY',http=24,tools=8,
                                                                  sessions=4,grade='GRADED_PASS'))
    ctx=legacy.books.binding(root,prior,'owner',p.PARENT,p.TREE,'operator')
    for action in ('Audit','Verify'):
        guard,_=legacy.cli.installation(root,ctx,lambda:None,action=='Audit',action)
    book=legacy.books.Campaign(root,ctx,guard,view.book.clock)
    book.activity=view.book.activity
    view.book=book
    view.flow=legacy.wizard.Flow(book,view,PUBLIC)
    view.through('Run')
    timeline(monkeypatch,book,view.io.peer,legacy.session,'incident')
    r=view.click()
    legacy.cli.publish(book,True)
    monkeypatch.setattr(p,'TIP',digest(book.rows(book.authority())))
    monkeypatch.setattr(p,'RESULT',digest(r))
    monkeypatch.setattr(legacy.archive,'historical',lambda *args:(prior,book.activity,lambda:None))
    book.clock.at+=3601
    before=legacy.archive.snapshot(book)
    current,stable=archive.historical(home,'owner','archive',book.clock)
    stable()
    assert current['incident']['grade']=='UNAVAILABLE' and legacy.archive.snapshot(book)==before
    assert current['previous']['spent'] and current['incident']['spent']
    assert p.projection(current,book.clock.now())['values']['month']==2483200000
    (book.log/'e027').write_bytes(b'{}')
    with pytest.raises(Stop):
        stable()


def test_redirection_and_no_activation(monkeypatch):
    monkeypatch.setattr(cli,'os',SimpleNamespace(name='nt'))
    for action in ('승인','실행','Run','Authorize','Issue','Start --yes'):
        with pytest.raises(Stop,match='ENTRY'):
            cli.execute(action,'a'*40,'b'*40,books.Meter())


def test_validator_failure_does_not_upgrade(desk,monkeypatch):
    accept=p.Question.accept
    def changed(self,data,item):
        if item['type']=='message':
            raise Stop('SAFETY')
        return accept(self,data,item)
    monkeypatch.setattr(p.Question,'accept',changed)
    r=desk.panel.run()
    assert r['http']==6 and r['disposition']=='HOLD'
    assert r['sessions'][0]['evaluation']=='UNAVAILABLE' and r['stop']['reason']=='SAFETY'


def test_pin_from_sealed_launch(tmp_path):
    previous=tmp_path/p.old.ROOT
    security.create_private(previous)
    pin=digest('fixture seal')
    books.ledger.append(previous/'installation',dict(head=p.PARENT,tree=p.TREE,audit=pin))
    assert cli.predecessor_pin(tmp_path)==pin
    (previous/'installation').write_bytes(b'{}')
    with pytest.raises(Stop):
        cli.predecessor_pin(tmp_path)


@pytest.mark.parametrize('name,reason',[('cost_private.csv','CSV'),('e027','JOURNAL'),
                                       ('result-'+'a'*24+'.json','RESULT'),('receipt.json','RECEIPT')])
def test_missing_history_kind(name,reason):
    assert cli.safe(FileNotFoundError(2,'missing',name))=='MISSING_'+reason


def test_optional_input_counts(desk):
    desk.answers[:0]=['상세','수정','wrong','STOP']
    del desk.panel.public['key_label']
    desk.answers.insert(0,PUBLIC['key_label'])
    desk.answers[-1]=''
    with pytest.raises(Stop,match='DECLINED'):
        desk.panel.run()
    assert len(desk.prompts)==3+1+3+1 and not desk.book.anchor.exists() and not desk.peer.sent


def test_install_start_report_and_restart(desk,tmp_path,monkeypatch,capsys):
    """Exercise the CLI including real file publication. Substitute OS, old history, Git and IPC."""
    import contextlib
    import io
    local = tmp_path/'인수 테스트'
    security.create_private(local)
    origin = local/p.old.ROOT
    security.create_private(origin)
    books.ledger.append(origin/'installation',dict(head=p.PARENT,tree=p.TREE,audit=digest('old')))
    monkeypatch.setattr(cli,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setitem(sys.modules,'agent',SimpleNamespace(confined=lambda path:None))
    monkeypatch.setitem(sys.modules,'s2_actions',SimpleNamespace(operator=lambda:'owner'))
    monkeypatch.setattr(cli,'REPO',local/(p.ROOT+'-src'))
    for module,rule in ((cli.old,p),(cli.old.old,p.old),(cli.old.old.previous,p.old.old)):
        monkeypatch.setattr(module,'REPO',local/(rule.old.ROOT+'-src'))
    monkeypatch.setattr(cli.old.old.previous.previous,'sources',lambda *a:None)
    monkeypatch.setattr(cli.campaign_offline,'source',lambda *a:None)
    monkeypatch.setattr(archive,'historical',lambda *a:(history(),lambda:None))
    monkeypatch.setattr(archive,'public',lambda prior:PUBLIC)
    monkeypatch.setattr(books.ledger,'Clock',lambda:desk.clock)
    head,tree='f'*40,'d'*40
    def independent(args,**kwargs):
        assert args[-3:]==['Report',head,tree] and desk.secret not in str((args,kwargs))
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.execute(*args[-3:],meter=books.Meter())
        return out.getvalue().encode('ascii')
    monkeypatch.setattr(cli,'subprocess',SimpleNamespace(check_output=independent,DEVNULL=-3))
    for action in ('Audit','Verify'):
        cli.execute(action,head,tree,books.Meter())
    assert not desk.prompts and not desk.peer.sent
    cli.execute('Start',head,tree,books.Meter())
    root=local/p.ROOT
    result,=root.glob('result-*.json')
    profile,=root.glob('timing-*.json')
    raw=result.read_bytes()
    assert loads(raw)['disposition']=='COMPLETE' and loads(profile.read_bytes())['report']==digest(loads(raw))
    cli.execute('Start',head,tree,books.Meter())
    assert result.read_bytes()==raw and len(desk.prompts)==3 and len(desk.peer.sent)==24
    assert desk.secret not in capsys.readouterr().out
