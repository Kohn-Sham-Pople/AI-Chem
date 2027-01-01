"""Generate both consumed chains with unchanged B3.8/B3.9 code. Never use a live install."""
from dataclasses import replace
from pathlib import Path
import sys

import pytest

import test_b4_s3_followup as parent
from ai_chem_agent import Stop, boundary_check, resume_check, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/windows'))
try:
    import s310_audit as audit
    import s310_cli as cli
    import s310_response as diagnostic
    import s310_exports as exports
finally:
    sys.path.pop(0)


@pytest.fixture(scope='module',autouse=True)
def isolated():
    with boundary_check.no_external_io():
        yield


class Extra(parent.lab.Replica):
    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        if path==transport.COUNT:
            self.peer.tokens = 489
            return replace(reply,raw=canonical(dict(object='response.input_tokens',input_tokens=489)))
        data = loads(reply.raw)
        data['tools'] = [dict(contracts.wire_tools([parent.b38.TOOL])[0],unknown_example=False)]
        data['usage'].update(output_tokens=15,total_tokens=504,output_tokens_details=dict(reasoning_tokens=0))
        return replace(reply,raw=canonical(data))


def generate(folder):
    sol = parent.legacy(folder)
    prior = dict(sol.prior,s3=parent.incident.audit(sol))
    root = folder/parent.p.ROOT
    security.create_private(root)
    binding = dict(lane='memory',prior=prior,policy=parent.p.PIN,
                   installation=parent.persistence.identity(root,True))
    for stage in parent.lab.STEPS:
        parent.lab.accept(root,binding,lambda:None,stage)
    clock = parent.Clock()
    book = parent.engine.Followup(root,binding,lambda:None,clock)
    parent.prepare(book,parent.observed(clock.at))
    book.issue(parent.yes)
    peer = Extra()
    result = parent.engine.run(book,parent.yes,peer)
    assert len(peer.sent)==2 and result['stop']['reason']=='TOOL_CHARGE_UNKNOWN'
    parent.cli.operator(book,'ExportAstraReport')
    clock.at += 86400
    return sol,book,digest(result),result['tip']


@pytest.fixture(scope='module')
def history(tmp_path_factory):
    return generate(tmp_path_factory.mktemp('history'))


def test_offline_chain(history,tmp_path):
    sol,book,report,tip = history
    output = tmp_path/audit.ROOT
    def run(create):
        result,stamps = audit.replay(sol,book,report,tip)
        def stable():
            audit.unchanged(sol,book,stamps)
        cli.publish(output,result,dict(test=True),stable,create)
        return result,stamps
    result,stamps = run(True)
    assert result['audit']=='PASS' and result['ranking']==result['s4']=='HOLD'
    assert result['s2']==dict(grade='PARTIAL',settled=6682000,held=2560000)
    assert result['sol']['grade']==result['astra']['grade']=='UNAVAILABLE'
    assert result['s3_http']==4 and result['counts']==result['generations']==2
    assert result['s3_local_tools']==result['s3_settled']==0
    assert result['astra']['reference']==4512000 and result['s3_hold']==102400000
    assert result['combined_unresolved']==104960000 and result['combined_exposure']==111642000
    assert result['paid_tool_use']=='UNVERIFIED' and result['external_bill']=='NOT_VERIFIED'
    files = {path.name:path.read_bytes() for path in output.iterdir()}
    assert run(True)==run(False)==(result,stamps)
    assert files=={path.name:path.read_bytes() for path in output.iterdir()}
    for ledger in (book,sol):
        assert ledger.used.exists()
        with pytest.raises(Stop,match='ALREADY_CLAIMED'):
            ledger.vacant()
    with pytest.raises(Stop,match='OBSERVATION_EXPIRED'):
        book.authority(True,4)


@pytest.mark.parametrize('fault,code',[
    ('body','APPROVAL_CHANGED'),('mirror','AUDIT_GAP'),('order','AUDIT_CHANGED'),
    ('hidden','AUDIT_GAP'),('duplicate','REPORT_MULTIPLE'),('missing','REPORT_MISSING'),
    ('report','REPORT_CONTENT'),('grant','APPROVAL_CHANGED'),('partial','PARTIAL_AUTHORITY'),
    ('revoked','REVOKED_CONFLICT'),('older','AUDIT_GAP'),('receipt','RECEIPT_CHANGED'),
    ('pin','REPORT_NAME'),('tip','ASTRA_BINDING'),('race','READ_CONFLICT')])
