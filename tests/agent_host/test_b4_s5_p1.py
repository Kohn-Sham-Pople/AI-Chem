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
from test_b4_s4_timeout import AT, PUBLIC, mutate, operator
from test_b4_s4_r1 import desk as prior_desk

sys.path.insert(0,str(Path(previous.cli.__file__).parent))
try:
    import s322_policy as p
    import s322_book as books
    import s322_archive as archive
    import s322_console as console
    import s322_cli as cli
    import s322_session as session
    import s321_report
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def isolated():
    with boundary_check.no_external_io():
        yield


def wrong(data,**fields):
    part = data['output'][-1]
    part['arguments'] = canonical(dict(loads(part['arguments']),**fields)).decode()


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
    panel=console.Console(book,{k:v for k,v in PUBLIC.items() if k!='key_label'})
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


@pytest.mark.parametrize('bad,http,tools,correct',[((),16,6,2),((2,),10,3,1),((2,4),4,0,0),((10,),10,3,1)])
def test_two_sessions(desk,bad,http,tools,correct,capsys):
    def change(n,data):
        if n in bad:
            wrong(data,limit=11)
    mutate(desk.peer,change)
    result=desk.panel.run()
    assert result['http']==len(desk.peer.sent)==http and result['tools']==tools,result['stop']
    assert result['disposition']==('GRADED_FAIL' if bad else 'COMPLETE'),result['stop']
    assert result['reserved']==486400000 and result['wrong']=='CONTINUE'
    assert result['combined_paid']==p.PAID+result['settled'] and result['combined_pending']==125440000
    assert len(desk.prompts)==3 and desk.panel.secret is None
    assert all(i['input'][0]['content']==p.plan.PROMPT for i in desk.bodies)
    assert [i['model'] for i in desk.bodies if len(i['input'])==1]==[m for m in p.MODELS for _ in range(2)]
    assert all(x['case']=='P1' for x in result['sessions'])
    assert sum(s['evaluation']=='GRADED_PASS' for s in result['sessions'])==correct
    assert result['assessment_complete'] and result['all_correct']==(not bad)
    assert result['terminated_normally']==(not bad) and result['prior_requests']==0
    assert result['ranking']==result['live_dispatch']=='HOLD'
    for count,gen in zip(desk.bodies[::2],desk.bodies[1::2]):
        assert count=={k:gen[k] for k in p.plan.wire.COUNT_FIELDS}
    assert result==cli.publish(desk.book,True)==cli.publish(desk.open(),False)
    assert set(desk.panel.form['clauses'])==set(p.CLAUSES)
    assert desk.secret not in capsys.readouterr().out
    for root in (desk.book.root,desk.book.anchor):
        for file in root.rglob('*'):
            if file.is_file():
                raw=file.read_bytes()
                assert all(value.encode() not in raw for value in [desk.secret,*PUBLIC.values(),p.plan.PROMPT])
    with pytest.raises(Stop):
        console.Console(desk.open(),PUBLIC).run()
    assert len(desk.peer.sent)==http


def test_month():
    state=archive.fixture(AT)
    original=canonical(state)
    v=p.budget(state,AT,p.DEFAULT)
    assert v['values']==dict(request=112640000,sol=705126000,astra=2820952000,campaign=3804160000,
                             stage=486400000,month=3315200000,daily=3151360000)
    assert v['combined_risk']==708418000 and v['net'] is None and v['released']==0
    assert v['applied']==1520640000 and len(v['qualified'])==7
    assert v['monthly']==1794560000 and v['remaining_internal']==705440000
    assert v['monthly']-p.TOTAL==1308160000
    assert p.budget(state,AT,p.DEFAULT)==v and canonical(state)==original
    gross=p.projection(state,AT)
    assert gross['applied']==0 and gross['remaining_internal']==-815200000
    with pytest.raises(Stop,match='LIMIT_SCOPE'):
        p.budget(state,AT,dict(p.DEFAULT,month='GROSS'))
    with pytest.raises(Stop):
        p.budget(state,AT,dict(p.DEFAULT,month='GROSS',key='3.00'))
    assert v['table']['stage'][-1]==13600000 and v['table']['campaign'][-1]==1195840000
    assert p.projection(state,AT+86400)['proposed']['daily']==500000000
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
    for delta in (-1,0,1):
        assert p.gaps(values,dict(values,**{field:values[field]+delta}))==({field:1} if delta<0 else {})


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


