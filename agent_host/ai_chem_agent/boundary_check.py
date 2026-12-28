"""No live ports. Replace only console, account source, time and the network worker's I/O."""
import os
import sys
from contextlib import contextmanager
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.early_integration import scripted
from ai_chem_input.provenance import sha256
from . import account, check, fixtures, operations, key_limit, personal, persistence, residual, risk, s2, Stop, transport
from .profiles import MODELS, PRICE_VERSION
from .smoke_policy import CHECK_LANES, PERSONAL_LANES, RESIDUAL_LANES, KEY_LANES, ENDPOINTS, S2_MATRIX, digest
from .smoke_store import Journal
from .smoke_wire import wire


LANES = CHECK_LANES+PERSONAL_LANES+RESIDUAL_LANES+KEY_LANES
OVER = (CHECK_LANES[1],PERSONAL_LANES[1],RESIDUAL_LANES[1],KEY_LANES[1])
UNKNOWN = (PERSONAL_LANES[2],RESIDUAL_LANES[2],KEY_LANES[2])


class Connection:
    def __init__(self,io,host,timeout):
        check(host==transport.HOST and 0<timeout<=30,'ENDPOINT')
        self.io,self.sock = io,self

    def set_debuglevel(self,n):
        check(n==0,'TRANSPORT')

    def settimeout(self,timeout):
        check(0<timeout<=30,'TIMEOUT')

    def connect(self):
        pass

    def request(self,method,path,body,headers):
        required = {'Content-Type':'application/json','Authorization':'Bearer '+self.io.token}
        if self.io.lane in PERSONAL_LANES+RESIDUAL_LANES+KEY_LANES:
            required.update({'OpenAI-Organization':'org-offline','OpenAI-Project':'proj_isolated'})
        check(method=='POST' and headers==required,'CREDENTIAL_SCOPE')
        expected = self.io.plan[len(self.io.sent)]
        check(path==expected['path'] and sha256(body)==expected['binding'][
              'count' if path==transport.COUNT else 'create'],'COUNT_BINDING')
        self.io.sent.append((path,expected['model']))
        self.status,self.raw = self.io.respond(path,body)

    def getresponse(self):
        return self

    def getheader(self,name,default=None):
        return str(len(self.raw)) if name=='Content-Length' else 'req_'+uuid4().hex

    def read(self,size):
        return self.raw[:size]

    def close(self):
        pass


class MemoryPipe:
    """In-process peer with the exact worker protocol. No socket, Popen or key input."""
    returncode = 0

    def __init__(self,io,path,seconds,token,route):
        self.route = route
        self.io,self.path,self.seconds,self.token = io,path,seconds,token

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def poll(self):
        return 0

    def wait(self):
        return 0

    def communicate(self,body):
        def factory():
            return (lambda host,timeout:Connection(self.io,host,timeout)),lambda:self.token
        return transport._worker(body,self.seconds,factory,self.path,self.route),None


