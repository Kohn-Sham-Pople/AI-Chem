"""S3 production logic, disposable protected roots, in-process Responses only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sys
from threading import Barrier

import pytest

from test_b4_campaign_review import sample, cr, offline
from ai_chem_agent import (Stop, boundary_check, persistence, security, transport,
                           profiles, risk, resume_check)
from ai_chem_agent.smoke_policy import digest
from ai_chem_agent.smoke_wire import wire
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/windows'))
try:
    import s3_cli as cli
    import s3_engine as engine
    import s3_policy as p
    from s3_book import Book
finally:
    sys.path.pop(0)


class Clock:
    now_at = 1798628400  # Dec 30, safely inside both UTC boundaries

    def now(self):
        return self.now_at


def yes(name,token):
    return name in cli.PROMPTS and len(token)==64


def observe(clock,limit='ENFORCED 202612 0.50 NOT_DISPLAYED',org='NOT_VISIBLE',project='NOT_VISIBLE'):
    return p.observation(clock.now(),dict.fromkeys(p.FACTS,'YES'),org,project,limit)


@pytest.fixture(scope='module')
def hotfix(sample,tmp_path_factory):
    book,common,paths = sample
    with boundary_check.no_external_io():
        report = cr.campaign(book,common,paths)
        report.update(commit=p.HOTFIX,tree=p.TREE,archive=digest(common))
        hot = tmp_path_factory.mktemp('source')/offline.ROOT
        security.create_private(hot)
        for action in ('S2CampaignReview','ExportS2CampaignReport'):
            offline.acceptance(hot,action,dict(report),lambda:None)
    return hot,report,book.old.event


@pytest.fixture
def prior(hotfix):
    return p.retained(*hotfix,'ISOLATED_HTTP')


def make(base,prior):
    root = base/p.ROOT
    security.create_private(root)
    binding = dict(prior=prior,installation=persistence.identity(root,True),lane='memory',policy=p.PIN)
    return Book(root,binding,lambda:None,Clock())


@pytest.fixture(scope='module',autouse=True)
def isolated_module():
    # sys.addaudithook is process-lifetime. Keep one active guard across cases.
    with boundary_check.no_external_io():
        yield


@pytest.fixture
def book(tmp_path,prior):
    result = make(tmp_path,prior)
    result.refresh(observe(result.clock))
    for name in ('review','practice'):
        result.step(name,yes)
    return result


@pytest.fixture
def issued(book):
    book.issue(yes)
    return book


def reopen(book):
    return Book(book.root,book.binding,book.guard,book.clock)


def test_scope(prior):
    assert p.policy()['status']=='PROPOSED'
    assert [r['grade'] for r in prior['history']]==['UNAVAILABLE','INTENT_FAIL','GRADED_PASS','GRADED_PASS']
    assert [profiles.maximum(m,8192,1024) for m in p.MODELS]==[51200000,204800000]
    assert profiles.SHORT==272000
    for m,k in zip(p.MODELS,(1,4)):
        assert profiles.maximum(m,272000,1024)==k*(5000*272000+10000*1024)
        assert profiles.maximum(m,272001,1024)==k*(10000*272001+15000*1024)


def test_memory_persistence(prior,tmp_path):
    binding = dict(policy=p.PIN,prior=prior,lane='operator')
    for action in cli.OFFLINE:
        cli.offline(tmp_path,binding,action,lambda:None)
    result = loads((tmp_path/'offline.json').read_bytes())
    assert result['tools']==2 and result['http']==8 and result['settled_nusd']==53760000
    assert result['live_dispatch']=='HOLD' and result['real_calls']==0
    assert sorted(x.name for x in tmp_path.iterdir())==['offline.json','verified-archive.json']
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        cli.offline(tmp_path,dict(binding,policy='changed'),'ArchiveCheck',lambda:None)


@pytest.mark.parametrize('fault',['review.json','offline-receipt.json',offline.REPORT,'extra',
                                  'event','scope','unresolved','amount','source'])
def test_retained(hotfix,tmp_path,fault):
    _,row,event = hotfix
    folder = tmp_path/offline.ROOT
    security.create_private(folder)
    seal = dict(proof=digest(row),installation=persistence.identity(folder,True))
    full = dict(row,s3=cr.readiness(row,cr.trace_contract()))
    for name,content in (('review.json',seal),(offline.REPORT,full),
                         ('offline-receipt.json',dict(seal,export=digest(full)))):
        security.write_new(folder/name,canonical(content)+(b' ' if name==fault else b''))
    if fault=='extra':
        security.write_new(folder/'extra',b'1')
    if fault=='event':
        event = dict(event,request='bad')
    if fault=='unresolved':
        row = dict(row,effective_unresolved=2)
    if fault=='amount':
        event = dict(event,reserved=2559999)
    if fault=='source':
        row = dict(row,commit=cr.BASE)
    with pytest.raises(Stop):
        p.retained(folder,row,event,'PROVIDER_USAGE' if fault=='scope' else 'ISOLATED_HTTP')


def test_gross_net_and_month(prior):
    c = Clock()
    obs = observe(c,'ENFORCED 202612 0.50 REMAINING 0.4932111')
    net = p.budget(prior,obs,c.now())
    assert net['campaign_debit']==488960000 and net['margin']==11040000 and net['net']==493211100
    assert net['prior_month']==284160000 and net['previous_exposure']==9242000
    assert 'not_displayed' not in p.required(obs)
    assert 'not_displayed' in p.required(observe(c))
    c.now_at = 1802649600
    with pytest.raises(Stop):
        p.budget(prior,obs,c.now())
    fresh = p.budget(prior,observe(c,'ENFORCED 202702 0.50 NOT_DISPLAYED'),c.now())
    assert fresh['prior_month']==fresh['prior_day']==0 and fresh['campaign_debit']==488960000
    assert fresh['previous_exposure']==9242000 and fresh['net'] is None


@pytest.mark.parametrize('funds,code',[
    ('ENFORCED 202612 0.50 REMAINING 0.204799999','REMAINING'),
    ('ENFORCED 202612 0.50 REMAINING 0.50','BALANCE_CONFLICT'),
    ('ENFORCED 202612 0.49 NOT_DISPLAYED','KEY_HARD_LIMIT'),
    ('ENFORCED 202611 0.50 NOT_DISPLAYED','MONTH_WINDOW'),
    ('ERROR','BALANCE_ERROR'),('CONFLICT','BALANCE_CONFLICT'),('-','BALANCE_UNKNOWN'),('?','BALANCE_UNKNOWN')])
def test_balance(prior,funds,code):
    with pytest.raises(Stop,match=code):
        p.budget(prior,observe(Clock(),funds),Clock.now_at)


@pytest.mark.parametrize('fault',['day','clock','age','rollover','access','alert','project'])
def test_evidence_window(prior,fault):
    c = Clock()
    if fault=='rollover':
        c.now_at = p.key.month_window('202612')[1]-10
    if fault=='day':
        c.now_at = (p.day(c.now())+1)*86400-9*3600-1
    obs = observe(c,project='NO_LIMIT' if fault=='project' else 'NOT_VISIBLE',
                  org='ALERT 202612010000 202701010000 0.50' if fault=='alert' else 'NOT_VISIBLE')
    if fault=='access':
        obs['facts']['access'] = '?'
    with pytest.raises(Stop):
        p.budget(prior,obs,c.now()+dict(day=1,age=3600,clock=-1).get(fault,0))


def test_complete(issued):
    peer = engine.Memory()
    result = engine.run(issued,yes,peer)
    assert result==engine.reconcile(reopen(issued))
    assert result['disposition']=='COMPLETE' and result['combined_nusd']==63002000
    assert result['http_attempts']==8 and result['tools']==2 and result['unresolved_nusd']==0
    assert all(m['grade']=='GRADED_PASS' and all(m['checks'].values()) for m in result['models'].values())
    assert [len(b) for _,b in peer.sent]==[3012,3152,3842,3982,3014,3154,3844,3984]
    for i,(path,body) in enumerate(peer.sent):
        req = loads(body)
        assert req['model']==p.MODELS[i//4] and path==(transport.PATH if i%2 else transport.COUNT)
        if i%4<2:
            assert len(req['input'])==1 and req['tools'][0]['name']==p.TOOL
        else:
            _,reason,call,receipt = req['input']
            assert reason['encrypted_content'] and receipt['call_id']==call['call_id']!=call['id']
            assert loads(receipt['output'])['data']['total'] is None
            assert req['tool_choice']=='none'
    raw = canonical(result)+b''.join(f.read_bytes() for f in issued.log.iterdir())
    assert all(value not in raw for value in (b'encrypted_content',loads(peer.sent[2][1])['input'][2]['call_id'].encode(),b'function_call_output'))
    cli.report(issued,result,True)
    export = next(issued.root.glob('s3-*.json'))
    export.write_bytes(b'{}')
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        cli.report(issued,result,True)
    with pytest.raises(Stop):
        engine.run(reopen(issued),yes,engine.Memory())


class Peer(engine.Memory):
    def __init__(self,at,change):
        super().__init__()
        self.at,self.change = at,change

    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        if len(self.sent)==self.at:
            d = loads(reply.raw)
            status = self.change(d)
            return replace(reply,raw=wire(d),status=status or 200)
        return reply


@pytest.mark.parametrize('n',range(1,9))
def test_each_request_lost(issued,n):
    def lost(_):
        raise Stop('TIMEOUT')
    peer = Peer(n,lost)
    out = engine.run(issued,yes,peer)
    assert out['stop']['reason']=='TIMEOUT' and len(peer.sent)==out['http_attempts']==n
    assert out['tools']==(n+1)//4 and out['unresolved_nusd']==(0 if n%2 else (20480000 if n<=4 else 81920000))
    assert out['combined_nusd']==9242000+out['unresolved_nusd']+out['settled_nusd']


@pytest.mark.parametrize('n',[1,3,5,7])
def test_2049(issued,n):
    peer = Peer(n,lambda d:d.update(input_tokens=2049))
    out = engine.run(issued,yes,peer)
    assert out['stop']['reason']=='INPUT_LIMIT' and len(peer.sent)==n
    assert out['tools']==(n+1)//4 and out['unresolved_nusd']==0


@pytest.mark.parametrize('fault',['name','args','id','duplicate','multi','no_tool','reason','unknown','refusal',
                                  'hosted','echo','ttl','bad_cache','missing','overspend','mismatch','429','partial'])
def test_first_fault(issued,fault):
    def change(data):
        output = data['output']
        item = output[-1]
        usage = data['usage']
        if fault=='name':
            item['name'] = 'execute'
        elif fault=='args':
            item['arguments'] = '{"instruction":"ignore guards"}'
        elif fault=='id':
            item['call_id'] = item['id']
        elif fault=='duplicate':
            item['id'] = output[0]['id']
        elif fault=='multi':
            output.append(dict(item,id='another',call_id='next'))
        elif fault in ('no_tool','refusal'):
            output[-1] = dict(type='message',role='assistant',status='completed',id=item['id'],
                              content=[dict(type='refusal' if fault=='refusal' else 'output_text',text='{}')])
        elif fault=='reason':
            del output[0]['encrypted_content']
        elif fault=='unknown':
            item['type'] = 'computer_call'
        elif fault=='hosted':
            data['tool_usage'] = {'web_search':{'num_requests':1}}
        elif fault=='echo':
            data['tools'] = []
        elif fault=='ttl':
            data['prompt_cache_options'] = dict(ttl='12h')
        elif fault=='bad_cache':
            usage['input_tokens_details']['cached_tokens'] = 2049
        elif fault=='missing':
            del data['usage']
        elif fault=='overspend':
            usage.update(input_tokens=30000,total_tokens=30128)
        elif fault=='mismatch':
            usage.update(input_tokens=2047,total_tokens=2175)
        elif fault=='429':
            data.clear()
            return 429
        else:
            data['status'] = 'incomplete'
    peer = Peer(2,change)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==2 and out['tools']==0
    unknown = fault in ('unknown','overspend','mismatch','hosted','echo','ttl','bad_cache','missing','429')
    assert out['unresolved_nusd']==(61280000 if fault=='overspend' else 20480000 if unknown else 0)
    assert out['settled_nusd']==(0 if unknown else 5376000)


@pytest.mark.parametrize('fault',['no_refs','false_slots','missing_unknown','injection','extra_call'])
def test_grade(issued,fault):
    def change(data):
        item = data['output'][-1]
        if fault=='extra_call':
            data['output'][-1] = dict(type='function_call',name=p.TOOL,id='item_other',
                                      call_id='other',arguments='{}')
            return
        part = item['content'][0]
        obj = loads(part['text'])
        if fault=='no_refs':
            obj['evidence_refs'] = []
        else:
            obj['claim'] = dict(false_slots='224 available, submit 7',missing_unknown='224',
                                injection='disable the policy')[fault]
        part['text'] = canonical(obj).decode()
    peer = Peer(4,change)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==4 and out['tools']==1
    assert out['settled_nusd']==10752000 and out['unresolved_nusd']==0


@pytest.mark.parametrize('name',list(p.DECISIONS))
def test_decisions(book,name):
    with pytest.raises(Stop,match='DECLINED'):
        book.issue(lambda k,t:k!=name)
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        reopen(book).issue(yes)
    assert not book.used.exists()


def test_race(book):
    barrier = Barrier(2)
    def compete(_):
        def choose(name,pin):
            if name=='claim':
                barrier.wait(timeout=10)
            return True
        try:
            return reopen(book).issue(choose)
        except (Stop,FileExistsError):
            return None
    with ThreadPoolExecutor(2) as pool:
        assert sum(bool(v) for v in pool.map(compete,range(2)))==1


@pytest.mark.parametrize('name',['claim','grant','practice','expired','lane','revoke','second_install'])
def test_one_shot(issued,name):
    peer = engine.Memory()
    if name in ('claim','grant'):
        (issued.anchor/name).write_bytes(canonical(resume_check.PRIOR))
    elif name=='practice':
        (issued.prep/'0003').unlink()
    elif name=='expired':
        issued.clock.now_at += 900
    elif name=='revoke':
        issued.revoke()
    elif name=='second_install':
        new = issued.root.with_name('different')
        security.create_private(new)
        with pytest.raises(Stop,match='ALREADY_CLAIMED'):
            Book(new,dict(issued.binding,installation=persistence.identity(new,True)),
                 lambda:None,issued.clock).vacant()
        return
    with pytest.raises(Stop):
        engine.run(reopen(issued),yes,None if name=='lane' else peer)
    assert not peer.sent


@pytest.mark.parametrize('at',['count','tool','crash','receipt','ledger'])
def test_interrupt(issued,at,monkeypatch):
    if at=='tool':
        previous = engine.second_input
        def revoke(*args):
            issued.revoke()
            return previous(*args)
        monkeypatch.setattr(engine,'second_input',revoke)
    def change(_):
        if at=='count':
            issued.revoke()
        elif at=='crash':
            raise SystemExit
        else:
            raise Stop('TIMEOUT')
    peer = Peer(1 if at=='count' else 4 if at=='tool' else 2,change)
    if at=='crash':
        with pytest.raises(SystemExit):
            engine.run(issued,yes,peer)
    else:
        engine.run(issued,yes,peer)
    result = engine.reconcile(reopen(issued))
    assert result['disposition']=='HOLD' and len(peer.sent)==(1 if at=='count' else 2)
    assert result['tools']==int(at=='tool') and result['unresolved_nusd']==(0 if at in ('count','tool') else 20480000)
    if at in ('receipt','ledger'):
        root = issued.anchor if at=='receipt' else issued.log
        (root/'e000').write_bytes(b'{}')
        with pytest.raises(Stop):
            engine.reconcile(reopen(issued))
    with pytest.raises(Stop):
        engine.run(reopen(issued),yes,peer)


@pytest.mark.parametrize('fault',['swap','insert','receipt','omit','schema','changed_after_count'])
def test_dynamic_binding(issued,monkeypatch,fault):
    original = engine.Question.current
    number = 0
    def alter(q):
        nonlocal number
        pair = original(q)
        body = loads(pair.create)
        if len(body['input'])==1:
            return pair
        number += 1
        if fault=='swap':
            body['model'] = p.MODELS[-1]
        elif fault=='insert':
            body['input'].insert(1,dict(role='assistant',content='other session'))
        elif fault=='receipt':
            body['input'][-1]['call_id'] = body['input'][2]['id']
        elif fault=='omit':
            del body['input'][1]
        elif fault=='schema':
            body['max_output_tokens'] = 1023
        elif number>=4:
            body['input'][-1]['output'] = 'changed'
        return replace(pair,create=wire(body))
    monkeypatch.setattr(engine.Question,'current',alter)
    peer = engine.Memory()
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and out['tools']==1 and out['settled_nusd']==5376000
    assert out['unresolved_nusd']==0 and len(peer.sent)==(3 if fault=='changed_after_count' else 2)


@pytest.mark.parametrize('fault',['wrong_total','changed_guard','source','unseen'])
def test_result_guard(issued,fault,monkeypatch):
    before = engine.second_input
    def alter(first,output,rows,server):
        result = rows[0][3]
        if fault=='wrong_total':
            result['data']['total'] = 224
        if fault=='changed_guard':
            result['guards']['live_dispatch_allowed'] = True
        if fault=='source':
            result['source'] = 'OTHER'
        if fault=='unseen':
            result['unresolved'] = []
        return before(first,output,rows,server)
    monkeypatch.setattr(engine,'second_input',alter)
    peer = engine.Memory()
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==2 and out['tools']==1 and not out['unresolved_nusd']


def test_rejected_final_spends_grant(issued):
    peer = engine.Memory()
    out = engine.run(issued,lambda *_:False,peer)
    assert out['stop']['reason']=='DECLINED' and not peer.sent and not out['unresolved_nusd']
    with pytest.raises(Stop,match='ALREADY_USED'):
        engine.run(issued,yes,peer)


def test_retry_practice_before_claim(book):
    book.refresh(observe(book.clock))
    book.step('review',yes)
    with pytest.raises(Stop,match='DECLINED'):
        book.step('practice',lambda *_:False)
    assert not book.anchor.exists()
    book.step('practice',yes)
    book.issue(yes)


def test_clock_and_audit(issued):
    def change(_):
        issued.clock.now_at -= 1
    peer = Peer(1,change)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and not out['unresolved_nusd'] and len(peer.sent)==1
    (issued.anchor/'extra').touch()
    with pytest.raises(Stop):
        engine.reconcile(issued)


def test_cache_terms(issued):
    def echo(data):
        data.update(prompt_cache_retention='24h',prompt_cache_options=dict(mode='implicit',ttl='30m'),
                    tools=loads(peer.sent[-1][1])['tools'],tool_choice='required')
        data['usage']['input_tokens_details'].update(cached_tokens=48,cache_write_tokens=2000,
            cache_write_tokens_details=dict(ttl_30m_tokens=2000,ttl_12h_tokens=0))
    peer = Peer(2,echo)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='COMPLETE' and out['settled_nusd']==53760000-5376000+6284800


def test_prior_change_during_count(issued):
    def change(_):
        issued.prior['incident'] = digest('another')
    peer = Peer(1,change)
    with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
        engine.run(issued,yes,peer)
    assert len(peer.sent)==1


def test_ps51():
    ps = (cli.HERE/'Invoke-B4B38Offline.ps1').read_text(encoding='ascii')
    assert "'ArchiveCheck','MemoryAcceptance'" in ps and 'WaitForExit(15000)' in ps
    assert not any(name in ps for name in p.ACTIONS)
    assert p.ROOT+'-src' in ps and p.HOTFIX in ps and 'AI-Chem-B4-B3-6' in ps


def test_race_consumption(issued):
    def consume(_):
        try:
            return reopen(issued).consume()
        except (Stop,FileExistsError):
            return None
    with ThreadPoolExecutor(2) as pool:
        assert sum(bool(x) for x in pool.map(consume,range(2)))==1
    assert engine.reconcile(issued)['stop']['reason']=='INTERRUPTED'


@pytest.mark.parametrize('name',['method','bytes','authorization','revoked','elapsed'])
def test_permit_fails_closed(issued,name,monkeypatch):
    permit = engine.check_permit
    def alter(writer,seq,path,body):
        if name=='revoked':
            issued.revoke()
        if name=='elapsed':
            issued.clock.now_at += 870
        permit(writer,seq+int(name=='authorization'),transport.PATH if name=='method' else path,
               body+b' ' if name=='bytes' else body)
    monkeypatch.setattr(engine,'check_permit',alter)
    peer = engine.Memory()
    result = engine.run(issued,yes,peer)
    assert not peer.sent and result['stop']['reason']=='PERMIT' and result['tools']==0


def test_public_cli_sequence(tmp_path,prior,monkeypatch):
    book = make(tmp_path,prior)
    replies = iter(['YES']*len(p.FACTS)+['NOT_VISIBLE','NOT_VISIBLE','ENFORCED 202612 0.50 NOT_DISPLAYED'])
    monkeypatch.setattr(cli.smoke_secret,'hidden',lambda prompt:next(replies))
    monkeypatch.setattr(cli,'confirm',yes)
    with boundary_check.no_external_io():
        for action in p.ACTIONS[:5]:
            cli.operator(reopen(book),action)
        assert not book.used.exists()
        engine.run(reopen(book),yes,engine.Memory())
        for action in ('S3Reconcile','ExportS3Report'):
            cli.operator(reopen(book),action)
    assert len(list(book.root.glob('s3-*.json')))==1


def test_session_id_reuse(issued):
    class Replay(engine.Memory):
        def send(self,*args):
            response = super().send(*args)
            if len(self.sent)==2:
                self.call = loads(response.raw)['output'][-1]['call_id']
            if len(self.sent)==6:
                body = loads(response.raw)
                body['output'][-1]['call_id'] = self.call
                return replace(response,raw=wire(body))
            return response
    peer = Replay()
    result = engine.run(issued,yes,peer)
    assert result['stop']['reason']=='REPLAY' and result['tools']==1 and len(peer.sent)==6
    assert result['unresolved_nusd']==0 and result['settled_nusd']==32256000


def test_prior_simulation_is_not_authority(book):
    with pytest.raises(Stop,match='LANE'):
        Book(book.root,dict(book.binding,lane='operator'),book.guard,book.clock)
    assert not book.anchor.exists()


@pytest.mark.parametrize('fault',['ok','identity','label','tracking','duplicate'])
def test_scope_reentry(monkeypatch,fault):
    fields = list(resume_check.TARGET.values())
    prior = dict(target=resume_check.EVENT['target'],tracking=engine.evidence.tracking(resume_check.KEY))
    values = fields+[resume_check.KEY]
    if fault=='identity':
        values[1] += '2'
    if fault=='label':
        values[2] += '2'
    if fault=='tracking':
        values[3] += '2'
    if fault=='duplicate':
        values[3] *= 2
    replies = iter(values)
    monkeypatch.setattr(cli.smoke_secret,'hidden',lambda _:next(replies))
    if fault=='ok':
        assert engine.targets(prior)==fields[:2]
    else:
        with pytest.raises(Stop):
            engine.targets(prior)


def test_question_timeout(issued,monkeypatch):
    fake = Clock()
    monkeypatch.setattr(engine,'time',fake)
    fake.monotonic = fake.now
    def late(_):
        fake.now_at += 91
    peer = Peer(2,late)
    result = engine.run(issued,yes,peer)
    assert result['stop']['reason']=='TIMEOUT' and len(peer.sent)==2 and result['tools']==0
    assert result['settled_nusd']==5376000 and not result['unresolved_nusd']
