"""No live ports. Replace only console, account source, time and the network worker's I/O."""
import os
import sys
from contextlib import contextmanager
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.early_integration import scripted
from ai_chem_input.provenance import sha256
from . import account, check, fixtures, operations, personal, persistence, s2, Stop, transport
from .profiles import MODELS, PRICE_VERSION
from .smoke_policy import CHECK_LANES, PERSONAL_LANES, ENDPOINTS, S2_MATRIX, digest
from .smoke_store import Journal
from .smoke_wire import wire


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
        if self.io.lane in PERSONAL_LANES:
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
        check(self.lane in CHECK_LANES+PERSONAL_LANES,'OFFLINE_ONLY')
        self.plan = s2.s2_plan()
        self.sent,self.prompts,self.reads = [],[],0
        self.token = 'synthetic_'+uuid4().hex
        self.release = 'REVIEW '+db.context['commit']+' '+tree
        self.epoch = account.MIN_TIME+86400
        now = self.epoch
        if self.lane in PERSONAL_LANES:
            self.answers = dict(organization='org-offline',project='proj_isolated',key_label='연구용1',
                project_scope='EXCLUSIVE_PROJECT_KEY',history='UNUSED_NEW_PROJECT',
                access='ALL_FOUR_AND_BOTH',region='GLOBAL',plan='STANDARD_PUBLIC',
                organization_limit='ALERT 202612010900 202701010900 5.00',
                project_limit='ENFORCED 202612010900 202701010900 0.50',key_limit='NO_LIMIT')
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
        n = 30000 if self.lane in (CHECK_LANES[1],PERSONAL_LANES[1]) and data['model']==MODELS[1] else 2048
        data['usage'].update(input_tokens=n,total_tokens=n+128)
        if self.lane==PERSONAL_LANES[2]:
            del data['usage']
        return 200,wire(data)


def summarize(db):
    check(db.root.name in CHECK_LANES+PERSONAL_LANES,'OFFLINE_ONLY')
    result = s2.review(db)
    t = result['totals']
    fault = db.root.name in (CHECK_LANES[1],PERSONAL_LANES[1])
    unknown = db.root.name==PERSONAL_LANES[2]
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
    desk = operations.Desk(db,local,io,operator=operator)
    if operator:
        facts = personal.interview(desk,store=True)
        check(facts['eligible'] and facts['hypothetical'],'ACCOUNT_UNVERIFIED')
    desk.review_release()
    desk.issue()
    try:
        operations.Desk(db,local,io,operator=operator).run()
    except Stop as exc:
        expected = {CHECK_LANES[1]:'COUNT_DIFFERENCE',PERSONAL_LANES[1]:'COUNT_DIFFERENCE',
                    PERSONAL_LANES[2]:'USAGE_UNKNOWN'}
        if str(exc)!=expected.get(io.lane):
            raise
    report = summarize(db)
    expected = 7 + (len(personal.QUESTIONS)+1+len(personal.TARGET) if operator else 0)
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
    for lane in CHECK_LANES+PERSONAL_LANES:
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
