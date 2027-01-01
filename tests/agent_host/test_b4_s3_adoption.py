"""B3.12. Operator branch with isolated files, OS/console fixtures and a closed wire."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4
import os
import re
import sys

import pytest
import test_b4_s3_week as parent
from ai_chem_agent import (Stop, boundary_check, persistence, personal, resume_check,
                           security, smoke_secret, transport)
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import canonical

SCRIPTS = parent.ROOT/'scripts/windows'
sys.path.insert(0,str(SCRIPTS))
try:
    import s312_archive as archive
    import s312_cli as cli
    import s312_engine as engine
    import s312_policy as p
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def offline():
    with boundary_check.no_external_io():
        yield


class Terminal:
    """Only the terminal and the worker pipe are replaced. Never read the native console."""
    def __init__(self):
        self.peer = parent.Fault(None)
        self.decline = None
        self.prompts = []
        self.key_reads = 0
        self.balance = 'ENFORCED 202701 0.50 REMAINING 0.495488'
        self.after = lambda:None

    def hidden(self,prompt):
        for k,v in personal.QUESTIONS.items():
            if k in personal.TARGET and prompt.startswith(v):
                return resume_check.TARGET[k]
        if prompt.startswith('Tracking ID'):
            return resume_check.KEY
        if prompt.startswith(('조직 Spend','프로젝트 Spend')) and '개별 동의' not in prompt:
            return 'NOT_VISIBLE'
        if prompt.startswith('ENFORCED'):
            return self.balance
        if '확인 YES' in prompt:
            return 'YES'
        phrase = prompt.split('  ')[-1]
        assert re.fullmatch(r'[A-Z_]+ [a-f0-9]{10}',phrase)
        key = phrase.split()[0].lower()
        self.prompts.append(key)
        return 'YES' if self.decline==key else phrase

    def console(self):
        assert self.prompts[-1]=='final'
        self.key_reads += 1
        return 'synthetic_'+uuid4().hex

    def pipe(self,path,seconds,secret,*,route):
        assert secret.startswith('synthetic_') and self.key_reads==1
        assert route==[resume_check.TARGET[k] for k in personal.TARGET[:2]]
        state = self

        class Connection(boundary_check.Connection):
            def request(self,method,target,body,headers):
                assert method=='POST' and target==path
                assert headers['Authorization']=='Bearer '+secret
                assert (headers['OpenAI-Organization'],headers['OpenAI-Project'])==tuple(route)
                reply = state.peer.send(path,body,lambda:False)
                self.raw,self.status,self.request_id = reply.raw,reply.status,reply.request_id
                state.after()

            def getheader(self,name,default=None):
                return str(len(self.raw)) if name=='Content-Length' else self.request_id

        class Pipe(boundary_check.MemoryPipe):
            def communicate(self,body):
                def factory():
                    return (lambda host,timeout:Connection(state,host,timeout)),lambda:secret
                return transport._worker(body,seconds,factory,path,route),None
        return b'',Pipe(self,path,seconds,secret,route)


@pytest.fixture
def operator(tmp_path,monkeypatch):
    # Module-local OS view only. No change to permissions, authority or permit checks.
    platform = SimpleNamespace(name='nt',path=os.path)
    for m in (engine.base,engine.ledger):
        monkeypatch.setattr(m,'os',platform)
    io = Terminal()
    monkeypatch.setattr(smoke_secret,'hidden',io.hidden)
    monkeypatch.setattr(smoke_secret,'_console',io.console)
    monkeypatch.setattr(smoke_secret,'_pipe',io.pipe)
    root = tmp_path/p.ROOT
    security.create_private(root)
    prior = dict(parent.scope(),evidence='PROVIDER_USAGE')
    release = archive.binding(root,'operator','fixture','tree','operator',prior,'archives')
    clock = SimpleNamespace(at=parent.NOW)
    clock.now = lambda:clock.at
    def reopen():
        return engine.Independent(root,release,lambda:None,clock)
    def invoke(name):
        book = reopen()
        assert not book.memory
        return cli.dispatch(book,name)
    return SimpleNamespace(io=io,clock=clock,book=reopen,call=invoke,release=release,root=root)


def prepare(op):
    for action in ('Refresh','Review','Practice'):
        op.call(action)


def authorize_fixture(op):
    prepare(op)
    op.call('Adopt')
    assert not op.book().anchor.exists()
    return op.call('Issue')


@pytest.mark.parametrize('fault,reason,http,tools,held,paid',[
    (None,None,4,1,0,10752000),('missing','USAGE_MISSING',2,0,20480000,0),
    ('unpriced','UNKNOWN_FIELD',2,0,20480000,0),('different_call','CALL_ID_REUSE',2,0,20480000,0),
    ('over','OVER_LIMIT',2,0,24096000,0),('rate','RATE_LIMIT',2,0,20480000,0),
    ('second','TURN_TWO_TOOL',4,1,20480000,5376000),
    ('second_paid','HOSTED_WEB_NONZERO',4,1,20480000,5376000),
    ('grade','ANSWER_SCHEMA',4,1,0,10752000)])
def test_operator_wire(operator,fault,reason,http,tools,held,paid):
    op = operator
    op.io.peer = parent.Fault(fault)
    assert authorize_fixture(op)['seconds']==900
    assert op.call('Preflight')['run']=='FINAL_CHECKS_REQUIRED'
    assert not op.io.key_reads
    result = op.call('Run')
    assert result['lane']=='operator' and result['http_attempts']==len(op.io.peer.sent)==http
    assert [path for path,_ in op.io.peer.sent]==[transport.COUNT,transport.PATH]*(http//2)
    assert op.io.key_reads==1 and result['tools']==tools and result['settled_nusd']==paid
    assert result['combined_unresolved']==104960000+held
    assert result['combined_nusd']==111642000+held+paid
    assert result['external_bill']=='NOT_VERIFIED' and result['s4']==result['live_dispatch']=='HOLD'
    if reason:
        assert result['stop']['reason']==reason and result['disposition']=='HOLD'
    else:
        assert result['disposition']=='COMPLETE' and result['models'][p.SOL]['grade']=='GRADED_PASS'
        assert op.call('Reconcile')==op.call('Export')==op.call('Export')==result
        assert op.io.prompts==['review','practice',*p.AMEND,'claim',
                              *p.required(op.book().latest()[1]['obs']),'final']
    assert op.call('Preflight')['permission']=='CONSUMED'
    with pytest.raises(Stop,match='ALREADY_USED'):
        op.call('Run')
    assert op.io.key_reads==1 and len(op.io.peer.sent)==http


def test_separate_releases(operator):
    op = operator
    assert p.policy()['status']=='PROPOSED' and not p.policy()['active']
    assert p.policy()['request']==p.old.policy()['request']
    assert p.old.check_files()['operator_authority']=='HOLD_B39_NO_ADDITIONAL_EVALUATION'
    folder = op.root.parent/p.old.ROOT
    security.create_private(folder)
    old = dict(op.release,policy=p.old.PIN,installation=persistence.identity(folder,True))
    book = parent.engine.Sample(folder,old,lambda:None,op.clock)
    with pytest.raises(Stop,match='HOLD_B39_NO_ADDITIONAL_EVALUATION'):
        book.issue(parent.approve)
    with pytest.raises(Stop,match='LANE'):
        cli.dispatch(book,'Issue')
    prepare(op)
    with pytest.raises(Stop,match='ADOPTION_REQUIRED'):
        op.call('Issue')
    assert not op.book().anchor.exists()
    op.call('Adopt')
    state = op.call('Preflight')
    assert state['pending']==['Issue','Run'] and state['permission']=='NONE'
    assert not op.io.key_reads and not op.io.peer.sent
    op.call('Refresh')
    assert op.call('Preflight')['adoption']=='PENDING'


@pytest.mark.parametrize('decision',list(p.AMEND)+['claim','provider_bound','price','budget','issue',
                                                    'not_displayed','estimate_error','external_delay'])
def test_separate_decisions(operator,decision):
    op = operator
    op.io.balance = 'ENFORCED 202701 0.50 NOT_DISPLAYED'
    prepare(op)
    op.io.decline = decision
    with pytest.raises(Stop,match='DECLINED'):
        op.call('Adopt')
        op.call('Issue')
    spent = decision not in (*p.AMEND,'claim')
    assert op.book().anchor.exists()==spent
    if spent:
        with pytest.raises(Stop,match='ALREADY_CLAIMED'):
            op.call('Issue')
        assert op.call('Preflight')['permission']=='INCOMPLETE'
    assert not op.io.peer.sent and not op.io.key_reads


@pytest.mark.parametrize('fault',['event','policy','time','proof','grant','mirror','install','lane'])
def test_altered_or_moved_decision(operator,fault):
    op = operator
    authorize_fixture(op)
    book = op.book()
    if fault=='install':
        op.root.rename(op.root.parent/'original')
        security.create_private(op.root)
    elif fault=='lane':
        op.release['prior']['evidence']='ISOLATED_HTTP'
        op.release['event']=digest(op.release['prior'])
    elif fault=='grant':
        (book.log/'grant').unlink()
    elif fault=='mirror':
        (book.anchor/'grant').write_bytes(b'{}')
    else:
        file = book.decision_path(book.latest()[1])
        record = engine.ledger.read(file)
        if fault in ('policy','event'):
            record[fault]=digest('other')
        elif fault=='time':
            record['choices'][0][1]+=11
        else:
            record['choices'][0][2]=digest('forged')
        file.write_bytes(canonical(dict(body=record,seal=digest(record))))
    with pytest.raises(Stop,match=dict(install='INSTALLATION_CHANGED',lane='LANE',grant='ISSUE_REQUIRED',
            mirror='APPROVAL_CHANGED',time='DECISION_TIME').get(fault,'AMENDMENT_INVALID')):
        op.call('Run')
    assert book.anchor.exists() and not op.io.peer.sent and not op.io.key_reads


def test_atomic_issue(operator):
    op = operator
    prepare(op)
    op.call('Adopt')
    barrier = Barrier(2)
    def claim(_):
        barrier.wait(timeout=10)
        try:
            return op.call('Issue')['permission']
        except FileExistsError:
            return 'RACE'
        except Stop as e:
            assert str(e)=='ALREADY_CLAIMED'
            return 'RACE'
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(claim,range(2)))==['ISSUED','RACE']
    assert op.book().authority(True,4)


@pytest.mark.parametrize('fault,code',[('revoke','REVOKED'),('reverse','RELEASE_CHANGED'),
                                       ('expire','TIME_SHORT'),('short','TIME_SHORT')])
def test_permanent_consumption(operator,fault,code):
    op = operator
    authorize_fixture(op)
    if fault=='revoke':
        op.book().revoke()
    else:
        op.clock.at += dict(reverse=-1,expire=900,short=777)[fault]
    with pytest.raises(Stop,match=code):
        op.call('Run')
    op.clock.at=parent.NOW
    with pytest.raises(Stop,match='ALREADY_USED'):
        op.call('Run')
    assert not op.io.key_reads and not op.io.peer.sent


def test_final_refusal(operator):
    op = operator
    authorize_fixture(op)
    op.io.decline='final'
    result = op.call('Run')
    assert result['stop']['reason']=='DECLINED' and not op.io.key_reads and not op.io.peer.sent
    with pytest.raises(Stop,match='ALREADY_USED'):
        op.call('Run')


def test_revoke_after_count(operator):
    op = operator
    authorize_fixture(op)
    op.io.after = lambda:op.book().revoke()
    report = op.call('Run')
    assert report['disposition']=='HOLD' and report['revoked']
    assert len(op.io.peer.sent)==1 and not report['generations']


@pytest.mark.parametrize('fault',['open','rollover','net','conflict','activity','calendar','stale'])
def test_observation_guards(operator,fault):
    op = operator
    if fault=='open':
        op.clock.at = parent.week.DAYS[-1]+86399
        assert op.call('Preflight')['projection']['snapshot']=='PROVISIONAL'
        op.call('Refresh')
        return
    if fault=='calendar':
        op.clock.at = p.old.base.key.month_window('202701')[1]-100
    if fault=='net':
        op.io.balance = 'ENFORCED 202701 0.50 REMAINING 0.040959999'
    if fault=='conflict':
        op.io.balance = 'ENFORCED 202701 0.50 REMAINING 0.495487999'
    if fault=='activity':
        with pytest.raises(Stop,match='ACTIVITY_OR_ACCOUNT'):
            p.observation(op.clock.at,dict(dict.fromkeys(p.FACTS,'YES'),since_export='?'),
                          'NOT_VISIBLE','NOT_VISIBLE',op.io.balance)
        return
    if fault=='rollover':
        op.clock.at = (engine.day(op.clock.at)+1)*86400-9*3600-123
    code = dict(calendar='MONTH_WINDOW',net='REMAINING',
                conflict='BALANCE_CONFLICT',rollover='TIME_SHORT',stale='OBSERVATION_EXPIRED')
    with pytest.raises(Stop,match=code[fault]):
        prepare(op)
        op.call('Adopt')
        if fault=='stale':
            op.clock.at+=3600
        op.call('Issue')
    assert not op.book().anchor.exists()


def previous_install(op,monkeypatch):
    folder = op.root.parent/p.old.ROOT
    security.create_private(folder)
    prior = op.release['prior']
    pair = parent.week.paths(op.root.parent)
    for path,raw in zip(pair,parent.encode(*parent.tables())):
        path.write_bytes(raw)
    monkeypatch.setattr(parent.week,'time',SimpleNamespace(time=op.clock.now))
    weekly,pins,stable = parent.week.inspect(pair,prior)
    audit = dict(held=p.old.PENDING,scope='synthetic')
    previous = dict(lane='operator',installation=persistence.identity(folder,True),
                    policy=p.old.PIN,text=p.old.TEXT,operator='operator',head=p.PARENT,tree=p.TREE,
                    prior=prior,week=digest(pins))
    parent.cli.receipt(folder,previous,audit,weekly,pins,stable,True)
    # B3.11 practice is inert, including when the user already tried a Refresh.
    old = parent.engine.Sample(folder,previous,stable,op.clock)
    old.refresh(parent.observation())
    return folder,'operator',audit,prior,stable,pair


def test_history_and_private_install(operator,monkeypatch):
    op = operator
    args = previous_install(op,monkeypatch)
    prior,stamp,guard = archive.inherited(*args)
    assert prior==op.release['prior']
    release=archive.binding(op.root,'operator','test','tree','operator',prior,stamp)
    for create in (True,False,True):
        archive.acceptance(op.root,release,guard,create)()
    assert sorted(f.name for f in op.root.iterdir())==['audit.json','receipt.json']
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('me','me',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
    receipt = op.root/'receipt.json'
    receipt.write_bytes(b'changed')
    with pytest.raises(Stop,match='RECEIPT_CHANGED'):
        archive.acceptance(op.root,release,guard,True)
    assert receipt.read_bytes()==b'changed'
    for name in archive.FILES:
        path = args[0]/name
        raw = path.read_bytes()
        path.write_bytes(raw+b' ')
        with pytest.raises(Stop,match='B311_CHANGED'):
            guard()
        with pytest.raises(Stop,match='RECEIPT_CHANGED'):
            archive.inherited(*args)
        path.write_bytes(raw)
    guard()
    args[-1][0].write_bytes(b'changed')
    with pytest.raises(Stop,match='CSV_CHANGED'):
        guard()


def test_windows_script():
    script = (SCRIPTS/'Invoke-B4B312Offline.ps1').read_text('ascii')
    for marker in ('AI-Chem-B4-B3-12a-src','AI-Chem-B4-B3-6',p.SOURCE_PARENT,'WaitForExit(15000)',
                   '-I -S -B -X utf8',"@('Audit','Verify','Preflight')",'s312_cli.py'):
        assert marker in script
    assert not any(word in script for word in ("'Issue'","'Run'","'Adopt'"))


def test_operator_entrypoint(operator,monkeypatch,capsys):
    """Exercise the public action dispatcher across cold opens with a real parent receipt."""
    op = operator
    local = op.root.parent
    folder,owner,audit,prior,stable,pair = previous_install(op,monkeypatch)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    monkeypatch.setattr(cli,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setattr(cli,'REPO',local/(p.ROOT+'-src'))
    monkeypatch.setattr(parent.cli,'REPO',local/(p.old.ROOT+'-src'))
    monkeypatch.setattr(cli.s3_book,'Clock',lambda:op.clock)
    monkeypatch.setenv('AICHEM_WEEK_USAGE',str(pair[0]))
    monkeypatch.setenv('AICHEM_WEEK_COST',str(pair[1]))
    monkeypatch.setenv('AICHEM_USAGE_CSV',str(local/'old-usage'))
    monkeypatch.setenv('AICHEM_COST_CSV',str(local/'old-cost'))
    pin = digest('local fixture')
    head,tree = 'a'*40,'b'*40
    def inputs(home,proof):
        assert (home,proof)==(local,pin)
        return audit,prior,stable
    monkeypatch.setattr(parent.cli.history,'historical',inputs)
    refs = {cli.REPO:(head,p.SOURCE_PARENT,tree),parent.cli.REPO:(p.PARENT,p.old.PARENT,p.TREE)}
    def git(command,**kw):
        assert command[0]=='git'
        ref = refs[Path(command[command.index('-C')+1])]
        if 'status' in command:
            return b''
        assert 'show' in command
        return ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    before = archive.stamp(folder)
    def execute(action):
        cli.execute(action,head,tree,pin)
        return capsys.readouterr().out
    assert 'OFFLINE_ONLY' in execute('Audit') and 'VERIFIED' in execute('Verify')
    assert 'OWNER_DECISION_REQUIRED' in execute('Preflight')
    assert not op.io.prompts and not op.io.key_reads and not op.io.peer.sent
    for action in ('Refresh','Review','Practice','Adopt','Issue'):
        execute(action)
    assert 'FINAL_CHECKS_REQUIRED' in execute('Preflight')
    assert 'COMPLETE' in execute('Run')
    assert 'COMPLETE' in execute('Reconcile') and 'COMPLETE' in execute('Export')
    assert archive.stamp(folder)==before
    assert op.io.key_reads==1 and len(op.io.peer.sent)==4
    assert 'CONSUMED' in execute('Preflight')


def test_withdraw_before_issue(operator):
    prepare(operator)
    operator.call('Adopt')
    cli.revoke(operator.root,operator.book().anchor)
    assert operator.call('Preflight')['permission']=='REVOKED'
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        operator.call('Issue')
    with pytest.raises(Stop,match='ISSUE_REQUIRED'):
        operator.call('Run')
    assert not operator.io.key_reads


def test_recheck_after_first_request(operator):
    authorize_fixture(operator)
    book = operator.book()
    def change():
        path = book.decision_path(book.latest()[1])
        path.write_bytes(b'{}')
    operator.io.after=change
    with pytest.raises(Stop,match='APPROVAL_CHANGED'):
        operator.call('Run')
    assert len(operator.io.peer.sent)==1 and book.used.exists()
    with pytest.raises(Stop,match='ALREADY_USED'):
        operator.call('Run')
