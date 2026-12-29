"""Two explicit Windows launches. Local receipts establish continuity, not host attestation."""
import os
from pathlib import Path, PureWindowsPath
import re
import sys
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import check
from .security import check_windows_path, verify, windows_location, write_new
from .smoke_policy import digest
from .smoke_store import Journal

ACTIONS = ('PersistenceStart','PersistenceVerify','PersistenceStatus')
TEMP_NAME = re.compile(r'(?:tmp|temp|sandbox|(?:#!)?sandbox\.(?:\{[a-f0-9-]{32,36}\}|[a-f0-9-]{32,36}))',
                       re.IGNORECASE)
ROOT_NAMES = ('AI-Chem','AI-Chem-B2-1','AI-Chem-B3-A','AI-Chem-B3-C','AI-Chem-B3-C-1','AI-Chem-B4-A','AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6')


def check_locations(root, local, temporary, execution):
    """PureWindowsPath compares complete components, case-insensitively."""
    root,local = PureWindowsPath(root),PureWindowsPath(local)
    check_windows_path(local)
    check(root in [local/name for name in ROOT_NAMES], 'PERSISTENCE_ROOT')
    temps = [PureWindowsPath(p) for p in temporary]
    for temp in temps:
        check_windows_path(temp)
    for p in (root,*map(PureWindowsPath,execution)):
        check_windows_path(p)
        check(not any(TEMP_NAME.fullmatch(part) or part.casefold().startswith('#!sandbox.')
                      for part in p.parts)
              and not any(t==p or t in p.parents for t in temps), 'PERSISTENCE_TEMPORARY')


def native_locations(root, creating=False):
    from .winacl import local_app_data
    local = Path(local_app_data())
    check(local==Path(os.environ['LOCALAPPDATA']),'PERSISTENCE_ROOT')
    temp = [Path(os.environ[k]) for k in ('TMP','TEMP') if os.environ.get(k)]
    execution = [Path(sys.executable),Path(__file__),Path.cwd()]
    check_locations(root,local,temp,execution)
    # A new versioned installation has no root yet. Check all existing ancestors.
    existing = [local,*execution]
    if not creating or os.path.lexists(root):
        existing.append(root)
    for p in existing:
        windows_location(p)
        check(p.resolve(strict=True)==p,'PERSISTENCE_ROOT')
    check_locations(root,local,[t.resolve(strict=False) for t in temp],execution)


def identity(path, directory=False):
    verify(path,directory=directory,root=directory)
    st = path.stat()
    check(st.st_ino>0 and st.st_dev>0, 'FILE_IDENTITY')
    return digest([os.path.normcase(str(path.resolve(strict=True))),st.st_dev,st.st_ino])


def marker(root,context,lanes,create=False,*,readonly=False):
    """Compare file IDs and independently pinned INIT content on every reopen."""
    state = root/'state'
    path = state/'b2.id'
    initial = create and not os.path.lexists(path)
    if initial:
        check(not any(os.path.lexists(root/lane/'b2-smoke.sqlite3') for lane in lanes)
              and not any(state.glob('persistence-*.json')), 'INSTALLATION_CHANGED')
    else:
        check(os.path.lexists(path),'INSTALLATION_MARKER')
        verify(path)
    binding = dict(version=1,scope=digest(context),root=identity(root,True),
                   runtime=identity(root/'runtime.id'),state=identity(state,True),databases={})
    for lane in lanes:
        journal = Journal(root/lane,context,create=initial,readonly=readonly)
        h = journal.read()
        binding['databases'][lane] = dict(file=identity(journal.path),id=h.installation,
                                         sentinel=h.sentinel)
    if initial:
        write_new(path,canonical(binding))
    verify(path)
    check(path.read_bytes()==canonical(binding),'INSTALLATION_CHANGED')
    return digest(binding)


def launch(host_pid):
    from .winacl import process_start
    check(type(host_pid) is int and 0<host_pid<2**32 and host_pid!=os.getpid(),'HOST_REQUIRED')
    shell = process_start(host_pid)
    agent = process_start(os.getpid())
    check(0<shell<agent,'HOST_REQUIRED')
    return dict(shell=shell,agent=agent,nonce=uuid4().hex)


def _receipt(path,installation,previous):
    verify(path)
    check(path.stat().st_size<=2048,'RECEIPT')
    item = loads(path.read_bytes())
    check(type(item) is dict and set(item)=={'installation','previous','run','seal'},'RECEIPT')
    seal = item.pop('seal')
    check(seal==digest(item) and item['installation']==installation and
          item['previous']==previous,'RECEIPT')
    run = item['run']
    check(type(run) is dict and set(run)=={'shell','agent','nonce'} and
          type(run['shell']) is type(run['agent']) is int and 0<run['shell']<run['agent']
          and re.fullmatch('[0-9a-f]{32}',run['nonce']), 'RECEIPT')
    return run,seal


def continuity(root,installation,action,run=None):
    """Only explicit actions can write, and neither action replaces a prior receipt."""
    first = root/'state'/'persistence-first.json'
    second = root/'state'/'persistence-second.json'

    def save(path,prior):
        check(run is not None,'HOST_REQUIRED')
        item = dict(installation=installation,previous=prior,run=run)
        write_new(path,canonical(dict(item,seal=digest(item))))

    if action=='PersistenceStart':
        check(not os.path.lexists(second),'RECEIPT')
        save(first,None)
    if not os.path.lexists(first):
        check(not os.path.lexists(second) and action!='PersistenceVerify','RECEIPT_MISSING')
        return 'NOT_RUN',None,None
    old,link = _receipt(first,installation,None)
    if action=='PersistenceVerify':
        check(run and run['shell']>old['agent'] and run['nonce']!=old['nonce'],'INDEPENDENT_RUN')
        save(second,link)
    if not os.path.lexists(second):
        return 'PENDING',link,None
    new,seal = _receipt(second,installation,link)
    check(new['shell']>old['agent'] and new['nonce']!=old['nonce'],'INDEPENDENT_RUN')
    return 'PASS',link,seal
