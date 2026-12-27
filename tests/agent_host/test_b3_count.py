"""B3 release regression. No user credentials, real endpoint, or real installation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import http.client
import socket
import sqlite3
import threading

import pytest

from ai_chem_agent import Stop, count_only, smoke_secret, smoke_wire, tariff_evidence, transport
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import (COUNT_MATRIX, COUNT_URL, CountGrant, digest, scope,
                                        volumes, STAGES)
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica, Question, wire, read_count
from ai_chem_agent.transport import COUNT, PATH, Reply
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256

NOW = 1798372800
CTX = scope('a'*40)
INSTALL = 'f'*64
SECRET = 'SYNTHETIC_PRIVATE_MARKER_93827'
# Independently captured with the accepted B2.1 Question.build() and output limit.
PINS = {
    'gpt-6-luna': '1aca0f47b60645d89472b51f2f76cd70573ad2819b9e99bdb0908717265ed174',
    'gpt-6.1-terra': 'f1568232e6f78923c2376c46bbbf1132c8e060ce6851ca0cd9c7de50c9eeb33b',
    'gpt-6.2-sol': '000a3dbdf1d148e54a72437323d81c330e44f0e7e7a9a6be4161d265cde3da04',
    'gpt-6.3-astra': 'a96253774b37fe2b03d8dac025c22e115e0331a1de981f4b81e76945527da4b4',
}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def forbidden(*args,**kw):
        pytest.fail('External access attempted')
    for obj,key in ((socket,'getaddrinfo'),(socket,'create_connection'),
                    (http.client.HTTPSConnection,'connect'),(smoke_secret,'_console'),
                    (smoke_secret,'_pipe')):
        monkeypatch.setattr(obj,key,forbidden)


@pytest.fixture
def journal(tmp_path):
    root=tmp_path/'offline'
    create_private(root)
    return Journal(root,CTX,True)


@pytest.fixture
def grant(journal):
    return CountGrant('0'*32,'fixture-b2','COUNT_ONLY','OFFLINE_TRANSPORT',digest(CTX),
                      tuple(PINS),('S1',),NOW,NOW+900,900,0,0,(0,)*4,0,4,4,0,8192,1024,
                      CTX['commit'],INSTALL,journal.read().installation,COUNT_MATRIX,COUNT_URL)


class Tape(Replica):
    def __init__(self,reply=None):
        self.sent=[]
        self.reply=reply

    def send(self,path,raw,seconds,cancelled):
        assert path=='/v1/responses/input_tokens' and 0<seconds<=30
        body=loads(raw)
        assert sha256(raw)==PINS[body['model']]
        assert body['input']==[{'role':'user','content':'그때 끝난 건 몇 개야?'}]
        assert body['tools']==[] and body['tool_choice']=='none'
        assert body['reasoning']==dict(effort='medium') and body['text']['format']['strict']
        self.sent.append(body['model'])
        if isinstance(self.reply,BaseException):
            raise self.reply
        return self.reply or Reply(200,b'{"object":"response.input_tokens","input_tokens":11}',
                                   'req_'+body['model'].split('-')[-1])


def run(journal,grant,tape,now=NOW,**kw):
    return count_only.execute(journal,INSTALL,grant,tape,wall=lambda:now,**kw)


def test_release_success_and_reopen(journal,grant):
    assert tuple(PINS)==MODELS and [volumes(s) for s in STAGES]==[(1,0),(1,1),(2,2),(6,6),(4,4)]
    assert COUNT_URL=='https://api.openai.com/v1/responses/input_tokens'
    client=Tape()
    result=run(journal,grant,client)
    assert result['source']=='SYNTHETIC' and result['disposition']=='COMPLETE'
    assert result['measured']==4 and result['generation_requests']==result['unresolved']==0
    assert client.sent==list(PINS)
    for r in result['observations']:
        assert r['case']=='G4' and r['stage']=='S1' and r['input_tokens']==11
        assert r['fee_usd']=='0' and r['timestamp']==NOW and r['http']==200
        assert r['attempt']==1 and r['approval']==grant.fingerprint
        assert r['wire']==PINS[r['model']] and r['canonical']!=r['wire']
        assert r['response_sha256']==sha256(b'{"object":"response.input_tokens","input_tokens":11}')
    again=Journal(journal.root,CTX)
    assert count_only.report(again,INSTALL,grant)==result==count_only.report(journal,INSTALL,grant)
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        run(again,grant,client)
    assert client.sent==list(PINS)


@pytest.mark.parametrize('change',[
    dict(commit='c'*40),dict(operation='GENERATION'),dict(mode='API_SYNTHETIC'),dict(approval_id='b'*32),
    dict(expires=NOW),
    dict(not_before=NOW+1),dict(duration=901),dict(installation='a'*64),dict(journal_id='0'*32),
    dict(plan_digest='d'*64),dict(scope_digest='e'*64),dict(endpoint='https://other'),
    dict(endpoint='https://api.openai.com/v1/responses'),dict(stages=('S2',)),
    dict(models=MODELS[:-1]+('unauthorized',)),dict(models=MODELS[::-1]),dict(max_requests=5),
    dict(max_counts=3),dict(max_generations=1),dict(total_limit=1),dict(input_limit=9999),
    dict(model_limits=(0,0,0,1)),dict(request_limit=1),dict(daily_limit=1),dict(output_limit=999)])
def test_wrong_authority_rejected_before_claim(change,journal,grant):
    client=Tape()
    with pytest.raises(Stop):
        run(journal,replace(grant,**change),client)
    assert not journal.read().steps and not client.sent


@pytest.mark.parametrize('key',['commit','contract','dataset','fixtures','count_matrix','endpoints'])
def test_rebinding_scope_cannot_approve_modified_release(key,journal,grant):
    changed=dict(CTX,**{key:'b'*40})
    with pytest.raises(Stop,match='COUNT_BINDING'):
        replace(grant,scope_digest=digest(changed)).verify(changed,NOW,True)


def test_missing_and_mixed_authority(journal,grant,monkeypatch):
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        run(journal,None,Tape())
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        grant.verify(CTX,NOW,False)
    with pytest.raises(Stop,match='COUNT_ONLY'):
        grant.permits('generation','S1')
    monkeypatch.setattr(tariff_evidence,'COUNT',None)
    with pytest.raises(Stop,match='COUNT_TARIFF_UNVERIFIED'):
        run(journal,grant,Tape())
    assert not journal.read().calls


@pytest.mark.parametrize('field',['input','instructions','tools','text','model','reasoning','truncation'])
def test_mutation_of_both_wire_bodies_blocked(field,journal,grant,monkeypatch):
    old=Question.current
    def tampered(self):
        pair=old(self)
        data=loads(pair.create)
        count=loads(pair.count)
        data[field]=count[field]=SECRET
        return replace(pair,create=wire(data),count=wire(count))
    monkeypatch.setattr(Question,'current',tampered)
    tape=Tape()
    with pytest.raises(Stop,match='COUNT_BINDING|COUNT_MATRIX'):
        run(journal,grant,tape)
    assert not tape.sent and SECRET.encode() not in journal.path.read_bytes()


@pytest.mark.parametrize('value',[True,False,None,-1,0,3.5,'2',8193,10**11])
def test_integer_bound(value):
    with pytest.raises(Stop,match='COUNT_RESPONSE'):
        read_count(Reply(200,wire(dict(object='response.input_tokens',input_tokens=value)),'r'),
                   MODELS[0],8192,True)


@pytest.mark.parametrize('raw',[
    b'{',b'',b'null',b'{"object":"response.input_tokens"}',b'{"input_tokens":12}',
    b'{"input_tokens":12,"object":"response"}',
    b'{"object":"response.input_tokens","input_tokens":11,"input_tokens":12}',
    b'{"object":"response.input_tokens","input_tokens":12,"output":[]}',
    b'{"object":"response.input_tokens","input_tokens":1.0}',
    b'{"object":"response.input_tokens","input_tokens":NaN}',
    b'{"object":"response.input_tokens","input_tokens":1,"model":"other"}',
    b' '*(transport.ENVELOPE+1)])
def test_bad_response_never_measured(raw,journal,grant):
    tape=Tape(Reply(200,raw,'req_only'))
    with pytest.raises(Stop):
        run(journal,grant,tape)
    assert len(tape.sent)==1
    report=count_only.report(journal,INSTALL,grant)
    assert report['measured']==0 and report['disposition']=='HOLD'
    assert report['observations'][0]['input_tokens'] is None


@pytest.mark.parametrize('status,code,reason',[
    (301,None,'REDIRECT'),(307,None,'REDIRECT'),(400,None,'BAD_REQUEST'),(401,None,'AUTH'),
    (403,None,'AUTH_FORBIDDEN'),(404,None,'NOT_FOUND'),(404,'model_not_found','MODEL_UNAVAILABLE'),
    (400,'unsupported_model','MODEL_UNSUPPORTED'),(429,None,'RATE_LIMIT'),(500,None,'PROVIDER')])
def test_provider_failures_no_substitution(status,code,reason,journal,grant):
    reply=Reply(status,wire(dict(error=dict(message=SECRET,code=code))),'req_only')
    client=Tape(reply)
    with pytest.raises(Stop,match='^'+reason+'$'):
        run(journal,grant,client)
    item=count_only.report(journal,INSTALL,grant)['observations'][0]
    assert item['failure']==reason and item['http']==status and item['input_tokens'] is None
    assert client.sent==[MODELS[0]] and SECRET.encode() not in journal.path.read_bytes()


@pytest.mark.parametrize('fault,reason',[(TimeoutError(SECRET),'TIMEOUT'),(ConnectionError(SECRET),'CONNECTION'),
                                        (Stop('CONNECTION'),'CONNECTION'),
                                        (Stop('DISCONNECT'),'DISCONNECT')])
def test_uncertain_never_retried(fault,reason,journal,grant):
    tape=Tape(fault)
    with pytest.raises(Stop,match=reason):
        run(journal,grant,tape)
    again=Journal(journal.root,CTX)
    assert count_only.report(again,INSTALL,grant)['observations'][0]['disposition']=='UNKNOWN'
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        run(again,grant,tape)
    assert len(tape.sent)==1 and SECRET.encode() not in journal.path.read_bytes()


@pytest.mark.parametrize('cut',['CLAIMED','RESERVED','SENDING','RECEIVED','SETTLED'])
def test_interruption_at_checkpoint(journal,grant,cut):
    def crash(event):
        if event==cut:
            raise SystemExit
    client=Tape()
    with pytest.raises(SystemExit):
        run(journal,grant,client,checkpoint=crash)
    again=Journal(journal.root,CTX)
    report=count_only.report(again,INSTALL,grant)
    assert report['disposition']=='HOLD' and not report['measured']
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        run(again,grant,Tape())


def test_resume_only_unclaimed_models(journal,grant):
    tape=Tape()
    Stage(journal,grant,tape,wall=lambda:NOW).run(MODELS[0],'S1')
    again=Journal(journal.root,CTX)
    assert count_only.report(again,INSTALL,grant)['disposition']=='PARTIAL'
    with pytest.raises(Stop,match='EXPIRED'):
        run(again,grant,tape,NOW+900)
    assert run(again,grant,tape)['measured']==4 and tape.sent==list(PINS)


def test_concurrent_and_replayed_provider_identity(journal,grant):
    reply=Reply(200,wire(dict(object='response.input_tokens',input_tokens=32)),'req_repeat')
    tape=Tape(reply)
    entered,release=threading.Event(),threading.Event()
    def gate(event):
        if event=='SENDING':
            entered.set()
            assert release.wait(20)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f=pool.submit(run,journal,grant,tape,checkpoint=gate)
        try:
            assert entered.wait(20)
            with pytest.raises(Stop,match='CAMPAIGN_HELD'):
                run(Journal(journal.root,CTX),grant,Tape())
        finally:
            release.set()
        with pytest.raises(Stop,match='REPLAY'):
            f.result()
    assert tape.sent==list(MODELS[:2]) and journal.read().held


@pytest.mark.parametrize('key',['count_receipt','verified_input_tokens','response_digest'])
def test_resealed_corrupt_receipt(journal,grant,key):
    run(journal,grant,Tape())
    with sqlite3.connect(journal.path) as db:
        prior=''
        for seq,body in db.execute('SELECT seq,body FROM events ORDER BY seq').fetchall():
            data=loads(body)
            if data['event']=='RESULT':
                data[key]=23 if key=='verified_input_tokens' else '7'*64
                body=canonical(data)
            prior=sha256(prior.encode()+body)
            db.execute('UPDATE events SET body=?,seal=? WHERE seq=?',(body,prior,seq))
    with pytest.raises(Stop,match='COUNT_RECEIPT'):
        count_only.report(journal,INSTALL,grant)


@pytest.mark.parametrize('request_id',['', 'bad id', 'invalid\nheader', 'a'*201])
def test_request_identity_mandatory(journal,grant,request_id):
    reply=Reply(200,wire(dict(object='response.input_tokens',input_tokens=31)),request_id)
    with pytest.raises(Stop,match='PROTOCOL'):
        run(journal,grant,Tape(reply))
    assert count_only.report(journal,INSTALL,grant)['measured']==0


def test_recheck_changed_outbound_after_success(monkeypatch,journal,grant):
    run(journal,grant,Tape())
    old=Question.build
    def changed(self):
        candidate=old(self)
        body=loads(candidate.count)
        body['input'][0]['content']='other'
        return replace(candidate,count=wire(body))
    monkeypatch.setattr(Question,'build',changed)
    with pytest.raises(Stop,match='COUNT_BINDING'):
        count_only.report(journal,INSTALL,grant)
