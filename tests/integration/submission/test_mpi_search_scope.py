"""Exercise glibc 2.12 candidate scope on a synthetic filesystem."""
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256


@pytest.fixture
def search(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import open_d_site as site
    lib,usr,intel,mkl,mpi = [tmp_path/name for name in ('lib64','usr/lib64','opt/intel','opt/mkl','opt/mpi')]
    for path in (lib,usr,intel,mkl,mpi):
        path.mkdir(parents=True)
    monkeypatch.setattr(site,'SYSTEM_SEARCH_DIRS',(str(lib),str(usr)))
    monkeypatch.setattr(site,'INTEL',str(intel))
    monkeypatch.setattr(site,'MKL',str(mkl)+'/')
    monkeypatch.setattr(site,'MPI_LIB',str(mpi))
    unrelated = [usr/'audit',usr/'perl5/vendor_perl/auto/Amanda',usr/'perl5/vendor_perl/Amanda',usr/'amanda']
    for path in unrelated:
        path.mkdir(parents=True,exist_ok=True)
    normal = lib/'librt.so.1'
    variant = lib/'rtkaio/librt.so.1'
    variant.parent.mkdir()
    header = b'\x7fELF\x02\x01' + b'\0'*12+b'\x3e\0'
    normal.write_bytes(header+b'normal')
    variant.write_bytes(header+b'rtkaio')
    monkeypatch.setattr(site,'LEGACY_RTKAIO',str(variant))
    cache = [f'librt.so.1 (libc6,x86-64) => {normal}\n']
    monkeypatch.setattr(site.subprocess,'run',lambda *a,**kw:
                        SimpleNamespace(returncode=0,stderr=b'',stdout=''.join(cache).encode()))
    lstat = Path.lstat
    checked = []
    inaccessible = {usr/'audit'}
    unsafe = set(unrelated[1:])
    def checked_lstat(path,*args,**kwargs):
        checked.append(path)
        if path in inaccessible:
            raise PermissionError(f'inaccessible {path}')
        return lstat(path,*args,**kwargs)
    monkeypatch.setattr(Path,'lstat',checked_lstat)
    def chain(operand):
        path = Path(operand)
        st = path.lstat()
        return str(path),[dict(path=str(path),uid=521 if path in unsafe else 0,gid=0,mode=0o755,
                               kind=stat.S_IFMT(st.st_mode),effective_writable=False,device=4,inode=st.st_ino)]
    monkeypatch.setattr(site,'chain',chain)
    monkeypatch.setattr(site.boundary,'protected_target',Path)
    monkeypatch.setattr(site,'open_read',lambda path:open(path,'rb'))
    monkeypatch.setattr(site,'inspect',lambda path:dict(sha256=sha256(Path(path).read_bytes())))
    approved = {'librt.so.1':dict(path=str(normal),sha256=sha256(normal.read_bytes()))}
    return SimpleNamespace(site=site,lib=lib,variant=variant,normal=normal,approved=approved,cache=cache,
                           unrelated=unrelated,inaccessible=inaccessible,unsafe=unsafe,checked=checked)


def test_unrelated_program_trees_and_nested_rtkaio_are_outside_scope(search):
    scope = search.site.search_scope()
    before = search.site.search_inventory({'approved':search.approved},scope=scope)
    assert before['rtkaio']['scope'] == 'EXCLUDED'
    assert before['rtkaio']['selection'] == 'NOT_PROBED'
    assert not set(search.unrelated+[search.variant,search.variant.parent]) & set(search.checked)
    assert before['candidates'][0]['sources'] == ['cache','directory']
    after = search.site.search_inventory({'approved':search.approved},scope=scope)
    assert canonical(before) == canonical(after)
    assert search.site.verify_search_inventory(after,search.approved,scope)


@pytest.mark.parametrize('inaccessible',[False,True])
def test_relevant_hwcap_candidate_cannot_be_unsafe_or_inaccessible(search,inaccessible):
    candidate = search.lib/'tls/x86_64/librt.so.1'
    candidate.parent.mkdir(parents=True)
    candidate.write_bytes(search.normal.read_bytes())
    (search.inaccessible if inaccessible else search.unsafe).add(candidate)
    with pytest.raises(PermissionError if inaccessible else InputError):
        search.site.search_inventory({'approved':search.approved})


def test_cache_route_exposes_rtkaio_and_preserves_unapproved_candidate_details(search):
    search.cache.append(f'librt.so.1 (libc6,x86-64) => {search.variant}\n')
    errors = []
    report = search.site.search_inventory({'approved':search.approved},
                                         on_error=lambda path,exc:errors.append((path,exc.code)))
    assert errors == [(str(search.variant),'OPEN_D_SEARCH_ALTERNATIVE')]
    rtkaio = report['rtkaio']
    assert rtkaio['scope'] == 'CANDIDATE' and rtkaio['sources'] == ['cache'] and rtkaio['selection'] == 'NOT_PROBED'
    row, = rtkaio['candidates']
    assert row['canonical'] == str(search.variant)
    assert row['components'][-1]['uid'] == 0
    assert row['pin']['sha256'] == sha256(search.variant.read_bytes())
    assert row['status'] == 'UNAPPROVED'
    with pytest.raises(InputError,match='OPEN_D_SEARCH_ALTERNATIVE'):
        search.site.verify_search_inventory(report,search.approved,search.site.search_scope())


def test_search_replay_rejects_changes_to_reviewed_scope(search):
    scope = search.site.search_scope()
    report = search.site.search_inventory({'approved':search.approved},scope=scope)
    report['directories'].append(str(search.variant.parent))
    with pytest.raises(InputError,match='OPEN_D_SEARCH_REPLAY'):
        search.site.verify_search_inventory(report,search.approved,scope)
