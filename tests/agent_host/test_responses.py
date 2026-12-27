from dataclasses import replace
from functools import partial
import time

import pytest

from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts, scripted
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.provenance import canonical
from ai_chem_agent import Stop
from ai_chem_agent.adapter import Conversation, envelope, normalize
from ai_chem_agent.fixtures import Fixture
from ai_chem_agent.profiles import MODELS, Usage
from ai_chem_agent.transport import Reply, IsolatedHTTP, ENVELOPE, log_headers, _post

M=MODELS[0]
SECRET='PRIVATE_EIC2_MARKER'


def start():
    conv=Conversation(scripted.session('all',Audit()),M,'U1')
    wire=conv.build()
    reply=Fixture('resources').send(wire,30,lambda:False)
    return conv,loads(wire),reply


def test_encrypted_replay_and_strict_tools():
    c,wire,reply=start()
    assert wire['model']==M and wire['service_tier']=='default' and wire['reasoning']=={'effort':'medium'}
    assert not any(wire[k] for k in ('store','stream','background','parallel_tool_calls'))
    assert {t['name'] for t in wire['tools']}==set(contracts.TOOLS)
    for tool in wire['tools']:
        assert tool['strict'] and tool['type']=='function'
        contracts.check_schema(tool['parameters'])
    contracts.check_schema(wire['text']['format']['schema'])
    assert wire['text']['format']['strict'] is True
    body=envelope(reply,M)
    body.update(created_at=1.0,metadata={'private':SECRET})
    opaque,call=body['output']
    assert call['call_id']!=c.turn+'_1'
    assert c.accept(body) is None
    req=loads(c.build())
    assert req['input'][:-3]==wire['input'] and req['input'][-3:-1]==[opaque,call]
    assert req['input'][-1]['call_id']==call['call_id']
    assert SECRET not in str(req)
    fresh,wire2,_=start()
    assert opaque['encrypted_content'] not in str((c.audit.events,wire2))
    with pytest.raises(Stop,match='REPLAY'):
        c.accept(body)
    c.close()
    assert not c.calls


@pytest.mark.parametrize('change', [
    lambda b:b.update(incomplete_details={'reason':'max_output_tokens'}),
    lambda b:b.update(status='incomplete'),lambda b:b.update(output=[]),
    lambda b:b['output'].append(dict(b['output'][1],id='new')),
    lambda b:b['output'].append(dict(type='message',id='new')),
    lambda b:b['output'][0].update(type='web_search_call'),
    lambda b:b['output'][0].update(summary=[{'text':SECRET}]),
    lambda b:b['output'][0].pop('encrypted_content'),
    lambda b:b['output'][1].update(status='in_progress'),
    lambda b:b['output'][1].update(arguments='{"x":0,"x":1}'),
    lambda b:b['output'][1].update(arguments=' '*65537+'{}'),
    lambda b:b['output'][1].update(name='send'),
    lambda b:b['output'][1].update(call_id='../foreign'),
    lambda b:b['output'][1].update(extra=True),
    lambda b:b.update(model=MODELS[2]),lambda b:b.update(reasoning={'effort':'low'}),
    lambda b:b.update(service_tier='fast'),lambda b:b.update(store=True),
    lambda b:b.update(error={'code':'failed','message':SECRET})])
def test_reject_before_dispatch(change):
    c,_,reply=start()
    body=loads(reply.raw)
    change(body)
    with pytest.raises(Stop):
        c.accept(envelope(replace(reply,raw=canonical(body)),M))
    assert not c.session._sequence


def test_size_domains_and_refusal():
    c,_,reply=start()
    b=loads(reply.raw)
    b['output'][0]['encrypted_content']='x'*80000
    c.accept(envelope(replace(reply,raw=canonical(b)),M))
    assert len(c.build())>65536
    with pytest.raises(Stop,match='SIZE'):
        envelope(replace(reply,raw=b' '* (ENVELOPE+1)),M)
    b['output'][1]=dict(type='message',id='a',role='assistant',status='completed',
                         content=[dict(type='refusal',refusal=SECRET)])
    with pytest.raises(Stop,match='REFUSAL'):
        normalize(b)


@pytest.mark.parametrize('status,expected', [(401,'AUTH'),(403,'AUTH'),(429,'RATE_LIMIT'),
                                             (500,'PROVIDER'),(302,'HTTP')])
def test_http_errors(status,expected):
    with pytest.raises(Stop,match=expected):
        envelope(Reply(status,b'{}','req'),M)
    with pytest.raises(Stop,match='QUOTA'):
        envelope(Reply(429,b'{"error":{"code":"insufficient_quota"}}','req'),M)


