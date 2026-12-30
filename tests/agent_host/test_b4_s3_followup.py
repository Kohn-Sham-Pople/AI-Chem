"""Disposable Sol journal and Astra follow-up. No operator, secret, or socket."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sys
from threading import Barrier

import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import (boundary_check, evidence, persistence, profiles, resume_check,
                           risk, security, Stop, transport)
from ai_chem_agent.smoke_policy import digest
from ai_chem_agent.smoke_wire import wire

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/windows'))
try:
    import s3_book
    import s3_cli as original
    import s3_engine as old
    import s3_policy as b38
    import s39_acceptance as lab
    import s39_cli as cli
    import s39_exports as exports
    import s39_engine as engine
    import s39_incident as incident
    import s39_policy as p
finally:
    sys.path.pop(0)


@pytest.fixture(scope='module',autouse=True)
def isolation():
    with boundary_check.no_external_io():
        yield


class Clock:
    at = 1800000000

    def now(self):
        return self.at


def yes(name,token):
    return name in cli.NOTICE and len(token)==64


def observed(at,month='202701',value='NOT_DISPLAYED'):
    return p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                         'ENFORCED '+month+' 0.50 '+value)


def s2():
    rows = [dict(model=m,sent=1798450000+i,paid=paid,debit=risk.ESTIMATE[i],
                 held=0 if i else 2560000,grade=grade)
            for i,(m,paid,grade) in enumerate(zip(profiles.MODELS,(0,604000,1126000,4952000),
                                      ('UNAVAILABLE','INTENT_FAIL','GRADED_PASS','GRADED_PASS')))]
    return dict(evidence='ISOLATED_HTTP',history=rows,target=resume_check.EVENT['target'],
                tracking=evidence.tracking(resume_check.KEY))


def prepare(book,obs):
    book.refresh(obs)
    for step in ('review','practice'):
        book.step(step,yes)


def legacy(base):
    root = base/b38.ROOT
    security.create_private(root)
    clock = Clock()
    clock.at = p.SENT
    binding = dict(lane='memory',prior=s2(),policy=b38.PIN,installation=persistence.identity(root,True))
    for stage in original.OFFLINE:
        original.offline(root,binding,stage,lambda:None)
    book = s3_book.Book(root,binding,lambda:None,clock)
    prepare(book,observed(clock.at,'202612'))
    book.issue(yes)

    class Replay(old.Memory):
        def send(self,path,body,cancelled):
            reply = super().send(path,body,cancelled)
            data = loads(reply.raw)
            if path==transport.COUNT:
                self.peer.tokens = data['input_tokens'] = 561
            else:
                clock.at += 2
                data.update(tools=[])
            return replace(reply,raw=wire(data))

    result = old.run(book,yes,Replay())
    with pytest.raises(Stop,match='^HOLD$'):
        original.report(book,result,True)
    return book


@pytest.fixture(scope='module')
def prior(tmp_path_factory):
    book = legacy(tmp_path_factory.mktemp('legacy'))
    seal = incident.audit(book)
    assert seal['total_hold']==23040000 and seal['total_exposure']==29722000 and seal['detail']=='UNKNOWN'
    assert seal['archive']==incident.snapshot(book)
    return dict(book.prior,s3=seal)


@pytest.fixture
def ready(tmp_path,prior):
    root = tmp_path/p.ROOT
    security.create_private(root)
    binding = dict(lane='memory',prior=prior,policy=p.PIN,installation=persistence.identity(root,True))
    book = engine.Followup(root,binding,lambda:None,Clock())
    prepare(book,observed(book.clock.now()))
    return book


@pytest.fixture
def issued(ready):
    ready.issue(yes)
    return ready


def reopen(book):
    return engine.Followup(book.root,book.binding,book.guard,book.clock)


def test_acceptance_independent_restart(tmp_path,prior):
    binding = dict(lane='memory',policy=p.PIN,prior=prior)
    for action in lab.STEPS:
        lab.accept(tmp_path,binding,lambda:None,action)
    initial = {p.name:p.read_bytes() for p in tmp_path.iterdir()}
    for action in lab.STEPS:
        lab.accept(tmp_path,binding,lambda:None,action)
    assert initial=={p.name:p.read_bytes() for p in tmp_path.iterdir()} and len(initial)==4
    assert loads(initial['offline.json'])['live_dispatch']=='HOLD'
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        lab.accept(tmp_path,dict(binding,extra=True),lambda:None,lab.STEPS[0])


def test_astra_only(issued):
    peer = lab.Replica()
    result = engine.run(issued,yes,peer)
    assert result==engine.reconcile(reopen(issued))
    assert result['disposition']=='COMPLETE' and result['http_attempts']==4
    assert result['settled_nusd']==43008000 and result['combined_nusd']==72730000
    assert result['unresolved_nusd']==0 and result['tools']==1
    assert result['models'][p.ASTRA]['grade']=='GRADED_PASS' and p.SOL not in result['models']
    c1,g1,c2,g2 = [loads(payload) for _,payload in peer.sent]
    assert all(v['model']==p.ASTRA for v in (c1,g1,c2,g2))
    assert c1['input']==g1['input'] and c2['input']==g2['input']
    reasoning,call,answer = c2['input'][-3:]
    assert reasoning['encrypted_content'] and call['call_id']==answer['call_id']!=call['id']
    assert g2['tools']==[] and g2['tool_choice']=='none'
    assert loads(answer['output'])['data']['observed_gap']==224
    with pytest.raises(Stop,match='ALREADY_USED'):
        engine.run(reopen(issued),yes,peer)
    assert len(peer.sent)==4


@pytest.mark.parametrize('fields',[(),('tools',),('tool_choice',),('tools','tool_choice')])
def test_original(fields):
    q = old.Question('S3','U2',p.SOL,1024)
    try:
        pair = q.build()
        peer = old.Memory()
        peer.send(transport.COUNT,pair.count,lambda:False)
        reply = peer.send(transport.PATH,pair.create,lambda:False)
        data = loads(reply.raw)
        for field in fields:
            data[field] = [] if field=='tools' else 'none'
        if fields:
            with pytest.raises(Stop,match='^TOOL_ECHO$'):
                old.billable(reply,data,loads(pair.create))
        else:
            assert old.billable(reply,data,loads(pair.create))[1].inputs==2048
    finally:
        q.conv.close()


def test_policy(prior):
    assert not p.policy()['active']
    assert p.comparisons()['hypothetical_left']==31520000
    at = p.SENT+3
    with pytest.raises(Stop,match='BUDGET'):
        p.budget(prior,observed(at,'202612'),at)
    at = Clock.at
    fresh = p.budget(prior,observed(at,value='REMAINING 0.50'),at)
    assert fresh['campaign_debit']==652800000 and fresh['prior_month']==0
    assert fresh['prior_day']==0 and fresh['model_debit']==332632000
    assert fresh['net']==500000000 and fresh['previous_exposure']==29722000


class Peer(lab.Replica):
    def __init__(self,n,change):
        super().__init__()
        self.n,self.change = n,change

    def send(self,path,body,cancelled):
        r = super().send(path,body,cancelled)
        if len(self.sent)==self.n:
            data = loads(r.raw)
            special = self.change(data,r)
            return special if type(special) is transport.Reply else replace(r,raw=wire(data))
        return r


@pytest.mark.parametrize('n',[2,4])
@pytest.mark.parametrize('fault',['missing','null','wrong_type','choice','both','hosted','extra_local'])
def test_each_turn(issued,n,fault):
    def mutate(data,reply):
        if fault in ('missing','both'):
            del data['tools']
        if fault=='null':
            data['tools'] = None
        if fault=='wrong_type':
            data['tools'] = {}
        if fault in ('choice','both'):
            data['tool_choice'] = 'auto'
        if fault=='hosted':
            data['tools'].append(dict(type='web_search'))
        if fault=='extra_local':
            data['tools'].append(dict(type='function',name='extra'))
    peer = Peer(n,mutate)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==n and out['tools']==n//2-1
    call = out['models'][p.ASTRA]['turns'][-1]['generation']
    assert len(call['echo']['issues'])==(2 if fault=='both' else 1)
    held = fault in ('hosted','null','wrong_type')
    assert out['unresolved_nusd']==(81920000 if held else 0)
    assert out['settled_nusd']==(n//2-int(held))*21504000
    assert call['echo']['seq']==n-1 and call['echo']['turn']==n//2
    assert call['echo']['issues'][0]['observed']['present']==(fault not in ('missing','both'))
    assert out==engine.reconcile(issued)


@pytest.mark.parametrize('fault',['name','strict','missing','required','extra','properties','duplicate',
                                  'deferred','unknown','explicit_null','force','type','call','args',
                                  'id','multiple','refusal','incomplete','wrong_session','hosted','reuse'])
def test_denied_before_tool(issued,fault):
    def mutate(d,r):
        tool = d['tools'][0]
        call = d['output'][-1]
        if fault=='name':
            tool['name'] = 'other'
        if fault=='strict':
            tool['strict'] = 1
        if fault=='missing':
            del tool['strict']
        if fault=='required':
            del tool['parameters']['required']
        if fault=='extra':
            tool['parameters']['additionalProperties'] = True
        if fault=='properties':
            tool['parameters']['properties']['sensitive_unknown'] = {}
        if fault=='duplicate':
            d['tools'] *= 2
        if fault=='deferred':
            tool['defer_loading'] = True
        if fault=='unknown':
            tool['sensitive_unknown'] = 'private_response'
        if fault=='explicit_null':
            tool['defer_loading'] = None
        if fault=='force':
            d['tool_choice'] = dict(type='function',name=b38.TOOL)
        if fault=='type':
            tool['type'] = 'custom'
        if fault=='call':
            call['name'] = 'other'
        if fault=='args':
            call['arguments'] = '{"sensitive_unknown":"private_response"}'
        if fault=='id':
            call['call_id'] = call['id']
        if fault=='multiple':
            d['output'].append(dict(call,id='second',call_id='second_call'))
        if fault=='refusal':
            d['output'][-1] = dict(type='message',id='unique',role='assistant',status='completed',
                                   content=[dict(type='refusal',refusal='private_response')])
        if fault=='incomplete':
            d['status'] = 'incomplete'
        if fault=='wrong_session':
            d['previous_response_id'] = 'private_response'
        if fault=='hosted':
            call['type'] = 'web_search_call'
        if fault=='reuse':
            d['id'] = r.request_id
    peer = Peer(2,mutate)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==2 and out['tools']==0
    kept = fault in ('unknown','type','id','hosted','reuse')
    assert out['settled_nusd']==(0 if kept else 21504000)
    assert out['unresolved_nusd']==(81920000 if kept else 0)
    saved = canonical(out)+canonical(issued.rows(issued.authority()))
    for marker in (b'private_response',b'sensitive_unknown',b'encrypted_content',b'SYNTHETIC_'):
        assert marker not in saved


@pytest.mark.parametrize('fault',['usage','negative','duplicate','hosted','cache','write','identity',
                                  'background','rate','429','timeout','count_mismatch','over'])
def test_partial_evidence(issued,fault):
    def mutate(d,r):
        d['tool_choice'] = 'auto'
        u = d['usage']
        if fault=='usage':
            del d['usage']
        if fault=='negative':
            u['input_tokens'] = -1
        if fault=='duplicate':
            return replace(r,raw=r.raw[:-1]+b',"usage":{}}')
        if fault=='hosted':
            d['tool_usage'] = dict(web_search=dict(num_requests=1))
        if fault=='cache':
            d['prompt_cache_options'] = dict(ttl='12h')
        if fault=='write':
            u['input_tokens_details'].update(cache_write_tokens=1,
                 cache_write_tokens_details=dict(ttl_30m_tokens=0,ttl_12h_tokens=1))
        if fault=='identity':
            d['model'] = p.SOL
        if fault=='background':
            d['background'] = True
        if fault=='rate':
            d['service_tier'] = 'priority'
        if fault=='429':
            return replace(r,status=429)
        if fault=='timeout':
            raise Stop('TIMEOUT')
        if fault=='count_mismatch':
            u.update(input_tokens=2047,total_tokens=2175)
        if fault=='over':
            u.update(output_tokens=2000,total_tokens=4048)
    peer = Peer(2,mutate)
    out = engine.run(issued,yes,peer)
    assert out['disposition']=='HOLD' and len(peer.sent)==2 and out['tools']==0
    assert out['unresolved_nusd']==(96384000 if fault=='over' else 81920000)
    assert out['settled_nusd']==0 and out['combined_nusd']==29722000+out['unresolved_nusd']
    if fault not in ('usage','negative','duplicate','timeout'):
        call = out['models'][p.ASTRA]['turns'][0]['generation']
        assert call['reference_nusd']>0 and call['settled'] is None
    with pytest.raises(Stop,match='ALREADY_USED'):
        engine.run(issued,yes,peer)


@pytest.mark.parametrize('n',[1,3])
def test_count_2049(issued,n):
    peer = Peer(n,lambda data,r:data.update(input_tokens=2049))
    out = engine.run(issued,yes,peer)
    assert out['stop']['reason']=='INPUT_LIMIT' and len(peer.sent)==n
    assert out['settled_nusd']==(n//2)*21504000 and out['unresolved_nusd']==0


@pytest.mark.parametrize('kind,seq,requests,paid,held',[
    ('response',1,2,0,81920000),('cost',1,2,21504000,0),('structure',1,2,21504000,0),
    ('tool_entry',None,2,21504000,0),('tool',None,2,21504000,0),('history',None,2,21504000,0),('reserve',2,2,21504000,0),
    ('response',2,3,21504000,0),('attempt',3,3,21504000,81920000),
    ('response',3,4,21504000,81920000),('cost',3,4,43008000,0),('grade',None,4,43008000,0)])
def test_interruption(issued,monkeypatch,kind,seq,requests,paid,held):
    add = s3_book.Writer.add
    def crash(self,event,**kw):
        add(self,event,**kw)
        if event==kind and kw.get('seq')==seq:
            raise SystemExit
    monkeypatch.setattr(s3_book.Writer,'add',crash)
    peer = lab.Replica()
    with pytest.raises(SystemExit):
        engine.run(issued,yes,peer)
    out = engine.reconcile(reopen(issued))
    assert out==engine.reconcile(issued) and out['stop']['reason']=='INTERRUPTED'
    assert (out['settled_nusd'],out['unresolved_nusd'])==(paid,held)
    if kind=='tool_entry':
        assert out['models'][p.ASTRA]['tool_receipt']=='UNCONFIRMED'
    with pytest.raises(Stop,match='ALREADY_USED'):
        engine.run(issued,yes,peer)
    assert len(peer.sent)==requests


@pytest.mark.parametrize('fault',['journal','pin','report','extra','hidden','removed','form','grant','race'])
def test_double_archive(tmp_path,fault,monkeypatch):
    book = legacy(tmp_path)
    report, = book.root.glob('s3-*.json')
    if fault=='race':
        original_snapshot = incident.snapshot
        def change(b):
            if not hasattr(b,'sampled'):
                b.sampled = True
                return original_snapshot(b)
            return 'changed'
        monkeypatch.setattr(incident,'snapshot',change)
    elif fault=='removed':
        report.unlink()
    elif fault=='extra':
        security.write_new(report.with_name('s3-copy.json'),report.read_bytes())
    elif fault=='hidden':
        security.write_new(book.log/'e008',b'{}')
    else:
        path = dict(journal=book.log/'e006',pin=book.anchor/'e001',report=report,
                    form=book.prep/'0001',grant=book.anchor/'grant')[fault]
        path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(Stop):
        incident.audit(book)


def test_competing_install(ready):
    barrier = Barrier(2)
    def compete(_):
        def consent(name,token):
            if name=='claim':
                barrier.wait(timeout=5)
            return yes(name,token)
        try:
            return reopen(ready).issue(consent)
        except (Stop,FileExistsError):
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(x is not None for x in pool.map(compete,[0,1]))==1
    root = ready.root.with_name('other')
    security.create_private(root)
    binding = dict(ready.binding,installation=persistence.identity(root,True))
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        engine.Followup(root,binding,lambda:None,ready.clock).vacant()


@pytest.mark.parametrize('fault',['practice','claim','echo','final','expired','revoked','lane','old','price'])
def test_pre_send(ready,fault,monkeypatch):
    peer = lab.Replica()
    if fault in ('practice','claim'):
        if fault=='practice':
            ready.refresh(observed(ready.clock.at))
        with pytest.raises(Stop):
            ready.issue(lambda *args:False)
        ready.vacant()
        return
    if fault=='echo':
        with pytest.raises(Stop,match='DECLINED'):
            ready.issue(lambda k,t:k!='echo')
        with pytest.raises(Stop,match='ALREADY_CLAIMED'):
            ready.issue(yes)
        return
    auth = ready.issue(yes)
    if fault=='expired':
        ready.clock.at = auth['end']-123
    if fault=='revoked':
        ready.revoke()
    if fault in ('expired','revoked','lane','old'):
        with pytest.raises(Stop):
            (old if fault=='old' else engine).run(ready,yes,None if fault=='lane' else peer)
    else:
        if fault=='price':
            monkeypatch.setattr(old,'tariff',lambda *args:replace(
                old_tariff(*args),model=p.SOL))
        result = engine.run(ready,lambda *args:fault!='final',peer)
        assert result['stop']['reason']==('DECLINED' if fault=='final' else 'RATE_CHANGED')
    assert not peer.sent


old_tariff = old.tariff


@pytest.mark.parametrize('offset,valid',[(-12*3600,False),(-1,False),(0,True),(1,True)])
def test_new_month(prior,offset,valid):
    at = b38.key.month_window('202701')[0]+offset
    if valid:
        assert p.budget(prior,observed(at),at)['prior_month']==0
    else:
        with pytest.raises(Stop,match='MONTH_WINDOW'):
            p.budget(prior,observed(at),at)


@pytest.mark.parametrize('value',['-','ERROR','?','REMAINING 0.163839999','REMAINING 0.499999999'])
def test_balance(prior,value):
    with pytest.raises(Stop):
        p.budget(prior,observed(Clock.at,value=value),Clock.at)


def test_expired_observation(prior):
    with pytest.raises(Stop,match='OBSERVATION_EXPIRED'):
        p.budget(prior,observed(Clock.at),Clock.at+3600)


@pytest.mark.parametrize('fault,expected',[
    ('normal','ARITHMETIC_ONLY'),('no_key','KEY_UNVERIFIED'),('project','TARGET_FILTER'),
    ('key','KEY_UNVERIFIED'),('source','SOURCE_FILTER'),('count','REQUEST_COUNT'),
    ('multi','WINDOW_OR_DUPLICATE'),('adjust','NEGATIVE_ADJUSTMENT'),('rounded','ROUNDING_REVIEW'),
    ('input','INPUT_OBSERVATION'),('extra','EXTRA_CHARGE_REVIEW'),('luna','MODEL_FILTER'),
    ('missing','NO_EXPORT'),('empty','ABSENT_OR_DELAYED'),('difference','AMOUNT_REVIEW')])
def test_sol_csv(tmp_path,prior,fault,expected,monkeypatch):
    monkeypatch.setattr(resume_check,'DATA',p.SENT//86400*86400)
    def alter(rows):
        header = rows[0]
        row = rows[-2]
        if 'model' in header:
            for k in ('input_tokens','input_uncached_tokens','input_text_tokens'):
                row[header.index(k)] = '561'
            row[header.index('model')] = p.SOL
            if fault=='empty':
                row[4:] = ['']*(len(row)-4)
            if fault=='multi':
                rows.append(row)
            for case,k,v in [('input','input_tokens','560'),('count','num_model_requests','2'),
                             ('project','project_id','proj_other'),('key','api_key_id','key-synthetic'),
                             ('no_key','api_key_id',''),('source','api_source','other'),
                             ('luna','model',profiles.MODELS[0])]:
                if fault==case:
                    row[header.index(k)] = v
        else:
            row[header.index('amount_value')] = dict(adjust='-0.0000010',rounded='0.002562',
                difference='0.002562001').get(fault,'0.002562000')
            if fault=='extra':
                row[header.index('line_item')] = 'tool'
    if fault!='missing':
        (tmp_path/'completions_usage_test.csv').write_bytes(resume_check.export(False,alter))
        (tmp_path/'cost_test.csv').write_bytes(resume_check.export(True,alter))
    result = exports.inspect(tmp_path,prior)
    assert result['status']==expected and result['hold']==20480000
    assert result['settlement']=='NOT_PERFORMED' and result['attribution']=='INSUFFICIENT'
    assert resume_check.KEY.encode() not in canonical(result)


def test_exact_and_false(issued):
    def change(data,reply):
        del data['tools'][0]['defer_loading']
        data.update(prompt_cache_retention='24h',prompt_cache_options=dict(ttl='30m'))
        expected = loads(peer.sent[1][1])
        before = canonical([data,expected])
        assert engine.echo(expected,data,1)['issues']==[]
        assert canonical([data,expected])==before
    peer = Peer(2,change)
    assert engine.run(issued,yes,peer)['disposition']=='COMPLETE'


def test_echo_output_wrong_on_second_turn(issued):
    def change(data,reply):
        data['output'][-1] = dict(type='function_call',name=b38.TOOL,id='second',
                                  call_id='second_call',arguments='{}')
    peer = Peer(4,change)
    result = engine.run(issued,yes,peer)
    assert result['disposition']=='HOLD' and result['settled_nusd']==43008000
    assert len(peer.sent)==4 and result['tools']==1


def test_approval_lasts_exactly_four_requests(issued):
    issued.clock.at = issued.authority()['end']-124
    assert engine.run(issued,yes,lab.Replica())['http_attempts']==4


def test_damaged_post_cost_mirror(issued):
    engine.run(issued,yes,lab.Replica())
    (issued.anchor/'e007').unlink()
    with pytest.raises(Stop,match='AUDIT_GAP'):
        engine.reconcile(issued)
    with pytest.raises(Stop,match='ALREADY_USED'):
        engine.run(issued,yes,lab.Replica())


def test_no_partial_acceptance(tmp_path,prior):
    binding = dict(lane='memory',prior=prior,policy=p.PIN)
    with pytest.raises((Stop,OSError)):
        lab.accept(tmp_path,binding,lambda:None,lab.STEPS[-1])
    assert not list(tmp_path.iterdir())


def test_cli_never_enters_console_on_memory(issued,monkeypatch):
    monkeypatch.setattr(old,'targets',lambda *args:pytest.fail('target input'))
    monkeypatch.setattr(old,'Console',lambda *args:pytest.fail('console'))
    monkeypatch.setattr(transport,'IsolatedHTTP',lambda:pytest.fail('live port'))
    assert engine.run(issued,yes,lab.Replica())['disposition']=='COMPLETE'


@pytest.mark.parametrize('fault',['nulled','missing','case','empty','required','malformed'])
def test_choice_is_not_inferred(issued,fault):
    def edit(data,reply):
        if fault=='missing':
            del data['tool_choice']
        else:
            data['tool_choice'] = dict(nulled=None,case='None',empty=[],required='required',
                                       malformed=dict(type='function'))[fault]
    peer = Peer(4,edit)
    result = engine.run(issued,yes,peer)
    call = result['models'][p.ASTRA]['turns'][1]['generation']
    assert call['echo']['issues'][0]['reason']=='TOOL_ECHO_CHOICE_MISMATCH'
    assert len(peer.sent)==4 and result['disposition']=='HOLD' and result['tools']==1
    assert result['unresolved_nusd']==(81920000 if fault in ('nulled','empty','malformed','case') else 0)


@pytest.mark.parametrize('fault',['expired','revoke','mixed','reorder'])
def test_no_next_turn(issued,monkeypatch,fault):
    build = old.second_input
    def tamper(*args):
        expected = build(*args)
        if fault=='expired':
            issued.clock.at = issued.authority()['end']
        if fault=='revoke':
            issued.revoke()
        if fault=='mixed':
            expected[-1]['call_id'] = 'other'
        if fault=='reorder':
            expected[-2],expected[-3] = expected[-3],expected[-2]
        return expected
    monkeypatch.setattr(old,'second_input',tamper)
    peer = lab.Replica()
    result = engine.run(issued,yes,peer)
    assert result['disposition']=='HOLD' and len(peer.sent)==2 and result['tools']==1
    assert result['settled_nusd']==21504000 and result['unresolved_nusd']==0


def test_policy_only_once_per_decision(ready):
    seen = []
    ready.issue(lambda name,token:seen.append(name) is None)
    assert seen==['claim',*p.required(ready.latest()[1]['obs'])]
    assert {'sol','luna','echo','provider_bound','budget','issue'}<=set(seen)
    assert len(set(seen))==len(seen) and seen[-1]=='issue'


def test_kst_expiry(ready):
    day = b38.day(ready.clock.at)
    ready.clock.at = (day+1)*86400-9*3600-123
    prepare(ready,observed(ready.clock.at))
    with pytest.raises(Stop,match='TIME_SHORT'):
        ready.issue(yes)
    ready.vacant()


def test_private_operator_binding_cannot_use_memory(tmp_path,prior):
    with pytest.raises(Stop,match='LANE'):
        engine.Followup(tmp_path,dict(lane='operator',prior=prior),lambda:None,Clock())


def test_lost_incident_before_reservation(issued):
    def confirm(name,token):
        def corrupt():
            raise Stop('INCIDENT_CHANGED')
        issued.guard = corrupt
        return True
    peer = lab.Replica()
    with pytest.raises(Stop,match='INCIDENT_CHANGED'):
        engine.run(issued,confirm,peer)
    assert not peer.sent and issued.used.exists()
