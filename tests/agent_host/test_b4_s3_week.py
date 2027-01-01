"""B3.11. No export, grant, credential or Windows account from a real installation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
import sys
from threading import Barrier
from types import SimpleNamespace

import pytest
import test_b4_s3_audit as b310
from ai_chem_agent import Stop, boundary_check, evidence, persistence, resume_check as sample, security, transport
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/windows'))
try:
    import s311_cli as cli
    import s311_history as history
    import s311_engine as engine
    import s311_policy as p
    import s311_week as week
finally:
    sys.path.pop(0)

L,T,S,A = week.MODELS
NOW = 1800000000


@pytest.fixture(scope='module',autouse=True)
def isolation():
    with boundary_check.no_external_io():
        yield


def utc(n):
    return datetime.fromtimestamp(n,timezone.utc).isoformat()


def report(rows):
    models = {}
    for m,r,(i,o) in zip(week.MODELS,rows,[(349,144),(349,51),(408,31),(349,54)]):
        models[m] = dict(generation_kst=utc(r['sent']),count_tokens=i,
                         usage=None if m==L else asdict(Usage(i,o)))
    return dict(models=models,csv_observation_nusd=106900)


def scope():
    prior = cli.fixture()
    prior['astra']['usage'] = asdict(Usage(489,15))
    return dict(prior,sol_count=561,tracking=evidence.tracking(sample.KEY),target=sample.EVENT['target'],
                g4=history.g4(report(prior['history']),prior['history']))


def tables():
    columns = week.base
    usage,cost = [],[]
    for i,t in enumerate(week.DAYS):
        fields = dict(zip(columns.TIME,[str(t),str(t+week.DAY),utc(t),utc(t+week.DAY)]))
        amount = {2:'0.000106900000',3:'0.000604000',4:'0.007350000',6:'0.004512000'}.get(i)
        if not amount:
            usage.append(fields.copy())
            cost.append(fields.copy())
            continue
        cost.append(dict(fields,amount_value=amount,amount_currency='usd',
                         organization_id=sample.TARGET['organization'],organization_name='Example, Lab',
                         start_time_iso=utc(t)[:-6],end_time_iso=utc(t+week.DAY)[:-6]))
        for m,n,x,y in {2:[(L,1,349,144)],3:[(T,1,349,51)],4:[(A,1,349,54),(S,2,969,46)],
                        6:[(A,1,489,15)]}[i]:
            item = dict(fields,project_id=sample.TARGET['project'],user_id='user-example',
                        api_key_id=sample.KEY,model=m,num_model_requests=str(n)+'.0',
                        batch='False',service_tier='default')
            item.update(dict.fromkeys(columns.TOKENS,'0.0'))
            item.update(input_tokens=x,input_text_tokens=x,input_uncached_tokens=x,
                        output_tokens=y,output_text_tokens=y)
            usage.append(item)
    return usage,cost


def encode(u,c):
    return [b'\xef\xbb\xbf'+week.encode(keys,rows) for keys,rows in
            [(week.base.USAGE,u),(week.base.COST,c)]]


def test_week():
    u,c = tables()
    result = week.compare(scope(),*encode(u[::-1],c[::-1]))
    assert [result[k] for k in ('requests','inputs','outputs','cached','total_nusd')]==[6,2505,310,0,12572900]
    assert result['sol']==dict(inputs=561,outputs=15,requests=1)
    assert result['astra']==dict(status='ARITHMETIC_ONLY',cost_key='UNKNOWN',cost_project='UNKNOWN',
                                 source='UNSPECIFIED',delta_nusd=0)
    assert result['daily'][4]['amount']==7350000 and len(result['daily'][4]['groups'])==2
    assert result['cases'][S]['basis']=='RESIDUAL_INFERENCE'
    assert [result['cases'][m]['reference'] for m in (L,S,A)]==[106900,1272000,4512000]
    assert (result['reference'],result['hypothetical'],result['released'])==(5890900,99069100,0)
    assert result['unresolved']==104960000 and result['exposure']==111642000
    assert result['settlement']=='NOT_PERFORMED' and result['free_counts_from_journals']==6
    with pytest.raises(Stop,match='OTHER_ACTIVITY'):
        week.base.days(encode(u,c)[0],week.base.USAGE,week.DAYS[2])


@pytest.mark.parametrize('index,key,value,reason',[
    (0,'start_time_iso','2026-12-26T01:00:00+01:00','CSV_ISO'),
    (3,'start_time',str(week.DAYS[3]+1),'CSV_WINDOW'),
    (5,'end_time',str(week.DAYS[5]+3600),'CSV_WINDOW'),
    (5,'batch','True','BATCH'),(5,'model','unlisted','MODEL'),
    (4,'api_source','other','USAGE_SOURCE'),(4,'service_tier','flex','TIER'),
    (5,'input_cached_tokens','1','CACHE'),(2,'input_audio_tokens','1','TOKEN_BREAKDOWN'),
    (3,'user_id','other-example','MIXED_USER'),(4,'api_key_id','key-another','KEY_SCOPE'),
    (2,'project_id','proj_other','PROJECT'),(5,'num_model_requests','3','AMBIGUOUS_RESIDUAL'),
    (7,'num_model_requests','2','AGGREGATE'),(7,'output_tokens','-1','CSV_INTEGER'),
    (7,'input_tokens','489.0000000000001','CSV_INTEGER')])
def test_bad_usage(index,key,value,reason):
    u,c = tables()
    u[index][key] = value
    with pytest.raises(Stop,match=reason):
        week.compare(scope(),*encode(u,c))


@pytest.mark.parametrize('index,key,value,reason',[
    (2,'amount_value','0.000106901','DAY_AMOUNT'),(6,'amount_value','0.004512001','ASTRA_DELTA'),
    (4,'amount_value','0.007350001','RESIDUAL_AMOUNT'),(4,'amount_value','0.0010000','NONPOSITIVE'),
    (4,'amount_value','-0.0000100','NEGATIVE'),(6,'amount_value','0.0045120001','SUB_NUSD'),
    (6,'amount_value','0.004512','ROUNDED'),(4,'amount_currency','EUR','CURRENCY'),
    (4,'api_source','extra','COST_SOURCE'),(3,'quantity','1','EXTRA_ITEM'),
    (4,'line_item','tools','EXTRA_ITEM'),(3,'organization_id','org-other','ORGANIZATION'),
    (6,'project_id','proj_other','COST_ID_CONFLICT'),(2,'api_key_id','key-another','COST_ID_CONFLICT'),
    (4,'user_id','different','COST_ID_CONFLICT')])
def test_bad_cost(index,key,value,reason):
    u,c = tables()
    c[index][key] = value
    with pytest.raises(Stop,match=reason):
        week.compare(scope(),*encode(u,c))


@pytest.mark.parametrize('fault,reason',[
    ('duplicate','DUPLICATE_GROUP'),('empty','DUPLICATE_EMPTY'),('missing','WEEK_GAP'),
    ('hidden','EMPTY_WITH_ACTIVITY'),('duplicate_amount','DUPLICATE_COST'),
    ('more','WEEK_ACTIVITY'),('negative','NONPOSITIVE'),('count','AMBIGUOUS_RESIDUAL'),
    ('utc','ASTRA_DAY'),('wrong_day','G4_DAY'),('delta','RESIDUAL_SCOPE')])
def test_breakdown(fault,reason):
    prior,u,c = scope(),*tables()
    if fault=='duplicate':
        u.append(u[5])
    if fault=='empty':
        c.append(c[0])
    if fault=='missing':
        u.pop(1)
    if fault=='hidden':
        u.append({k:u[2][k] for k in week.base.TIME})
    if fault=='duplicate_amount':
        c.append(c[4])
    if fault=='more':
        u.append(dict(u[4],model=T))
    if fault=='negative':
        u[5].update(input_tokens=407,input_text_tokens=407,input_uncached_tokens=407)
    if fault=='count':
        prior['sol_count'] += 1
    if fault=='utc':
        prior['astra']['reply'] += week.DAY
    if fault=='wrong_day':
        prior['g4'][S]['day'] -= week.DAY
    if fault=='delta':
        u[5].update(output_tokens=47,output_text_tokens=47)
        c[4]['amount_value'] = '0.007360000'
    with pytest.raises(Stop,match=reason):
        week.compare(prior,*encode(u,c))


def test_select_stable_pair(tmp_path,monkeypatch):
    monkeypatch.setattr(week.time,'time',lambda:NOW)
    pair = week.paths(tmp_path)
    sample.pair(tmp_path)
    assert week.inspect(pair,scope())[0]['reason']=='WEEK_MISSING'
    for path,data in zip(pair,encode(*tables())):
        path.write_bytes(data)
    assert week.paths(tmp_path,*pair)==pair
    with pytest.raises(Stop,match='EXPLICIT_PAIR'):
        week.paths(tmp_path,pair[0])
    result,pins,check = week.inspect(pair,scope())
    assert pins==[sha256(f.read_bytes()) for f in pair] and result['status']=='ARITHMETIC_ONLY'
    check()
    pair[1].write_bytes(pair[1].read_bytes()+b' ')
    with pytest.raises(Stop,match='CSV_CHANGED'):
        check()
    assert week.inspect(pair,scope())[0]['status']=='HOLD'
    assert (tmp_path/sample.USAGE).read_bytes()==sample.export()


def test_chain_and_tamper(tmp_path,monkeypatch):
    old = b310.parent.s2()
    for row,source in zip(old['history'],cli.fixture()['history']):
        row.update(source)
    monkeypatch.setattr(b310.parent,'s2',lambda:old)
    monkeypatch.setattr(b310.parent.Clock,'at',week.DAYS[-1]+54000)
    sol,astra,report_pin,tip = b310.generate(tmp_path)
    audit,_ = b310.audit.replay(sol,astra,report_pin,tip)
    audit.update(compatibility=b310.diagnostic.self_check())
    folder = tmp_path/b310.audit.ROOT
    b310.cli.publish(folder,audit,dict(head=p.PARENT,tree=p.TREE),lambda:None,True)
    hot = tmp_path/cli.archive.ROOT
    security.create_private(hot)
    security.write_new(hot/cli.archive.REPORT,canonical(report(old['history'])))
    pin = sha256((folder/'s3-audit.json').read_bytes())
    result,prior,stable = history.reconstruct(tmp_path,pin,sol,astra)
    assert result['combined_exposure']==111642000
    assert week.compare(prior,*encode(*tables()))['status']=='ARITHMETIC_ONLY'
    stable()
    with pytest.raises(Stop,match='B310_PIN'):
        history.sealed(folder,'0'*64)
    receipt = folder/'receipt.json'
    data = receipt.read_bytes()
    receipt.write_bytes(data+b' ')
    with pytest.raises(Stop,match='RECEIPT_CHANGED'):
        stable()
    receipt.write_bytes(data)
    (astra.anchor/'e008').unlink()
    with pytest.raises(Stop,match='READ_CONFLICT'):
        stable()
    with pytest.raises(Stop,match='AUDIT_GAP'):
        history.reconstruct(tmp_path,pin,sol,astra)


def observation(at=NOW,net='REMAINING 0.495488',month='202701'):
    return p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                         'ENFORCED '+month+' 0.50 '+net)


def test_policy_binding_and_rollover():
    policy = p.policy()
    assert policy['status']=='PROPOSED' and policy['active'] is False
    assert policy['operator_authority']=='HOLD_B39_NO_ADDITIONAL_EVALUATION'
    assert policy['comparison']==dict(s2=284160000,stage_prior=368640000,sol=40960000,
        stage=409600000,astra_only=532480000,both=573440000,campaign=693760000,sol_model=83046000)
    data = p.budget(scope(),observation(),NOW)
    assert data['prior_month']==163840000 and data['month']==204800000
    assert data['net']==495488000 and data['margin']==295200000 and data['prior_day']==0
    obs = observation(net='NOT_DISPLAYED')
    assert p.budget(scope(),obs,NOW)['net'] is None
    assert set(p.base.capacity.EXTRA)<=set(p.required(obs))
    assert not set(p.base.capacity.EXTRA).intersection(p.required(observation()))
    feb = 1802649600
    refreshed = p.budget(scope(),observation(feb,'REMAINING 0.50','202702'),feb)
    assert refreshed['prior_month']==0 and refreshed['campaign']==693760000
    assert refreshed['model']==83046000 and refreshed['stage']==409600000


@pytest.mark.parametrize('key',('stage','month','daily','model','request','campaign'))
@pytest.mark.parametrize('delta',[-1,0,1])
def test_ceilings(key,delta):
    limits = p.check_files()['limits']
    values = dict(month=500000000,model=90000000,**{k:v for k,v in limits.items() if k!='models'})
    values[key] += delta
    if delta>0:
        with pytest.raises(Stop,match='LIMIT_'+key.upper()):
            p.ceilings(limits,p.base.key.CAP,values)
    else:
        p.ceilings(limits,p.base.key.CAP,values)


@pytest.mark.parametrize('value,code',[
    ('REMAINING 0.50','BALANCE_CONFLICT'),('REMAINING 0.495488001','BALANCE_CONFLICT'),
    ('REMAINING 0.040959999','REMAINING'),('ZERO_USAGE 0','BALANCE_BASIS'),
    ('REMAINING 0.495487999','BALANCE_CONFLICT')])
def test_net(value,code):
    with pytest.raises(Stop,match=code):
        p.budget(scope(),observation(net=value),NOW)


def test_time_window():
    with pytest.raises(Stop,match='OBSERVATION_EXPIRED'):
        p.budget(scope(),observation(),NOW+3600)
    at = p.base.key.month_window('202701')[1]-1
    with pytest.raises(Stop,match='MONTH_WINDOW'):
        p.budget(scope(),observation(at),at)
    with pytest.raises(Stop,match='WEEK_REQUIRED'):
        p.budget(dict(scope(),weekly='HOLD'),observation(),NOW)


def turn(seq=1):
    tool = engine.base.contracts.wire_tools([p.base.TOOL])
    request = dict(tools=tool if seq==1 else [],tool_choice='required' if seq==1 else 'none')
    output = (dict(id='item',type='function_call',name=p.base.TOOL,arguments='{}',call_id='private_call')
              if seq==1 else dict(id='text',type='message',role='assistant',status='completed',
                                 content=[dict(type='output_text',text='{}')]))
    image = dict(input_tokens=0,total_tokens=0,output_tokens=0,
                 input_tokens_details=dict(text_tokens=0,image_tokens=0))
    body = dict(loads(canonical(request)),status='completed',object='response',id='test_response',
                model=S,reasoning=dict(effort='medium'),service_tier='default',output=[output],
                usage=dict(input_tokens=561,output_tokens=15,total_tokens=576,
                           input_tokens_details=dict(cached_tokens=0,cache_write_tokens=0),
                           output_tokens_details=dict(reasoning_tokens=0)),
                tool_usage=dict(image_gen=image,web_search=dict(num_requests=0)))
    return request,body


def inspect(request,data,seq=1):
    reply = transport.Reply(200,canonical(data),'reply')
    return engine.diagnose(reply,data,request,seq,561,set(),'installation')[0]


@pytest.mark.parametrize('key,values',[
    ('async',[None,False,True,1,[],{}]),('output_schema',[None,False,{},True,1,[]]),
    ('defer_loading',[None,False,True,0,1,'false']),
    ('allowed_callers',[None,False,['direct'],['programmatic'],['direct','programmatic'],[],1])])
def test_all_variants(key,values):
    request,data = turn()
    assert not inspect(request,data)['billing_faults']
    for value in values:
        data['tools'][0][key] = value
        good = key=='allowed_callers' and value==['direct'] or key=='defer_loading' and value is False
        echo = inspect(request,data)
        assert echo['fields'][engine.OPTIONS[key]]['accepted_default']==good
        assert bool(echo['billing_faults'])!=good
        assert bool(echo['issues'])!=good


def test_local_comparison_and_compound_diagnostics():
    request,data = turn()
    data['tools'][0].update(allowed_callers=['direct'],defer_loading=False)
    assert not inspect(request,data)['billing_faults']
    data['tools'][0].update(opaque_attribute='private_value',output_schema=None)
    data['tools'][0]['parameters']['opaque_attribute'] = 'private_value'
    data['tool_choice'] = 'auto'
    data['tool_usage']['web_search']['num_requests'] = 1
    del data['usage']
    echo = inspect(request,data)
    raw = canonical(echo)
    assert all(t not in raw for t in [b'private_value',b'opaque_attribute',b'private_call'])
    assert len(echo['issues'])==3 and {'CHOICE','USAGE_MISSING','HOSTED_WEB_NONZERO'}<=set(echo['billing_faults'])
    assert echo['issues'][0]['candidate']==engine.candidate_pin('installation','opaque_attribute')
    assert echo['issues'][0]['candidate']!=engine.candidate_pin('elsewhere','opaque_attribute')


@pytest.mark.parametrize('seq',[1,3])
@pytest.mark.parametrize('fault,code',[
    ('paid','HOSTED_WEB_NONZERO'),('cache','WRITE_TTL'),('price','TARIFF'),
    ('missing','USAGE_MISSING'),('bad','USAGE_INVALID'),('echo','DECLARATION_CHANGED'),
    ('choice','CHOICE'),('id','REPLAY'),('output','OUTPUT_KIND'),('bad_counter','HOSTED_UNVERIFIED'),
    ('ttl','CACHE_TTL'),('empty','HOSTED_MISSING')])
def test_independent_turn_checks(seq,fault,code):
    request,data = turn(seq)
    assert not inspect(request,data,seq)['billing_faults']
    if fault=='paid':
        data['tool_usage']['web_search']['num_requests'] = 1
    if fault=='bad_counter':
        data['tool_usage']['image_gen']['cached_tokens'] = False
    if fault=='cache':
        data['usage']['input_tokens_details'].update(cache_write_tokens=1,
            cache_write_tokens_details=dict(ttl_30m_tokens=0,ttl_12h_tokens=1))
    if fault=='price':
        data.update(service_tier='priority')
    if fault=='missing':
        del data['usage']
    if fault=='bad':
        data['usage']['input_tokens'] = True
    if fault=='echo':
        data['tools'] = None
    if fault=='choice':
        data['tool_choice'] = 'auto'
    if fault=='id':
        data['output'][0]['id'] = 'reply'
    if fault=='output':
        data['output'][0]['type'] = 'program'
    if fault=='ttl':
        data['prompt_cache_options'] = dict(ttl='12h')
    if fault=='empty':
        del data['tool_usage']
    assert code in inspect(request,data,seq)['billing_faults']


def create(tmp_path):
    path = tmp_path/'private'
    security.create_private(path)
    ident = dict(prior=scope(),installation=persistence.identity(path,True),policy=p.PIN,lane='memory')
    clock = SimpleNamespace(at=NOW)
    clock.now = lambda:clock.at
    return engine.Sample(path,ident,lambda:None,clock)


def approve(name,token):
    return name in cli.NOTICE and len(token)==64


def action(book,name,peer=None):
    return cli.dispatch(book,name,approve,peer,lambda c:observation(c.now()),lambda _:None)


def prepare(book):
    for name in cli.ACTIONS[:4]:
        action(book,name)
        assert not book.anchor.exists()
    return book


@pytest.fixture
def issued(tmp_path):
    book = prepare(create(tmp_path))
    grant = action(book,'Issue')
    assert grant['end']==NOW+900
    return book


class Fault(cli.Witness):
    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        if len(self.sent)!=(4 if self.fault in ('second','second_paid','grade') else 2):
            return reply
        data = loads(reply.raw)
        if self.fault=='lost':
            raise EOFError
        if self.fault=='timeout':
            raise TimeoutError
        if self.fault=='rate':
            return replace(reply,status=429,raw=b'{}')
        if self.fault=='second':
            data['output'][-1] = dict(id='third',type='function_call',name=p.base.TOOL,
                                      arguments='{}',call_id='other')
        if self.fault=='second_paid':
            data['tool_usage']['web_search']['num_requests'] = 1
        if self.fault=='grade':
            data['output'][-1]['content'][0]['text'] = '{}'
        if self.fault=='wrong_args':
            data['output'][-1]['arguments'] = '{"unexpected":42}'
        if self.fault=='broken_args':
            data['output'][-1]['arguments'] = '{'
        if self.fault=='different_call':
            data['output'][-1]['call_id'] = data['id']
        if self.fault=='over':
            data['usage'].update(output_tokens=2000,total_tokens=4048)
        if self.fault=='unpriced':
            data['tools'][0]['untrusted'] = True
        if self.fault=='effort':
            data['reasoning']['effort'] = 'high'
        return replace(reply,raw=canonical(data))


@pytest.mark.parametrize('fault,code,n,tools,held,settled',[
    (None,None,4,1,0,10752000),('lost','RESPONSE_LOST',2,0,20480000,0),
    ('timeout','TIMEOUT',2,0,20480000,0),('missing','USAGE_MISSING',2,0,20480000,0),
    ('rate','RATE_LIMIT',2,0,20480000,0),('wrong_args','FUNCTION_ARGUMENTS',2,0,20480000,0),
    ('broken_args','FUNCTION_ARGUMENTS',2,0,20480000,0),
    ('unpriced','UNKNOWN_FIELD',2,0,20480000,0),('over','OVER_LIMIT',2,0,24096000,0),
    ('different_call','CALL_ID_REUSE',2,0,20480000,0),('effort','EFFORT',2,0,0,5376000),
    ('second','TURN_TWO_TOOL',4,1,20480000,5376000),
    ('second_paid','HOSTED_WEB_NONZERO',4,1,20480000,5376000),('grade','ANSWER_SCHEMA',4,1,0,10752000)])
def test_full_session(issued,fault,code,n,tools,held,settled):
    peer = Fault(fault)
    report = action(issued,'Run',peer)
    assert report==action(issued,'Reconcile')
    assert report['http_attempts']==len(peer.sent)==n and report['tools']==tools
    assert [path for path,_ in peer.sent]==[transport.COUNT,transport.PATH]*(n//2)
    assert report['unresolved_nusd']==held and report['settled_nusd']==settled
    assert report['combined_unresolved']==104960000+held and report['combined_nusd']==111642000+held+settled
    assert set(report['models'])=={S} and report['s4']==report['live_dispatch']=='HOLD'
    if code:
        assert report['stop']['reason']==code
        assert report['disposition']=='HOLD'
    else:
        last = loads(peer.sent[-1][1])
        assert last['input'][-1]['call_id']==last['input'][-2]['call_id']
        assert last['tools']==[] and last['tool_choice']=='none'
        assert report['disposition']=='COMPLETE' and report['models'][S]['grade']=='GRADED_PASS'
        assert action(issued,'Export')==action(issued,'Export')==report
    with pytest.raises(Stop,match='ALREADY_USED'):
        action(issued,'Run',peer)
    assert len(peer.sent)==n


def test_shared_claim(tmp_path):
    book = prepare(create(tmp_path))
    barrier = Barrier(2)
    def issue(_):
        def accept(k,t):
            if k=='claim':
                barrier.wait(timeout=10)
            return approve(k,t)
        try:
            return bool(cli.dispatch(book,'Issue',accept))
        except (FileExistsError,Stop):
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(issue,range(2)))==[False,True]
    again = tmp_path/'replacement'
    security.create_private(again)
    other = engine.Sample(again,dict(book.binding,installation=persistence.identity(again,True)),
                          book.guard,book.clock)
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        other.vacant()


@pytest.mark.parametrize('fault',('clock','expiry','revoke','cancel'))
def test_permanent_spend(issued,fault):
    peer = cli.Witness()
    if fault=='cancel':
        result = cli.dispatch(issued,'Run',lambda *args:False,peer)
        assert result['stop']['reason']=='DECLINED'
    else:
        if fault=='revoke':
            action(issued,'Revoke')
        else:
            issued.clock.at += -1 if fault=='clock' else 900
        with pytest.raises(Stop,match='TIME_SHORT|REVOKED|CLOCK_CHANGED'):
            action(issued,'Run',peer)
    issued.clock.at = NOW
    with pytest.raises(Stop,match='ALREADY_USED'):
        action(issued,'Run',peer)
    assert issued.used.exists() and not peer.sent


def test_scope_block_and_declined(tmp_path):
    book = prepare(create(tmp_path))
    book.memory = False
    for verb in ('Run','Issue'):
        with pytest.raises(Stop,match='HOLD_B39'):
            if verb=='Issue':
                book.issue(approve)
            else:
                engine.run(book,approve)
    assert not book.anchor.exists()
    book.memory = True
    with pytest.raises(Stop,match='DECLINED'):
        book.issue(lambda k,t:k!='astra')
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        action(book,'Issue')


def test_windows_receipt(tmp_path):
    root = tmp_path/p.ROOT
    security.create_private(root)
    binding = dict(head='release',tree='tree')
    audit = dict(grade='PARTIAL')
    summary = week.compare(scope(),*encode(*tables()))
    def run(create):
        return cli.receipt(root,binding,audit,summary,['a','b'],lambda:None,create)
    assert run(True)==run(False)
    assert sorted(f.name for f in root.iterdir())==['audit-receipt.json','audit.json','receipt.json','review.json']
    path = root/'receipt.json'
    path.write_bytes(b'changed')
    with pytest.raises(Stop,match='RECEIPT_CHANGED'):
        run(False)
    assert path.read_bytes()==b'changed'
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('test','test',[(0,3,security.FULL,'S-1-3-4')],True,True,True)


def test_windows_offline():
    text = (ROOT/'scripts/windows/Invoke-B4B311Offline.ps1').read_text('ascii')
    for part in ('-I -S -B -X utf8','WaitForExit(15000)',"@('Audit','Verify')",
                 'AI-Chem-B4-B3-6','AI-Chem-B4-B3-11-src','AICHEM_WEEK_USAGE','AICHEM_WEEK_COST'):
        assert part in text
    assert all(t not in text for t in ('Issue','Run','API_KEY','Revoke','-Force'))


def test_luna_explicit_only(monkeypatch,tmp_path):
    for key in ('USAGE','COST'):
        monkeypatch.setenv('AICHEM_'+key+'_CSV','')
    monkeypatch.setenv('AICHEM_EXPORT_DIR',str(tmp_path))
    cli.luna()
    for name,value in zip(('USAGE','COST'),(sample.USAGE,sample.COST)):
        assert Path(cli.os.environ['AICHEM_'+name+'_CSV'])==tmp_path/value
    assert week.paths(tmp_path)[0]!=tmp_path/sample.USAGE


def test_open_utc_day_and_kst_midnight(tmp_path):
    assert p.projection(scope(),week.DAYS[-1]+60000)['reason']=='OPEN_UTC_DAY'
    now = week.DAYS[-1]+week.DAY
    assert p.projection(scope(),now)['prior_day']==0
    prior = scope()
    prior['astra'].update(attempt=week.DAYS[-1]+54000,reply=week.DAYS[-1]+54001)
    values = p.projection(prior,now)
    assert values['prior_day']==163840000 and values['daily']==values['month']==204800000
    assert p.projection(prior,now+15*3600)['prior_day']==0
    book = create(tmp_path)
    book.clock.at = now+15*3600-200
    prepare(book)
    assert action(book,'Issue')['end']==now+15*3600


def test_missing_csv_independent_receipt(tmp_path):
    path = tmp_path/p.ROOT
    security.create_private(path)
    params = (path,dict(head='fixture',tree='tree'),{},dict(status='HOLD'),[],lambda:None)
    assert cli.receipt(*params,True)==cli.receipt(*params,False)
    assert sorted(x.name for x in path.iterdir())==['audit-receipt.json','audit.json']
    data = (path/'audit.json').read_bytes()
    assert loads(data)['real_calls']==0
    (path/'audit.json').write_bytes(data+b' ')
    with pytest.raises(Stop,match='RECEIPT_CHANGED'):
        cli.receipt(*params,False)


def test_post_claim_scope_change(issued):
    issued.prior['weekly'] = 'SETTLED'
    peer = cli.Witness()
    with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
        action(issued,'Run',peer)
    assert not peer.sent and issued.anchor.exists()


def test_no_generation_after_revoked_count(issued):
    class Interrupt(cli.Witness):
        def send(self,path,body,cancelled):
            reply = super().send(path,body,cancelled)
            issued.revoke()
            return reply
    peer = Interrupt()
    result = action(issued,'Run',peer)
    assert result['revoked'] and result['disposition']=='HOLD'
    assert result['http_attempts']==len(peer.sent)==1 and result['generations']==0


def test_claim_and_cancel_time(tmp_path):
    book = prepare(create(tmp_path))
    book.clock.at += 3600-123
    with pytest.raises(Stop,match='TIME_SHORT'):
        action(book,'Issue')
    assert not book.anchor.exists()