class IsolatedIO:
    realm = 'ISOLATED'

    def __init__(self,db,installation,tree):
        self.lane = db.root.name
        check(self.lane in LANES,'OFFLINE_ONLY')
        self.plan = s2.s2_plan()
        self.sent,self.prompts,self.reads = [],[],0
        self.token = 'synthetic_'+uuid4().hex
        self.release = 'REVIEW '+db.context['commit']+' '+tree
        self.epoch = account.MIN_TIME+86400
        now = self.epoch
        if self.lane in KEY_LANES:
            self.answers = dict(organization='org-offline',project='proj_isolated',key_label='연구용1',
                project_scope=key_limit.SCOPE,history='UNUSED_NEW_PROJECT',access=key_limit.ACCESS,
                region='GLOBAL',plan='STANDARD_PUBLIC',organization_limit='NOT_VISIBLE',
                project_limit='NOT_VISIBLE',key_limit='ENFORCED 202612 0.50 ZERO_USAGE 0')
            self.terms = ()
            return
        if self.lane in PERSONAL_LANES+RESIDUAL_LANES:
            self.answers = dict(organization='org-offline',project='proj_isolated',key_label='연구용1',
                project_scope='EXCLUSIVE_PROJECT_KEY',history='UNUSED_NEW_PROJECT',
                access='ALL_FOUR_AND_BOTH',region='GLOBAL',plan='STANDARD_PUBLIC',
                organization_limit='ALERT 202612010900 202701010900 5.00',
                project_limit='ENFORCED 202612010900 202701010900 0.50',key_limit='NO_LIMIT')
            if self.lane in RESIDUAL_LANES:
                self.terms = ()
                return
            # Hypothetical provider statement for this test project only. No Windows equivalent.
            target = digest([digest([k,v]) for k,v in zip(personal.TARGET,
                             ('org-offline','proj_isolated','연구용1'))])
            self.terms = (personal.Terms(self.realm,digest('hypothetical provider conditions'),
                target,digest(personal.pricing(now)),now,now+7200,'SAME_TEXT_RATES_OR_FREE',
                'NONE','DEFAULT_30M'),)
            return
        limits = {k:dict(mode='ENFORCED',start=now-100,end=now+4000,remaining_nusd=500000000)
                  for k in ('organization','project','key')}
        a = dict(installation=installation,journal=db.read().installation,
                 organization=digest('test org'),project=digest('test project'),
                 credential_binding=sha256(self.token.encode()),statement=digest('sample'),
                 observed=now,expires=now+1800,limits=limits,history='ONLY_RECONCILED_FREE_S1',
                 project_scope='EXCLUSIVE_PROJECT_KEY')
        p = dict(project=a['project'],terms=digest('sample terms'),observed=now,expires=now+1800,
                 region='GLOBAL',tier='default',models=list(MODELS),endpoints=list(ENDPOINTS),
                 matrix=S2_MATRIX,price_version=PRICE_VERSION,rates=account.rates.RATE_PIN,
                 count=account.rates.COUNT_PIN,output=account.rates.OUTPUT_PIN,cache='DEFAULT_30M',
                 failure='SAME_TEXT_RATES_OR_FREE',extras='NONE')
        self.form = dict(account=a,price=p)
        self.sources = (account.Source(digest(a),digest(p),self.realm),)

    def monotonic(self):
        return self.epoch

    def wall(self):
        return self.epoch

    def evidence(self,state):
        return self.form,self.sources

    def ask(self,message):
        self.prompts.append(message)
        if message.startswith('기존 관측'):
            return 'KEEP'
        if message.startswith('['):
            return self.answers[message[1:message.index(']')]]
        return self.release if message.endswith('<tree>') else message.splitlines()[-1]

    def credential(self):
        self.reads += 1
        return self.token

    def pipe(self,path,seconds,token,route=None):
        return b'',MemoryPipe(self,path,seconds,token,route)

    def respond(self,path,body):
        if path==transport.COUNT:
            return 200,wire(dict(object='response.input_tokens',input_tokens=2048))
        reply = fixtures.Fixture(scripted.TAPES['G4']).send(body,20,lambda:False)
        data = loads(reply.raw)
        n = 30000 if self.lane in OVER and data['model']==MODELS[1] else 2048
        data['usage'].update(input_tokens=n,total_tokens=n+128)
        if self.lane in UNKNOWN:
            del data['usage']
        return 200,wire(data)


def summarize(db):
    check(db.root.name in LANES,'OFFLINE_ONLY')
    result = s2.review(db)
    t = result['totals']
    fault = db.root.name in OVER
    unknown = db.root.name in UNKNOWN
    check(t['total_provider_requests']==(2 if unknown else 4 if fault else 8)
          and t['generation_requests']==t['token_count_requests']
          and all(row['dispatch']=='REPLIED' for row in result['requests']),'TRANSPORT')
    if unknown:
        check(result['disposition']=='HOLD' and t['unresolved']==1
              and t['unknown_exposure_nusd']==2560000
              and result['requests'][-1]['accounting']=='UNKNOWN_EXPOSURE','RECONCILE')
    elif fault:
        check(result['incident']=='OVER_LIMIT' and t['incident_exposure_nusd']==30640000
              and result['requests'][3]['reserved_maximum_cost']==25600000
              and result['requests'][3]['settlement_difference']==5040000
              and result['disposition']=='HOLD','OVER_LIMIT')
    else:
        check(result['disposition']=='COMPLETE' and t['reserved_nusd']==284160000
              and t['settled_nusd']==29836800 and not t['unresolved'],'RECONCILE')
    info = dict(hypothetical_terms=True,account_source=personal.ATTESTED,
                key_attribution='UNKNOWN') if db.root.name in PERSONAL_LANES else {}
    if db.root.name in RESIDUAL_LANES+KEY_LANES:
        module = key_limit if db.root.name in KEY_LANES else residual
        h = db.read()
        records = [operations.read_record(db.root/('s2-'+k)) for k in
                   ('release','observation-1','issue','consumed',*('decision-'+str(i) for i in range(1,7)))]
        release,observation,ticket,consumed,*decisions = records
        binding = release['binding']
        check(h.plan['policy_id']==module.ID and binding['realm']=='ISOLATED'
              and binding['residual']==residual.PIN and binding['lane']==db.root.name
              and observation['record']['release']==digest(binding)
              and ticket['release']==h.plan['release_digest']==digest(release)
              and ticket['evidence']==h.plan['account_review']
              and consumed==dict(run=digest(dict(h.plan,approval_id=ticket['id'])))
              and digest(decisions[4])==h.plan['decisions_digest']
              and decisions[1]['choices']==residual.choices(list(module.RISKS),digest(decisions[0]),
                      policy_id=module.ID,risks=module.RISKS)
              and all(row['previous']==digest(prev) and row['action']==label for row,prev,label in
                      zip(decisions,[ticket,*decisions],risk.DECISIONS)),'AUDIT_CHANGED')
        info = dict(hypothetical_terms=False,account_source=personal.ATTESTED,
                    key_attribution='UNKNOWN',provider_bound='UNVERIFIED',
                    unknown=['cache','failure','extras'],choices=list(module.RISKS),
                    evidence=digest(records))
        if module is key_limit:
            observed = observation['record']
            form,facts = module.assess(observed,binding,ticket['start'],())
            form['revision'] = digest(observation)
            check(binding['key_policy']==module.PIN and binding['key_text']==module.TEXT
                  and observation['previous'] is None and facts['reviewable']
                  and facts['required_choices']==info['choices'] and digest(form)==ticket['evidence']
                  and ticket['policy']==digest(module.policy()),'AUDIT_CHANGED')
            info.update(monthly_key=facts['monthly_key'],organization_limit='NOT_VISIBLE',
                        project_limit='NOT_VISIBLE',post_success='NOT_ESTABLISHED')
    return dict(**info,transport='MEMORY_ONLY',actual_api_requests=0,totals=t,
                disposition=result['disposition'],tip=result['audit_tip'],
                last_difference=result['requests'][-1]['settlement_difference'])


