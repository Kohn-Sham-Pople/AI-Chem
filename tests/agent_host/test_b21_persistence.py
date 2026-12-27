"""Portable continuity checks. Synthetic launch identities are never native Windows evidence."""
import os
from pathlib import Path, PureWindowsPath
import sqlite3
from types import SimpleNamespace

import pytest

from ai_chem_agent import Stop, persistence
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical,sha256

LOCAL=PureWindowsPath('C:/Profiles/Example/AppData/Local')
RUN=LOCAL/'AI-Chem'
BASE=PureWindowsPath('C:/Source')
CTX=scope('f'*40)
LANES=('offline',)
FIRST=dict(shell=10,agent=15,nonce='1'*32)
SECOND=dict(shell=20,agent=25,nonce='2'*32)


@pytest.mark.parametrize('name',['Attempt','Tempest','template','sandboxed','user-temp','mytemporary'])
def test_regular_paths_case_and_component_boundaries(name):
    local=PureWindowsPath('C:/Profiles')/name/'AppData/Local'
    persistence.check_locations(str(local/'AI-CHEM').upper(),local,
                                [local/'Temp',local/'AI-Chem'/ 'temp'],[BASE])


@pytest.mark.parametrize('name',['TMP','Temp','SaNdBoX','#!sandbox.{GUID}',
                                '#!SanDBox.{8f13c284-5071-4b6d-ac50-5c8c73ea01a2}',
                                'sandbox.32fff000-aaaa-bbbb-cccc-000000000000'])
@pytest.mark.parametrize('location',['local','execution'])
def test_disposable_ancestors(name,location):
    local=LOCAL if location=='execution' else LOCAL/name/'nested'
    with pytest.raises(Stop,match='PERSISTENCE_TEMPORARY'):
        persistence.check_locations(local/'AI-Chem',local,[],[BASE/name/'nested' if location=='execution' else BASE])


@pytest.mark.parametrize('index',[0,1])
def test_tmp_or_temp_under_normal_named_directory(index):
    paths=[BASE/'other',BASE/'another']
    paths[index]=str(LOCAL.parent).lower()
    with pytest.raises(Stop,match='PERSISTENCE_TEMPORARY'):
        persistence.check_locations(RUN,LOCAL,paths,[BASE])


@pytest.mark.parametrize('bad',[LOCAL/'elsewhere',RUN/'..'/'AI-Chem','relative',
                                'D:/Profiles/Example/AppData/Local/AI-Chem',''])
def test_wrong_or_unresolved_root(bad):
    with pytest.raises(Stop,match='PERSISTENCE_ROOT|LOCAL_PATH'):
        persistence.check_locations(bad,LOCAL,[],[BASE])


@pytest.fixture
def prepared(tmp_path):
    root=tmp_path/'root'
    create_private(root)
    for sub in ('state','offline'):
        create_private(root/sub)
    write_new(root/'runtime.id',b'private')
    install=persistence.marker(root,CTX,LANES,True)
    return root,install


def test_explicit_second_launch_and_receipt_link(prepared):
    root,install=prepared
    def check(action,run=None):
        assert persistence.marker(root,CTX,LANES)==install
        return persistence.continuity(root,install,action,run)
    assert check('Readiness')==('NOT_RUN',None,None)
    status,link,second=check('PersistenceStart',FIRST)
    assert status=='PENDING' and link and not second
    assert check('Readiness')==(status,link,None)
    with pytest.raises(Stop,match='INDEPENDENT_RUN'):
        check('PersistenceVerify',dict(SECOND,shell=FIRST['shell']))
    with pytest.raises(Stop,match='INDEPENDENT_RUN'):
        check('PersistenceVerify',dict(SECOND,nonce=FIRST['nonce']))
    with pytest.raises(Stop,match='INDEPENDENT_RUN'):
        check('PersistenceVerify',dict(SECOND,shell=14))
    passed,previous,receipt=check('PersistenceVerify',SECOND)
    assert passed=='PASS' and previous==link and receipt!=link
    assert check('PersistenceStatus')==('PASS',previous,receipt)
    with pytest.raises((FileExistsError,Stop)):
        check('PersistenceVerify',SECOND)


