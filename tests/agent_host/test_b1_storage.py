from pathlib import PureWindowsPath
import os

import pytest

from ai_chem_agent import Stop
from ai_chem_agent.ledger import Caps,Ledger,NAME
from ai_chem_agent.profiles import MODELS,maximum
from ai_chem_agent.security import check_acl, check_windows_path, FULL, ADMINS, SYSTEM, write_new
from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256,canonical

USER = 'S-1-5-21-1-2-3-1000'
GOOD = [(0,3,FULL,sid) for sid in (USER,SYSTEM,ADMINS)]


def test_sid_policy_and_inheritance():
    check_acl(USER,USER,GOOD,True,True,True)
    check_acl(USER,USER,[(0,16,FULL,USER)],False,False,False)
    for entries in ([],[(0,0,FULL,USER)],[(0,3,1,USER)],[(1,3,FULL,USER)],
                    [(0,19,FULL,USER)],[(0,11,FULL,USER)]):
        with pytest.raises(Stop):
            check_acl(USER,USER,entries,True,True,True)
    for owner,protected in [(SYSTEM,True),(USER,False)]:
        with pytest.raises(Stop):
            check_acl(USER,owner,GOOD,True,protected,True)


@pytest.mark.parametrize('sid',['S-1-1-0','S-1-5-11','S-1-5-32-545','S-1-5-21-1-2-3-1001'])
def test_broad_sid_rejected_even_for_inherited_read(sid):
    for flags,rights in [(16,1),(0,2)]:
        with pytest.raises(Stop,match='ACL_TRUST'):
            check_acl(USER,USER,GOOD+[(0,flags,rights,sid)],False,False,False)


@pytest.mark.parametrize('name',[r'\\server\share\directory',r'\\?\C:\root',r'C:\Users\Public\data',
                                 r'C:\OneDrive - example\private',r'C:\offline:ads',
                                 r'C:\offline\..\unsafe',r'C:\x\folder.'])
def test_reject_network_and_ambiguous_paths(name):
    with pytest.raises(Stop):
        check_windows_path(PureWindowsPath(name))
    check_windows_path(PureWindowsPath('C:/개인 환경/'+('긴 폴더/'*60)+'검증'))


@pytest.mark.parametrize('ending',['','-journal','-wal','-shm'])
def test_hardlink_sqlite_sidecars(campaign,tmp_path,ending):
    db=campaign.ledger
    path=db.root/(NAME+ending)
    if ending:
        path.write_bytes(b'not a database')
    os.link(path,tmp_path/'linked')
    with pytest.raises(Stop,match='PRIVATE'):
        db.totals()


def test_no_symlinked_output_or_journal(campaign,tmp_path):
    root=campaign.ledger.root
    output=tmp_path/'private'
    output.write_bytes(b'unchanged')
    (root/'report').symlink_to(output)
    with pytest.raises(FileExistsError):
        write_new(root/'report',b'new')
    (root/(NAME+'-journal')).symlink_to(output)
    with pytest.raises(Stop,match='PRIVATE'):
        campaign.ledger.totals()
    assert output.read_bytes()==b'unchanged'


def test_campaign_budget_does_not_refund_across_days(tmp_path):
    limit=maximum(MODELS[0],100)
    caps=Caps(limit*10,limit*2,per_campaign=limit)
    db=Ledger.create(tmp_path/'개인 폴더',caps)
    for plan in ('first','other'):
        db.plan(plan,{}, {plan:(MODELS[0],1,'G1'),plan+'2':(MODELS[0],1,'G2')}, True)
        key=db.reserve(db.claim(plan,plan),1,1,100)
        db.start(key)
        db.unknown(key)
        db=Ledger(db.root,caps)
        with pytest.raises(Stop,match='BUDGET'):
            db.reserve(db.claim(plan+'2',plan+'2'),1,2,100)
    assert db.totals('campaign')=={'first':limit,'other':limit}


def test_no_repricing_even_if_record_digest_updated(campaign):
    db=campaign.ledger
    campaign.execute(campaign.order[0])
    total=db.totals()
    with db.tx() as sql:
        raw=loads(sql.execute('SELECT snapshot FROM pricing').fetchone()[0])
        raw['price']['version']='alien'
        raw=canonical(raw)
        sql.execute('UPDATE pricing SET snapshot=?,digest=?',(raw,sha256(raw)))
    with pytest.raises(Stop,match='PRICE_VERSION'):
        Ledger(db.root,db.caps)
    assert db.totals()==total


def test_block_orphan_charge_on_restart(campaign):
    db=campaign.ledger
    campaign.execute(campaign.order[0])
    with db.tx() as sql:
        sql.execute('DELETE FROM pricing')
    with pytest.raises(Stop,match='CORRUPT'):
        Ledger(db.root,db.caps)


def test_exposure_counts_ambiguous_starts_as_unresolved(tmp_path):
    limit=maximum(MODELS[0],100)
    db=Ledger.create(tmp_path/'agent',Caps(3*limit,3*limit))
    db.plan('plan',{}, {s:(MODELS[0],1,s) for s in 'ab'},True)
    first,second=[db.reserve(db.claim(k,k),1,0,100) for k in 'ab']
    db.start(first)
    assert db.exposure()==dict(reserved_cost=limit,settled_cost=0,unresolved_cost=limit)
    db.unknown(first)
    db.cancel(second)
    assert Ledger(db.root,db.caps).exposure()==dict(reserved_cost=0,settled_cost=0,unresolved_cost=limit)
