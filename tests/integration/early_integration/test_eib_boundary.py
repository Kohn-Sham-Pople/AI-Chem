"""EI-B authorization, publication and local-only AT15 / AT16 checks."""
from dataclasses import replace
from copy import deepcopy
import json
import os
import socket
import sqlite3
import subprocess
import sys

import pytest

from ai_chem_input.early_integration import dispatcher, drafts, synthetic as syn
from ai_chem_input.early_integration.__main__ import main
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.m3 import from_m3
from ai_chem_input.provenance import canonical
from eib_support import PLAN, PREVIEW, fixtures, scope, host, nodes, project, catalog


def baseline(s):
    return deepcopy((s._references, s._evidence, s._drafts._items, s._cursors))


@pytest.mark.parametrize('failure', ['audit','grant','expiry','template','scope','exception',
                                     'status','estimate','gap','ref','guard','ordering'])
def test_no_partial_publication(monkeypatch, failure):
    log = Audit()
    ctx = syn.planning_context()
    grant = syn.grant(ctx)
    now = ctx.as_of
    s = host(audit=log, grants=lambda:grant, now=lambda:now)
    body = nodes(s)
    old = s.dispatch(PLAN, body)['data']['draft_ref']
    body['nodes'][0]['walltime_s'] += 1
    saved = baseline(s)
    original = drafts.response
    secret = 'PRIVATE_EI_B_CANARY'
    def crash(*args, **kwargs):
        raise ValueError(secret)
    def intervene(p, name, draft):
        nonlocal now, grant
        r = original(p, name, draft)
        if failure=='grant':
            grant = replace(grant,active=False)
        if failure=='expiry':
            now = ctx.expires_at
        if failure=='template':
            grant = replace(grant,revoked=frozenset({'row'}))
        if failure=='scope':
            grant = replace(grant,scopes=grant.scopes-{PLAN})
        if failure=='exception':
            crash()
        if failure=='status':
            r['status'] = 'OK'
        if failure=='estimate':
            r['data']['estimate']['jobs'] += 1
        if failure=='gap':
            r['data']['gaps'].append(dict(node_id='n0',reason=secret))
        if failure=='ref':
            r['data']['draft_ref'] = old
        if failure=='guard':
            r['guards']['reservation_releases'] = 1
        if failure=='ordering':
            r['data']['nodes'].reverse()
        return r
    with monkeypatch.context() as m:
        m.setattr(drafts,'response',intervene)
        if failure=='audit':
            m.setattr(log,'record',crash)
        result = s.dispatch(PLAN, body)
    assert result['reason'] == dict(audit='AUDIT_UNAVAILABLE',grant='SESSION_UNAVAILABLE',
        expiry='SESSION_UNAVAILABLE',template='REF_UNAVAILABLE',scope='SCOPE_DENIED',
        exception='INTERNAL_ERROR').get(failure,'OUTPUT_INVALID')
    assert secret not in str((log.events,result))
    assert baseline(s) == saved and not any(result['guards'].values())
    if failure not in ('expiry','grant','scope','template'):
        assert s.dispatch(PREVIEW,dict(draft_ref=old))['status']=='DRAFT_ONLY'


@pytest.mark.parametrize('fault',['session','close','expired','project','snapshot','revision',
                                  'revoked','template','subject','draft','scope','invalidated'])
def test_draft_lifecycle(fault):
    ctx = syn.planning_context()
    grant = syn.grant(ctx)
    now = ctx.as_of
    s = host(now=lambda:now, grants=lambda:grant)
    args = nodes(s)
    ref = s.dispatch(PLAN,args)['data']['draft_ref']
    if fault=='session':
        s = host()
    if fault=='close':
        s.close()
        assert not s._drafts._items
    if fault=='expired':
        now = ctx.expires_at
    if fault=='project':
        grant = replace(grant,project_ref='other')
    if fault=='snapshot':
        grant = replace(grant,snapshot_ref='other')
    if fault=='revision':
        s._snapshot = catalog(revision='revision2')
    if fault=='revoked':
        grant = replace(grant,active=False)
    if fault in ('draft','subject','template'):
        grant = replace(grant,revoked=frozenset([dict(subject='material',template='row',draft=ref)[fault]]))
    if fault=='scope':
        grant = replace(grant,scopes=grant.scopes-{PREVIEW})
    if fault=='invalidated':
        s.invalidate(ref)
        assert s.dispatch(PLAN,args)['reason']=='REF_UNAVAILABLE'
    r = s.dispatch(PREVIEW,dict(draft_ref=ref))
    assert r['status'] in ('DENIED','REVIEW_REQUIRED') and 'data' not in r


def test_tampered_preview_and_read(monkeypatch):
    s = host()
    body = nodes(s)
    ref = s.dispatch(PLAN,body)['data']['draft_ref']
    saved = baseline(s)
    original = drafts.response
    def wrong(*args):
        r = original(*args)
        r['data']['checks'][0]['state'] = 'REVIEW_ONLY'
        return r
    monkeypatch.setattr(drafts,'response',wrong)
    assert s.dispatch(PREVIEW,dict(draft_ref=ref))['reason']=='OUTPUT_INVALID'
    assert saved==baseline(s)
    resource = 'get_available_resources'
    read = dispatcher._HANDLERS[resource]
    def tamper(p, args):
        r = read(p,args)
        r['status'] = 'DRAFT_ONLY'
        p.projection_bytes = canonical(r)
        return r
    monkeypatch.setitem(dispatcher._HANDLERS,resource,tamper)
    assert s.dispatch(resource,{})['reason']=='OUTPUT_INVALID'


