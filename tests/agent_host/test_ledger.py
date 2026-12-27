import multiprocessing as mp
import os
import sqlite3

import pytest

from ai_chem_agent import Stop
from ai_chem_agent.ledger import Caps, Ledger, NAME
from ai_chem_agent.profiles import (MODELS, SHORT, INPUT, OUTPUT, Usage, arithmetic, maximum,
                                    nano, prices, profile, validate)
from ai_chem_agent.campaign import Campaign, TEST_CAPS


def test_rates():
    assert list(arithmetic().values()) == ['0.288','2.880','5.760','23.040','31.968']
    assert nano('0.00000000001') == nano('0.000000001') == 1
    assert Usage(100,20,0,15).cost(MODELS[0]) == 20000
    assert Usage(100,20,50,15,10,20).cost(MODELS[0]) == 18750
    assert Usage(SHORT,100).cost(MODELS[-1]) == SHORT*8000+4000000
    assert Usage(SHORT+1,100).cost(MODELS[-1]) == (SHORT+1)*16000+6000000
    assert maximum(MODELS[-1],SHORT+1,1)==(SHORT+1)*40000+60000
    for m in MODELS:
        p,r = profile(m), prices(m)
        assert validate(p,r)==m and p['enabled'] is p['verified_capabilities'] is False
        assert p['resolved_model_version'] is None
        for change in [dict(enabled=True), dict(reasoning_effort='low'), dict(service_tier='auto'),
                       dict(verified_capabilities=True)]:
            with pytest.raises(Stop):
                validate(dict(p,**change),r)
        for bad in (None,dict(r,short=None),dict(r,version='unknown'),dict(r,verified=True)):
            with pytest.raises(Stop):
                validate(p,bad)
    with pytest.raises(Stop):
        validate(profile(MODELS[0]),prices(MODELS[1]))


@pytest.mark.parametrize('args', [(0,0,1),(-1,0),(1,1,1,0,1),(1,1,0,2),(True,1),(1,0.1)])
def test_usage_bounds(args):
    with pytest.raises(Stop):
        Usage(*args)


@pytest.mark.parametrize('i,o', [(INPUT+1,1),(10,OUTPUT+1),(0,1),(5,0)])
def test_limits(i,o):
    with pytest.raises(Stop):
        maximum(MODELS[0],i,o)


def _plan(root,caps):
    db=Ledger.create(root,caps)
    db.plan('test',{}, {str(i):(m,1,'G1') for i,m in enumerate(MODELS)},True)
    return db


def reserve_worker(root,caps,i,ratio,start,results):
    db=Ledger(root,caps)
    attempt=db.claim(str(i),'session'+str(i))
    start.wait(10)
    try:
        db.reserve(attempt,1,7,ratio)
    except Stop as exc:
        results.put(str(exc))
    else:
        results.put('OK')