def test_preserve_damaged(tmp_path,fault,code,monkeypatch):
    sol,book,pin,tip = generate(tmp_path)
    path, = book.root.glob('astra-*.json')
    if fault in ('body','grant','report','receipt'):
        record = dict(body=book.log/'e006',grant=book.anchor/'grant',report=path,
                      receipt=book.root/'offline.json')[fault]
        record.write_bytes(record.read_bytes()+b' ')
    if fault=='order':
        (book.log/'e002').write_bytes((book.log/'e006').read_bytes())
    if fault=='mirror':
        (book.anchor/'e005').unlink()
    if fault=='older':
        (sol.log/'e003').unlink()
    if fault=='hidden':
        security.write_new(book.log/'e009',b'{}')
    if fault=='duplicate':
        security.write_new(book.root/'astra-other.json',path.read_bytes())
    if fault=='missing':
        path.unlink()
    if fault=='revoked':
        book.revoke()
    if fault=='partial':
        (book.anchor/'started').unlink()
    if fault=='pin':
        pin = digest('other')
    if fault=='tip':
        tip = digest('other')
    if fault=='race':
        replay = parent.engine.reconcile
        def mutate(b):
            result = replay(b)
            security.write_new(b.root/'later',b'{}')
            return result
        monkeypatch.setattr(parent.engine,'reconcile',mutate)
    with pytest.raises(Stop,match=code):
        audit.replay(sol,book,pin,tip)


@pytest.mark.parametrize('index,key,value,reason',[
    (0,'size',0,'REQUEST'),(1,'seq',True,'SEQUENCE'),(3,'tokens',488,'REQUEST'),
    (4,'model',parent.p.SOL,'REQUEST'),(5,'at',1,'TIME'),(6,'status',201,'HTTP'),
    (7,'reference_nusd',4512001,'REFERENCE'),(7,'echo',{},'DIAGNOSIS'),(8,'reason','other','STOP')])
def test_event_predicates(history,index,key,value,reason):
    book = history[1]
    auth = book.authority()
    rows = book.rows(auth)
    rows[index][key] = value
    with pytest.raises(Stop,match='ASTRA_'+reason):
        audit.verify_rows(rows,auth)


def test_utc_rollover():
    assert audit.times(1798649830)==dict(utc='2026-12-30T16:57:10+00:00',kst='2026-12-31T01:57:10+09:00')


def packet():
    data = dict(object='response',id='sample',status='completed',model=parent.p.ASTRA,
                tools=contracts.wire_tools([parent.b38.TOOL]),tool_choice='required',
                output=[dict(id='one',type='function_call',call_id='first',name=parent.b38.TOOL,arguments='{}')],
                service_tier='default',reasoning=dict(effort='medium'),
                usage=dict(input_tokens=489,output_tokens=15,total_tokens=504,
                           input_tokens_details=dict(cached_tokens=0,cache_write_tokens=0),
                           output_tokens_details=dict(reasoning_tokens=0)))
    image = dict(input_tokens=0,output_tokens=0,total_tokens=0,
                 input_tokens_details=dict(text_tokens=0,image_tokens=0),
                 output_tokens_details=dict(text_tokens=0,image_tokens=0))
    data.update(tool_usage=dict(web_search=dict(num_requests=0),image_gen=image))
    return data


def inspect(data):
    reply = transport.Reply(200,canonical(data),'local')
    result = diagnostic.inspect(reply,489)
    assert result['tool_calls']==result['followup_http']==0
    assert result['settlement']=='NOT_PERFORMED' and result['retained_nusd']==81920000
    return result


def test_isolated_scenarios():
    assert diagnostic.self_check()['rule']=='U2-OFFLINE-2'