def test_local_off_static_demo(monkeypatch,capsys):
    args = ['demo','--scenario','draft-two-spins']
    assert main(args)==0
    raw = capsys.readouterr().out
    monkeypatch.setitem(sys.modules,'openai',None)
    assert main(args)==0 and capsys.readouterr().out==raw
    r = json.loads(raw)
    assert r['mode']=='LOCAL_OFF' and r['status']=='DRAFT_ONLY' and not any(r['guards'].values())
    d = r['draft']
    assert d['estimate']==dict(jobs=2,slot_seconds=230400,storage_bytes=None) and d['slot_hours']==64
    assert d['layers']==[['n1','n2'],['n3']] and d['spins']==dict(n1='FM',n2='AFM1')
    assert [x['state'] for x in d['checks']]==['WAIT_INPUT','WAIT_INPUT','WAIT_PARENT']


def test_at15_m3_and_plans(tmp_path,monkeypatch,capsys):
    from ai_chem_input.early_integration import report  # load the CLI renderer before the file trap
    from ai_chem_input.submission import runner, service, store, worker, models
    from ai_chem_input.monitoring import field, metadata, capture
    from ai_chem_input.queue.simulation import controller
    from pathlib import Path
    cap, measured, hist = fixtures()
    ctx, allowed = scope(cap,hist)
    base = catalog()
    marker = 'PRIVATE_EI_B_CANARY'
    monkeypatch.setitem(sys.modules,'openai',None)
    monkeypatch.setenv('EI_TEST_MARKER',marker)
    for name in ('fence','approval','reservation','research','db','POTCAR'):
        (tmp_path/name).write_text(marker)
    def before():
        return {p.name:(p.stat().st_mode,p.stat().st_mtime_ns,p.read_bytes()) for p in tmp_path.iterdir()}
    prior = before(),canonical((cap,measured,hist))
    calls, opened = [], set()
    def stop(*args,**kwargs):
        calls.append(True)
        raise AssertionError('forbidden')
    for obj,key in ((service,'submit'),(runner.BoundedRunner,'query'),(runner.BoundedRunner,'dispatch'),
                    (worker,'once'),(store.SubmissionStore,'connect'),(sqlite3,'connect'),
                    (field,'collect'),(metadata,'measure'),(capture,'acquire'),(controller,'create'),
                    (socket,'socket'),(os,'getenv'),(subprocess,'Popen')):
        monkeypatch.setattr(obj,key,stop)
    schemas = {str(Path(models.__file__).parent/'schemas'/f) for f in ('config.json','request.json')}
    active = False
    def guard(event,args):
        if not active:
            return
        if event=='open' and args[0] in schemas and args[1] in (None,'r') and not (args[2] & (os.O_ACCMODE | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            opened.add(args[0])
        elif event.startswith(('open','os.','socket.','sqlite3.','subprocess.','shutil.')):
            stop()
    sys.addaudithook(guard)
    log = Audit()
    try:
        active = True
        snap = from_m3(ctx,cap,measured,hist,visibility=allowed,templates=base.templates,subjects=base.subjects)
        s = host(snap,ctx=ctx,now=ctx.as_of,audit=log)
        body = nodes(s)
        good = project(s,body)
        bad = [s.dispatch(PLAN,dict(body,sql=marker)),s.dispatch(PREVIEW,dict(draft_ref=marker)),
               s.dispatch('submit',dict(path=marker))]
        assert main(['demo','--scenario','draft-two-spins'])==0
    finally:
        active = False
    assert not calls and opened==schemas and prior==(before(),canonical((cap,measured,hist)))
    assert good['status']=='DRAFT_ONLY' and good['data']['ranked_candidates']==[]
    assert good['data']['selected_request_id'] is None and not good['data']['registered']
    assert all('data' not in r for r in bad)
    assert all(not any(r['guards'].values()) for r in [good]+bad)
    assert len(log.events)==6 and all(e['tokens']==e['cost']==0 for e in log.events)
    output = str((good,bad,log.events,capsys.readouterr().out))
    assert all(secret not in output for secret in (marker,'synthetic_owner','/SYNTHETIC','intent_1001'))


def test_inconsistent_staged_draft(monkeypatch):
    s = host()
    body = nodes(s)
    orig = drafts.project
    def tamper(*args):
        staged = orig(*args)
        proposal = json.loads(staged.proposal)
        proposal['estimate']['jobs'] += 1
        return replace(staged, proposal=canonical(proposal))
    monkeypatch.setattr(drafts,'project',tamper)
    prior = baseline(s)
    assert s.dispatch(PLAN,body)['reason']=='OUTPUT_INVALID'
    assert baseline(s)==prior
