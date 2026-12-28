"""B4-B3: same decision desk, cost journal, protocol and settlement, no credentials or sockets."""
from dataclasses import replace
import itertools
import multiprocessing as mp
from pathlib import Path

import pytest

from ai_chem_agent import (Stop, account, boundary_check as bench, operations as ops, personal,
                           residual as b3, risk, s2, smoke_secret, smoke_policy as policy)
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_policy import RESIDUAL_LANES, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical

CTX = scope('4'*40)
TREE = '6'*40
INSTALL = digest('test installation')
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'
BIND = ops.Binding(TREE,INSTALL,digest('test owner'),digest('test history'),())


def open_desk(path,io=None,create=False):
    db = Journal(path,CTX,create=create)
    return ops.Desk(db,lambda:BIND,io or bench.IsolatedIO(db,INSTALL,TREE),residual=True)


def forbidden(*args,**kwargs):
    pytest.fail('unexpected real worker or console')


@pytest.fixture
def lane(tmp_path,monkeypatch,request):
    for name in ('_console','_pipe'):
        monkeypatch.setattr(smoke_secret,name,forbidden)
    path = tmp_path/ops.ROOT/getattr(request,'param',RESIDUAL_LANES[0])
    create_private(path.parent)
    create_private(path)
    return path


@pytest.fixture
def desk(lane):
    with bench.no_external_io():
        yield open_desk(lane,create=True)


def prepare(d):
    review = personal.interview(d,store=True)
    assert review['reviewable'] and not review['eligible']
    d.review_release()
    return d


@pytest.fixture
def issued(desk):
    g = prepare(desk).issue()
    assert g.duration==900 and g.policy_id==b3.ID
    return desk


def scoped(d):
    p = b3.policy()
    values = {k:personal.parse(k,v) for k,v in d.io.answers.items()}
    return personal.Terms(d.io.realm,digest('test only'),personal.target(values),
                          digest(personal.pricing(d.now())),d.now(),d.now()+3600,
                          **{k:p[k] for k in personal.SUPPORT})


def test_no_synthetic_terms_or_automatic_decisions(desk,monkeypatch):
    assert not (personal.REVIEWED_TERMS or account.REVIEWED_SOURCES or policy.REVIEWED_TARIFFS)
    assert desk.io.terms==()
    before = list(desk.state.iterdir()),desk.db.read().tip
    monkeypatch.setenv('RESIDUAL_RISK_ACCEPTED','TRUE')
    f = personal.interview(desk)
    assert f['record']=='DRAFT' and f['unknown']==['cache','failure','extras']
    assert f['required_choices']==list(b3.RISKS) and not f['eligible']
    assert f['provider_bound']=='UNVERIFIED' and f['price']=='UNKNOWN'
    assert f['target_digest'] and all(f['fields'][k]['source']=='UNKNOWN' for k in f['unknown'])
    assert all(desk.io.answers[k].encode() not in canonical(f) for k in personal.TARGET)
    initial = desk.status()
    assert initial['review']['missing_decisions']==list(risk.DECISIONS)
    assert set(initial['review']['missing_fields'])==set(personal.QUESTIONS)
    assert before==(list(desk.state.iterdir()),desk.db.read().tip)
    prepare(desk)
    assert 'RESIDUAL_RISK_NOT_ACCEPTED' in desk.status()['blockers']
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        desk.run()
    assert not desk.io.sent and not desk.io.reads


@pytest.mark.parametrize('flags',list(itertools.product((False,True),repeat=3)))
def test_individual_choices_and_replay(desk,flags):
    d = desk
    keys = ('cache','failure','extras')
    missing = [k for k,ok in zip(keys,flags) if not ok]
    if any(flags):
        d.io.terms = (replace(scoped(d),**{k:None for k in missing}),)
    g = prepare(d).issue()
    reopened = open_desk(d.db.root,d.io)
    status = reopened.status()
    assert status['blockers']==['FINAL_CONFIRMATION_REQUIRED']
    assert status['review']['handled']==['provider_bound']+missing
    f = status['evidence']
    assert f['eligible'] and f['price_policy_permitted'] and f['price_eligible']==all(flags)
    assert f['unknown']==missing and f['provider_bound']=='UNVERIFIED'
    assert f['price']==('UNKNOWN' if missing else 'SUPPORTED')
    assert all(f['fields'][k]['source']==(personal.UNKNOWN if k in missing else personal.VERIFIED)
               for k in keys)
    assert reopened.read(5)[0]==g
    prompts = [m for m in d.io.prompts if m.startswith('위험 [')]
    assert len(prompts)==1+len(missing)
    for m,k in zip(prompts,['provider_bound']+missing):
        assert b3.RISKS[k] in m and all(w in m for w in ('초과','거절','중단','노출','ACCEPT '+k))
    assert not d.io.sent and not d.io.reads


