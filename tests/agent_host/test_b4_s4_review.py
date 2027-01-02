"""Disposable synthetic S3 installs and the published S4 memory-only path."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import sys

import pytest
import test_b4_s3_astra as last
from test_b4_s3_adoption import operator
from ai_chem_agent import Stop, boundary_check, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

prev = last.prev
p = last.p
data = prev.data
sys.path.insert(0,str(prev.previous.SCRIPTS))
try:
    import s316_cli as cli
    import s316_history as history
    import s316_matrix as matrix
    import s316_gate as gate
    import s316_csv as exports
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def closed(request):
    if request.node.name=="test_network_and_cross_session":
        yield
        return
    with boundary_check.no_external_io():
        yield


class Astra(last.response.Witness):
    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        raw = loads(reply.raw)
        n,out,reasoning = (489,15,0) if len(self.sent)<=2 else (629,59,6)
        if path==transport.COUNT:
            self.peer.tokens = raw['input_tokens'] = n
        else:
            raw['usage'].update(output_tokens=out,total_tokens=n+out,
                                output_tokens_details=dict(reasoning_tokens=reasoning))
        return replace(reply,raw=canonical(raw))


def legacy(op,local,monkeypatch):
    # Recreate the first two journals once in their original memory lanes, before
    # replaying the later operator entry points against a closed synthetic pipe.
    early = data.b310
    prior = op.release['prior']
    for row,source in zip(prior['history'],early.parent.s2()['history']):
        row.update(held=source['held'],grade=source['grade'])
    monkeypatch.setattr(early.parent.Clock,'at',prior['astra']['attempt'])
    sol,astra,ref,tip = early.generate(local)
    audit,seals = early.audit.replay(sol,astra,ref,tip)
    h = history.s311_history
    folder = local/early.audit.ROOT
    early.cli.publish(folder,audit,dict(head=h.PARENT,tree=h.TREE),lambda:None,True)
    pin = sha256((folder/'s3-audit.json').read_bytes())
    _,stamp = h.sealed(folder,pin)
    prior.update(s3=astra.prior['s3'],astra=audit['astra'],audit=stamp)
    def stable():
        early.audit.unchanged(sol,astra,seals)
    return pin,stable


def test_cold_export_and_reopen(operator,monkeypatch,capsys):
    op = operator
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
    root13 = local/p.parent.parent.ROOT
    security.create_private(root13)
    report = prev.archive.s313_replay.review(old,root13,dict(head=p.parent.PARENT,tree=p.parent.TREE))
    for name in ('Audit','Export'):
        prev.archive.s313_cli.publish(root13,name,report,lambda:None)
    monkeypatch.syspath_prepend(str(prev.previous.SCRIPTS))
    import s2_actions
    monkeypatch.setattr(s2_actions,'operator',lambda:owner)
    for module in (cli,last.cli,prev.cli):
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
    for mod,name,ref in [(cli,gate.ROOT,(head,gate.PARENT,tree)),
                         (last.cli,p.ROOT,(gate.PARENT,p.PARENT,gate.TREE)),
                         (prev.cli,p.parent.ROOT,(p.PARENT,p.parent.PARENT,p.TREE)),
                         (prev.archive.s313_cli,p.parent.parent.ROOT,
                          (p.parent.PARENT,p.parent.parent.PARENT,p.parent.TREE)),
                         (prev.cli.s312_cli,p.parent.previous.ROOT,
                          (p.parent.parent.PARENT,p.parent.previous.SOURCE_PARENT,p.parent.parent.TREE)),
                         (parent,p.parent.old.ROOT,
                          (p.parent.previous.PARENT,p.parent.old.PARENT,p.parent.previous.TREE))]:
        monkeypatch.setattr(mod,'REPO',local/(name+'-src'))
        refs[mod.REPO] = ref
    def git(command,**kwargs):
        ref = refs[Path(command[command.index('-C')+1])]
        return b'' if 'status' in command else ' '.join(ref).encode()
    monkeypatch.setattr(cli.subprocess,'check_output',git)
    for module,release,version,peer,balance in (
            (prev.cli,p.PARENT,p.TREE,last.RecordedShape(),'0.494216'),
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
    root = local/gate.ROOT
    def snapshot():
        return {path:sha256(path.read_bytes()) for path in local.rglob('*')
                if path.is_file() and root not in path.parents}
    original = snapshot()
    def invoke(action):
        cli.execute(action,head,tree,pin)
        return capsys.readouterr().out
    first = invoke('Export')
    assert 'S3=PARTIAL ATTEMPTS=5 EXPOSURE=147158000 CSV=NO_NEW_EXPORT' in first
    monkeypatch.setattr(matrix,'rehearsal',lambda:pytest.fail('second rehearsal'))
    assert invoke('Verify').split('SHA256=')[-1]==first.split('SHA256=')[-1]
    assert invoke('Export')==first
    assert snapshot()==original and not op.io.key_reads
    summary = loads((root/'s3-audit.json').read_bytes())
    assert summary['combined']==dict(exposure=147158000,pending=125440000,settled=21718000,
                                     released_prior=0,unresolved=4)
    assert summary['tools']==2 and summary['http']==14 and summary['wrong']==0
    assert summary['models'][history.SOL]==dict(attempts=3,completed=1)
    assert summary['events'][-1]['turns'][1]['usage']['reasoning']==6
    assert summary['events'][1]['reference_only']==summary['events'][-1]['turns'][0]['amount']
    assert summary['events'][1]['sixth_field']=='UNKNOWN'
    for fault in ('duplicate','pending','clock','hidden'):
        altered = deepcopy(summary['events'])
        if fault=='duplicate':
            altered[4]['tip'] = altered[3]['tip']
        elif fault=='pending':
            altered[1]['held'] -= 1
        elif fault=='clock':
            altered[4]['first_http'] = 0
        else:
            altered[4]['attempts'] += 1
        with pytest.raises(Stop):
            history.aggregate(altered,prior['history'])
    for path in [root/'s3-audit.json',root/'receipt.json',root/'s4-rehearsal.json',root/'s4-entry.json',
                 next(root.glob('review-*'))]:
        raw = path.read_bytes()
        path.write_bytes(raw+b' ')
        with pytest.raises(Stop):
            invoke('Verify')
        path.write_bytes(raw)
    anchor = local/p.ANCHOR
    mirror = anchor/'e007'
    mirror.write_bytes(canonical(dict(body={},seal=digest({}))))
    with pytest.raises(Stop,match='AUDIT_CHANGED'):
        invoke('Export')


def baseline():
    prior = last.scope()
    for row,source in zip(prior['history'],data.b310.parent.s2()['history']):
        row.update(held=source['held'],grade=source['grade'])
    events = [dict(at=x,complete=x) for x in (
        prior['s3']['attempt'],prior['astra']['attempt'],prior['sample']['attempt'],
        prior['success']['attempt'],last.AT+1000)]
    return dict(events=events,audit_pass=True),prior


def test_model_and_stage_and_month():
    report,prior = baseline()
    rows = gate.artifacts()
    now = report['events'][-1]['at']
    plans = gate.project(report,prior,rows,now)
    assert plans['prior']==dict(utc_month='202701',kst_day=gate.day(now),clear_window=True,
                                daily=245760000,month=409600000,campaign=898560000)
    assert plans['internal_headroom']==90400000 and plans['provider_balance']=='UNKNOWN'
    assert all(plans[k] is False for k in ('contract_eligible','budget_eligible','live_eligible'))
    flat = plans['scenarios']['flat_2048']
    for name,delta in [('SOL',32480000),('ASTRA',401120000),('SOL_ASTRA',524000000)]:
        assert flat[name]['shortfall']['month']==delta
    assert flat['SOL_ASTRA']['shortfall']['stage']==114400000
    sizes = plans['scenarios']['replica']
    assert [v['values']['stage'] for v in sizes.values()]==[767232000,691200000,138240000,552960000]
    assert [v['http'] for v in sizes.values()]==[48,24,12,12]
    assert [v['tools'] for v in sizes.values()]==[16,8,4,4]
    assert all(sizes[k]['scope']=='SUBSET_ONLY' for k in list(sizes)[1:])
    assert sizes['ALL']['cumulative']==dict(zip(gate.MODELS,[9472000,69724000,262246000,1049432000]))
    assert sizes['ALL']['shortfall'][history.SOL]==172246000
    assert sizes['ALL']['shortfall'][history.ASTRA]==689432000
    assert plans['scenarios']['smoke_8192']['ALL']['values']['request']==204800000
    for options in plans['scenarios'].values():
        for option in options.values():
            assert not option['live_eligible'] and not option['budget_eligible']
            assert set(gate.BLOCKS)<=set(option['blocks'])
    feb = gate.project(report,prior,rows,now+32*86400)
    assert feb['prior']['month']==feb['prior']['daily']==0
    assert feb['prior_models']==plans['prior_models']
    assert feb['scenarios']['replica']['ASTRA']['shortfall']['month']==52960000
    assert not feb['scenarios']['flat_2048']['SOL']['live_eligible']
    with pytest.raises(Stop,match='CLOCK_REVERSED'):
        gate.project(report,prior,rows,now-1)


@pytest.mark.parametrize('limit',[5000000,45000000,90000000,360000000,500000000,204800000,5000000000])
@pytest.mark.parametrize('delta',[-1,0,1])
def test_nano(limit,delta):
    assert gate.difference(limit+delta,limit)==max(delta,0)


def test_calendar_and_pins():
    stamp = last.AT
    ledger = [(stamp,100)]
    midnight = (gate.day(stamp)+1)*86400-9*3600
    assert gate.period(ledger,midnight-1)['daily']==100
    assert gate.period(ledger,midnight)['daily']==0
    start = gate.key_limit.month_window('202702')[0]
    assert not gate.period(ledger,start-1)['clear_window']
    assert gate.period([(start-26*3600,1)],start)['month']==1
    assert gate.period([(start-26*3600-1,1)],start)['month']==0
    for key in ('authority','real_calls','grade','order','extra'):
        rows = gate.artifacts()
        if key in rows:
            rows[key] = 1
        elif key=='grade':
            rows['rows'][-1]['grade']='LIVE_PASS'
        elif key=='extra':
            rows['rows'].append(rows['rows'][0])
        else:
            rows['rows'].reverse()
        with pytest.raises(Stop,match='REHEARSAL_MATRIX'):
            gate.plans(rows)


@pytest.mark.parametrize('fault,stop,attempts',[
    ('429','RATE_LIMIT',2),('timeout','timeout',1),('missing','USAGE_UNKNOWN',2),
    ('usage','USAGE_LIMIT',2),('hosted','INCOMPATIBLE',2),
    ('input','INPUT_LIMIT',1),('growth','COUNT_CHANGED',3),
    ('tool','TOOL_ARGUMENTS',2),('args','TOOL_ARGUMENTS',2),
    ('foreign_record','TOOL_ARGUMENTS',4),('echo','TOOL_ECHO',2),
    ('refusal','REFUSAL',6),('repeat','CROSS_SESSION_ID',3),
    ('reference','ANSWER_BINDING',6),('unapproved','ANSWER_BINDING',6)])
def test_abort_without_retry(monkeypatch,fault,stop,attempts):
    original = matrix.wire.Replica.send
    sent = []
    def send(self,path,body,*args):
        reply = original(self,path,body,*args)
        sent.append(reply.request_id)
        if len(sent)!=attempts:
            return reply
        raw = loads(reply.raw)
        if fault=='timeout':
            raise TimeoutError('timeout')
        if fault=='429':
            return replace(reply,status=429,raw=canonical(dict(error=dict(code='rate_limit_exceeded'))))
        if fault=='repeat':
            return replace(reply,request_id=sent[0])
        if fault=='missing':
            raw.pop('usage')
        elif fault=='usage':
            raw['usage'].update(input_tokens=2049,total_tokens=2177)
        elif fault=='hosted':
            raw['tool_usage']={'unknown':1}
        elif fault=='echo':
            raw['tools']=[]
        elif fault in ('input','growth'):
            raw['input_tokens']=8193 if fault=='input' else 2048
        elif fault=='tool':
            raw['output'][-1]['name']='inspect_results'
        elif fault in ('args','foreign_record'):
            raw['output'][-1]['arguments']='{"record_ref":"other"}'
        else:
            part = raw['output'][-1]['content'][0]
            if fault=='refusal':
                part['type']='refusal'
            else:
                answer = loads(part['text'])
                if fault=='reference':
                    answer['evidence_refs']=['ev_'+'a'*32]
                else:
                    answer['answer_kind']='RESULTS'
                part['text']=canonical(answer).decode()
        return replace(reply,raw=canonical(raw))
    monkeypatch.setattr(matrix.wire.Replica,'send',send)
    with pytest.raises(TimeoutError if fault=='timeout' else Stop,match=stop):
        matrix.session(history.SOL,'S2',set())
    assert len(sent)==attempts


@pytest.mark.parametrize('case,changed',[('R1',dict(collector='PASS')),('S2',dict(execution='PASS')),
                                         ('S2',dict(scope='HISTORICAL_SUMMARY')),
                                         ('R1',dict(scientific_gate='VERIFIED'))])
def test_no_scope_transfer(case,changed):
    sample = next(r['observations'] for r in gate.artifacts()['rows'] if r['case']==case and 'observations' in r)
    with pytest.raises(Stop,match='SCOPE'):
        matrix.scope(case,dict(sample,metrics=[],**changed))


def test_network_and_cross_session(monkeypatch):
    def connect(*args):
        sys.audit("socket.connect",None,"fixture")
    monkeypatch.setattr(matrix.wire.Replica,'send',connect)
    with pytest.raises(Stop,match='SIDE_EFFECT'):
        matrix.rehearsal()
    with pytest.raises(Stop,match='CROSS_SESSION_ID'):
        matrix.remember({'prior_call_id'},'prior_call_id')


def additions():
    u,c = last.extended()
    u.append(dict(u[-2],model=history.ASTRA,input_tokens=1118,input_text_tokens=1118,
                  input_uncached_tokens=1118,output_tokens=74,output_text_tokens=74))
    c[-1]['amount_value']='0.015036000'
    events = [dict(model=model,turns=[dict(at=last.AT,usage=dict(inputs=i,outputs=o),amount=n)
                        for i,o,n in values]) for model,values in [
        (history.SOL,[(561,15,1272000),(685,49,1860000)]),
        (history.ASTRA,[(489,15,4512000),(629,59,7392000)])]]
    return u,c,events


@pytest.mark.parametrize('fault',['no_export','match','adjust','key','duplicate','unit','month','overlap','extra'])
def test_optional_local_export(tmp_path,monkeypatch,fault):
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    for k in ('USAGE','COST'):
        monkeypatch.delenv('AICHEM_SOL_'+k,raising=False)
    folder = tmp_path/'Downloads'
    folder.mkdir()
    prior = last.scope()
    old = data.encode(*data.tables())+data.encode(*prev.exports())
    state = [(sha256(x),x) for x in old]
    prior['additional'].update(pins=[],original=list(map(sha256,old)))
    u,c,events = additions()
    if fault=='adjust':
        c[-1]['amount_value']='0.015036001'
    if fault=='key':
        u[-1]['api_key_id']='unknown'
    if fault=='duplicate':
        u.append(u[-1])
    if fault=='unit':
        c[-1]['amount_currency']='eur'
    if fault=='month':
        u[-1]['start_time']=str(last.AT+86400)
    if fault=='overlap':
        c[-2]['amount_value']='0.005784001'
    if fault=='extra':
        u[-1]['num_model_requests']=3
    if fault!='no_export':
        for name,raw in zip(prev.week.NAMES,data.encode(u,c)):
            (folder/name).write_bytes(raw)
            (folder/name.replace('.csv',' (1).csv')).write_bytes(raw)
    if fault not in ('match','no_export'):
        with pytest.raises(Stop):
            exports.optional(prior,state,events)
    else:
        report,guard = exports.optional(prior,state,events)
        guard()
        assert report['attribution']=='UNVERIFIED' and report['released']==0
        if fault=='match':
            assert report['increase_nusd']==15036000 and report['requests']==4
            assert report['status']=='ARITHMETIC_MATCH_ONLY'
        else:
            assert report['status']=='NO_NEW_EXPORT'


def test_windows_boundaries(tmp_path):
    script = (prev.previous.SCRIPTS/'Invoke-B4B316.ps1').read_text(encoding='ascii')
    assert all(v in script for v in (gate.PIN,gate.TEXT,gate.PARENT,"@('Export','Verify')",
               'WaitForExit(15000)','REPORT_CHANGED','StandardInput.Close()','exit $exitCode'))
    assert not any(v in script for v in ('Refresh','Issue','Adopt','Run','OPENAI_API_KEY'))
    for action in ('Run','Issue','Adopt','Claim','Refresh','Approve','S5'):
        with pytest.raises(Stop,match='OFFLINE_ONLY'):
            cli.publish(tmp_path,action,None,None,None,None,None,None,None)
    with pytest.raises(Stop,match='ACL_TRUST'):
        security.check_acl('me','me',[(0,3,security.FULL,'S-1-3-4')],True,True,True)