@pytest.mark.parametrize('field,value,ok',[
    ('',None,True),('defer_loading',False,True),('defer_loading',True,False),
    ('defer_loading',None,False),('defer_loading',0,False),('async',False,False),
    ('allowed_callers',None,False),('output_schema',None,False),('secret_marker',None,False)])
def test_optional(field,value,ok):
    data = packet()
    if field:
        data['tools'][0][field] = value
    result = inspect(data)
    assert result["declaration"]["match"] is ok
    assert result["faults"]==([] if ok else ["DECLARATION"])
    assert result['evaluation']==('STRUCTURE_ONLY' if ok else 'HOLD')
    assert b'secret_marker' not in canonical(result)


@pytest.mark.parametrize('fault,expected',[
    ('tools','DECLARATION'),('choice','CHOICE'),('extra','DECLARATION'),('schema','DECLARATION'),
    ('paid','HOSTED_USAGE'),('output','OUTPUT'),('usage','USAGE'),('rate','RATE_SCOPE'),
    ('id','OUTPUT'),('cache','CACHE'),('argument','OUTPUT'),('count','TOKEN_SCOPE')])
def test_independent(fault,expected):
    data = packet()
    if fault in ('tools','usage'):
        del data[fault]
    if fault=='choice':
        data['tool_choice'] = 'none'
    if fault=='extra':
        data['tools'].append(dict(type='web_search'))
    if fault=='schema':
        data['tools'][0]['parameters']['required'] = ['secret_marker']
    if fault=='paid':
        data['tool_usage']['web_search']['num_requests'] = 1
    if fault=='output':
        data['output'][0]['type'] = 'web_search_call'
    if fault=='rate':
        data['service_tier'] = 'priority'
    if fault=='id':
        data['output'].append(dict(data['output'][0],id='next'))
    if fault=='cache':
        data['prompt_cache_retention'] = '12h'
    if fault=='argument':
        data['output'][0]['arguments'] = 'secret_marker'
    if fault=='count':
        data['usage'].update(input_tokens=488,total_tokens=503)
    result = inspect(data)
    assert expected in result['faults'] and result['evaluation']=='HOLD'
    assert b'secret_marker' not in canonical(result)
    if fault=='id':
        assert 'DUPLICATE_CALL_ID' in result['output']


def test_combined_diagnostics_no_raw():
    data = packet()
    data['tools'][0]['not_a_public_name'] = 'private_content'
    data['tools'][0]['parameters']['properties']['not_a_public_name'] = None
    data['output'][0]['type'] = 'private_content'
    data.update(tool_choice=None,tool_usage={},usage={},service_tier='unknown')
    result = inspect(data)
    assert set(result['faults'])=={'USAGE','RATE_SCOPE','DECLARATION','CHOICE','HOSTED_USAGE','OUTPUT'}
    assert [x['field'] for x in result['declaration']['issues']]==['LOCAL_1','LOCAL_1']
    for word in (b'not_a_public_name',b'private_content',b'get_available_resources'):
        assert word not in canonical(result)


@pytest.mark.parametrize('fault,reason',[
    ('missing','NO_EXPORT'),('incomplete','PAIR_INCOMPLETE'),('ok','ARITHMETIC_ONLY'),
    ('rounded','ROUNDED_USD'),('delta','AMOUNT_DIFFERENCE'),('extra','EXTRA_ITEM'),
    ('other','MULTIPLE_EXPORTS'),('cache','TOKEN_BREAKDOWN'),('source','SOURCE_SCOPE'),
    ('key','KEY_SCOPE'),('project','TARGET'),('model','MODEL_TIER'),('mixed','AGGREGATE'),
    ('month','CSV_GAP'),('organization','TARGET'),('output','TOKEN_BREAKDOWN'),
    ('negative','NEGATIVE_ADJUSTMENT'),('tier','MODEL_TIER')])