def test_usage_and_cache_write():
    _,_,reply=start()
    u=loads(reply.raw)['usage']
    details=u['input_tokens_details']
    details.update(cached_tokens=100,cache_write_tokens=30,
                   cache_write_tokens_details=dict(ttl_30m_tokens=20,ttl_12h_tokens=10))
    assert Usage.parse(u)==Usage(u['input_tokens'],128,100,32,20,10)
    for bad in [dict(u,total_tokens=1),dict(u,input_tokens_details={}),
                dict(u,input_tokens_details=dict(details,cache_write_tokens=31)),None]:
        with pytest.raises(Stop,match='USAGE_UNKNOWN'):
            Usage.parse(bad)


def test_grant_loss_between_calls_and_duplicate():
    c,_,reply=start()
    first=envelope(reply,M)
    c.accept(first)
    c.build()
    c.accept(dict(first,id='second'))
    assert c.session._sequence==2 and len(c.view()[1])==1
    c.build()
    first['output'][1].update(name='list_templates',arguments='{"limit":5,"cursor":null,"subject_ref":null}')
    with pytest.raises(Stop,match='TOOL_REJECTED'):
        c.accept(dict(first,id='third'))
    c.session.close()
    with pytest.raises(Exception):
        c.build()


class Fake:
    status=200
    calls=0
    closed=False

    def __init__(self,fail,host,timeout):
        self.sock=self
        self.fail=fail
        assert host=='api.openai.com'
        self.settimeout(timeout)

    def settimeout(self,seconds):
        assert 0 < seconds <= 30

    def connect(self):
        if self.fail=='connect':
            raise TimeoutError

    def set_debuglevel(self,n):
        assert not n

    def request(self,method,path,body,headers):
        self.calls+=1
        assert method=='POST' and path=='/v1/responses' and headers['Authorization']=='Bearer '+SECRET
        if self.fail=='write':
            raise TimeoutError

    def getresponse(self):
        return self

    def getheader(self,key,default=None):
        if key=='Content-Length':
            return '9' if self.fail=='disconnect' else None
        return 'req'

    def read(self,n):
        if self.fail=='wait':
            time.sleep(20)
        if self.fail=='read':
            raise TimeoutError
        if self.fail=='size':
            return b'x'*n
        if self.fail=='error':
            raise ValueError(SECRET)
        return b'{}'

    def close(self):
        self.closed=True


def fake_factory(fail):
    return partial(Fake,fail),lambda:SECRET


@pytest.mark.parametrize('fail,expected',[('connect','TIMEOUT'),('write','TIMEOUT'),('read','TIMEOUT'),
                                          ('disconnect','DISCONNECT'),('size','SIZE'),('error','TRANSPORT')])
def test_worker_isolation(fail,expected):
    client=IsolatedHTTP(partial(fake_factory,fail))
    with pytest.raises(Stop,match=expected) as exc:
        client.send(b'{}',5,lambda:False)
    assert client.outstanding is None and SECRET not in str((exc.value,log_headers()))


def test_no_live_redirect_or_retry():
    with pytest.raises(Stop,match='API_DISABLED'):
        IsolatedHTTP().send(b'{}',5,lambda:False)
    http=Fake('ok','api.openai.com',1)
    http.status=302
    r=_post(b'{}',lambda:SECRET,lambda *args,**kwargs:http,lambda:1)
    assert r.status==302 and http.calls==1 and http.closed
    c=IsolatedHTTP(partial(fake_factory,'ok'))
    assert c.send(b'{}',5,lambda:False).raw==b'{}' and c.outstanding is None


@pytest.mark.parametrize('cancel',[True,False])
def test_hard_deadline_and_cancel(cancel):
    client=IsolatedHTTP(partial(fake_factory,'wait'))
    start_time=time.monotonic()
    with pytest.raises(Stop,match='CANCELLED' if cancel else 'TIMEOUT'):
        client.send(b'{}',5 if cancel else 0.25,lambda:cancel and time.monotonic()-start_time>0.2)
    assert client.outstanding is None and time.monotonic()-start_time<5


@pytest.mark.parametrize('loss',['revocation','expiry','grant','draft'])
def test_old_receipt_not_available_for_retransmission(loss):
    conv=Conversation(scripted.session('all',Audit()),M,'P1')
    tape=Fixture('templates draft preview PLAN')
    for _ in range(2):
        body=conv.build()
        conv.accept(envelope(tape.send(body,30,lambda:False),M))
    session=conv.session
    _,rows=conv.view()
    grant=session._grants()
    if loss=='draft':
        session.invalidate(rows[-1][3]['data']['draft_ref'])
    elif loss=='revocation':
        old=rows[0][3]['evidence'][0]['ref']
        session._grants=lambda:replace(grant,revoked=frozenset([old]))
    elif loss=='grant':
        session._grants=lambda:replace(grant,scopes=grant.scopes-{'list_templates'})
    else:
        session._clock=lambda:session._ctx.expires_at
    with pytest.raises(Stop,match='ACCESS'):
        conv.build()
    assert conv.number==2 and tape.count==2
    conv.close()