@pytest.mark.parametrize('file',['runtime.id','state/b2.id','offline/b2-smoke.sqlite3'])
def test_missing_marker_or_db_never_reinitialized(prepared,file):
    root,_=prepared
    (root/file).unlink()
    with pytest.raises((FileNotFoundError,Stop)):
        persistence.marker(root,CTX,LANES,True)
    assert not (root/file).exists()


@pytest.mark.parametrize('file',['offline/b2-smoke.sqlite3','runtime.id'])
def test_file_replacement_with_identical_bytes(prepared,file):
    root,_=prepared
    path=root/file
    previous=path.with_name('old')
    path.rename(previous)
    write_new(path,previous.read_bytes())
    with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
        persistence.marker(root,CTX,LANES)


def test_moved_root_or_link_rejected(prepared):
    root,_=prepared
    moved=root.with_name('moved')
    root.rename(moved)
    with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
        persistence.marker(moved,CTX,LANES)
    root.symlink_to(moved,target_is_directory=True)
    with pytest.raises(Stop,match='PRIVATE|REPARSE'):
        persistence.marker(root,CTX,LANES)


@pytest.mark.parametrize('fault,reason',[('missing','SENTINEL'),('changed','INSTALLATION_CHANGED'),
                                         ('digest','CORRUPT'),('schema','CORRUPT')])
def test_sentinel_and_schema(prepared,fault,reason):
    root,_=prepared
    conn=sqlite3.connect(root/'offline'/'b2-smoke.sqlite3')
    try:
        if fault=='schema':
            conn.execute('CREATE TABLE foreign_table(id INTEGER)')
        else:
            body=loads(conn.execute('SELECT body FROM events WHERE seq=1').fetchone()[0])
            if fault=='missing':
                del body['sentinel']
            else:
                body['sentinel']='0'*32
            raw=canonical(body)
            seal='broken' if fault=='digest' else sha256(raw)
            conn.execute('UPDATE events SET body=?, seal=? WHERE seq=1',(raw,seal))
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(Stop,match=reason):
        persistence.marker(root,CTX,LANES)


@pytest.mark.parametrize('fault',['missing','content','old_installation','wrong_link'])
def test_receipt_corruption_fails_closed(prepared,fault):
    root,install=prepared
    persistence.continuity(root,install,'PersistenceStart',FIRST)
    persistence.continuity(root,install,'PersistenceVerify',SECOND)
    path=root/'state'/'persistence-first.json'
    if fault=='missing':
        path.unlink()
    elif fault=='content':
        path.write_bytes(path.read_bytes().replace(b'"agent":15',b'"agent":16'))
    elif fault=='old_installation':
        install='0'*64
    else:
        path=root/'state'/'persistence-second.json'
        body=loads(path.read_bytes())
        del body['seal']
        body['previous']='3'*64
        path.write_bytes(canonical(dict(body,seal=sha256(canonical(body)))))
    with pytest.raises(Stop,match='RECEIPT'):
        persistence.continuity(root,install,'PersistenceStatus')


def test_no_pid_only_or_non_windows_promotion(monkeypatch,prepared):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'scripts/windows'))
    import smoke_actions as actions
    root,install=prepared
    out=dict(installation=install,windows_persistence='NOT_RUN')
    monkeypatch.setattr(actions,'WIN',False)
    actions.host_check(root,SimpleNamespace(action='PersistenceStart'),out,dict(full_replay=True))
    assert out['windows_persistence']=='NOT_RUN' and not list((root/'state').glob('persistence*'))
    # Exercise the portable decision logic, with no WMI/Win32 or actual host evidence.
    monkeypatch.setattr(actions,'WIN',True)
    monkeypatch.setattr(persistence,'native_locations',lambda _:None)
    monkeypatch.setattr(persistence,'launch',lambda pid:FIRST if pid==1 else SECOND)
    def act(name,pid):
        actions.host_check(root,SimpleNamespace(action=name,host_pid=pid,lane='offline'),
                           out,dict(full_replay=True))
        return out['persistence_status']
    assert act('PersistenceStart',1)=='PERSISTENCE_PENDING'
    assert act('Readiness',2)=='PERSISTENCE_PENDING'
    assert act('PersistenceVerify',2)=='PERSISTENCE_PASS'
    monkeypatch.setattr(persistence,'native_locations',lambda _:persistence.check_locations(
        RUN,LOCAL,[],[BASE/'#!sandbox.{GUID}']))
    assert act('Readiness',3)=='PERSISTENCE_BLOCKED'