def test_astra_csv(history,monkeypatch,tmp_path,fault,reason):
    book = history[1]
    rows = book.rows(book.authority())
    at = rows[5]['at']
    event = dict(attempt=at,reply=at+1,usage=rows[7]['usage'],reference=rows[7]['reference_nusd'])
    monkeypatch.setattr(resume_check,'DATA',at//86400*86400)
    def edit(rows):
        header,row = rows[0],rows[-2]
        def set_value(k,v):
            row[header.index(k)] = v
        if 'model' in header:
            for name in ('input_tokens','input_text_tokens','input_uncached_tokens'):
                set_value(name,'489')
            for name in ('output_tokens','output_text_tokens'):
                set_value(name,'15')
            set_value('model',parent.p.ASTRA)
            if fault=='month':
                del rows[2]
            for case,k,v in [('mixed','num_model_requests','2'),('key','api_key_id','key-other999'),
                             ('tier','service_tier','priority'),('source','api_source','elsewhere'),
                             ('project','project_id','proj_other'),('model','model',parent.p.SOL),
                             ('cache','input_cached_tokens','1'),('output','output_tokens','16')]:
                if case==fault:
                    set_value(k,v)
        else:
            set_value('amount_value',dict(rounded='0.004512',delta='0.004512001',
                                          negative='-0.004512000').get(fault,'0.004512000'))
            if fault=='extra':
                set_value('line_item','other')
            if fault=='organization':
                set_value('organization_id','org-other')
    if fault!='missing':
        (tmp_path/'completions_usage_one.csv').write_bytes(resume_check.export(False,edit))
    if fault not in ('missing','incomplete'):
        (tmp_path/'cost_one.csv').write_bytes(resume_check.export(True,edit))
    if fault=='other':
        (tmp_path/'cost_two.csv').write_bytes(resume_check.export(True,edit))
    result = exports.optional(tmp_path,event,book.prior)
    assert result['status']==reason and result['attribution']=='UNVERIFIED'
    assert result['settlement']=='NOT_PERFORMED' and resume_check.KEY.encode() not in canonical(result)
    if fault=='delta':
        assert result['delta_nusd']==1


@pytest.mark.parametrize('fault',['acl','race','collision','partial'])
def test_no_replacement(tmp_path,fault):
    folder = tmp_path/'private'
    security.create_private(folder)
    def stable():
        if fault=='race' and len(list(folder.iterdir())):
            raise Stop('CONFLICT')
    if fault=='acl':
        folder.chmod(0o755)
    if fault in ('collision','partial'):
        security.write_new(folder/('s3-audit.json' if fault=='collision' else 'receipt.json'),b'old')
    saved = list(folder.iterdir())
    with pytest.raises(Stop):
        cli.publish(folder,{},dict(test=True),stable,True)
    assert list(folder.iterdir())==saved
    assert all(path.read_bytes()==b'old' for path in saved)


@pytest.mark.parametrize('location',['declaration','choice','both'])
def test_distinguish_parent_charge_sites(location):
    data = packet()
    if location!='choice':
        data['tools'][0]['unknown_sixth'] = False
    if location!='declaration':
        data['tool_choice'] = None
    reply = transport.Reply(200,canonical(data),'fixture')
    with pytest.raises(Stop,match='^TOOL_CHARGE_UNKNOWN$'):
        parent.engine.billing(reply,data,parent.p.ASTRA,set())
    result = inspect(data)
    assert result['declaration']['match']==(location=='choice')
    assert result['choice']['match']==(location=='declaration')
    assert result['cost_evidence']=='INSUFFICIENT'


def test_windows_wrapper_keeps_stages_separate():
    text = (Path(cli.__file__).parent/'Invoke-B4B310Offline.ps1').read_text(encoding='ascii')
    assert "@('Audit','Verify')" in text and 'WaitForExit(15000)' in text
    assert 's310_cli.py' in text and '-I -S -B -X utf8' in text
    assert '$ReportPin' in text and '$TipPin' in text
    assert 'AstraRun' not in text and 'S3Run' not in text and 'API_KEY' not in text


def test_acl_owner_rights_not_granted():
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('local','local',[(0,3,security.FULL,'local'),
                           (0,3,security.FULL,'S-1-3-4')],True,True,True)


def test_changed_count_with_matching_reservation(history):
    book = history[1]
    auth = book.authority()
    rows = book.rows(auth)
    rows[3]['tokens'] = rows[4]['input_count'] = 488
    with pytest.raises(Stop,match='ASTRA_COUNT'):
        audit.verify_rows(rows,auth)
