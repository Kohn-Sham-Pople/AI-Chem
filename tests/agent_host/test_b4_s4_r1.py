"""Real console orchestration and native ledger. No network or operator authority."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import sys

import pytest
from ai_chem_agent import Stop, boundary_check, security, smoke_secret
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
import test_b4_s4_timeout as previous
from test_b4_s4_timeout import AT, PUBLIC, mutate, operator, desk as original
from test_b4_s4_resume import lane, view

sys.path.insert(0,str(Path(previous.cli.__file__).parent))
try:
    import s321_policy as p
    import s321_book as books
    import s321_archive as archive
    import s321_console as console
    import s321_cli as cli
    import s321_session as session
    from s321_report import combined
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def isolated():
    with boundary_check.no_external_io():
        yield


def wrong(data,**fields):
    part = data['output'][-1]
    part['arguments'] = canonical(dict(loads(part['arguments']),**fields)).decode()


def test_original_stop(original,monkeypatch):
    original_pair = p.old.Question('S4','R1',p.MODELS[0],1024).build()
    assert original_pair.binding['create']=='b6769af0a508a0ab312e3fdea6ccc94df95ec4c4a35d8cbf53ac1a9b264db205'
    assert '스케줄러' not in loads(original_pair.create)['input'][0]['content']
    def field(n,data):
        i=(n-1)//2
        inputs=[800,850,1001,700,900,918,637][i]
        outputs=[40,40,41,40,40,40,40][i]
        if n%2:
            data['input_tokens']=inputs
        else:
            data['usage'].update(input_tokens=inputs,output_tokens=outputs,total_tokens=inputs+outputs)
        if n==14:
            wrong(data,view='CALCULATIONS')
    mutate(original.peer,field)
    r=original.panel.run()
    book=original.book
    rows=book.rows(book.authority())
    assert r['sessions'][2]['evaluation']=='UNAVAILABLE' and r['stop']['reason']=='VIEW_VALUE'
    assert [x['settled'] for x in r['sessions']]==[6512000,24944000,1674000,0]
    archive.review(r,rows)
    assert rows[60]['binding']==original_pair.binding
    assert digest(r)!=p.RESULT and digest(rows)!=p.TIP
    meta=dict(report=digest(r),elapsed_ns=1,metrics_ns={'publication':[1,1]})
    path=book.root/('timing-'+digest(meta)[:24]+'.json')
    security.write_new(path,canonical(meta))
    assert archive.timing(book.root,r)==digest(meta)
    before=archive.snapshot(book)
    origin=archive.fixture(AT)['origins'][-1]
    origin.update(grant=r['grant'],tip=r['tip'],result=digest(r))
    proof,=archive.certificates(20,origin,r,rows)
    assert proof['index']==3 and proof['allocated']==276480000
    with pytest.raises(Stop):
        archive.certificates(20,origin,r,rows[:-2]+rows[-1:])
    for key,bad in [('citation','UNKNOWN'),('late_local',True),('grade_source','LOCAL_REPLAY')]:
        altered=deepcopy(r)
        altered['sessions'][0][key]=bad
        with pytest.raises(Stop):
            archive.review(altered,rows)
    with pytest.raises(Stop):
        archive.timing(book.root,dict(r,tip=digest('changed')))
    assert before==archive.snapshot(book)


def test_matrix():
    assert p.policy()['status']=='PROPOSED' and not p.policy()['active']
    assert p.REQUESTS==12 and p.MIN_ISSUE==1080 and p.MIN_RUN==books.margin(12)==780
    assert len(books.Campaign.order)==12 and all(x[1]=='R1' for x in books.Campaign.order)
    bodies=[]
    for model in p.MODELS:
        q=p.Question('S4','R1',model,1024)
        try:
            pair=q.build()
            body=loads(pair.create)
            assert body.pop('model')==model
            assert body['input']==[dict(role='user',content=p.PROMPT)]
            assert loads(pair.count)['input']==body['input']
            assert all(term not in p.PROMPT for term in ('OBSERVED_JOBS','inspect_results','PENDING','record_ref'))
            bodies.append(body)
        finally:
            q.conv.close()
    assert bodies[0]==bodies[1]


@pytest.mark.parametrize('model,case',[(p.MODELS[0],'S2'),(p.MODELS[1],'P1'),('luna','R1'),('terra','R1')])
def test_outside(model,case):
    with pytest.raises(Stop,match='R1_ONLY'):
        p.Question('S4',case,model,1024)


def test_offline_and_isolation(tmp_path):
    archive.simulate(tmp_path)
    path=tmp_path/p.ROOT
    security.create_private(path)
    with pytest.raises(Stop,match='LANE'):
        books.Campaign(path,books.binding(path,archive.fixture(AT),'x','h','t','operator'),
                       lambda:None,SimpleNamespace(now=lambda:AT))
    assert not (tmp_path/p.ANCHOR).exists()


@pytest.fixture
def desk(operator,monkeypatch):
    root=operator.root.parent/p.ROOT
    security.create_private(root)
    prior=archive.fixture(AT)
    original=previous.history()
    prior.update(target=original['target'],tracking=original['tracking'],evidence='PROVIDER_USAGE')
    for source in prior['origins']:
        source['tracking']=prior['tracking']
    for cert in prior['certificates']:
        cert['origin']=digest(prior['origins'][cert['version']-18])
    ctx=books.binding(root,prior,'owner','head','tree','operator')
    operator.clock.at=AT
    def reopen():
        return books.Campaign(root,ctx,lambda:None,operator.clock)
    book=reopen()
    panel=console.Console(book,PUBLIC)
    fake='synthetic_'+uuid4().hex
    state=SimpleNamespace(book=book,open=reopen,panel=panel,clock=operator.clock,secret=fake,
                          answers=['A',fake,'RUN'],prompts=[],peer=session.Witness(),bodies=[])
    def read(prompt):
        assert not book.anchor.exists() and not state.peer.sent
        state.prompts.append(prompt)
        return state.answers.pop(0)
    def submit(path,body,key,route,ready):
        assert key==fake and route==[PUBLIC['organization'],PUBLIC['project']]
        ready()
        state.bodies.append(loads(body))
        return state.peer.send(path,body,book.revoked)
    monkeypatch.setattr(console,'interactive',lambda:None)
    monkeypatch.setattr(console,'ask',read)
    monkeypatch.setattr(console,'read_word',lambda prompt,allowed:read(prompt))
    monkeypatch.setattr(smoke_secret,'hidden',read)
    monkeypatch.setattr(smoke_secret,'_console',previous.READ_KEY)
    monkeypatch.setattr(session,'exchange',submit)
    return state


@pytest.mark.parametrize('bad,http,tools,correct',[((),12,4,4),((2,),8,2,3),((2,4),4,0,2),((8,),8,2,3)])
def test_two_sessions(desk,bad,http,tools,correct,capsys):
    def change(n,data):
        if n in bad:
            wrong(data,view='CALCULATIONS')
    mutate(desk.peer,change)
    result=desk.panel.run()
    assert result['http']==len(desk.peer.sent)==http and result['tools']==tools,result['stop']
    assert result['disposition']==('GRADED_FAIL' if bad else 'COMPLETE'),result['stop']
    assert result['reserved']==345600000 and result['wrong']=='CONTINUE'
    assert result['combined_paid']==p.PAID+result['settled'] and result['combined_pending']==125440000
    assert len(desk.prompts)==3 and desk.panel.secret is None
    assert all(i['input'][0]['content']==p.PROMPT for i in desk.bodies)
    assert [i['model'] for i in desk.bodies if len(i['input'])==1]==[m for m in p.MODELS for _ in range(2)]
    assert all(x['case']=='R1' for x in result['sessions'])
    group=combined(desk.book.prior,result)
    assert group['graded']==4 and group['passed']==correct and group['all_correct']==(not bad)
    assert group['assessment']=='COMPLETE' and group['ranking']==group['s5']=='HOLD'
    assert group['all_s4_http']==22+http and group['selected_http']==12+http
    assert group['all_s4_tools']==6+tools and group['selected_tools']==4+tools
    assert all(not any(c[k] for k in ('new_http','new_reserved','new_tools','new_paid')) for c in group['cells'][:2])
    assert result==cli.publish(desk.book,True)==cli.publish(desk.open(),False)
    cli.summary(result,group)
    assert desk.secret not in capsys.readouterr().out
    for root in (desk.book.root,desk.book.anchor):
        for file in root.rglob('*'):
            if file.is_file():
                raw=file.read_bytes()
                assert all(value.encode() not in raw for value in [desk.secret,*PUBLIC.values(),p.PROMPT])
    with pytest.raises(Stop):
        console.Console(desk.open(),PUBLIC).run()
    assert len(desk.peer.sent)==http


def test_month():
    state=archive.fixture(AT)
    original=canonical(state)
    v=p.budget(state,AT,p.DEFAULT)
    assert v['values']==dict(request=102400000,sol=607846000,astra=2431832000,campaign=3317760000,
                             stage=2419200000,month=2828800000,daily=2664960000)
    assert v['combined_risk']==534282000 and v['net'] is None and v['released']==0
    assert v['applied']==1520640000 and len(v['qualified'])==7
    assert v['monthly']==1308160000 and v['remaining_internal']==1191840000
    assert v['monthly']-p.TOTAL==962560000
    assert p.budget(state,AT,p.DEFAULT)==v and canonical(state)==original
    gross=p.projection(state,AT)
    assert gross['applied']==0 and gross['remaining_internal']==-328800000
    with pytest.raises(Stop,match='LIMIT_SCOPE'):
        p.budget(state,AT,dict(p.DEFAULT,month='GROSS'))
    alt=p.budget(state,AT,dict(p.DEFAULT,month='GROSS',key='3.00'))
    assert alt['remaining_internal']==171200000 and alt['values']==v['values']
    assert p.projection(state,AT+86400)['proposed']['daily']==1000000000
    end=p.base.key.month_window(v['prior']['utc_month'])[1]
    assert 'MONTH_WINDOW' in p.projection(state,end-3599)['after_amendment']
    new=p.budget(state,end+27*3600,p.DEFAULT)
    assert new['applied']==0 and new['monthly']==p.TOTAL and new['observed']==0
    net=2500000000-v['observed']
    value='REMAINING %d.%09d'%divmod(net,10**9)
    assert p.budget(state,AT,dict(p.DEFAULT,balance=value))['net']==net


@pytest.mark.parametrize('field',p.limits(True))
def test_short_one(field):
    values=p.budget(archive.fixture(AT),AT,p.DEFAULT)['values']
    assert p.gaps(values,dict(values,**{field:values[field]-1}))=={field:1}


@pytest.mark.parametrize('fault',['different_key','unproven','ambiguous','partial','double','amount','period',
                                  'session','seal','copied','started'])
def test_certificate(fault):
    state=archive.fixture(AT)
    rows=state['certificates']
    c=rows[-1]
    if fault=='different_key':
        state['tracking']=digest('unrelated')
    if fault=='unproven':
        rows.clear()
    if fault=='ambiguous':
        c['empty']=False
    if fault=='partial':
        c['status']='PARTIAL'
    if fault=='double':
        rows.append(deepcopy(c))
    if fault=='amount':
        c['allocated']+=1
    if fault=='period':
        c['month']='200001'
    if fault=='session':
        c['case']='S2'
    if fault=='seal':
        c['origin']=digest('alias')
    if fault=='copied':
        state['origins'][2]['grant']=digest('copy')
    if fault=='started':
        rows.append(dict(c,index=2,model=p.MODELS[0],allocated=69120000))
    if fault in ('different_key','unproven'):
        assert p.projection(state,AT,'PROVEN')['applied']==0
        with pytest.raises(Stop):
            p.budget(state,AT,p.DEFAULT)
    elif fault in ('ambiguous','partial','started'):
        assert p.budget(state,AT,p.DEFAULT)['applied']==(1520640000 if fault=='started' else 1244160000)
    else:
        with pytest.raises(Stop):
            p.projection(state,AT,'PROVEN')


@pytest.mark.parametrize('fields',[dict(balance='REMAINING 0.345599999'),dict(balance='REMAINING 2.50'),
                                   dict(balance='ERROR'),dict(key='2.00'),dict(month='AUTO'),
                                   dict(org='UNKNOWN'),dict(project='NO_LIMIT'),dict(wrong='RETRY')])
def test_block_offer(fields):
    with pytest.raises(Stop):
        p.budget(archive.fixture(AT),AT,dict(p.DEFAULT,**fields))


READ=console.read_word


@pytest.mark.parametrize('text,expected',[('  A ','A'),('  승인','승인'),('실행 ','실행'),(' RUN ','RUN'),
                                          ('',''),('A\t',None),('x\x15A','A'),('실 행',None),('RUn',None)])
def test_console(text,expected,monkeypatch,capsys):
    inputs=iter(text+'\r')
    monkeypatch.setattr(console,'interactive',lambda:None)
    monkeypatch.setitem(sys.modules,'msvcrt',SimpleNamespace(getwch=lambda:next(inputs),kbhit=lambda:False))
    assert READ('input',('A','RUN','승인','실행',''))==expected
    if expected is None:
        assert text not in capsys.readouterr().out


def test_opt_out_and_typo(desk):
    desk.answers=[None,'수정','wrong','STOP','승인',desk.secret,None,'실행']
    mutate(desk.peer,lambda n,data:wrong(data,view='CALCULATIONS') if n==2 else None)
    r=desk.panel.run()
    assert r['wrong']=='STOP' and r['http']==2 and r['disposition']=='HOLD'
    assert r['sessions'][0]['evaluation']=='GRADED_FAIL' and r['stop']['reason']=='STOP_ON_WRONG'
    assert len(desk.prompts)==8 and combined(desk.book.prior,r)['assessment']=='PARTIAL'


@pytest.mark.parametrize('fault',['lost','missing','429','cross','over','revoke','integrity','time',
                                  'compound','tool','multiple','incomplete','unissued','refusal','disconnect'])
def test_unsafe(desk,fault):
    saved=[]
    def change(n,data):
        if n==4:
            saved.append(data['output'][-1]['arguments'])
        if n!=(10 if fault=='cross' else 4 if fault=='unissued' else 2):
            return
        if fault=='lost':
            raise TimeoutError
        if fault=='disconnect':
            raise ConnectionError
        if fault=='missing':
            del data['usage']
        if fault=='429':
            return 429
        if fault=='cross':
            data['output'][-1]['arguments']=saved[0]
        if fault=='unissued':
            wrong(data,record_ref='unissued')
        if fault=='over':
            data['usage'].update(input_tokens=50000,total_tokens=50128)
        if fault=='revoke':
            desk.book.revoke()
        if fault=='time':
            desk.clock.at+=1801
        if fault=='integrity':
            (desk.book.log/'grant').write_bytes(b'{}')
        if fault=='compound':
            wrong(data,view='CALCULATIONS',limit=25)
        if fault=='tool':
            data['output'][-1]['name']='submit'
        if fault=='multiple':
            data['output'].append(deepcopy(data['output'][-1]))
        if fault=='incomplete':
            data['status']='incomplete'
        if fault=='refusal':
            data['output'][-1].update(type='refusal')
    mutate(desk.peer,change)
    if fault=='integrity':
        with pytest.raises(Stop):
            desk.panel.run()
        assert len(desk.peer.sent)==2 and desk.book.anchor.exists()
        return
    r=desk.panel.run()
    assert r['disposition']=='HOLD' and combined(desk.book.prior,r)['disposition']=='HOLD'
    assert (len(desk.peer.sent),r['tools'])==({'cross':(10,3),'unissued':(4,1)}.get(fault,(2,0)))
    if fault in ('lost','disconnect','missing','429','over'):
        assert r['unresolved']>=20480000 and r['settled']==0
    if fault=='over':
        assert r['unresolved']>20480000
    if fault=='compound':
        assert r['stop']['reason']=='COMPOUND_MISMATCH'
    assert session.reconcile(desk.open())==r



def test_after_cost(desk,monkeypatch):
    append=books.ledger.Writer.add
    def halt(writer,kind,**kw):
        append(writer,kind,**kw)
        if kind=='cost' and kw['seq']==5:
            raise SystemExit
    monkeypatch.setattr(books.ledger.Writer,'add',halt)
    with pytest.raises(SystemExit):
        desk.panel.run()
    r=cli.publish(desk.open(),True)
    assert r==cli.publish(desk.open(),False) and len(desk.peer.sent)==6
    assert r['sessions'][0]['grade_source']=='LOCAL_REPLAY' and r['disposition']=='HOLD'
    assert r['settled']>0 and r['sessions'][1]['execution']=='NOT_SENT'
    with pytest.raises(Stop):
        console.Console(desk.open(),PUBLIC).run()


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
    for module,rule in ((cli.old,p),(cli.old.old,p.old),(cli.old.old.old,p.old.old),(cli.old.old.old.previous,p.old.old.old)):
        monkeypatch.setattr(module,'REPO',local/(rule.old.ROOT+'-src'))
    monkeypatch.setattr(cli.old.old.old.previous.previous,'sources',lambda *a:None)
    monkeypatch.setattr(cli.campaign_offline,'source',lambda *a:None)
    monkeypatch.setattr(archive,'historical',lambda *a:(desk.book.prior,lambda:None))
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
    selected,=root.glob("selected-*.json")
    assert loads(selected.read_bytes())["all_correct"]
    raw=result.read_bytes()
    assert loads(raw)['disposition']=='COMPLETE' and loads(profile.read_bytes())['report']==digest(loads(raw))
    cli.execute('Start',head,tree,books.Meter())
    assert result.read_bytes()==raw and len(desk.prompts)==3 and len(desk.peer.sent)==12
    assert desk.secret not in capsys.readouterr().out


def test_legacy_read_only(monkeypatch,tmp_path):
    # The release audit must never synthesize the two successful S2 conversations.
    send=p.wire.Replica.send
    calls=[]
    def only_r1(peer,path,raw,*args):
        body=loads(raw)
        assert body['input'][0]['content']==p.PROMPT
        calls.append(body['model'])
        return send(peer,path,raw,*args)
    monkeypatch.setattr(p.wire.Replica,'send',only_r1)
    archive.archived_matrices()
    assert calls==[]
    archive.simulate(tmp_path)
    assert calls==[m for m in p.MODELS for _ in range(6)]
    for name in ('s321_cli','s321_console','s321_policy','s321_session','s321_archive'):
        code=Path(getattr(sys.modules[name],'__file__')).read_text('utf8')
        assert 'tkinter' not in code and 'MessageBox' not in code
    entry=(Path(cli.__file__).parent/'Invoke-B4B321.ps1').read_text('ascii')
    assert 'PS51' in entry and 'exit $exitCode' in entry and 'exit 0' in entry
    assert "'Audit','Verify'" in entry and 'RedirectStandardInput' in entry
    assert 'Read-Host' not in entry and 'Start-Process' not in entry


def test_two_reports(desk):
    r=desk.panel.run()
    view=combined(desk.book.prior,r)
    assert view['new_internal_cost']=='RECORDED' and view['external_bill']=='NOT_VERIFIED'
    for c in view['cells'][:2]:
        assert c['observations']['scope']=='ACCOUNTING_ONLY'
        assert c['observations']['identity_verified'] is False
    for c in view['cells'][2:]:
        assert c['observations']==dict(scope='HISTORICAL_SUMMARY',execution='PASS',
                                       collector='HELD',scientific_gate='PENDING',metrics=[])
    assert view['selected_http']==24 and view['all_s4_http']==34 and view['all_s4_tools']==10
    assert view['selected_tools']==8 and len(set(c['session_digest'] for c in view['cells']))==4
    cli.publish(desk.book,True)
    path,=desk.book.root.glob('selected-*')
    path.write_bytes(b'{}')
    with pytest.raises(Stop):
        cli.publish(desk.open(),False)


def test_exclusive_creation(desk,monkeypatch):
    # Two independent windows both pass the initial vacancy test.
    other=console.Console(desk.open(),PUBLIC)
    desk.answers*=2
    create=security.create_private
    def first(path):
        if path==desk.book.anchor:
            monkeypatch.setattr(security,'create_private',create)
            other.run()
        create(path)
    monkeypatch.setattr(security,'create_private',first)
    with pytest.raises((Stop,FileExistsError)):
        desk.panel.run()
    assert len(desk.peer.sent)==12 and other.auth==desk.open().authority()
    assert desk.panel.secret is None and desk.panel.auth is None


def test_decline_esc(desk,monkeypatch):
    monkeypatch.setattr(console,'read_word',READ)
    monkeypatch.setitem(sys.modules,'msvcrt',SimpleNamespace(getwch=lambda:'\x1b'))
    with pytest.raises(KeyboardInterrupt):
        desk.panel.run()
    assert not desk.peer.sent and not desk.book.anchor.exists()


def test_reject_modified_bundle(desk,monkeypatch):
    authorize=desk.panel.confirm
    def tamper():
        authorize()
        desk.panel.form['fields']['wrong']='STOP'
    monkeypatch.setattr(desk.panel,'confirm',tamper)
    with pytest.raises(Stop,match='DECISION_CHANGED'):
        desk.panel.run()
    assert not desk.peer.sent and not desk.book.anchor.exists()


def test_audit_relabel(desk):
    other=archive.fixture(AT)
    ctx=books.binding(desk.book.root,other,'owner','head','tree','memory')
    book=books.Campaign(desk.book.root,ctx,lambda:None,desk.clock)
    with pytest.raises(Stop,match='LANE'):
        console.Console(book,PUBLIC).run()
    with pytest.raises(Stop,match='MEMORY_ONLY'):
        desk.panel.simulate()
    form=books.offer(book,AT,dict(p.DEFAULT),digest('fixture'))
    review=books.decision(form,AT)
    with pytest.raises(Stop,match='DECISION_CHANGED'):
        desk.book.validate_decisions(form,review,books.final(review,AT))
    assert not desk.peer.sent and not desk.book.anchor.exists()


def closed_suffix(book,version,result):
    rows=book.rows(book.authority())
    origin=dict(archive.fixture(AT)['origins'][version-18],grant=result['grant'],
                tip=result['tip'],result=digest(result))
    certs=archive.certificates(version,origin,result,rows)
    assert [c['index'] for c in certs]==[1,2,3]
    assert sum(c['allocated'] for c in certs)==622080000
    # Even a resealed summary with one attempt missing cannot prove a closed prefix.
    incomplete=[r for r in rows if r['kind']!='attempt' or r['seq']!=1]
    new=dict(result,tip=digest(incomplete))
    with pytest.raises(Stop,match='S4_PREFIX'):
        archive.certificates(version,dict(origin,tip=new['tip'],result=digest(new)),new,incomplete)
    assert rows==book.rows(book.authority())


def test_b318_suffix(lane):
    mutate(lane.io.peer,lambda n,data:wrong(data,limit=25) if n==2 else None)
    previous.legacy.old.prepare(lane)
    closed_suffix(lane.book,18,lane.call('Run'))


def test_b319_suffix(view,monkeypatch):
    view.through('Run')
    previous.timeline(monkeypatch,view.book,view.io.peer,previous.legacy.session,'incident')
    closed_suffix(view.book,19,view.click())
