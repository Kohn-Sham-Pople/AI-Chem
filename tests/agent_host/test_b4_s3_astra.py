"""B3.15 only. Operator entry in a synthetic installation with a closed worker pipe."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
import sys

import pytest
import test_b4_s3_limits as prev
from test_b4_s3_adoption import operator
from ai_chem_agent import Stop, boundary_check, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

sys.path.insert(0,str(prev.previous.SCRIPTS))
try:
    import s39_engine as historical
    import s315_cli as cli
    import s315_archive as archive
    import s315_csv as exports
    import s315_engine as engine
    import s315_policy as p
    import s315_response as response
finally:
    sys.path.pop(0)

NOW = prev.NOW
AT = p.week.END+1800
BALANCE = 'ENFORCED 202701 0.50 REMAINING 0.491084'


@pytest.fixture(autouse=True)
def closed():
    with boundary_check.no_external_io():
        yield


def scope():
    return dict(prev.scope(),success=dict(attempt=AT,complete=AT+31,spent=True,settled=3132000),
                additional=dict(status='NO_NEW_EXPORT'))


def observation(at=NOW,net=BALANCE):
    return p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',net)


def test_commitments():
    policy = p.policy()
    assert policy['active'] is False and policy['proposal']==dict(stage=614400000,model=496472000)
    assert policy['request']==p.astra.policy()['request']!=p.parent.policy()['request']
    assert policy['limits']==p.parent.policy()['limits']
    v = p.budget(scope(),observation(),NOW)
    assert v['shortfalls']=={'LIMIT_MODEL':136472000,'LIMIT_STAGE':114400000}
    assert v['previous_model']==332632000 and v['previous_stage']==450560000
    assert v['prior_month']==245760000 and v['observed']==8916000 and v['margin']==90400000
    assert v['available']==254240000 and v['net']==491084000
    assert v['values']==dict(request=81920000,model=496472000,stage=614400000,campaign=898560000,
                             daily=163840000,month=409600000)
    assert v['combined_risk']==299094000 and v['exposure']==135254000 and v['released']==0
    assert p.projection(scope(),AT+31)['prior_day']==81920000
    midnight = p.week.END+15*3600
    assert p.projection(scope(),midnight-1)['prior_day']==81920000
    assert p.projection(scope(),midnight)['prior_day']==0
    feb = p.projection(scope(),NOW+31*86400)
    assert feb['prior_month']==0 and feb['values']['model']==v['values']['model']
    assert feb['values']['stage']==v['values']['stage']
    start,end = p.base.key.month_window('202702')
    for at in [start-1,end-3599]:
        assert 'MONTH_WINDOW' in p.projection(scope(),at)['shortfalls']
    for at in [start,end-3600]:
        assert 'MONTH_WINDOW' not in p.projection(scope(),at)['shortfalls']
    with pytest.raises(Stop,match='HISTORY_TIME'):
        p.projection(scope(),AT)


@pytest.mark.parametrize('key',['model','stage','campaign','daily','month','request'])
@pytest.mark.parametrize('change',[-1,0,1])
def test_bound(key,change):
    for caps in (p.limits(),dict(p.limits(),**p.CHANGES)):
        check = p.parent.deficits(dict(caps,**{key:caps[key]+change}),caps)
        assert check==({'LIMIT_'+key.upper():1} if change>0 else {})


@pytest.mark.parametrize('net',['?','ERROR','CONFLICT','ENFORCED 202701 0.50 REMAINING 0.491084001',
    'ENFORCED 202701 0.50 REMAINING 0.491083999','ENFORCED 202701 0.50 REMAINING 0.163839999',
    'ENFORCED 202702 0.50 NOT_DISPLAYED','ENFORCED 202701 0.500000001 NOT_DISPLAYED'])
def test_balance(net):
    with pytest.raises(Stop):
        p.budget(scope(),observation(net=net),NOW)


def extended():
    u,c = prev.exports()
    u[-2]=dict(u[-1],**u[-2],num_model_requests=2,input_tokens=1246,input_text_tokens=1246,
               input_uncached_tokens=1246,output_tokens=64,output_text_tokens=64)
    c[-1]=dict(c[-2],**c[-1],amount_value='0.003132000')
    return u,c


def test_shifted_and_same_period(tmp_path,monkeypatch):
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    folder=tmp_path/'Downloads'
    folder.mkdir()
    for key in ('WEEK','SHIFT','SOL'):
        for suffix in ('USAGE','COST'):
            monkeypatch.delenv('AICHEM_'+key+'_'+suffix,raising=False)
    prior = scope()
    root=tmp_path/p.parent.ROOT
    security.create_private(root)
    rows = prev.data.encode(*prev.data.tables())+prev.data.encode(*prev.exports())
    pins=list(map(sha256,rows))
    prior.update(shift=dict(pins=pins))
    security.write_new(root/'audit.json',canonical(dict(comparison=prior['shift'])))
    for name,raw in zip(exports.old.NAMES+prev.week.NAMES,rows):
        (folder/name).write_bytes(raw)
    original,state = exports.bind_original(root)
    first,stable = exports.inspect(prior,original,state)
    assert first['status']=='NO_NEW_EXPORT' and first['current_observation_required']
    for name,raw in zip(prev.week.NAMES,prev.data.encode(*extended())):
        (folder/name.replace('.csv',' (1).csv')).write_bytes(raw)
    with pytest.raises(Stop,match='CSV_CHANGED'):
        stable()
    assert original==exports.bind_original(root)[0]
    report,stable = exports.inspect(prior,original,state)
    assert report['status']=='ARITHMETIC_MATCH_ONLY' and report['observed_nusd']==3132000
    assert report['released']==0 and report['external_bill']=='NOT_VERIFIED'
    u,c = extended()
    moved = [list(row for row in items if int(row['start_time'])>=prev.week.LAST) for items in (u,c)]
    for prefix,raw in zip(exports.PREFIXES,prev.data.encode(*moved)):
        (folder/(prefix+'2027-01-01_2027-01-02.csv')).write_bytes(raw)
    with pytest.raises(Stop,match='SOL_PAIR_AMBIGUOUS'):
        stable()
    for key,prefix in zip(('USAGE','COST'),exports.PREFIXES):
        monkeypatch.setenv('AICHEM_SOL_'+key,str(folder/(prefix+'2027-01-01_2027-01-02.csv')))
    second,guard = exports.inspect(prior,original,state)
    assert second['observed_nusd']==report['observed_nusd'] and second['pins']!=report['pins']
    original[0].write_bytes(b'changed')
    with pytest.raises(Stop,match='CSV_CHANGED'):
        guard()


@pytest.mark.parametrize('fault',['duplicate','date','iso','calls','model','money','tokens','key','project',
                                  'overlap','missing','currency','cached','user','period'])
def test_invalid_csv(fault):
    u,c=extended()
    if fault=='duplicate':
        u.append(u[-2])
    elif fault=='date':
        c[-1]['end_time']=c[-1]['start_time']
    elif fault=='iso':
        u[-2]['start_time_iso']=u[-1]['start_time_iso']
    elif fault=='money':
        c[-1]['amount_value']='0.003132001'
    elif fault=='overlap':
        c[-2]['amount_value']='0.005784001'
    elif fault=='missing':
        u.pop(1)
    elif fault=='currency':
        c[-1]['amount_currency']='eur'
    elif fault=='period':
        c.pop(0)
    else:
        key,value={'calls':('num_model_requests',3),'model':('model',p.MODEL),
                   'key':('api_key_id','other'),'project':('project_id','other'),
                   'tokens':('output_tokens',65),'cached':('input_cached_tokens',1),
                   'user':('user_id','other')}[fault]
        u[-2][key]=value
    with pytest.raises(Stop):
        exports.compare(scope(),prev.data.encode(*prev.exports()),prev.data.encode(u,c))


@pytest.fixture
def lane(operator):
    root = operator.root.parent/p.ROOT
    security.create_private(root)
    ctx = archive.binding(root,'operator','head','tree','owner',scope())
    operator.io.balance=BALANCE
    operator.io.peer=response.Witness()
    book=engine.Sample(root,ctx,lambda:None,operator.clock)
    return SimpleNamespace(io=operator.io,book=book,clock=operator.clock,
                           call=lambda action:cli.dispatch(book,action))


def issued(op):
    prev.previous.prepare(op)
    op.call('Adopt')
    op.call('Issue')


@pytest.mark.parametrize('name',list(p.AMEND)+['claim','budget','issue','provider_bound','final'])
def test_no_implicit_permission(lane,name):
    state=lane.call('Preflight')
    assert set(p.GAPS)<=set(state['blockers']) and not list(lane.book.root.iterdir())
    lane.io.decline=name
    prev.previous.prepare(lane)
    if name in p.AMEND:
        with pytest.raises(Stop,match='DECLINED'):
            lane.call('Adopt')
        with pytest.raises(Stop,match='ADOPTION_REQUIRED'):
            lane.call('Issue')
        assert not lane.book.anchor.exists()
    else:
        lane.call('Adopt')
        assert not set(p.GAPS).intersection(lane.call('Preflight')['blockers'])
        if name=='final':
            lane.call('Issue')
            assert lane.call('Run')['disposition']=='HOLD'
            assert lane.book.used.exists()
        else:
            with pytest.raises(Stop,match='DECLINED'):
                lane.call('Issue')
            assert lane.book.anchor.exists()==(name!='claim')
    assert not lane.io.key_reads and not lane.io.peer.sent


@pytest.mark.parametrize('fault',['model','stage','both','scope','event','old','refresh','timestamp'])
def test_no_partial_adoption(lane,fault):
    prev.previous.prepare(lane)
    lane.call('Adopt')
    book=lane.book
    path=book.decision_path(book.latest()[1])
    row=cli.ledger.read(path)
    if fault in ('model','stage','both'):
        remove = {'model','stage'} if fault=='both' else {fault}
        row['choices']=[c for c in row['choices'] if c[0] not in remove]
    elif fault=='scope':
        row['scope'][3]['stage']+=1
    elif fault=='timestamp':
        row['choices'][0][1]+=2
    elif fault=='event':
        row['event']=digest('other')
    elif fault=='old':
        row['policy']=p.parent.PIN
    else:
        prev.previous.prepare(lane)
    path.write_bytes(canonical(dict(body=row,seal=digest(row))))
    with pytest.raises(Stop,match='ADOPTION_REQUIRED|DECISION_TIME|AMENDMENT'):
        lane.call('Issue')
    assert not book.anchor.exists()


@pytest.mark.parametrize('fault',['race','partial','replacement','revoked','reverse','expired','midnight'])
def test_consumption(lane,fault):
    book=lane.book
    if fault=='midnight':
        lane.clock.at=p.week.END+15*3600-123
    prev.previous.prepare(lane)
    lane.call('Adopt')
    if fault=='race':
        start=Barrier(2)
        def issue(_):
            # Each independent process has its own console and Book.
            other=engine.Sample(book.root,book.binding,lambda:None,lane.clock)
            start.wait(timeout=10)
            try:
                return cli.dispatch(other,'Issue')['permission']
            except FileExistsError:
                return 'RACE'
            except Stop as exc:
                assert str(exc)=='ALREADY_CLAIMED'
                return 'RACE'
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(issue,range(2)))==['ISSUED','RACE']
    elif fault=='midnight':
        with pytest.raises(Stop,match='TIME_SHORT'):
            lane.call('Issue')
        assert not book.anchor.exists()
        return
    elif fault=='partial':
        security.create_private(book.anchor)
        assert 'PARTIAL_CLAIM' in lane.call('Preflight')['blockers']
    else:
        lane.call('Issue')
        if fault=='replacement':
            book.root.rename(book.root.with_name('earlier'))
            security.create_private(book.root)
            with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
                book.check_install()
            ctx=archive.binding(book.root,'operator','head','tree','owner',scope())
            with pytest.raises(Stop,match='ALREADY_CLAIMED'):
                engine.Sample(book.root,ctx,lambda:None,lane.clock).vacant()
            return
        if fault=='revoked':
            book.revoke()
        else:
            lane.clock.at+=-1 if fault=='reverse' else 900
        with pytest.raises(Stop,match='REVOKED|TIME_SHORT|RELEASE_CHANGED'):
            lane.call('Run')
        lane.clock.at=NOW
        with pytest.raises(Stop,match='ALREADY_USED'):
            lane.call('Run')
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        lane.call('Issue')
    assert not lane.io.peer.sent


@pytest.mark.parametrize('fault,reason',[
    ('null',None),('absent',None),('defaults',None),('object','UNSUPPORTED_OUTPUT_SCHEMA'),
    ('unknown','UNKNOWN_FIELD'),('call','CALL_ID_REUSE'),('extra','DECLARATION_CHANGED'),
    ('name','DECLARATION_CHANGED'),('params','DECLARATION_CHANGED'),('args','FUNCTION_ARGUMENTS'),
    ('late','TURN_TWO_TOOL'),('hosted','HOSTED_WEB_NONZERO'),('usage','USAGE_MISSING'),
    ('lost','DISCONNECT'),('over','OVER_LIMIT'),('ttl','CACHE_TTL'),('timeout','TIMEOUT'),
    ('429','RATE_LIMIT'),('duplicate','BAD_JSON'),('effort','EFFORT'),('sol','MODEL')])
def test_terminal_and_pipe(lane,fault,reason,monkeypatch):
    send=response.Witness.send
    def mutate(self,*args):
        reply=send(self,*args)
        if len(self.sent)!=(4 if fault=='late' else 2):
            return reply
        data=loads(reply.raw)
        if fault=='late':
            data['output']=prev.data.turn()[1]['output']
        elif fault=='absent':
            del data['tools'][0]['output_schema']
        elif fault=='defaults':
            data['tools'][0].update(allowed_callers=['direct'],defer_loading=False)
        elif fault=='object':
            data['tools'][0]['output_schema']={}
        elif fault=='unknown':
            del data['tools'][0]['output_schema']
            data['tools'][0]['unseen_fixture_field']='never_persist'
        elif fault=='extra':
            data['tools'].append(dict(type='web_search'))
        elif fault=='name':
            data['tools'][0]['name']='other'
        elif fault=='params':
            data['tools'][0]['parameters']['additionalProperties']=True
        elif fault=='args':
            data['output'][-1]['arguments']='{"x":1}'
        elif fault=='hosted':
            data['tool_usage']['web_search']['num_requests']=1
        elif fault=='call':
            data['output'][-1]['call_id']=data['id']
        elif fault=='usage':
            del data['usage']
        elif fault=='over':
            data['usage'].update(output_tokens=2000,total_tokens=4048)
        elif fault=='ttl':
            data['prompt_cache_options']=dict(ttl='12h')
        elif fault=='lost':
            raise Stop('DISCONNECT')
        elif fault=='timeout':
            raise TimeoutError
        elif fault=='429':
            return replace(reply,status=429,raw=b'{}')
        elif fault=='duplicate':
            key=b'"output_schema":null'
            return replace(reply,raw=reply.raw.replace(key,key+b','+key))
        elif fault=='sol':
            del data['tools'][0]['output_schema']
            data['model']=p.parent.SOL
        elif fault=='effort':
            data['reasoning']['effort']='high'
        return replace(reply,raw=canonical(data))
    monkeypatch.setattr(response.Witness,'send',mutate)
    issued(lane)
    with pytest.raises(Stop,match='LANE'):
        engine.run(lane.book,lane.io.peer)
    assert not lane.book.used.exists()
    result=lane.call('Run')
    assert result==lane.call('Reconcile')==lane.call('Export')
    assert result['ranking']==result['s4']==result['live_dispatch']=='HOLD'
    assert lane.io.key_reads==1 and result['http_attempts']==len(lane.io.peer.sent)
    if reason:
        assert result['stop']['reason']==reason and result['disposition']=='HOLD'
        assert result['tools']==int(fault=='late')
        assert result['evaluation']=='UNAVAILABLE'
        if fault in ('usage','timeout','lost'):
            assert result['combined_unresolved']==207360000 and result['combined_nusd']==217174000
        if fault=='over':
            assert result['combined_unresolved']>207360000
        if fault=='effort':
            assert result['settled_nusd']>0 and not result['unresolved_nusd']
        if fault=='object':
            assert result['stop']['detail']['field']=='tools[0].output_schema'
        if fault=='unknown':
            detail=result['models'][p.MODEL]['turns'][0]['generation']['echo']['issues'][0]
            assert detail['candidate']==response.compare.candidate_pin(p.PIN,'unseen_fixture_field')
            assert all(key not in canonical(result) for key in (b'unseen_fixture_field',b'never_persist'))
    else:
        assert result['evaluation']=='GRADED_PASS'
        assert result['http_attempts']==4 and result['tools']==1
        assert result['combined_unresolved']==p.PENDING and result['combined_nusd']==p.PRIOR+result['settled_nusd']
    with pytest.raises(Stop,match='ALREADY_USED'):
        lane.call('Run')


def test_revoke_at_intent(lane,monkeypatch):
    issued(lane)
    append=engine.ledger.Writer.add
    def revoke(writer,kind,**fields):
        append(writer,kind,**fields)
        if kind=='attempt' and fields['seq']==1:
            lane.book.revoke()
    monkeypatch.setattr(engine.ledger.Writer,'add',revoke)
    result=lane.call('Run')
    assert result['stop']['reason']=='REVOKED' and len(lane.io.peer.sent)==1
    assert result['combined_unresolved']==207360000


def test_numbered_refusal(lane,capsys):
    lane.io.balance='CONFLICT'
    with pytest.raises(Stop,match='BALANCE_CONFLICT'):
        lane.call('Refresh')
    out=capsys.readouterr().out
    assert 'Q13_FUNDS_LIMIT' in out and ' KST' in out and '13/13' in out
    assert not list(lane.book.root.iterdir())


class RecordedShape(prev.engine.sol.Witness):
    """Generate the two known Sol measurements, never a real receipt."""
    def send(self,path,body,cancelled):
        reply=super().send(path,body,cancelled)
        if len(self.sent)<3:
            return reply
        data=loads(reply.raw)
        if path==transport.COUNT:
            self.peer.tokens=data['input_tokens']=685
        else:
            data['usage'].update(output_tokens=49,total_tokens=734,output_tokens_details=dict(reasoning_tokens=0))
        return replace(reply,raw=canonical(data))


def test_windows_cold_chain(operator,monkeypatch,capsys):
    op=operator
    local=op.root.parent
    args=prev.previous.previous_install(op,monkeypatch)
    folder,owner,proof,history,stable,pair=args
    op.release['inherited']=prev.archive.source.inherited(*args)[1]
    op.clock.at=prev.SENT
    old=prev.retained.seed(op)
    op.clock.at=AT
    root13=local/p.parent.parent.ROOT
    security.create_private(root13)
    report=prev.archive.s313_replay.review(old,root13,dict(head=p.parent.PARENT,tree=p.parent.TREE))
    for name in ('Audit','Export'):
        prev.archive.s313_cli.publish(root13,name,report,lambda:None)
    op.io.key_reads=0
    op.io.prompts.clear()
    op.io.balance='ENFORCED 202701 0.50 REMAINING 0.494216'
    op.io.peer=RecordedShape()
    monkeypatch.syspath_prepend(str(prev.previous.SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    for m in (cli,prev.cli):
        monkeypatch.setattr(m,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setattr(cli.ledger,'Clock',lambda:op.clock)
    parent=prev.archive.source.parent
    monkeypatch.setattr(parent.history,'historical',lambda home,pin:(proof,history,stable))
    prev.write_pair(local)
    monkeypatch.setattr(Path,'home',lambda:local)
    for key,value in zip(('AICHEM_WEEK_USAGE','AICHEM_WEEK_COST','AICHEM_USAGE_CSV','AICHEM_COST_CSV',
                          'AICHEM_SHIFT_USAGE','AICHEM_SHIFT_COST'),
                         (*pair,local/'old-usage',local/'old-cost',*(local/k for k in p.week.NAMES))):
        monkeypatch.setenv(key,str(value))
    head,tree,pin='a'*40,'b'*40,digest('fixture')
    refs={}
    for mod,name,ref in [(cli,p.ROOT,(head,p.PARENT,tree)),
                         (prev.cli,p.parent.ROOT,(p.PARENT,p.parent.PARENT,p.TREE)),
                         (prev.archive.s313_cli,p.parent.parent.ROOT,
                          (p.parent.PARENT,p.parent.parent.PARENT,p.parent.TREE)),
                         (prev.cli.s312_cli,p.parent.previous.ROOT,
                          (p.parent.parent.PARENT,p.parent.previous.SOURCE_PARENT,p.parent.parent.TREE)),
                         (parent,p.parent.old.ROOT,
                          (p.parent.previous.PARENT,p.parent.old.PARENT,p.parent.previous.TREE))]:
        monkeypatch.setattr(mod,'REPO',local/(name+'-src'))
        refs[mod.REPO]=ref
    def git(command,**kwargs):
        ref=refs[Path(command[command.index('-C')+1])]
        return b'' if 'status' in command else ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    for action in ('Audit',*prev.cli.ACTIONS[1:]):
        prev.cli.execute(action,p.PARENT,p.TREE,pin)
    assert op.io.key_reads==1 and len(op.io.peer.sent)==4
    op.clock.at=NOW
    op.io.key_reads=0
    op.io.balance=BALANCE
    op.io.peer=response.Witness()
    capsys.readouterr()
    stamps=set()
    for name in ('Audit','Verify','Preflight','Audit'):
        cli.execute(name,head,tree,pin)
        output=capsys.readouterr().out
        assert all(k in output for k in (p.GAPS if name=='Preflight' else ['REAL_CALLS=0','NO_NEW_EXPORT']))
        stamps.add(output.split('SHA256=')[-1].strip())
    assert len(stamps)==1 and not (local/p.ANCHOR).exists() and not op.io.key_reads
    for action in cli.ACTIONS[1:]:
        cli.execute(action,head,tree,pin)
    assert len(op.io.peer.sent)==4 and op.io.key_reads==1 and 'COMPLETE' in capsys.readouterr().out
    root=local/p.parent.ROOT
    old_report,=root.glob('result-*.json')
    report,=(local/p.ROOT).glob('result-*.json')
    assert loads(report.read_bytes())['evaluation']=='GRADED_PASS'
    assert loads(old_report.read_bytes())['settled_nusd']==3132000
    assert prev.archive.source.stamp(folder)
    extra=root/'extra'
    security.write_new(extra,b'fixture')
    with pytest.raises(Stop,match='SOL_FILES'):
        cli.execute('Audit',head,tree,pin)
    extra.unlink()
    mirror=local/p.parent.ANCHOR/'e007'
    mirror.write_bytes(canonical(dict(body={},seal=digest({}))))
    with pytest.raises(Stop,match='AUDIT_CHANGED'):
        cli.execute('Preflight',head,tree,pin)


def test_windows_entry():
    ps=(prev.previous.SCRIPTS/'Invoke-B4B315.ps1').read_text(encoding='ascii')
    assert all(v in ps for v in (p.PIN,p.TEXT,p.PARENT,"$Action = 'Offline'",
               "@('Audit','Verify','Preflight')",'WaitForExit(15000)','REPORT_CHANGED'))
    assert 'AICHEM_SOL_USAGE' in ps and 'AICHEM_SHIFT_USAGE' in ps and 'AICHEM_WEEK_USAGE' in ps
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('me','me',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
    with pytest.raises(Stop,match='LOCAL_PATH'):
        exports.old.snapshot([Path('relative')])


def test_stale_preparation_and_declared_rights(lane,monkeypatch):
    original=lane.io.hidden
    def decline(prompt):
        return '?' if prompt.startswith(p.FACTS['rights']) else original(prompt)
    monkeypatch.setattr(engine.smoke_secret,'hidden',decline)
    with pytest.raises(Stop,match='ACCOUNT_CHANGED'):
        lane.call('Refresh')
    monkeypatch.setattr(engine.smoke_secret,'hidden',original)
    prev.previous.prepare(lane)
    lane.call('Adopt')
    path,row=lane.book.latest()
    row['obs']['facts']['rights']='?'
    path.write_bytes(canonical(dict(body=row,seal=digest(row))))
    with pytest.raises(Stop,match='PREPARATION_CHANGED'):
        lane.call('Issue')
    assert not lane.book.anchor.exists()


def test_incompatible_old_and_new_rules():
    tool=prev.data.turn()[1]
    request=engine.base.Question('S3','U2',p.MODEL,1024)
    try:
        wire=loads(request.build().create)
        tool['model']=p.MODEL
        tool['tools'][0]['unknown_example']=None
        echo=historical.echo(wire,tool,1)
        assert echo['rule']=='U2-ECHO-1' and echo['issues'][0]['field']=='tools[0].<extra>'
        assert echo['issues'][0]['observed']['count']==6 and echo['issues'][0]['expected']['count']==5
        assert response.declaration(wire,tool,1)['issues'][0]['code']=='UNKNOWN_FIELD'
        del tool['tools'][0]['unknown_example']
        tool['tools'][0]['output_schema']=None
        assert response.declaration(wire,tool,1)['applied']==['OUTPUT_SCHEMA']
        with pytest.raises(Stop,match='TURN'):
            prev.engine.sol._comparison(wire,tool,1)
        with pytest.raises(Stop,match='STATIC_MATRIX'):
            response.declaration(dict(wire,max_output_tokens=1023),tool,1)
    finally:
        request.conv.close()
