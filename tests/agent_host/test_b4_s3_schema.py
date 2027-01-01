"""Offline Sol declaration, spent installation and separate Windows receipt."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import test_b4_s3_adoption as prior
from test_b4_s3_adoption import operator

from ai_chem_agent import Stop, boundary_check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

sys.path.insert(0,str(prior.SCRIPTS))
try:
    import s313_cli as cli
    import s313_policy as p
    import s313_replay as audit
    import s313_sol as sol
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def isolated():
    with boundary_check.no_external_io():
        yield


@pytest.fixture(scope='module')
def static_request():
    q = sol.base.Question('S3','U2',sol.SOL,1024)
    try:
        pair = q.build()
        assert pair.binding==p.policy()['request']['first']
        return pair.create
    finally:
        q.conv.close()


def observe(raw,data,seq=1):
    request = loads(raw)
    reply = sol.transport.Reply(200,canonical(data),'fixture')
    echo = sol.diagnose(reply,data,request,seq,561,set())[0]
    assert raw==sol.base.wire(request) and reply.raw==canonical(data)
    return echo


def turn():
    data = prior.parent.turn()[1]
    data['tools'][0]['output_schema'] = None
    return data


@pytest.mark.parametrize('null',[False,True])
@pytest.mark.parametrize('defer',[False,True])
@pytest.mark.parametrize('callers',[False,True])
def test_exact_defaults(static_request,null,defer,callers):
    data = turn()
    tool = data['tools'][0]
    if not null:
        del tool['output_schema']
    if defer:
        tool['defer_loading'] = False
    if callers:
        tool['allowed_callers'] = ['direct']
    echo = observe(static_request,data)
    assert echo['rule']=='U2-SOL-4' and not echo['issues'] and not echo['billing_faults']
    assert echo['fields']['OUTPUT_SCHEMA']==dict(present=null,accepted_default=null,
                                                  kind='NULL' if null else 'MISSING',count=None)
    assert len(echo['applied'])==sum([null,defer,callers])
    old = prior.parent.inspect(loads(static_request),data)
    assert old['rule']=='U2-SOL-3' and bool(old['issues'])==null


@pytest.mark.parametrize('value',[{},[],0,False,True,1,'null',{'type':'object'}])
def test_not_null(static_request,value):
    data = turn()
    data['tools'][0]['output_schema'] = value
    echo = observe(static_request,data)
    assert echo['first_failure']==dict(code=audit.ERROR,stage='declaration',field=sol.SCHEMA,
                                        observed=sol.legacy.describe(value)['kind'])
    assert echo['billing_faults']==[audit.ERROR] and not echo['applied']


@pytest.mark.parametrize('field,value',[
    ('type','custom'),('name','other'),('strict',1),('description','other'),
    ('defer_loading',0),('allowed_callers',['programmatic']),('async',False),
    ('parameters',{'type':'object'}),('private_unknown','private_value')])
def test_changed_declaration(static_request,field,value):
    data = turn()
    data['tools'][0][field] = value
    echo = observe(static_request,data)
    assert echo['issues'] and echo['billing_faults'] and 'OUTPUT_SCHEMA' not in echo['applied']
    assert 'private_' not in str(echo) and 'candidate' not in str(echo)


def test_multiple_errors_redacted(static_request):
    data = turn()
    data['tools'][0]['parameters']['private_nested'] = 'private_text'
    data['tools'][0].update(output_schema={},private_name='private_content')
    del data['usage']
    data.update(tool_choice='none',store=True)
    echo = observe(static_request,data)
    assert len(echo['issues'])==3 and 'private_' not in str(echo)
    assert 'USAGE_MISSING' in echo['billing_faults'] and 'CHOICE' in echo['billing_faults']
    assert echo['evaluation_faults']==['STORE']
    assert {v['path'] for v in echo['issues']}=={
        'tools[0].parameters.<extra>',sol.SCHEMA,'tools[0].<extra>'}


@pytest.mark.parametrize('fault',['tool','multiple','model','choice','nested','call','other_turn'])
def test_wrong_context(static_request,fault):
    data = turn()
    if fault=='tool':
        data['tools'] = {'output_schema':None}
    if fault=='multiple':
        data['tools'] *= 2
    if fault=='model':
        data['model'] = 'other'
    if fault=='choice':
        data['tool_choice'] = 'auto'
    if fault=='nested':
        data['tools'][0]['parameters']['output_schema'] = None
    if fault=='call':
        data['output'][0]['output_schema'] = None
    if fault=='other_turn':
        static_request = sol.base.wire(dict(loads(static_request),tools=[],tool_choice='none'))
    echo = observe(static_request,data,3 if fault=='other_turn' else 1)
    assert echo['billing_faults']


@pytest.mark.parametrize('field',['model','tools','max_output_tokens'])
def test_request_is_pinned(static_request,field):
    data = turn()
    request = loads(static_request)
    if field=='tools':
        request[field][0]['output_schema'] = None
    else:
        request[field] = 'changed'
    with pytest.raises(Stop,match='STATIC_MATRIX|TURN'):
        observe(sol.base.wire(request),data)


@pytest.mark.parametrize('fault,reason,stage,field',[
    ('schema',audit.ERROR,'declaration',sol.SCHEMA),
    ('missing','USAGE_MISSING','billing','usage'),
    ('unknown','USAGE_INVALID','billing','usage'),
    ('over','OVER_LIMIT','billing','usage'),
    ('cache','CACHE_TTL','billing','prompt_cache_options.ttl'),
    ('paid','HOSTED_WEB_NONZERO','billing','tool_usage'),
    ('call','CALL_ID_REUSE','structure','output.function_call.call_id'),
    ('arguments','FUNCTION_ARGUMENTS','structure','output.function_call.arguments'),
    ('duplicate','BAD_JSON','response','body'),
    ('rate','RATE_LIMIT','response','http.status'),
    ('timeout','TIMEOUT','transport','generation'),
    ('second','TURN_TWO_TOOL','structure','output'),
    ('effort','EFFORT','evaluation','reasoning.effort')])
def test_memory_faults(tmp_path,monkeypatch,fault,reason,stage,field):
    send = sol.Witness.send
    def faulted(self,*args):
        reply = send(self,*args)
        if len(self.sent)!=(4 if fault=='second' else 2):
            return reply
        data = loads(reply.raw)
        if fault=='schema':
            data['tools'][0]['output_schema'] = {}
        elif fault=='missing':
            del data['usage']
        elif fault=='unknown':
            data['usage']['private_cost'] = 5
        elif fault=='over':
            data['usage'].update(output_tokens=2000,total_tokens=2561)
        elif fault=='cache':
            data['prompt_cache_options'] = dict(ttl='12h')
        elif fault=='paid':
            data['tool_usage']['web_search']['num_requests'] = 1
        elif fault=='call':
            data['output'][0]['call_id'] = data['id']
        elif fault=='arguments':
            data['output'][0]['arguments'] = '{"private_arg":true}'
        elif fault=='duplicate':
            marker = b'"output_schema":null'
            assert marker in reply.raw
            return replace(reply,raw=reply.raw.replace(marker,marker+b','+marker))
        elif fault=='rate':
            return replace(reply,status=429,raw=b'{}')
        elif fault=='timeout':
            raise TimeoutError
        elif fault=='second':
            data['output'] = turn()['output']
        elif fault=='effort':
            data['reasoning']['effort'] = 'high'
        return replace(reply,raw=canonical(data))
    monkeypatch.setattr(sol.Witness,'send',faulted)
    report,rows = sol._exercise(tmp_path,sol._Session)
    stop = report['stop']
    assert stop['reason']==stop['detail']['code']==reason
    assert stop['detail']['stage']==stage and stop['detail']['field']==field
    assert report['http_attempts']==(4 if fault=='second' else 2)
    assert report['tools']==int(fault=='second') and report['disposition']=='HOLD'
    assert not list(tmp_path.iterdir()) and 'private_' not in str(rows)
    if fault=='over':
        assert report['unresolved_nusd']==21122000
    elif fault=='effort':
        assert report['settled_nusd']==1272000
    else:
        assert report['unresolved_nusd']==20480000


def seed(op):
    op.release.update(head=p.PARENT,tree=p.TREE)
    cli.archive.acceptance(op.root,op.release,lambda:None,True)
    op.io.peer = sol.Witness()
    prior.authorize_fixture(op)
    assert op.call('Run')==op.call('Export')
    return op.book()


def test_separate_scopes_and_repeat(operator):
    book = seed(operator)
    root = book.root.parent/p.ROOT
    security.create_private(root)
    state = cli.s39_incident.snapshot(book)
    release = dict(head='a'*40,tree='b'*40)
    report = audit.review(book,root,release)
    assert audit.review(book,root,release)==report
    original = report['historical']
    assert original['spent'] and original['http']==2 and original['tools']==0
    assert original['grade']=='UNAVAILABLE' and original['original_stop']['detail']==audit.DETAIL
    assert report['derived']['original_response']=='NOT_REEVALUABLE'
    assert report['synthetic']['legacy']['disposition']=='HOLD'
    assert report['synthetic']['candidate']==dict(http=4,tools=1,turns=2,
        grade='GRADED_PASS',settled_nusd=6648000,held_nusd=0,disposition='COMPLETE')
    assert original['nusd']==dict(previous_pending=104960000,new_pending=20480000,
        previous_settled=6682000,new_settled=0,pending=125440000,settled=6682000,exposure=132122000,
        reference_only=1272000,released=0,external_bill='NOT_VERIFIED')
    assert report['real_calls']==report['operational_budget']==0 and not report['authorization']
    for action in cli.ACTIONS*2:
        cli.publish(root,action,report,lambda:None)
    assert cli.s39_incident.snapshot(book)==state and len(operator.io.peer.sent)==2
    with pytest.raises(Stop,match='ALREADY_USED'):
        operator.call('Run')
    with pytest.raises(Stop,match='ALREADY_CLAIMED'):
        operator.call('Issue')


@pytest.mark.parametrize('fault',['head','tree','receipt','revoked','used','started','grant','decision',
                                   'log','mirror','missing','report','duplicate','moved'])
def test_changed_or_missing_install(operator,fault):
    book = seed(operator)
    path = next(book.root.glob('result-*.json'))
    if fault in ('head','tree'):
        book.binding[fault] = 'e'*40
    elif fault=='receipt':
        (book.root/'receipt.json').write_bytes(b'{}')
    elif fault=='revoked':
        cli.s3_book.revoke(book.anchor,book.identity,book.clock)
    elif fault in ('used','started'):
        (book.used if fault=='used' else book.log/'started').unlink()
        with pytest.raises(Stop,match='^SOL_CONSUMPTION_MISSING$'):
            audit.consumed(book)
        return
    elif fault=='grant':
        (book.anchor/'grant').write_bytes(b'{}')
    elif fault=='decision':
        book.decision_path(book.latest()[1]).unlink()
    elif fault=='log':
        (book.log/'e007').write_bytes((book.log/'e003').read_bytes())
    elif fault=='mirror':
        (book.anchor/'e007').write_bytes((book.anchor/'e003').read_bytes())
    elif fault=='missing':
        path.unlink()
    elif fault=='report':
        value = loads(path.read_bytes())
        value['models'][sol.SOL]['turns'][0]['generation']['echo']['applied'] = ['OUTPUT_SCHEMA']
        path.write_bytes(canonical(value))
    elif fault=='duplicate':
        (book.root/'result-other.json').write_bytes(path.read_bytes())
    else:
        import shutil
        original = book.root.rename(book.root.with_name('moved'))
        shutil.copytree(original,book.root)
    with pytest.raises(Stop):
        audit.consumed(book)


@pytest.mark.parametrize('fault',['echo','reference','count','http','price','shape','stop','binding'])
def test_resealed_rows_cannot_change_incident(tmp_path,fault):
    _,rows = sol._exercise(tmp_path,sol.original.Session)
    auth = dict(issued=1800000000,end=1800000900)
    audit.verify_rows(rows,auth)
    if fault=='echo':
        rows[7]['echo']['fields']['OUTPUT_SCHEMA']['accepted_default'] = True
    elif fault=='reference':
        rows[7]['reference_nusd'] = 0
    elif fault=='count':
        rows[3]['tokens'] = 560
    elif fault=='http':
        rows[6]['status'] = 429
    elif fault=='price':
        rows[4]['reserved'] = 0
    elif fault=='shape':
        rows[1]['other'] = None
    elif fault=='stop':
        rows[8]['detail']['stage'] = 'declaration'
    else:
        rows[0]['binding']['create'] = 'e'*64
    with pytest.raises(Stop):
        audit.verify_rows(rows,auth)


@pytest.mark.parametrize('field',['settled_nusd','combined_nusd','previous_unresolved_nusd',
                                   'unresolved_nusd','previous_settled_nusd','combined_unresolved'])
def test_no_reference_debit_or_release(field):
    totals = dict(previous_unresolved_nusd=104960000,previous_settled_nusd=6682000,
                  settled_nusd=0,unresolved_nusd=20480000,prior_nusd=111642000,
                  combined_nusd=132122000,combined_unresolved=125440000)
    totals[field] += 1272000
    with pytest.raises(Stop,match='SOL_TOTALS'):
        audit.accounting(totals)


def test_collision_and_acl(tmp_path):
    root = tmp_path/p.ROOT
    security.create_private(root)
    report = dict(installation=cli.persistence.identity(root,True),release={})
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('user','user',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
    def race():
        raise Stop('READ_CONFLICT')
    with pytest.raises(Stop,match='READ_CONFLICT'):
        cli.publish(root,'Audit',report,race)
    assert not list(root.iterdir())
    cli.publish(root,'Audit',report,lambda:None)
    security.write_new(root/'sol-review.json',b'{}')
    with pytest.raises(Stop,match='EXPORT_CONFLICT'):
        cli.publish(root,'Export',report,lambda:None)
    assert (root/'sol-review.json').read_bytes()==b'{}'
    with pytest.raises(Stop,match='AUDIT_FILES'):
        security.write_new(root/'extra',b'{}')
        cli.publish(root,'Audit',report,lambda:None)


def test_windows_offline():
    text = (prior.SCRIPTS/'Invoke-B4B313Offline.ps1').read_text(encoding='ascii')
    assert p.PARENT in text and p.ROOT+'-src' in text and 'AI-Chem-B4-B3-6' in text
    assert 'venv.sha256' in text and 'WaitForExit(15000)' in text and '-I -S -B -X utf8' in text
    assert "'Audit','Verify','Export','Compare'" in text and 's313_cli.py' in text
    assert not set(cli.ACTIONS).intersection(prior.cli.ACTIONS)-{'Export'}
    assert all(name not in text for name in ('Issue','Run','Adopt','OPENAI_API_KEY'))


def test_four_cold_opens(operator,monkeypatch,capsys):
    op = operator
    local = op.root.parent
    args = prior.previous_install(op,monkeypatch)
    folder,owner,proof,history,stable,pair = args
    op.release['inherited'] = cli.archive.inherited(*args)[1]
    book = seed(op)
    before = cli.s39_incident.snapshot(book)
    monkeypatch.syspath_prepend(str(prior.SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    monkeypatch.setattr(cli,'os',SimpleNamespace(name='nt',environ={'LOCALAPPDATA':str(local)}))
    monkeypatch.setattr(cli,'REPO',local/(p.ROOT+'-src'))
    parent = cli.archive.parent
    monkeypatch.setattr(parent,'REPO',local/(p.prior.old.ROOT+'-src'))
    source = local/(p.prior.ROOT+'-src')
    monkeypatch.setattr(cli.archive,'__file__',str(source/'scripts/windows/s312_archive.py'))
    for key,value in zip(('AICHEM_WEEK_USAGE','AICHEM_WEEK_COST','AICHEM_USAGE_CSV','AICHEM_COST_CSV'),
                         (*pair,local/'old-usage',local/'old-cost')):
        monkeypatch.setenv(key,str(value))
    monkeypatch.setattr(parent.history,'historical',lambda home,pin:(proof,history,stable))
    head,tree,pin = 'a'*40,'b'*40,digest('fixture')
    refs = {cli.REPO:(head,p.PARENT,tree),source:(p.PARENT,p.prior.SOURCE_PARENT,p.TREE),
            parent.REPO:(p.prior.PARENT,p.prior.old.PARENT,p.prior.TREE)}
    def git(command,**kwargs):
        ref = refs[Path(command[command.index('-C')+1])]
        return b'' if 'status' in command else ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    for name in ('Issue','Adopt','Run','Reconcile','Revoke'):
        with pytest.raises(Stop,match='ENTRY'):
            cli.execute(name,head,tree,pin)
    for action in cli.ACTIONS:
        cli.execute(action,head,tree,pin)
        assert 'REAL_CALLS=0' in capsys.readouterr().out
    assert before==cli.s39_incident.snapshot(book) and len(op.io.peer.sent)==2
    assert op.io.key_reads==1 and cli.archive.stamp(folder)
    refs[source] = (p.prior.SOURCE_PARENT,p.prior.PARENT,p.TREE)
    with pytest.raises(Stop,match='SOURCE_CHANGED'):
        cli.execute('Compare',head,tree,pin)