@pytest.mark.parametrize('key',b3.RISKS)
@pytest.mark.parametrize('value',['','!','YES'])
def test_no_batch_or_default(desk,key,value):
    d = prepare(desk)
    ask = d.io.ask
    d.io.ask = lambda msg:value if msg.startswith('위험 ['+key+']') else ask(msg)
    with pytest.raises(Stop,match='CANCELLED'):
        d.issue()
    assert d.exists('revoked') and not d.exists('decision-2')
    assert not d.io.sent and not d.io.reads


@pytest.mark.parametrize('i',range(1,7))
def test_missing_decision(desk,i):
    d = prepare(desk)
    ask = d.io.ask
    d.io.ask = lambda m:'' if m.startswith('위험 [' if i==2 else risk.DECISIONS[i-1]) else ask(m)
    with pytest.raises(Stop,match='CANCELLED'):
        d.issue()
        d.run()
    with pytest.raises(Stop,match='RUN_CONSUMED|REVOKED'):
        open_desk(d.db.root).run()
    assert not d.exists('decision-'+str(i)) and not d.io.sent and not d.io.reads


@pytest.mark.parametrize('field',personal.QUESTIONS)
def test_no_account_exceptions(desk,field):
    desk.io.answers[field] = '?'
    assert personal.interview(desk)['missing_fields']==[field]
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        personal.interview(desk,store=True)
    assert not desk.io.sent and not desk.exists('observation-1')


@pytest.mark.parametrize('field,value',[
    ('project_scope','SHARED'),('project_scope','DEFAULT'),('history','UNSURE'),
    ('plan','OTHER'),('region','REGIONAL'),('access','NOT_ALLOWED'),
    ('project_limit','ALERT 202612010900 202701010900 10'),
    ('project_limit','ENFORCED 202612290900 202612291000 0.499999999'),
    ('organization_limit','ENFORCED 202612290901 202701010900 1'),
    ('key_limit','ENFORCED 202612010900 202612290900 1')])
def test_scope_conflicts(desk,field,value):
    desk.io.answers[field] = value
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        personal.interview(desk,store=True)
    assert not desk.io.sent


@pytest.mark.parametrize('field',('cache','failure','extras','source','scope','target','realm',
                                  'observed','expires','duplicate'))
def test_bad_provider_row_cannot_become_absence(desk,field):
    d = prepare(desk)
    row = scoped(d)
    value = {'expires':d.now(),'observed':d.now()+1,'realm':'WINDOWS'}.get(field,'incompatible')
    d.io.terms = (row,row) if field=='duplicate' else (replace(row,**{field:value}),)
    assert d.status()['review']['conflicts']
    with pytest.raises(Stop,match='PRICE_SCOPE_UNVERIFIED'):
        d.issue()
    assert not d.io.sent and not d.exists('issue')


def test_limit_and_time_boundary(desk):
    d = desk
    d.io.answers.update(history='ONLY_RECONCILED_FREE_S1',
                        project_limit='ENFORCED 202612290900 202612290901 0.500000000')
    prepare(d)
    d.io.epoch += 29
    assert d.issue().duration==31
    d.io.epoch += 1
    with pytest.raises(Stop,match='EXPIRED'):
        d.run()
    assert not d.io.sent
    d.io.epoch += 30
    assert d.status()['evidence']['record']=='EXPIRED'


@pytest.mark.parametrize('change',('source','evidence','risk','age','withdraw','revoke','approval'))
def test_bound_decisions_do_not_survive_changes(desk,change):
    d = desk
    if change=='source':
        d.io.terms = (scoped(d),)
    prepare(d).issue()
    if change=='source':
        d.io.terms = (replace(d.io.terms[0],source=digest('new terms')),)
    elif change=='evidence':
        d.io.terms = (scoped(d),)
    elif change=='risk':
        record = d.load('decision-2')
        record['choices'].pop()
        d.path('decision-2').write_bytes(canonical(dict(body=record,seal=digest(record))))
    elif change=='age':
        d.io.epoch += 900
    elif change=='withdraw':
        personal.withdraw(d)
    elif change=='revoke':
        d.revoke()
    else:
        ops.save(d.path('approval.json'),dict(operation='COUNT_ONLY'))
    with pytest.raises(Stop,match='EXPIRED|APPROVAL_CHANGED|RISK_CHOICES|ACCOUNT_UNVERIFIED|REVOKED'):
        open_desk(d.db.root,d.io).run()
    assert not d.io.reads and not d.io.sent


