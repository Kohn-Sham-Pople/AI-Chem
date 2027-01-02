"""B3.17. Closed Windows operator path, no network, real grants or historical files."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
import sys

import pytest
import test_b4_s4_review as prior16
from test_b4_s3_adoption import operator
from ai_chem_agent import Stop, boundary_check, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

prev,last = prior16.prev,prior16.last
sys.path.insert(0,str(prev.previous.SCRIPTS))
try:
    import s317_cli as cli
    import s317_archive as archive
    import s317_policy as p
    import s317_session as session
    import s317_book as books
finally:
    sys.path.pop(0)

AT = p.previous.week.END+5400
BALANCE = 'ENFORCED 202701 0.50 REMAINING 0.479180'


@pytest.fixture(autouse=True)
def closed():
    with boundary_check.no_external_io():
        yield


@pytest.fixture
def lane(operator):
    root = operator.root.parent/p.ROOT
    security.create_private(root)
    old = last.scope()
    source = dict(archive.fixture(),target=old['target'],tracking=old['tracking'],evidence='PROVIDER_USAGE')
    ctx = books.binding(root,source,'owner','head','tree','operator')
    operator.clock.at = AT
    operator.io.balance = BALANCE
    operator.io.peer = session.Witness()
    def reopen():
        book = books.Pilot(root,ctx,lambda:None,operator.clock)
        book.activity = dict(status='NO_NEW_EXPORT')
        return book
    return SimpleNamespace(book=reopen(),reopen=reopen,io=operator.io,clock=operator.clock,
                           call=lambda name:cli.dispatch(reopen(),name))


def prepare(op,through='Issue'):
    for action in ('Refresh','Review','Practice','Adopt','Issue'):
        op.call(action)
        if action==through:
            return


def test_operator(lane):
    s = lane.call('Preflight')
    assert s['permission']=='NONE' and 'model' in s['blockers']
    prepare(lane)
    assert lane.call('Preflight')['pending']==['Run']
    report = lane.call('Run')
    assert report['evaluation']=='GRADED_PASS' and report['s4']=='PARTIAL',report
    assert report['r1']==report['ranking']=='HOLD'
    assert report['settled']==19200000 and report['combined_pending']==p.PENDING
    assert report['released_prior']==0 and report['tools']==2
    assert report['reserved']==69120000 and report['http']==6
    assert lane.io.peer.sent==[transport.COUNT,transport.PATH]*3 and lane.io.key_reads==1
    assert lane.io.prompts[-1]=='final' and 'budget' in lane.io.prompts
    assert lane.call('Reconcile')==lane.call('Export')==report
    with pytest.raises(Stop,match='ALREADY_USED'):
        lane.call('Run')
    for action in ('R1','Astra','Refresh','Issue'):
        with pytest.raises(Stop):
            lane.call(action)
    assert len(lane.io.peer.sent)==6


def test_b316_to_317(operator,monkeypatch,capsys):
    op = operator
    cli16,gate,legacy,Astra = prior16.cli,prior16.gate,prior16.legacy,prior16.Astra
    p15 = last.p
    local = op.root.parent
    pin,early_guard = legacy(op,local,monkeypatch)
    args = prev.previous.previous_install(op,monkeypatch)
    folder,owner,proof,prior,prior_guard,pair = args
    parent = prev.archive.source.parent
    op.release['event'] = digest(op.release['prior'])
    op.release['inherited'] = prev.archive.source.inherited(*args)[1]
    op.clock.at = prev.SENT
    old = prev.retained.seed(op)
    op.clock.at = last.AT
    root13 = local/p15.parent.parent.ROOT
    security.create_private(root13)
    report = prev.archive.s313_replay.review(old,root13,dict(head=p15.parent.PARENT,tree=p15.parent.TREE))
    for name in ('Audit','Export'):
        prev.archive.s313_cli.publish(root13,name,report,lambda:None)
    monkeypatch.syspath_prepend(str(prev.previous.SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    for module in (cli,cli16,last.cli,prev.cli):
        monkeypatch.setattr(module,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setattr(cli.ledger,'Clock',lambda:op.clock)
    def stable():
        early_guard()
        prior_guard()
    monkeypatch.setattr(parent.history,'historical',lambda home,value:(proof,prior,stable))
    downloads = local/'Downloads'
    downloads.mkdir()
    prev.write_pair(downloads)
    for path in pair:
        (downloads/path.name).write_bytes(path.read_bytes())
    monkeypatch.setattr(Path,'home',lambda:local)
    for prefix in ('WEEK','SHIFT','SOL'):
        for suffix in ('USAGE','COST'):
            monkeypatch.delenv('AICHEM_'+prefix+'_'+suffix,raising=False)
    head,tree = 'a'*40,'b'*40
    refs = {}
    for mod,name,ref in [(cli,p.ROOT,(head,p.PARENT,tree)),
                         (cli16,gate.ROOT,(p.PARENT,gate.PARENT,p.TREE)),
                         (last.cli,p15.ROOT,(gate.PARENT,p15.PARENT,gate.TREE)),
                         (prev.cli,p15.parent.ROOT,(p15.PARENT,p15.parent.PARENT,p15.TREE)),
                         (prev.archive.s313_cli,p15.parent.parent.ROOT,
                          (p15.parent.PARENT,p15.parent.parent.PARENT,p15.parent.TREE)),
                         (prev.cli.s312_cli,p15.parent.previous.ROOT,
                          (p15.parent.parent.PARENT,p15.parent.previous.SOURCE_PARENT,p15.parent.parent.TREE)),
                         (parent,p15.parent.old.ROOT,
                          (p15.parent.previous.PARENT,p15.parent.old.PARENT,p15.parent.previous.TREE))]:
        monkeypatch.setattr(mod,'REPO',local/(name+'-src'))
        refs[mod.REPO] = ref
    def git(command,**kwargs):
        ref = refs[Path(command[command.index('-C')+1])]
        return b'' if 'status' in command else ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    for module,release,version,peer,balance in (
            (prev.cli,p15.PARENT,p15.TREE,last.RecordedShape(),'0.494216'),
            (last.cli,gate.PARENT,gate.TREE,Astra(),'0.491084')):
        op.io.key_reads = 0
        op.io.prompts.clear()
        op.io.balance = 'ENFORCED 202701 0.50 REMAINING '+balance
        op.io.peer = peer
        for action in ('Audit',*module.ACTIONS[1:]):
            module.execute(action,release,version,pin)
        assert len(peer.sent)==4
        op.clock.at += 1000
    op.clock.at += 86400
    op.io.key_reads = 0
    capsys.readouterr()
    cli16.execute('Export',p.PARENT,p.TREE,pin)
    capsys.readouterr()
    before = local/gate.ROOT
    def hashes():
        return {x.name:sha256(x.read_bytes()) for x in before.iterdir()}
    original = hashes()
    op.clock.at+=86400
    def call(action):
        cli.execute(action,head,tree,pin)
        return capsys.readouterr().out
    first = call('Audit').split('SHA256=')[-1]
    with pytest.raises((Stop,FileNotFoundError)):
        call('Refresh')
    assert call('Verify').split('SHA256=')[-1]==call('Preflight').split('SHA256=')[-1]==first
    assert not op.io.key_reads and not (local/p.ANCHOR).exists() and original==hashes()
    op.io.peer = session.Witness()
    op.io.balance = BALANCE
    for action in ('Refresh','Review','Practice','Adopt','Issue'):
        call(action)
    assert 'GRADED_PASS' in call('Run')
    assert call('Export').split(' ',1)[1]==call('Reconcile').split(' ',1)[1]
    assert original==hashes() and len(op.io.peer.sent)==6
    for path in [before/'receipt.json',next(before.glob('review-*')),before/'s3-audit.json',
                 before/'s4-entry.json',before/'s4-rehearsal.json',local/p.ROOT/'receipt.json']:
        contents = path.read_bytes()
        path.write_bytes(contents+b' ')
        with pytest.raises(Stop):
            call('Verify')
        path.write_bytes(contents)


def test_caps_and_split():
    source = archive.fixture()
    one = p.projection(source,AT)
    assert p.policy()['active'] is False and p.RESERVES==(20480000,23040000,25600000)
    assert one['values']==dict(request=25600000,model=193126000,stage=69120000,
                              campaign=967680000,daily=314880000,month=478720000)
    assert one['shortfalls']==dict(model=103126000)
    assert one['remaining_internal']==21280000 and one['combined_risk']==216278000
    rest = p.followup(source,AT)
    assert rest['full_sol']['shortfalls']==dict(model=172246000,month=47840000)
    assert rest['R1_fresh_month']['shortfalls']==dict(model=172246000)
    assert rest['R1_fresh_month']['values']['stage']==138240000
    assert rest['R1_fresh_month']['values']['campaign']==1036800000
    assert rest['Astra_fresh_month']['shortfalls']==dict(
        model=689432000,stage=122080000,daily=52960000,month=52960000)
    assert all(not v['live'] for v in rest.values())
    assert (90400000-6*1024*10000)//5000==5792<2*sum(p.INPUT)==15360
    later = p.projection(source,AT+32*86400)
    assert later['values']['month']==later['values']['daily']==p.TOTAL
    assert later['values']['model']==p.CAP and later['values']['campaign']==967680000


@pytest.mark.parametrize('key',['request','daily','month','stage','model','campaign','adopted'])
@pytest.mark.parametrize('delta',[-1,0,1])
def test_budget_boundary(key,delta):
    cap = dict(p.limits(),adopted=p.CAP)[key]
    assert p.gaps({key:cap+delta},{key:cap})==({key:1} if delta==1 else {})


@pytest.mark.parametrize('wrong',['?','ERROR','CONFLICT','ENFORCED 202701 0.50 REMAINING 0.479179999',
                                   'ENFORCED 202701 0.50 REMAINING 0.069119999',
                                   'ENFORCED 202701 0.51 NOT_DISPLAYED','ENFORCED 202612 0.50 NOT_DISPLAYED'])
def test_funds(wrong):
    with pytest.raises(Stop):
        obs = p.observation(AT,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',wrong)
        p.budget(archive.fixture(),obs,AT)


def test_hidden_balance():
    obs = p.observation(AT,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                        'ENFORCED 202701 0.50 NOT_DISPLAYED')
    review = p.budget(archive.fixture(),obs,AT)
    assert review['net'] is None and review['available']==90400000
    assert set(p.required(obs))==set(p.DECISIONS) and 'not_displayed' in p.required(obs)
    for name in p.FACTS:
        with pytest.raises(Stop):
            p.budget(archive.fixture(),dict(obs,facts=dict(obs['facts'],**{name:'?'})),AT)


@pytest.mark.parametrize('name',[*p.AMEND,'claim','budget','issue','provider_bound','final'])
def test_individual_refusal(lane,name):
    lane.io.decline = name
    prepare(lane,'Practice')
    if name in p.AMEND:
        with pytest.raises(Stop,match='DECLINED'):
            lane.call('Adopt')
        with pytest.raises(Stop,match='ADOPTION_REQUIRED'):
            lane.call('Issue')
    else:
        lane.call('Adopt')
        if name=='final':
            lane.call('Issue')
            assert lane.call('Run')['stop']['reason']=='DECLINED'
            assert lane.book.used.exists()
        else:
            with pytest.raises(Stop,match='DECLINED'):
                lane.call('Issue')
        assert lane.book.anchor.exists()==(name!='claim')
    assert not lane.io.key_reads and not lane.io.peer.sent


@pytest.mark.parametrize('fault',['race','revoked','expired','clock','partial','reinstall','amendment',
                                   'midnight','other_csv','other_month'])
def test_one_use(lane,monkeypatch,fault):
    book = lane.book
    if fault=='midnight':
        lane.clock.at = (p.gate.day(AT)+1)*86400-9*3600-100
    if fault=='other_month':
        lane.clock.at = p.base.key.month_window('202701')[1]-60
        with pytest.raises(Stop,match='MONTH_WINDOW'):
            lane.call('Refresh')
        return
    prepare(lane,'Adopt')
    if fault=='race':
        gate = Barrier(2)
        create = security.create_private
        def simultaneous(path):
            if path==book.anchor:
                gate.wait(timeout=10)
            return create(path)
        monkeypatch.setattr(security,'create_private',simultaneous)
        def issue(_):
            try:
                lane.call('Issue')
                return 1
            except (FileExistsError,Stop):
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sum(pool.map(issue,range(2)))==1
    elif fault=='partial':
        security.create_private(book.anchor)
    elif fault=='midnight':
        with pytest.raises(Stop,match='TIME_SHORT'):
            lane.call('Issue')
        return
    else:
        lane.call('Issue')
        if fault=='revoked':
            cli.revoke(book.root,book.anchor)
        elif fault=='expired':
            lane.clock.at+=901
        elif fault=='clock':
            lane.clock.at-=1
        elif fault=='reinstall':
            book.root.rename(book.root.parent/'old')
            security.create_private(book.root)
            with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
                lane.reopen()
            assert book.anchor.exists()
            return
        elif fault=='other_csv':
            book.activity['status']='CHANGED'
        elif fault=='amendment':
            record = book.decision_path(book.latest()[1])
            row = cli.ledger.read(record)
            row['choices'].pop(1)
            record.write_bytes(canonical(dict(body=row,seal=digest(row))))
    with pytest.raises(Stop):
        lane.call('Issue')
    if fault!='race':
        with pytest.raises(Stop):
            cli.dispatch(book,'Run')
    assert not lane.io.peer.sent


@pytest.mark.parametrize('bad',['null','extra','nested','alias','order','wrong','missing','hosted','nonzero'])
@pytest.mark.parametrize('turn',[1,2,3])
def test_declarations(turn,bad):
    tools = session.tools(turn)
    req = dict(model=p.MODEL,tools=tools,tool_choice='required' if turn<3 else 'none')
    usage = dict(web_search=dict(num_requests=0),image_gen=dict(input_tokens=0,output_tokens=0,
                 total_tokens=0,input_tokens_details=dict(text_tokens=0,image_tokens=0)))
    body = dict(req,tool_usage=usage,tools=[dict(t,output_schema=None) for t in tools])
    if bad=='null':
        assert session.declaration(req,body,turn)==(['output_schema'] if tools else [])
        return
    if bad=='missing':
        del body['tools']
    elif bad=='nonzero':
        usage['web_search']['num_requests']=1
    elif bad=='hosted':
        usage['x']=0
    elif bad=='order':
        body['tools']=session.tools(turn%3+1)
    elif bad=='wrong':
        body['tool_choice']='auto'
    elif not tools:
        body['tools']=[{}]
    elif bad=='extra':
        body['tools'][0]['unreviewed']=None
    elif bad=='nested':
        body['tools'][0]['parameters']=dict(tools[0]['parameters'],output_schema=None)
    else:
        body['tools'][0]['output_schema']={}
    with pytest.raises(Stop):
        session.declaration(req,body,turn)


@pytest.mark.parametrize('n,delta',[(i,d) for i in range(3) for d in (-1,0,1)])
def test_input_cap(lane,monkeypatch,n,delta):
    peer = lane.io.peer
    original = peer.send
    def count(path,body,cancelled):
        reply = original(path,body,cancelled)
        data = loads(reply.raw)
        if len(peer.sent)==2*n+1:
            peer.peer.tokens = data['input_tokens'] = p.INPUT[n]+delta
        return replace(reply,raw=canonical(data))
    monkeypatch.setattr(peer,'send',count)
    prepare(lane)
    result = lane.call('Run')
    if delta>0:
        assert result['stop']['reason']=='INPUT_LIMIT'
        assert len(peer.sent)==2*n+1 and result['unresolved']==0
    else:
        assert result['disposition']=='COMPLETE'
    assert result['reserved']==p.TOTAL and result['r1']=='HOLD'


@pytest.mark.parametrize('fault,n,reason,held',[
    ('missing_count',1,'COUNT_RESPONSE',0),('429',2,'RATE_LIMIT',20480000),
    ('timeout',2,'TIMEOUT',20480000),('disconnect',4,'DISCONNECT',23040000),
    ('usage',6,'USAGE_UNKNOWN',25600000),('ttl',2,'CACHE_TTL',20480000),
    ('repeat',4,'REPLAY',23040000),('tools',4,'TOOL_DECLARATION',23040000),
    ('remote',2,'UNSUPPORTED_ITEM',20480000),('effort',2,'EFFORT',0),
    ('wrong',4,'TOOL_ARGUMENTS',0),('refusal',6,'REFUSAL',0),
    ('reasoning',2,'USAGE_UNKNOWN',20480000),('wrong_count',2,'USAGE_MISMATCH',20480000),
    ('output',6,'USAGE_MISMATCH',25600000),('paid',2,'TOOL_CHARGE_UNKNOWN',20480000)])
def test_unknown_and_evaluation(lane,monkeypatch,fault,n,reason,held):
    peer = lane.io.peer
    original = peer.send
    seen = []
    def mutate(path,body,cancelled):
        reply = original(path,body,cancelled)
        data = loads(reply.raw)
        if len(peer.sent)==2:
            seen.append(data['output'][-1]['call_id'])
        if len(peer.sent)!=n:
            return reply
        if fault=='missing_count':
            del data['input_tokens']
        elif fault=='429':
            return replace(reply,status=429,raw=b'{}')
        elif fault=='timeout':
            raise TimeoutError
        elif fault=='disconnect':
            raise Stop('DISCONNECT')
        elif fault=='usage':
            del data['usage']
        elif fault=='ttl':
            data['prompt_cache_options']={'ttl':'12h'}
        elif fault=='repeat':
            data['output'][-1]['call_id']=seen[0]
        elif fault=='tools':
            data['tools'][0]['extra']=None
        elif fault=='remote':
            data['output'][-1]['type']='web_search_call'
        elif fault=='effort':
            data['reasoning']['effort']='high'
        elif fault=='wrong':
            data['output'][-1]['arguments']='{"record_ref":"other"}'
        elif fault=='refusal':
            data['output'][-1]['content'][0]['type']='refusal'
        elif fault=='reasoning':
            data['usage']['output_tokens_details']['reasoning_tokens']=129
        elif fault=='wrong_count':
            data['usage'].update(input_tokens=2049,total_tokens=2177)
        elif fault=='output':
            data['usage'].update(output_tokens=1025,total_tokens=4097)
        elif fault=='paid':
            data['tool_usage']['web_search']['num_requests']=1
        return replace(reply,raw=canonical(data))
    monkeypatch.setattr(peer,'send',mutate)
    prepare(lane)
    result = lane.call('Run')
    assert result['stop']['reason']==reason
    assert result['http']==len(peer.sent)==n
    assert result['evaluation']=='UNAVAILABLE' and result['unresolved']==held
    assert result['combined_pending']==p.PENDING+held
    if n>1 and not held:
        assert result['settled']>0
    assert result==lane.call('Export')
    with pytest.raises(Stop):
        lane.call('Run')


def test_cancel_at_intent(lane,monkeypatch):
    prepare(lane)
    add = cli.ledger.Writer.add
    def revoke(self,kind,**fields):
        add(self,kind,**fields)
        if kind=='attempt' and fields['seq']==1:
            self.book.revoke()
    monkeypatch.setattr(cli.ledger.Writer,'add',revoke)
    result = lane.call('Run')
    assert result['disposition']=='HOLD' and result['revoked']
    assert result['unresolved']==20480000 and lane.io.peer.sent==[transport.COUNT]


def test_result_and_history(lane,monkeypatch):
    prepare(lane)
    build = session.Question.build
    def inject(q):
        pair = build(q)
        data = loads(pair.create)
        if len(data['input'])>1:
            data['input'][-1]['output']='{}'
            return replace(pair,create=session.wire(data))
        return pair
    monkeypatch.setattr(session.Question,'build',inject)
    report = lane.call('Run')
    assert report['stop']['reason']=='DYNAMIC_REQUEST' and report['http']==2
    assert lane.call('Export')==report
    dest, = lane.book.root.glob('result-*')
    dest.write_bytes(b'{}')
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        lane.call('Export')
    (lane.book.anchor/'e007').write_bytes(canonical(dict(body={},seal=digest({}))))
    with pytest.raises(Stop,match='AUDIT_CHANGED'):
        lane.call('Reconcile')


def test_entry_and_memory_isolation(lane):
    entry = (prev.previous.SCRIPTS/'Invoke-B4B317.ps1').read_text(encoding='ascii')
    assert all(key in entry for key in (p.PARENT,p.MATRIX,p.PIN,p.TEXT,
           "@('Audit','Verify','Preflight')",'WaitForExit(15000)','REPORT_CHANGED','StandardInput.Close()'))
    assert 'OPENAI_API_KEY' not in entry and 'S4_FULL=HOLD' in entry
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('user','user',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
    prepare(lane)
    with pytest.raises(Stop,match='LANE'):
        session.run(lane.book,lane.io.peer)
    assert not lane.book.used.exists()
    with pytest.raises(Stop,match='LANE'):
        last.engine.run(lane.book)