def exercise(db,installation,tree,verify_installation):
    """Separate receipt pair in this test lane only. No Windows acceptance credit."""
    io = IsolatedIO(db,installation,tree)
    root = db.root
    from .security import create_private
    create_private(root/'state')
    for i,action in enumerate(('PersistenceStart','PersistenceVerify')):
        persistence.continuity(root,installation,action,
                               dict(shell=1+2*i,agent=2+2*i,nonce=uuid4().hex))

    def local():
        verify_installation()
        pair = persistence.continuity(root,installation,'PersistenceStatus')
        return operations.Binding(tree,installation,digest('isolated sid'),digest(pair),
                                  () if pair[0]=='PASS' else ('INSTALLATION_RECEIPTS',))

    operator = io.lane in PERSONAL_LANES
    b3 = io.lane in RESIDUAL_LANES
    key = io.lane in KEY_LANES
    module = key_limit if key else residual
    desk = operations.Desk(db,local,io,operator=operator,residual=b3,key=key)
    if key:
        preview = personal.interview(desk)
        check(preview['record']=='DRAFT' and preview['account_eligible']
              and not desk.exists('observation-1'),'ACCOUNT_CHANGED')
    if operator or b3 or key:
        facts = personal.interview(desk,store=True)
        check(facts['hypothetical'],'OFFLINE_ONLY')
        if key:
            desk = operations.Desk(Journal(root,db.context),local,io,key=True)
            check(desk.status()['evidence']==facts,'ACCOUNT_CHANGED')
        if b3 or key:
            check(facts['reviewable'] and not facts['eligible'] and not io.terms
                  and facts['required_choices']==list(module.RISKS),'RISK_CHOICES')
        else:
            check(facts['eligible'],'ACCOUNT_UNVERIFIED')
    desk.review_release()
    desk.issue()
    try:
        operations.Desk(db,local,io,operator=operator,residual=b3,key=key).run()
    except Stop as exc:
        expected = {**dict.fromkeys(OVER,'COUNT_DIFFERENCE'),**dict.fromkeys(UNKNOWN,'USAGE_UNKNOWN')}
        if str(exc)!=expected.get(io.lane):
            raise
    report = summarize(db)
    expected = 7 + (len(personal.QUESTIONS)+1+len(personal.TARGET) if operator or b3 or key else 0)
    if b3 or key:
        expected += len(module.RISKS)-1
    if key:
        expected += len(personal.QUESTIONS)
    check(len(io.prompts)==expected and io.reads==1
          and len(io.sent)==report['totals']['total_provider_requests'],'TRANSPORT')
    operations.save(root/'check-seal',report)
    return report


@contextmanager
def no_external_io():
    active,events = True,[]

    def guard(event,args):
        if active and event.startswith(('socket.','http.client.','subprocess.','os.system','os.exec','os.spawn')):
            events.append(event)
            raise Stop('SIDE_EFFECT')
    sys.addaudithook(guard)
    try:
        yield
    finally:
        active = False
        check(not events,'SIDE_EFFECT')


def checks(root,ctx,installation,tree,verify_installation,execute):
    result = {}
    for lane in LANES:
        db = Journal(root/lane,ctx)
        seal = db.root/'check-seal'
        if os.path.lexists(seal):
            result[lane] = summarize(db)
            check(operations.read_record(seal)==result[lane],'AUDIT_CHANGED')
        elif execute:
            check(not db.read().steps and not os.path.lexists(db.root/'state'),'REVIEW_REQUIRED')
            with no_external_io():
                result[lane] = exercise(db,installation,tree,verify_installation)
    return result