@pytest.mark.parametrize('fields',[dict(balance='REMAINING 0.486399999'),dict(balance='REMAINING 2.50'),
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
    mutate(desk.peer,lambda n,data:wrong(data,limit=20) if n==2 else None)
    r=desk.panel.run()
    assert r['wrong']=='STOP' and r['http']==2 and r['disposition']=='HOLD'
    assert r['sessions'][0]['evaluation']=='GRADED_FAIL' and r['stop']['reason']=='STOP_ON_WRONG'
    assert len(desk.prompts)==8 and not r['assessment_complete']


@pytest.mark.parametrize('fault',['lost','missing','429','cross','over','revoke','integrity','time',
                                  'compound','tool','multiple','incomplete','unissued','refusal','disconnect'])
def test_unsafe(desk,fault):
    saved=[]
    def change(n,data):
        if n==4:
            saved.append(data['output'][-1]['arguments'])
        if n!=(12 if fault=='cross' else 4 if fault=='unissued' else 2):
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
            wrong(data,nodes=[])
        if fault=='over':
            data['usage'].update(input_tokens=50000,total_tokens=50128)
        if fault=='revoke':
            desk.book.revoke()
        if fault=='time':
            desk.clock.at+=1801
        if fault=='integrity':
            (desk.book.log/'grant').write_bytes(b'{}')
        if fault=='compound':
            wrong(data,cursor='bad',limit=25)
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
    assert r['disposition']=='HOLD' and not r['all_correct']
    assert (len(desk.peer.sent),r['tools'])==({'cross':(12,4),'unissued':(4,1)}.get(fault,(2,0)))
    if fault in ('lost','disconnect','missing','429','over'):
        assert r['unresolved']>=20480000 and r['settled']==0
    if fault=='over':
        assert r['unresolved']>20480000
    if fault=='compound':
        assert r['stop']['reason']in ('COMPOUND','ARGUMENT_SCHEMA')
    assert session.reconcile(desk.open())==r



def test_after_cost(desk,monkeypatch):
    append=books.ledger.Writer.add
    def halt(writer,kind,**kw):
        append(writer,kind,**kw)
        if kind=='cost' and kw['seq']==7:
            raise SystemExit
    monkeypatch.setattr(books.ledger.Writer,'add',halt)
    with pytest.raises(SystemExit):
        desk.panel.run()
    r=cli.publish(desk.open(),True)
    assert r==cli.publish(desk.open(),False) and len(desk.peer.sent)==8
    assert r['sessions'][0]['grade_source']=='PENDING_LOCAL_GRADE' and r['disposition']=='HOLD'
    assert r['settled']>0 and r['sessions'][1]['execution']=='NOT_RUN'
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
    for module,rule in ((cli.old,p),(cli.old.old,p.old),(cli.old.old.old,p.old.old),(cli.old.old.old.old,p.old.old.old),
                        (cli.old.old.old.old.previous,p.old.old.old.old)):
        monkeypatch.setattr(module,'REPO',local/(rule.old.ROOT+'-src'))
    monkeypatch.setattr(cli.old.old.old.old.previous.previous,'sources',lambda *a:None)
    monkeypatch.setattr(cli.campaign_offline,'source',lambda *a:None)
    sample=dict(passed=4,selected_http=24,selected_tools=8,all_s4_http=34,all_s4_tools=10,synthetic=True)
    monkeypatch.setattr(archive,'historical',lambda *a:(dict(desk.book.prior,s4=sample),lambda:None))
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
    cli.execute("Check",head,tree,books.Meter())
    raw=result.read_bytes()
    assert loads(raw)['s4']==sample
    assert loads(raw)['disposition']=='COMPLETE' and loads(profile.read_bytes())['report']==digest(loads(raw))
    cli.execute('Start',head,tree,books.Meter())
    assert result.read_bytes()==raw and len(desk.prompts)==3 and len(desk.peer.sent)==16
    assert desk.secret not in capsys.readouterr().out


def test_p1_matrix():
    policy=p.policy()
    assert policy['status']=='PROPOSED' and not policy['active'] and not policy['operational_budget']
    assert policy['requests']==16 and books.margin(16)==p.MIN_RUN==900
    assert p.SESSION==300 and p.MIN_ISSUE==1200 and p.TTL==1800
    release=loads(p.artifact('matrix.json',p.MATRIX))
    assert [x['turns'] for x in release['sessions']]==[
        [20480000,23040000,25600000,28160000],[81920000,92160000,102400000,112640000]]
    bodies=[]
    for row in release['sessions']:
        model=row['model']
        q=p.plan.Question(model)
        try:
            body=loads(q.build().create)
            assert body.pop('model')==model and body['input']==[dict(role='user',content=p.plan.PROMPT)]
            assert body['instructions'].endswith(p.plan.RULE)
            assert all(name not in p.plan.RULE for name in p.plan.NAMES)
            assert all(x['create_template']!=y['create_template'] and x['tokens']==y['tokens']
                       for x,y in zip(row['original'],row['rows']))
            bodies.append(body)
        finally:
            q.conv.close()
    assert bodies[0]==bodies[1]
    with pytest.raises(Stop):
        p.plan.Question('other')


def test_prior_replay(prior_desk):
    def observed(slot,body):
        tokens=[1000,1000,1052,800,900,954][(slot-1)//2]
        if slot%2:
            body['input_tokens']=tokens
        else:
            body['usage'].update(input_tokens=tokens,output_tokens=40,total_tokens=tokens+40)
    mutate(prior_desk.peer,observed)
    result=prior_desk.panel.run()
    book=prior_desk.book
    rows=book.rows(book.authority())
    joint=s321_report.combined(book.prior,result)
    archive.review(result,rows,joint)
    assert sum(c['original_cost'] for c in joint['cells'])==64792000
    assert digest(rows)!=p.TIP and digest(joint)!=p.SELECTED and digest(result)!=p.RESULT
    before=archive.old.archive.snapshot(book)
    for changed in [rows[:-1],[dict(rows[0],at=0),*rows[1:]]]:
        with pytest.raises(Stop,match='B321_EVENTS'):
            archive.review(result,changed,joint)
    for key,value in [('late_local',True),('citation','UNKNOWN'),('grade_source','LOCAL_REPLAY')]:
        bad=deepcopy(result)
        bad['sessions'][1][key]=value
        with pytest.raises(Stop,match='B321_R1'):
            archive.review(bad,rows,joint)
    with pytest.raises(Stop,match='S4_SELECTION'):
        archive.review(result,rows,dict(joint,passed=3))
    assert archive.old.archive.snapshot(book)==before


@pytest.mark.parametrize('slot,fault',[
    (1,'count'),(1,'count_type'),(2,'schema'),(2,'echo'),(2,'hosted'),(2,'arguments'),
    (4,'spin'),(4,'clock'),(4,'storage'),(4,'review'),(4,'edge'),(4,'missing'),(4,'tool_order'),
    (6,'id'),(6,'call'),(6,'other'),(8,'assertion'),(8,'citation'),(8,'unknown'),(14,'mixed')])
def test_wire_stop(desk,slot,fault):
    saved={}
    def change(n,data):
        if n==2:
            saved.update(data['output'][-1])
        if n==6:
            saved['preview']=data['output'][-1]['arguments']
        if n!=slot:
            return
        if n==1:
            data['input_tokens']=2049 if fault=='count' else True
            return
        part=data['output'][-1]
        if fault=='schema':
            data['tools'][0]['output_schema']={}
        if fault=='echo':
            data['tools'][0]['description']='changed'
        if fault=='hosted':
            data['tool_usage']['web_search']['num_requests']=1
        if fault=='arguments':
            wrong(data,limit=12,execute=True)
        if n==4:
            args=loads(part['arguments'])
            a,b,c=args['nodes']
            if fault=='spin':
                a['spin_ref'],b['spin_ref']=b['spin_ref'],a['spin_ref']
            if fault=='clock':
                a['walltime_s']=60
            if fault=='storage':
                b['storage_bytes']=1
            if fault=='review':
                c['stage']='STATIC'
            if fault=='edge':
                args['edges'].reverse()
            if fault=='missing':
                del c['storage_bytes']
            if fault=='tool_order':
                part['name']='preview_workflow'
            part['arguments']=canonical(args).decode()
        if fault in ('id','call'):
            key='call_id' if fault=='call' else 'id'
            part[key]=saved[key]
        if fault=='other':
            wrong(data,draft_ref='draft_'+'1'*32)
        if fault=='mixed':
            part['arguments']=saved['preview']
        if n==8:
            value=loads(part['content'][0]['text'])
            if fault=='assertion':
                value['claim']='SUBMITTED'
            if fault=='citation':
                value['evidence_refs']=[]
            if fault=='unknown':
                value['answer_kind']='STATUS'
            part['content'][0]['text']=canonical(value).decode()
    mutate(desk.peer,change)
    r=desk.panel.run()
    assert r['disposition']=='HOLD' and r['http']==len(desk.peer.sent)==slot
    assert r['tools']=={1:0,2:0,4:1,6:2,8:3,14:5}[slot]
    assert not r['all_correct'] and r['prior_requests']==0
    if fault in ('schema','echo','hosted'):
        assert r['unresolved']==20480000
    if fault in ('clock','storage','review','mixed'):
        assert 'arguments' in r['sessions'][slot//9]['diagnostic']['path']
    if slot<9:
        assert r['sessions'][1]['evaluation']=='NOT_RUN'


def test_large_echo_count_cutoff(desk):
    # The fixture peer must remember its own expanded response. Never estimate tokens from bytes.
    def change(n,data):
        if n==2:
            data['output'][0]['encrypted_content']='A'*65536
            del data['tools'][0]['output_schema']
            desk.peer.peer.tape.prefix[-2]=data['output'][0]
        if n==5:
            data['input_tokens']=3073
    mutate(desk.peer,change)
    r=desk.panel.run()
    assert r['http']==5 and r['tools']==2 and r['stop']['reason']=='INPUT_LIMIT'
    assert len(canonical(desk.bodies[3]))>65536 and r['unresolved']==0


def test_mutated_count(desk,monkeypatch):
    post=session.Session.post
    def changed(self,q,pair,turn,receipt=None):
        if receipt:
            receipt['common']=digest('other')
        return post(self,q,pair,turn,receipt)
    monkeypatch.setattr(session.Session,'post',changed)
    r=desk.panel.run()
    assert (r['http'],r['tools'],r['stop']['reason'])==(1,0,'COUNT_BINDING')


def test_late_final(desk):
    def change(n,data):
        if n==8:
            desk.clock.at+=1801
    mutate(desk.peer,change)
    r=desk.panel.run()
    item=r['sessions'][0]
    assert item['late_local'] and item['grade_source']=='RECORDED' and item['settled']>0
    assert r['disposition']=='HOLD' and not r['all_correct'] and r['http']==8


def test_absent_route(desk):
    desk.panel.public.clear()
    with pytest.raises(Stop,match='MISSING_PUBLIC'):
        desk.panel.run()
    assert not desk.prompts and not desk.peer.sent and not desk.book.anchor.exists()


def test_missing_monthly_proof(desk):
    del desk.book.prior['certificates'][:]
    desk.book.binding['event']=digest(desk.book.prior)
    desk.book.identity=digest(desk.book.binding)
    desk.answers=['']
    with pytest.raises(Stop):
        desk.panel.run()
    assert len(desk.prompts)==1 and not desk.peer.sent and not desk.book.anchor.exists()


def test_hidden(monkeypatch,capsys):
    text='synthetic_'+uuid4().hex
    inputs=iter('oops\x15'+text+'\r')
    monkeypatch.setattr(smoke_secret,'os',SimpleNamespace(name='nt'))
    fake=SimpleNamespace(isatty=lambda:True)
    monkeypatch.setattr(smoke_secret,'sys',SimpleNamespace(stdin=fake,stderr=sys.stderr))
    monkeypatch.setattr(sys.stderr,'isatty',lambda:True)
    monkeypatch.setitem(sys.modules,'msvcrt',SimpleNamespace(getwch=lambda:next(inputs),kbhit=lambda:False))
    assert smoke_secret.hidden('test')==text
    out=capsys.readouterr().err
    assert '입력 없음' in out and '입력 있음' in out and text not in out and 'oops' not in out


@pytest.mark.parametrize('turn,path',[(1,'arguments.limit'),(2,'arguments.nodes[1].spin_ref'),
                                      (2,'arguments.edges[0].requires'),(3,'arguments.draft_ref')])
def test_diagnostic_whitelist(turn,path):
    d=p.plan.Difference('ARGUMENT_VALUE',path,'sensitive','VALIDATED').record
    assert d['expected']==['str','VALIDATED'] and d['observed']==['str',None]
    p.plan.verify_diagnostic(d,turn)
    for unsafe in [dict(d,path='arguments.secret'),dict(d,observed=['str','sensitive']),dict(d,extra=True)]:
        with pytest.raises(Stop,match='DIAGNOSTIC'):
            p.plan.verify_diagnostic(unsafe,turn)


def test_month_window_before_confirmation(desk):
    desk.clock.at=p.base.key.month_window(p.gate.period(desk.book.prior['ledger'],AT)['utc_month'])[1]-3599
    with pytest.raises(Stop,match='LIMIT_SCOPE'):
        desk.panel.run()
    assert not desk.prompts and not desk.peer.sent and not desk.book.anchor.exists()


def test_long_serialized_tool_history(desk):
    def expand(n,data):
        if n in (2,4,6):
            part=data['output'][-1]
            part['arguments']=' '*2048+part['arguments']
            desk.peer.peer.tape.prefix[-1]=part
        if n==7:
            data['input_tokens']=3585
    mutate(desk.peer,expand)
    r=desk.panel.run()
    assert r['http']==7 and r['tools']==3 and r['stop']['reason']=='INPUT_LIMIT'
    assert len(canonical(desk.bodies[-1]))>13000 and not r['unresolved']
    assert len([v for v in desk.bodies[-1]['input'] if v.get('type')=='function_call_output'])==3


def test_pinned_history(prior_desk,monkeypatch):
    # A separate synthetic installation. No fixture pins enter the program.
    book=prior_desk.book
    local=book.root.parent
    pin=digest('synthetic audit')
    for attr in ('PARENT','TREE'):
        monkeypatch.setattr(p,attr,book.binding['head' if attr=='PARENT' else 'tree'])
    monkeypatch.setattr(archive.old.archive,'historical',lambda *a:(book.prior,lambda:None))
    def history(n,data):
        tokens=[1000,1000,1052,800,900,954][(n-1)//2]
        if n%2:
            data['input_tokens']=tokens
        else:
            data['usage'].update(input_tokens=tokens,output_tokens=40,total_tokens=tokens+40)
    mutate(prior_desk.peer,history)
    report=prior_desk.panel.run()
    joint=s321_report.combined(book.prior,report)
    receipt=dict(release=book.identity,archive=book.prior['archive'],predecessor=p.old.RESULT,
                 version='B3.21',http_memory=12,tools=4,authorization=False,live_dispatch='HOLD',operational_budget=0)
    marker=dict(audit=digest(receipt),installation=book.binding['installation'],authority=False)
    timing=dict(report=digest(report),elapsed_ns=20,metrics_ns=dict(publication=[1,2]))
    books.ledger.append(book.root/'installation',dict(head=p.PARENT,tree=p.TREE,audit=pin))
    for filename,value in [
                           ('audit.json',receipt),('verified.json',marker),
                           ('timing-'+digest(timing)[:24]+'.json',timing)]:
        security.write_new(book.root/filename,canonical(value))
    archive.old.publish(book,True)
    sig=archive.old.archive.snapshot(book)
    def replay():
        return archive.historical(local,'owner',pin,book.clock)
    with pytest.raises(Stop,match='B321_RESULT'):
        replay()
    monkeypatch.setattr(p,'RESULT',digest(report))
    monkeypatch.setattr(p,'TIP',report['tip'])
    with pytest.raises(Stop,match='B321_SELECTED'):
        replay()
    monkeypatch.setattr(p,'SELECTED',digest(joint))
    saved,guard=replay()
    guard()
    assert saved['s4']==joint and saved['models']==dict(zip(p.MODELS,(607846000,2431832000)))
    assert sig==archive.old.archive.snapshot(book) and len(prior_desk.peer.sent)==12
    (book.log/'e059').write_bytes(b'{}')
    with pytest.raises(Stop,match='B321_CHANGED'):
        guard()
