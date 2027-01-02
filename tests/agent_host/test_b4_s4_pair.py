"""B3.18. Closed Windows operator path, no network, real grants or historical files."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
import sys

import pytest
import test_b4_s4_pilot as pilot
import test_b4_s4_review as prior16
from test_b4_s3_adoption import operator
from ai_chem_agent import Stop, boundary_check, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

prev,last = prior16.prev,prior16.last
sys.path.insert(0,str(prev.previous.SCRIPTS))
try:
    import s318_cli as cli
    import s318_archive as archive
    import s318_policy as p
    import s318_session as session
    import s318_book as books
finally:
    sys.path.pop(0)

AT = p.old.previous.week.END+5400
BALANCE = 'ENFORCED 202701 2.00 REMAINING 1.979180'


@pytest.fixture(autouse=True)
def closed():
    with boundary_check.no_external_io():
        yield


@pytest.fixture
def lane(operator):
    root = operator.root.parent/p.ROOT
    security.create_private(root)
    old = last.scope()
    source = dict(archive.archive.fixture(),target=old['target'],tracking=old['tracking'],evidence='PROVIDER_USAGE')
    ctx = books.binding(root,source,'owner','head','tree','operator')
    operator.clock.at = AT
    operator.io.balance = BALANCE
    operator.io.peer = session.Witness()
    def reopen():
        book = books.Campaign(root,ctx,lambda:None,operator.clock)
        book.activity = dict(status='NO_NEW_EXPORT')
        return book
    return SimpleNamespace(book=reopen(),reopen=reopen,io=operator.io,clock=operator.clock,
                           call=lambda name:cli.dispatch(reopen(),name))


def prepare(op,through='Issue'):
    for action in ('Refresh','Review','Practice','Adopt','Issue'):
        op.call(action)
        if action==through:
            return


def test_replay_and_acceptance(operator,monkeypatch,capsys):
    op = operator
    cli17 = pilot.cli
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
    for module in (cli,cli17,cli16,last.cli,prev.cli):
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
                         (cli17,p.old.ROOT,(p.PARENT,p.old.PARENT,p.TREE)),
                         (cli16,gate.ROOT,(p.old.PARENT,gate.PARENT,p.old.TREE)),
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
    cli16.execute('Export',p.old.PARENT,p.old.TREE,pin)
    for action in ('Audit','Verify','Preflight'):
        cli17.execute(action,p.PARENT,p.TREE,pin)
    capsys.readouterr()
    before = local/p.old.ROOT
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
    assert len(original)==4
    for path in [*before.iterdir(),local/p.ROOT/'receipt.json',local/p.ROOT/'verified.json']:
        contents = path.read_bytes()
        path.write_bytes(contents+b' ')
        with pytest.raises(Stop):
            call('Preflight')
        path.write_bytes(contents)
    assert original==hashes()
    security.create_private(before/'preparation')
    with pytest.raises(Stop,match='B317_PARTIAL'):
        call('Audit')


@pytest.mark.parametrize('bad',['null','extra','nested','alias','order','wrong','missing','hosted','nonzero'])
@pytest.mark.parametrize('turn',[1,2,3])
@pytest.mark.parametrize('model,case',p.ORDER)
def test_declarations(model,case,turn,bad):
    tools = session.tools(case,turn)
    req = dict(model=model,tools=tools,tool_choice='required' if turn<3 else 'none')
    usage = dict(web_search=dict(num_requests=0),image_gen=dict(input_tokens=0,output_tokens=0,
                 total_tokens=0,input_tokens_details=dict(text_tokens=0,image_tokens=0)))
    body = dict(req,tool_usage=usage,tools=[dict(t,output_schema=None) for t in tools])
    if bad=='null':
        assert session.declaration(req,body,model,case,turn)==(['output_schema'] if tools else [])
        return
    if bad=='missing':
        del body['tools']
    elif bad=='nonzero':
        usage['web_search']['num_requests']=1
    elif bad=='hosted':
        usage['x']=0
    elif bad=='order':
        body['tools']=session.tools(case,turn%3+1)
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
        session.declaration(req,body,model,case,turn)


@pytest.mark.parametrize('fault,n,reason,held',[
    ('missing_count',1,'COUNT_RESPONSE',0),('429',2,'RATE_LIMIT',20480000),
    ('timeout',2,'TIMEOUT',20480000),('disconnect',4,'DISCONNECT',23040000),
    ('usage',6,'USAGE_UNKNOWN',25600000),('ttl',2,'CACHE_TTL',20480000),
    ('repeat',8,'REPLAY',81920000),('tools',4,'TOOL_DECLARATION',23040000),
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
    if fault=='repeat':
        assert result['sessions'][0]['evaluation']=='GRADED_PASS'
        assert result['sessions'][0]['execution']=='COMPLETE'
        assert result['sessions'][1]['evaluation']=='UNAVAILABLE'
        assert result['sessions'][1]['pending']==result['unresolved']==held
        assert result['stop']['session']==2
    else:
        assert result['sessions'][0]['evaluation']=='UNAVAILABLE' and result['unresolved']==held
    assert result['combined_pending']==p.PENDING+held
    if n>1 and not held:
        assert result['settled']>0
    assert result==lane.call('Export')
    with pytest.raises(Stop):
        lane.call('Run')


def test_campaign(lane):
    assert lane.call('Preflight')['account']=='UNKNOWN'
    prepare(lane)
    assert lane.call('Preflight')['pending']==['Run']
    assert lane.io.prompts[-3:]==['astra','issue','claim']
    ready = lane.call('Reconcile')
    assert not ready['consumed'] and ready['reserved']==691200000 and ready['http']==0
    result = lane.call('Run')
    assert result['disposition']=='COMPLETE' and result['consumed']
    assert result['s5']==result['ranking']==result['live_dispatch']=='HOLD'
    assert result['full_four_model']=='NOT_RUN'
    assert result['http']==24 and result['tools']==8 and result['unresolved']==0
    assert result['settled']==192000000 and result['exposure']==339158000
    assert lane.io.peer.sent==[transport.COUNT,transport.PATH]*12 and lane.io.key_reads==1
    assert lane.call('Export')==result==lane.call('Reconcile')
    for (model,case),row in zip(p.ORDER,result['sessions']):
        assert row['model']==model and row['case']==case
        assert row['counts']==list(p.INPUT) and row['reserved']==sum(p.tranches(model,p.INPUT))
        assert row['selected']==['list_calculations','get_job_status' if case=='S2' else 'inspect_results']
        assert row['evaluation']=='GRADED_PASS' and row['citation']=='VERIFIED'
        assert row['evidence_verified']==row['arguments_verified']==len(row['local_us'])==2
        assert len(row['usage'])==len(row['count_us'])==len(row['generation_us'])==3
        assert all(x['reasoning']==32 for x in row['usage'])
    for name in ('Run','Issue','S5','Refresh','P1'):
        with pytest.raises(Stop):
            lane.call(name)
    with pytest.raises(Stop,match='PERMIT'):
        session.permit(SimpleNamespace(),24,None,None)
    assert len(lane.io.peer.sent)==24
    event = lane.book.log/'e099'
    event.write_bytes(event.read_bytes()+b' ')
    with pytest.raises(Stop):
        lane.call('Export')


def test_budget_and_s5(lane):
    report = p.projection(lane.book.prior,AT)
    assert p.policy()['status']=='PROPOSED'
    assert report['values']==dict(sol=262246000,astra=1049432000,stage=691200000,
                                  request=102400000,campaign=1589760000,daily=936960000,month=1100800000)
    assert report['shortfalls']==dict(sol=172246000,astra=689432000,stage=191200000,
                                      daily=436960000,month=600800000)
    assert not report['after_amendment'] and report['remaining_internal']==899200000
    assert report['combined_risk']==838358000 and report['unchanged_daily_empty_day_gap']==191200000
    draft = p.followup(lane.book.prior,AT)
    assert draft['same_day']==dict(sol=359526000,astra=1438552000,stage=486400000,
                                 request=112640000,campaign=2076160000,daily=1423360000,month=1587200000)
    assert draft['s5']=='DRAFT_ONLY' and draft['mode']=='STATIC_DRAFT'
    assert draft['reserved']==0 and draft['authority'] is False
    assert draft['other_day']==486400000 and draft['month_margin']==412800000
    assert draft['same_day_gap']==423360000 and not lane.book.anchor.exists()


@pytest.mark.parametrize('key',['sol','astra','stage','campaign','request','daily','month'])
@pytest.mark.parametrize('delta',[-1,0,1])
def test_budget_edges(key,delta):
    for proposed in (True,False):
        caps = p.limits(proposed)
        values = dict(caps)
        values[key]+=delta
        assert p.gaps(values,caps)==({key:1} if delta>0 else {})


@pytest.mark.parametrize('bad',['?','ERROR','CONFLICT','0.50 REMAINING 0.47918','0.50 NOT_DISPLAYED',
                                '2.00 REMAINING 0.691199999','2.00 REMAINING 1.979180001',
                                '2.00 REMAINING 1.979179999','2.01 NOT_DISPLAYED','2.00 ZERO_USAGE 0',
                                '2.00 REMAINING NaN','2.00 REMAINING 1.9791800001'])
def test_key(lane,bad):
    lane.io.balance = bad if ' ' not in bad else 'ENFORCED 202701 '+bad
    with pytest.raises(Stop):
        lane.call('Refresh')
    assert not lane.book.anchor.exists()


def test_hidden_and_activity(lane):
    lane.io.balance = 'ENFORCED 202701 2.00 NOT_DISPLAYED'
    obs = p.observation(AT,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',lane.io.balance)
    assert p.budget(lane.book.prior,obs,AT)['net'] is None
    assert 'not_displayed' in p.required(obs)
    for k in p.FACTS:
        with pytest.raises(Stop):
            p.budget(lane.book.prior,dict(obs,facts=dict(obs['facts'],**{k:'?'})),AT)
    prepare(lane,'Adopt')
    lane.book.activity['status']='CHANGED'
    with pytest.raises(Stop,match='ACTIVITY_CHANGED'):
        cli.dispatch(lane.book,'Issue')


@pytest.mark.parametrize('slot',range(24))
def test_fail_each_http(lane,monkeypatch,slot):
    peer = lane.io.peer
    initial = peer.send
    def fault(*args):
        reply = initial(*args)
        if len(peer.sent)==slot+1:
            return replace(reply,raw=b'{}')
        return reply
    monkeypatch.setattr(peer,'send',fault)
    prepare(lane)
    result = lane.call('Run')
    assert result['disposition']=='HOLD' and result['http']==len(peer.sent)==slot+1
    assert result['unresolved']==session.tranche(slot) and result['released_prior']==0
    assert result['exposure']==p.PRIOR+result['settled']+session.tranche(slot)
    for i,row in enumerate(result['sessions']):
        assert row['execution']==('COMPLETE' if i<slot//6 else 'PARTIAL' if i==slot//6 else 'NOT_SENT')
    assert result==lane.call('Reconcile')
    with pytest.raises(Stop,match='ALREADY_USED'):
        lane.call('Run')


@pytest.mark.parametrize('turn',[0,1,2])
def test_dynamic_limit(lane,monkeypatch,turn):
    peer = lane.io.peer
    initial = peer.send
    def excess(*args):
        reply = initial(*args)
        if len(peer.sent)==19+2*turn:
            return replace(reply,raw=canonical(dict(object='response.input_tokens',input_tokens=p.INPUT[turn]+1)))
        return reply
    monkeypatch.setattr(peer,'send',excess)
    prepare(lane)
    result = lane.call('Run')
    assert result['stop']['reason']=='INPUT_LIMIT' and result['http']==19+2*turn
    assert not result['unresolved']


@pytest.mark.parametrize('name',[*p.AMEND,'budget','issue','claim','final'])
def test_refusal(lane,name):
    lane.io.decline=name
    if name=='final':
        prepare(lane)
        result = lane.call('Run')
        assert result['consumed'] and result['stop']['reason']=='DECLINED'
        assert lane.call('Export')==result
    else:
        with pytest.raises(Stop,match='DECLINED'):
            prepare(lane)
        assert not lane.book.anchor.exists()
    assert not lane.io.key_reads and not lane.io.peer.sent


@pytest.mark.parametrize('race',['old','new'])
def test_atomic_claim(lane,operator,monkeypatch,race):
    prepare(lane,'Adopt')
    other = lane.call
    if race=='old':
        other_lane = pilot.lane.__wrapped__(operator)
        other_lane.io.balance=pilot.BALANCE
        pilot.prepare(other_lane,'Adopt')
        other = other_lane.call
        assert other_lane.book.anchor==lane.book.anchor
    assert not lane.book.anchor.exists()
    barrier = Barrier(2)
    create = security.create_private
    def simultaneous(path):
        if path==lane.book.anchor:
            barrier.wait(timeout=10)
        return create(path)
    monkeypatch.setattr(security,'create_private',simultaneous)
    def issue(run):
        try:
            run('Issue')
            return True
        except (FileExistsError,Stop):
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(issue,[lane.call,other]))==1
    assert lane.book.anchor.exists()
    for run in (lane.call,other):
        with pytest.raises(Stop,match='ALREADY_CLAIMED'):
            run('Issue')


@pytest.mark.parametrize('failure',['partial','expired','rollback','short_run','reinstall','revoke',
                                     'revoked_before','midnight','month','slow','tamper','cancel'])
def test_fences(lane,monkeypatch,failure):
    book = lane.book
    if failure=='month':
        lane.clock.at = p.base.key.month_window('202701')[1]-10
        with pytest.raises(Stop,match='MONTH_WINDOW'):
            lane.call('Refresh')
        return
    if failure=='midnight':
        lane.clock.at = (p.gate.day(AT)+1)*86400-9*3600-p.MIN_ISSUE+1
    prepare(lane,'Adopt')
    if failure=='slow':
        original = lane.io.hidden
        def slow(text):
            answer = original(text)
            if 'CLAIM ' in text:
                lane.clock.at+=p.TTL-p.MIN_ISSUE+1
            return answer
        monkeypatch.setattr(session.base.smoke_secret,'hidden',slow)
    if failure in ('midnight','slow'):
        with pytest.raises(Stop,match='TIME_SHORT'):
            lane.call('Issue')
        assert not book.anchor.exists()
        return
    if failure=='partial':
        security.create_private(book.anchor)
        assert 'B317_OR_PARTIAL_CLAIM' in lane.call('Preflight')['blockers']
    elif failure=='revoked_before':
        cli.revoke(book.root)
    else:
        lane.call('Issue')
        if failure=='expired':
            lane.clock.at+=p.TTL+1
        elif failure=='rollback':
            lane.clock.at-=1
        elif failure=='short_run':
            lane.clock.at+=p.TTL-p.MIN_RUN+1
        elif failure=='reinstall':
            book.root.rename(book.root.parent/'moved')
            security.create_private(book.root)
            with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
                lane.reopen()
            assert book.anchor.exists()
            return
        elif failure=='revoke':
            cli.revoke(book.root)
            assert lane.call('Reconcile')['revoked']
        elif failure=='tamper':
            path=book.anchor/'claim'
            path.write_bytes(path.read_bytes()+b' ')
        elif failure=='cancel':
            lane.io.after=lambda:cli.ledger.revoke(book.anchor,book.identity,lane.clock)
            report = lane.call('Run')
            assert report['disposition']=='HOLD' and report['revoked']
            assert len(lane.io.peer.sent)==1 and report==lane.call('Export')
            return
    for action in ('Issue','Run'):
        with pytest.raises((Stop,FileNotFoundError)):
            lane.call(action)
    assert not lane.io.peer.sent


def test_windows(lane):
    path = prev.previous.SCRIPTS/'Invoke-B4B318.ps1'
    entry = path.read_text(encoding='ascii')
    assert all(k in entry for k in (p.PARENT,p.MATRIX,p.PIN,p.TEXT,'WaitForExit(15000)',
                                     "@('Audit','Verify','Preflight')",'REPORT_CHANGED',
                                     'StandardInput.Close()','S5=HOLD','AI-Chem-B4-B3-18-src'))
    assert 'OPENAI_API_KEY' not in entry
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('user','user',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
    with pytest.raises(Stop,match='LANE'):
        session.run(lane.book,lane.io.peer)
    with pytest.raises(Stop,match='LANE'):
        pilot.session.run(lane.book)
    assert not lane.book.used.exists()


def test_error_with_overrun(lane,monkeypatch):
    peer = lane.io.peer
    initial = peer.send
    def exceed(*args):
        reply = initial(*args)
        if len(peer.sent)==2:
            data = loads(reply.raw)
            data['usage'].update(output_tokens=3000,total_tokens=5048)
            return replace(reply,raw=canonical(data))
        return reply
    monkeypatch.setattr(peer,'send',exceed)
    prepare(lane)
    result = lane.call('Run')
    assert result['disposition']=='HOLD' and result['http']==2
    assert result['unresolved']==34096000 and not result['settled']
    assert result['sessions'][0]['overrun']==13616000
    assert result['combined_pending']==p.PENDING+34096000


def test_grade_failure(lane,monkeypatch):
    from ai_chem_agent import smoke_wire
    def fail(*args):
        raise Stop('INTENT')
    monkeypatch.setattr(smoke_wire,'grade',fail)
    prepare(lane)
    report = lane.call('Run')
    assert report['disposition']=='HOLD' and report['sessions'][0]['evaluation']=='GRADED_FAIL'
    assert report['settled']==19200000 and not report['unresolved']
    assert all(r['execution']=='NOT_SENT' for r in report['sessions'][1:])
    assert report==lane.call('Export')