@pytest.mark.parametrize('lane',RESIDUAL_LANES,indirect=True)
def test_unassumed_memory_http(desk):
    d = desk
    name = d.db.root.name
    report = bench.exercise(d.db,INSTALL,TREE,lambda:None)
    assert ops.read_record(d.state/'check-seal')==report==bench.summarize(open_desk(d.db.root).db)
    assert not report['hypothetical_terms'] and report['unknown']==['cache','failure','extras']
    assert report['provider_bound']=='UNVERIFIED' and report['actual_api_requests']==0
    r = s2.review(d.db)
    calls = r['requests']
    assert [c['model'] for c in calls]==[m for m in bench.MODELS for _ in range(2)][:len(calls)]
    assert [c['category'] for c in calls]==['count','generation']*(len(calls)//2)
    t = report['totals']
    assert t['external_bill']=='NOT_VERIFIED' and not r['automatic_retry']
    if name==RESIDUAL_LANES[0]:
        assert (len(calls),t['reserved_nusd'],t['settled_nusd'],t['unresolved'])==(8,284160000,29836800,0)
        assert [c['reserved_maximum_cost'] for c in calls[1::2]]==list(risk.ESTIMATE)
    elif name==RESIDUAL_LANES[1]:
        assert len(calls)==4 and r['disposition']=='HOLD'
        assert tuple(calls[3][k] for k in ('reserved_maximum_cost','actual_usage_cost',
                                         'settlement_difference'))==(25600000,30640000,5040000)
    else:
        assert len(calls)==2 and t['unknown_exposure_nusd']==2560000 and r['disposition']=='HOLD'
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        open_desk(d.db.root).run()
    # A changed report cannot earn acceptance on replay, even with a fresh envelope.
    changed = dict(report,hypothetical_terms=True)
    (d.state/'check-seal').write_bytes(canonical(dict(body=changed,seal=digest(changed))))
    for other in bench.LANES:
        if other!=name:
            create_private(d.state.parent/other)
            Journal(d.state.parent/other,CTX,create=True)
    with pytest.raises(Stop,match='AUDIT_CHANGED'):
        bench.checks(d.state.parent,CTX,INSTALL,TREE,lambda:None,False)


class ProcessLost(BaseException):
    pass


@pytest.mark.parametrize('cause',['cancel','crash','timeout','malformed','revoked','settlement'])
def test_orphaned_generation_is_never_retried(issued,cause,monkeypatch):
    d = issued
    responder = d.io.respond
    def respond(path,body):
        if path==bench.transport.PATH:
            if cause=='timeout':
                raise TimeoutError()
            if cause=='malformed':
                return 200,b'{'
        return responder(path,body)
    d.io.respond = respond
    def checkpoint(phase):
        if phase=='SENDING' and len(d.db.read().calls)==2:
            if cause=='cancel':
                raise KeyboardInterrupt()
            if cause=='crash':
                raise ProcessLost()
    if cause=='revoked':
        permit = smoke_secret.S2Channel.permit
        def revoke_after_permit(channel,*args):
            permit(channel,*args)
            if len(d.io.sent)==1:
                open_desk(d.db.root).revoke()
        monkeypatch.setattr(smoke_secret.S2Channel,'permit',revoke_after_permit)
    if cause=='settlement':
        record = d.db.record
        def fail(event,*args,**kw):
            if event=='RESULT' and kw['seq']==2:
                raise OSError('disk')
            return record(event,*args,**kw)
        monkeypatch.setattr(d.db,'record',fail)
    expected = dict(cancel='CANCELLED',timeout='TIMEOUT',malformed='BAD_JSON',
                    revoked='REVOKED',settlement='CONNECTOR')
    if cause=='crash':
        with pytest.raises(ProcessLost):
            d.run(checkpoint)
    else:
        with pytest.raises(Stop,match=expected[cause]):
            d.run(checkpoint)
    db = open_desk(d.db.root).db
    h = db.read()
    assert h.steps[-1]['status']==('INTERRUPTED_OR_RUNNING' if cause=='crash' else 'STOP')
    assert s2.review(db)['totals']['unknown_exposure_nusd']==2560000
    assert len(d.io.sent)==(1 if cause in ('revoked','crash','cancel') else 2)
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        open_desk(d.db.root).run()


def race(path,barrier,output):
    with bench.no_external_io():
        d = open_desk(path)
        ask = d.io.ask
        d.io.ask = lambda msg:'!' if msg.startswith(risk.DECISIONS[-1]) else ask(msg)
        barrier.wait(60)
        try:
            d.run()
        except FileExistsError:
            result = 'RUN_CONSUMED'
        except Stop as exc:
            result = str(exc)
        assert not d.io.sent and not d.io.reads
        output.send(result)


def test_two_processes_one_consumer(lane):
    with bench.no_external_io():
        prepare(open_desk(lane,create=True)).issue()
    # No external ports. The two processes share the real O_EXCL fence.
    ctx = mp.get_context('spawn')
    barrier = ctx.Barrier(2)
    pipes = [ctx.Pipe(duplex=False) for _ in range(2)]
    workers = [ctx.Process(target=race,args=(lane,barrier,writer)) for _,writer in pipes]
    for w in workers:
        w.start()
    for w in workers:
        w.join(90)
        assert w.exitcode==0
    assert sorted(reader.recv() for reader,_ in pipes)==['CANCELLED','RUN_CONSUMED']
    assert open_desk(lane).exists('consumed')


def test_no_policy_or_count_promotion(issued):
    d = issued
    g,_ = d.read(5)
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(d.db,d.local,ops.LocalIO(),residual=True)
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(d.db,d.local,d.io,operator=True)
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        replace(g,policy_id=personal.ID).verify(CTX,d.now(),False)
    with pytest.raises(Stop,match='APPROVAL_SCOPE'):
        replace(g,operation='COUNT_ONLY').verify(CTX,d.now(),False)
    with pytest.raises(Stop,match='LIVE_DISABLED'):
        smoke_secret.S2Channel(g,d.db,d.confirm,desk=d)
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        policy.generation_ceiling(policy.tariff(g.models[0],d.now(),False),349,False,d.now())
    assert not d.io.sent and not d.io.reads


def test_price_sensitivity_and_hard_caps(desk,monkeypatch):
    p = b3.policy()
    calc = b3.pricing_check(p)
    scenarios = s2.plan(CTX)['scenarios']
    assert {k:v['s2_nusd'] for k,v in scenarios.items()}==p['scenario_s2_nusd']
    for scenario,key in zip('FIG',('ordinary','write30m','write12h')):
        assert [r[key] for r in calc.values()]==[
            scenarios[scenario]['models'][m]['total_nusd'] for m in policy.MODELS]
    assert scenarios['G']['campaign_nusd']==3694080000 and scenarios['J']['s2_nusd']==26022748000
    for k in ('daily','campaign','stage','request','models'):
        budget = dict(p['candidate_nusd'])
        budget[k] = [x-1 for x in risk.ESTIMATE] if k=='models' else (
            max(risk.ESTIMATE) if k=='request' else sum(risk.ESTIMATE))-1
        with pytest.raises(Stop,match='BUDGET'):
            b3.pricing_check(dict(p,candidate_nusd=budget))
    original = b3.prices
    monkeypatch.setattr(b3,'prices',lambda m:dict(original(m),short=(1000,10,500,1250,2500)))
    with pytest.raises(Stop,match='BUDGET'):
        personal.interview(desk)
    assert not desk.io.sent


@pytest.mark.parametrize('ext',['.json','.md'])
def test_release_pins(tmp_path,monkeypatch,ext):
    b = tmp_path/'policy'
    for suffix in ('.json','.md'):
        b.with_suffix(suffix).write_bytes(b3.BASE.with_suffix(suffix).read_bytes())
    monkeypatch.setattr(b3,'BASE',b)
    assert not b3.policy()['active'] and b3.policy()['inherits']==personal.PIN
    target = b.with_suffix(ext)
    target.write_bytes(target.read_bytes().replace(b'PROPOSED',b'ACTIVE'))
    with pytest.raises(Stop,match='ADDENDUM_CHANGED'):
        b3.policy()


def test_windows_entry_and_prior(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    import s2_actions
    ps = (SCRIPTS/'Invoke-B4B3Offline.ps1').read_text('ascii')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    assert agent.B3_BASE==ops.B3_PARENT and set(agent.MANAGED)==set(ops.ACTIONS)
    assert all(s in ps for s in (ops.B3_PARENT,s2_actions.B2_REPORT,'AI-Chem-B4-B2-src',
                                  'S2ResidualCheck','INDEPENDENT_RUN',*RESIDUAL_LANES,b3.PIN,b3.TEXT))
    assert all(s not in ps for s in (*ops.ACTIONS,'S2Run','S2ResidualRecord','-Lane live'))
    prior = scope(ops.B3_PARENT)
    prior.update(policy='ei-c2-b4-b2-1',code='0dc34abff52be7343f54c2595a3d9501d29ae3cc957c7985c706d225ff081ec1')
    assert digest(prior)=='cf93f092edb6d3c7f18246dc37cce3b68c061414bbdc3b5b056f6df3d74284c5'
    path = tmp_path/s2_actions.B2_REPORT
    path.write_bytes(b'{}')
    path.chmod(0o600)
    with pytest.raises(Stop,match='PRIOR_CHANGED'):
        s2_actions.prior_report(path,None,{},None,None,None,None)