def test_process_atomicity(tmp_path):
    maximums = [maximum(m,999) for m in MODELS]
    limit = sum(maximums)-1
    caps = Caps(limit,limit)
    root = tmp_path/'shared'
    db = _plan(root,caps)
    ctx = mp.get_context('spawn')
    barrier, queue = ctx.Barrier(4), ctx.Queue()
    workers = [ctx.Process(target=reserve_worker,args=(root,caps,i,999,barrier,queue)) for i in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(20)
        assert w.exitcode==0
    assert sorted(queue.get(timeout=2) for _ in workers) == ['BUDGET','OK','OK','OK']
    assert len(db.totals('model'))==3 and db.totals()['RESERVED']<=limit
    assert sum(db.totals('question').values()) == sum(db.totals('campaign').values())


def test_daily_global_and_mixed_settlements(tmp_path):
    root=tmp_path/'own'
    m=MODELS[0]
    cap=maximum(m,200)
    caps=Caps(cap*3,cap,(cap*2,)*4)
    db=_plan(root,caps)
    a=db.claim('0','one')
    key=db.reserve(a,1,1,200)
    db.start(key)
    with pytest.raises(Stop):
        db.start(key)
    with pytest.raises(Stop):
        db.cancel(key)
    db.unknown(key)
    db.unknown(key)
    db=Ledger(root,caps)
    assert db.totals()=={'USAGE_UNKNOWN':cap}
    b=db.claim('1','two')
    with pytest.raises(Stop,match='BUDGET'):
        db.reserve(b,1,2,200)
    u=Usage(100,5,10,2)
    for _ in range(2):
        assert db.settle(key,u,'r','t')=='SETTLED'
    with pytest.raises(Stop,match='CONFLICT'):
        db.settle(key,u,'different','t')
    with pytest.raises(Stop, match='BUDGET'):
        db.reserve(a,2,1,200)
    k=db.reserve(a,2,2,200)
    db.start(k)
    db.settle(k,u,'r2','t2')
    assert db.totals()=={'SETTLED':2*u.cost(m)}
    assert db.totals('day')=={1:u.cost(m),2:u.cost(m)}
    k=db.reserve(a,3,3,200)
    db.cancel(k)
    db.cancel(k)
    assert db.totals()['CANCELLED_BEFORE_SEND']==0
    with pytest.raises(Stop):
        db.start(k)


def test_per_model_and_over_limit_trip(tmp_path):
    db=_plan(tmp_path/'models',Caps(10**10,10**10,(1,10**10,10**10,10**10)))
    with pytest.raises(Stop,match='BUDGET'):
        db.reserve(db.claim('0','x'),1,0,1)
    key=db.reserve(db.claim('1','y'),1,1,1)
    db.start(key)
    u=Usage(2000000,30000)
    assert db.settle(key,u,'r','t')=='OVER_LIMIT'
    db=Ledger(db.root,db.caps)
    assert db.totals()['OVER_LIMIT']==u.cost(MODELS[1])>maximum(MODELS[1],1)
    with pytest.raises(Stop,match='OVER_LIMIT'):
        db.reserve(db.claim('2','z'),1,3,10)


def kill_at(root, stage):
    c=Campaign(Ledger(root,TEST_CAPS))
    def exit_now(point):
        if point==stage:
            os._exit(77)
    c.execute(c.order[12],checkpoint=exit_now)


@pytest.mark.parametrize('stage,state', [('CLAIMED',None), ('RESERVED','RESERVED'),
    ('DISPATCH_STARTED','DISPATCH_STARTED'),('RECEIVED','DISPATCH_STARTED'),
    ('SETTLED','SETTLED'),('RECORDED','SETTLED')])
def test_actual_crash_then_no_repeat(campaign,stage,state):
    db=campaign.ledger
    w=mp.get_context('spawn').Process(target=kill_at,args=(db.root,stage))
    w.start()
    w.join(20)
    assert w.exitcode==77
    fresh=Campaign(Ledger(db.root,db.caps))
    old=fresh.ledger.totals()
    assert set(old)==({state} if state else set())
    assert fresh.status()['review']==int(stage!='RECORDED')
    assert fresh.execute(fresh.order[12]) is None and fresh.ledger.totals()==old


@pytest.mark.parametrize('damage',['pragma','file','limits','schema','lock','manifest','closed'])
def test_fail_closed(campaign,damage):
    db=campaign.ledger
    file=db.root/NAME
    if damage=='file':
        file.write_bytes(b'invalid')
    elif damage=='limits':
        with pytest.raises(Stop):
            Ledger(db.root,Caps())
        return
    elif damage=='manifest':
        with pytest.raises(Stop,match='MANIFEST'):
            db.plan(campaign.name,{'changed':True},campaign.slots)
        return
    elif damage=='closed':
        with pytest.raises(FileExistsError):
            Ledger.create(db.root,db.caps)
        return
    else:
        with db.tx() as conn:
            if damage=='lock':
                with pytest.raises(sqlite3.OperationalError):
                    Ledger(db.root,db.caps,timeout=0.01)
                return
            conn.execute('PRAGMA user_version=2' if damage=='pragma' else 'DROP TABLE trace')
    with pytest.raises(Stop):
        Ledger(db.root,db.caps)
