import os
import sys
import socket
import sqlite3
import subprocess
import http.client
from threading import Event
from concurrent.futures import ThreadPoolExecutor

import pytest

from ai_chem_agent import transport
from ai_chem_agent.campaign import Campaign,OfflineAudit
from ai_chem_agent.ledger import Ledger, Caps, NAME
from ai_chem_agent.metrics import export
from ai_chem_agent.fixtures import Fixture
from ai_chem_agent.__main__ import main
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical


def test_at15_read_write_and_no_transmission(campaign,monkeypatch,tmp_path,capsys,caplog):
    from ai_chem_input.submission import runner, service, store, worker
    from ai_chem_input.monitoring import field
    from ai_chem_input.queue.simulation import controller
    secret='EIC2_PRIVATE_MARKER'
    db=campaign.ledger
    for label in ('approval','fence','learning','reservation','research','db'):
        (tmp_path/label).write_text(secret)
    def outside():
        return [(p.name,p.stat().st_mtime_ns,p.read_bytes()) for p in sorted(tmp_path.iterdir()) if p.is_file()]
    prior=outside()
    "".encode("utf-8-sig")  # preload the CSV codec before trapping file access
    calls,virtual,files=[],[],set()
    def stop(*args,**kw):
        calls.append('forbidden')
        raise AssertionError
    for obj,key in ((runner.BoundedRunner,'query'),(runner.BoundedRunner,'dispatch'),
                    (service,'submit'),(worker,'once'),(store.SubmissionStore,'connect'),(field,'collect'),
                    (controller,'create'),(subprocess,'Popen'),(os,'getenv'),(socket,'socket'),
                    (socket,'getaddrinfo'),(http.client.HTTPSConnection,'request'),
                    (transport,'_live_credential')):
        monkeypatch.setattr(obj,key,stop)
    original=sqlite3.connect
    def connect(target,*args,**kwargs):
        if target!=(db.root/NAME).as_uri()+'?mode=rw':
            stop()
        return original(target,*args,**kwargs)
    monkeypatch.setattr(sqlite3,'connect',connect)
    active=False
    def guard(event,args):
        if not active:
            return
        if event=='open':
            if args[0] not in {str(db.root/n) for n in (NAME,'fixture-report.json','fixture-report.csv')}:
                stop()
            files.add(args[0])
        if event.startswith(('socket.','http.client.','subprocess.','os.system','os.exec',
                             'os.remove','os.rename','os.chmod','shutil.')):
            stop()
    sys.addaudithook(guard)
    audit=OfflineAudit()
    class Provider(Fixture):
        def send(self,body,*args):
            virtual.append(body)
            reply=super().send(body,*args)
            data=loads(reply.raw)
            data['metadata']={'raw':secret}
            if self.count==2:
                raise RuntimeError(secret)
            return transport.Reply(200,canonical(data),secret)
    try:
        active=True
        results=campaign.execute(campaign.order[48],transport=Provider('resources RESOURCES'),audit=audit)
        stored=campaign.results()
        export(stored,db.root)
        assert main(['API_SYNTHETIC'])==2 and main(['send'])==2
        assert main(['readiness'])==0
    finally:
        active=False
    assert not calls and outside()==prior and len(files)==3
    assert len(virtual)==2 and results[0]['failure_category']=='TRANSPORT'
    assert audit.events and all(secret not in str(s) for s in (
        results,stored,virtual,audit.events,caplog.text,capsys.readouterr(),transport.log_headers()))
    for file in db.root.iterdir():
        raw=file.read_bytes()
        assert secret.encode() not in raw and b'SYNTHETIC_' not in raw
        assert '32짜리 몇 개 더 돌려?'.encode() not in raw
    assert not any(results[1]['guards'].values())


def test_at16_api_wait_does_not_block_m3_or_local_report(campaign):
    from integration.early_integration.test_eic1_isolation import cycle
    before=cycle()
    waiting,release=Event(),Event()
    class Suspend(Fixture):
        def send(self,*args):
            waiting.set()
            release.wait(10)
            raise TimeoutError
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(campaign.execute,campaign.order[48],transport=Suspend('resources'))
        try:
            assert waiting.wait(5) and cycle()==before and not pending.done()
        finally:
            release.set()
        result,report=pending.result(timeout=3)
    assert result['failure_category']=='TIMEOUT' and report['answer_kind']=='LOCAL_OFF'
    db=Ledger.create(campaign.ledger.root.parent/'zero',Caps())
    empty=Campaign(db,create=True)
    r,local=empty.execute(empty.order[48])
    assert r['failure_category']=='BUDGET' and r['model_request_count']==0
    assert local['status']=='HOLD' and before==cycle()


@pytest.mark.parametrize('stage',['agent','record'])
def test_audit_or_credentials_failure(campaign,stage,monkeypatch):
    audit=OfflineAudit()
    def failure(**kwargs):
        raise RuntimeError('PRIVATE')
    monkeypatch.setattr(audit,stage,failure)
    r,local=campaign.execute(campaign.order[48],audit=audit)
    assert r['model_request_count']==int(stage=='record') and local['facts']==['확인할 수 없음']
    assert 'PRIVATE' not in str((r,local))
    if stage=='agent':
        assert campaign.ledger.totals()=={'CANCELLED_BEFORE_SEND':0}


def test_cli_offline_only(monkeypatch,tmp_path,capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('EI_MODE','API_SYNTHETIC')
    monkeypatch.setenv('EI_ENDPOINT','FORBIDDEN')
    for action in ('models','validate','preview','fixture','cost','init','ledger','plan','status','summary','readiness'):
        assert main([action])==0
        body=loads(capsys.readouterr().out)
        assert body['offline'] and body['actual_api_requests']==0
    assert main(['init'])==4
    assert main(['preview','--live'])==2
    assert main(['API_SYNTHETIC'])==2
