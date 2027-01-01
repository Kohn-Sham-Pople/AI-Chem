"""Windows-only offline acceptance and separate Sol decision entry points."""
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
if __name__=='__main__':
    if not (os.name=='nt' and sys.flags.isolated and sys.flags.no_site and
            sys.flags.dont_write_bytecode and sys.flags.utf8_mode):
        raise SystemExit('ISOLATION_REQUIRED')
    old = Path(os.environ['LOCALAPPDATA'])/'AI-Chem-B4-B3-10-src'
    git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(old)]
    if (subprocess.check_output(git+['rev-parse','HEAD']).strip()!=
            b'6dca870596a51fba063d9d9f46ca478f7bca92fe' or
            subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
        raise SystemExit('B310_SOURCE')
    # Resolve historical modules from the verified original checkout. The three
    # existing search roots also match the original B3.10 isolated entry.
    sys.path[:0] = [str(old/'scripts/windows'),str(old/'agent_host'),str(old/'src'),
                    str(REPO/'scripts/windows')]

from ai_chem_agent import (Stop, boundary_check, check, persistence, profiles, risk,
                           security, smoke_secret, transport)
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
import campaign_offline as archive
import s3_book
import s3_cli
import s3_engine as base
import s39_acceptance
import s311_engine as engine
import s311_history as history
import s311_policy as p
import s311_week as week

ACTIONS = ('Preflight','Refresh','Review','Practice','Issue','Run','Revoke','Reconcile','Export')
NOTICE = dict(s3_cli.PROMPTS,**p.DECISIONS)
NOTICE['final'] = '관측·계정·한도 변경 없음. 지금 Sol 단독 최대 HTTP 4회 유료 실행'


def confirm(name,token):
    phrase = name.upper()+' '+token[:10]
    return smoke_secret.hidden(NOTICE[name]+'\n개별 동의 시 정확히 입력  '+phrase)==phrase


def observation(clock):
    at = clock.now()
    ask = smoke_secret.hidden
    facts = {k:ask(v+' · 확인 YES 또는 미확인 ?') for k,v in p.FACTS.items()}
    return p.observation(at,facts,ask('조직 Spend 미표시 NOT_VISIBLE, 명시적 무제한 NO_LIMIT, 미확인 ?'),
                         ask('프로젝트 Spend 미표시 NOT_VISIBLE, 미확인 ?'),
                         ask('ENFORCED YYYYMM 0.50 REMAINING 실제순액 또는 잔액란이 없을 때만 '
                             'ENFORCED YYYYMM 0.50 NOT_DISPLAYED. 미확인 ?'))


def dispatch(book,action,decide=confirm,memory=None,observe=observation,practice=base.targets):
    """One action per invocation. The CLI cannot inject callbacks or select a test lane."""
    check(type(book) is engine.Sample and action in ACTIONS,'ACTION')
    if not book.memory:
        check(decide is confirm and memory is None and observe is observation and
              practice is base.targets,'LANE')
    if action=='Revoke':
        check(decide('revoke',book.identity) is True,'DECLINED')
        return book.revoke()
    if action in ('Reconcile','Export'):
        report = engine.reconcile(book)
        if action=='Export':
            def stable():
                check(report==engine.reconcile(book),'AUDIT_CHANGED')
            archive.publish(book.root/('sol-'+digest(report)[:24]+'.json'),report,stable)
            stable()
        return report
    if action=='Run':
        return engine.run(book,decide,memory)
    book.vacant()
    check(book.prior['weekly']=='ARITHMETIC_ONLY','WEEK_REQUIRED')
    if action=='Preflight':
        return dict(candidate=p.comparisons(),operator=p.check_files()['operator_authority'],
                    projection=p.projection(book.prior,book.clock.now()))
    if action=='Refresh':
        check(p.projection(book.prior,book.clock.now())['status']=='ACCOUNT_REVIEW_REQUIRED',
              'OBSERVATION_WINDOW')
        return book.refresh(observe(book.clock))
    _,row = book.latest()
    book.validate(row,book.clock.now())
    if not book.memory:
        print('대상 지문',*(v[:12] for v in book.prior['target'].values()),
              '결정 순서',*p.required(row['obs']),'비용 및 약정 nUSD',row['costs'])
    if action=='Practice':
        practice(book.prior)
    if action in ('Practice','Review'):
        return book.step(action.lower(),decide)
    check(action=='Issue','ORDER')
    return book.issue(decide)


class Witness(s39_acceptance.Replica):
    """Use the inherited tape. The response declaration is independent of the sender."""
    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        if path==transport.COUNT:
            return reply
        data = loads(reply.raw)
        if len(self.sent)==2:
            data['tools'][0]['allowed_callers'] = ['direct']
        details = dict(text_tokens=0,image_tokens=0)
        data['tool_usage'] = dict(web_search=dict(num_requests=0),
            image_gen=dict(input_tokens=0,output_tokens=0,total_tokens=0,
                           input_tokens_details=details,output_tokens_details=details))
        if self.fault=='missing' and len(self.sent)==2:
            del data['usage']
        return transport.Reply(reply.status,canonical(data),reply.request_id)


def fixture():
    paid = (0,604000,1126000,4952000)
    rows = [dict(model=model,paid=paid[i],sent=week.DAYS[min(2+i,4)]+100,debit=risk.ESTIMATE[i])
            for i,model in enumerate(profiles.MODELS)]
    return dict(history=rows,evidence='ISOLATED_HTTP',weekly='ARITHMETIC_ONLY',
                s3=dict(attempt=p.previous.SENT,spent=True,hold=20480000),
                astra=dict(attempt=week.DAYS[-1]+50000,reply=week.DAYS[-1]+50001,
                           held=81920000,reference=4512000))


def rehearsal(root,fault):
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as folder:
        path = Path(folder)/'private'
        security.create_private(path)
        identity = dict(lane='memory',policy=p.PIN,installation=persistence.identity(path,True),
                        prior=fixture())
        clock = SimpleNamespace(now=lambda:1800000000)
        peer = Witness(fault)
        def simulate(action):
            book = engine.Sample(path,identity,lambda:None,clock)
            return dispatch(book,action,lambda k,t:k in NOTICE and len(t)==64,peer,
                lambda c:p.observation(c.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE',
                                       'NOT_VISIBLE','ENFORCED 202701 0.50 REMAINING 0.495488'),
                lambda prior:check(prior==fixture(),'LANE'))
        for action in ACTIONS[:5]:
            simulate(action)
        result = simulate('Run')
        check(result==simulate('Reconcile')==simulate('Export') and
              len(peer.sent)==result['http_attempts'],'MEMORY_REPLAY')
        return [result[k] for k in ('http_attempts','tools','settled_nusd','unresolved_nusd',
                                    'combined_unresolved','disposition')]


def receipt(root,binding,audit,weekly,pins,stable,create):
    ident = persistence.identity(root,True)
    valid = weekly['status']=='ARITHMETIC_ONLY'
    core = dict(installation=ident,historical=digest(audit),compatibility=p.RULE,
                source=binding['head'],tree=binding['tree'],policy=p.PIN,text=p.TEXT,
                success=[4,1,10752000,0,p.PENDING,'COMPLETE'],
                missing=[2,0,0,20480000,125440000,'HOLD'],scope='ISOLATED_HTTP',
                budget_candidate=p.comparisons(),operator=p.check_files()['operator_authority'],
                settlement='NOT_PERFORMED',live_dispatch='HOLD',real_calls=0,operational_budget=0,s4='HOLD')
    proof = dict(core,release=digest(binding),weekly=weekly,preflight='REVIEW_ONLY' if valid else 'HOLD')
    def before():
        stable()
        check(ident==persistence.identity(root,True),'ROOT_CHANGED')
    before()
    if create:
        for fault,k in [(None,'success'),('missing','missing')]:
            check(rehearsal(root,fault)==core[k],'MEMORY_'+k.upper())
    # Independent audit survives missing exports. No successful week receipt without both files.
    records = [('audit.json',core),('audit-receipt.json',dict(audit=digest(core),installation=ident))]
    if valid:
        records.extend([('review.json',proof),('receipt.json',dict(
            review=digest(proof),csv=pins,installation=ident,release=digest(binding)))])
    else:
        check(not any(s3_book.exists(root/name) for name in ('review.json','receipt.json')),
              'WEEK_CHANGED')
    checked = []
    def pinned():
        before()
        for path,value in checked:
            s3_cli.verify_file(path,value)
    for name,value in records:
        if create:
            archive.publish(root/name,value,pinned)
        checked.append((root/name,value))
    pinned()
    return proof


def luna():
    # Avoid legacy fallback enumeration when both export weeks are present.
    folder = Path(os.getenv('AICHEM_EXPORT_DIR') or Path.home()/'Downloads')
    names = ('AICHEM_USAGE_CSV','AICHEM_COST_CSV')
    check(bool(os.getenv(names[0]))==bool(os.getenv(names[1])),'LUNA_PAIR')
    if not os.getenv(names[0]):
        for var,prefix in zip(names,('completions_usage','cost')):
            os.environ[var] = str(folder/(prefix+'_2026-12-23_2026-12-29.csv'))


def execute(action,head,tree,pin):
    import agent
    import s2_actions
    check(os.name=='nt' and action in ('Audit','Verify',*ACTIONS)
          and all(re.fullmatch('[a-f0-9]{40}',x) for x in (head,tree))
          and re.fullmatch('[a-f0-9]{64}',pin),'ENTRY')
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/p.ROOT
    check(REPO==local/(p.ROOT+'-src'),'SOURCE_LOCATION')
    agent.confined(root)
    def source():
        archive.source(REPO,head,p.PARENT,tree)
        p.check_files()
    source()
    if action=='Revoke':
        anchor = local/p.ANCHOR
        security.verify(anchor,directory=True,root=True)
        identity = s3_book.read(anchor/'claim')['release']
        check(confirm('revoke',identity),'DECLINED')
        s3_book.revoke(anchor,identity,s3_book.Clock())
        return
    luna()
    audit,prior,unchanged = history.historical(local,pin)
    p.policy()
    pair = week.paths(Path.home()/'Downloads',os.getenv('AICHEM_WEEK_USAGE'),os.getenv('AICHEM_WEEK_COST'))
    weekly,pins,stable_week = week.inspect(pair,prior)
    def stable():
        source()
        unchanged()
        stable_week()
    stable()
    if not s3_book.exists(root):
        check(action=='Audit' and not s3_book.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
    binding = dict(lane='operator',installation=persistence.identity(root,True),
                   policy=p.PIN,text=p.TEXT,operator=s2_actions.operator(),head=head,tree=tree,
                   prior=dict(prior,weekly=weekly['status']),week=digest(pins))
    def verify():
        proof = receipt(root,binding,audit,weekly,pins,stable,False)
        check(proof['preflight']=='REVIEW_ONLY','WEEK_REQUIRED')
    if action in ('Audit','Verify'):
        proof = receipt(root,binding,audit,weekly,pins,stable,action=='Audit')
        print('B310=PASS S2=PARTIAL S3_HTTP=4 S3_TOOLS=0 SOL=UNAVAILABLE ASTRA=UNAVAILABLE',
              'UNRESOLVED=104960000 EXPOSURE=111642000 EXTERNAL_BILL=NOT_VERIFIED')
        print('WEEK='+weekly['status'],weekly.get('reason',''),'PREFLIGHT='+proof['preflight'],
              'OPERATOR='+proof['operator'])
        if weekly['status']=='ARITHMETIC_ONLY':
            print('생성·입력·출력',weekly['requests'],weekly['inputs'],weekly['outputs'],
                  '주간 nUSD',weekly['total_nusd'],'Sol 잔차',weekly['sol'],
                  'Astra 대조',weekly['astra'],'세 미결 참고',weekly['reference'],
                  '가정 차이',weekly['hypothetical'])
            print('현재 약정 사전 심사 · 계정 관측 전',p.projection(binding['prior'],s3_book.Clock().now()))
        print('MEMORY_ONLY',proof['success'],proof['missing'],'LIVE_DISPATCH=HOLD S4=HOLD',
              'REAL_SETTLEMENT=NOT_PERFORMED NEW_REAL_API_CALLS=0')
        return
    verify()
    book = engine.Sample(root,binding,verify,s3_book.Clock())
    result = dispatch(book,action)
    if result is not None:
        print('Sol',action,result.get('disposition',result),'LIVE_DISPATCH=HOLD')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[A-Za-z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
