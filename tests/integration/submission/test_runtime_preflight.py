"""Exercise master permission and toolchain checks with private synthetic installs."""
from pathlib import Path
import stat
import subprocess

import pytest


@pytest.fixture
def preflight(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import runtime_preflight
    return runtime_preflight


@pytest.mark.parametrize('unsafe',['lib/python3.9/__pycache__','lib/python3.9/unused.py',
                                    'lib/python3.9/__pycache__/unused.pyc','lib/python3.9/_unused.so',
                                    'lib/libcrypto.so.1.1'])
def test_tree_rejects_then_accepts_only_after_remediation(preflight,tmp_path,monkeypatch,unsafe):
    root = tmp_path/'install'
    cache = root/'lib/python3.9/__pycache__'
    cache.mkdir(parents=True)
    for path in ('lib/python3.9/unused.py','lib/python3.9/__pycache__/unused.pyc',
                 'lib/python3.9/_unused.so','lib/libcrypto.so.1.1'):
        (root/path).write_bytes(b'unchanged')
    for path in root.rglob('*'):
        path.chmod(0o755 if path.is_dir() else 0o644)
    # Model a protected mount at the fixture root; /tmp itself is shared.
    def fixture_mount(p):
        assert p == root
        return p
    monkeypatch.setattr(preflight,'checked_target',fixture_mount)
    bad = root/unsafe
    clean_mode = stat.S_IMODE(bad.stat().st_mode) & ~0o022
    bad.chmod(clean_mode | 0o020)
    with pytest.raises(ValueError,match='unsafe permissions') as exc:
        preflight.runtime_tree(root)
    assert str(bad) in str(exc.value) and bad.stat().st_mode & 0o020
    bad.chmod(clean_mode)
    assert preflight.runtime_tree(root) == 7
    assert all(p.read_bytes()==b'unchanged' for p in root.rglob('*') if p.is_file())


def test_absent_static_lib_rejects_before_compiler(preflight,tmp_path,monkeypatch):
    monkeypatch.setattr(preflight,'checked_target',lambda p:p)
    monkeypatch.setattr(subprocess,'run',lambda *a,**kw:pytest.fail('unexpected compiler invocation'))
    with pytest.raises(ValueError,match='libc.a'):
        preflight.static_tools(tmp_path)


def test_checked_target_rejects_unsafe_lookup_before_missing_leaf(preflight):
    # Every supported test platform uses a shared, writable /tmp. The name
    # below is never opened; the writable ancestor alone must stop lookup.
    if not Path('/tmp').stat().st_mode & 0o022:
        pytest.skip('requires a shared temporary directory')
    with pytest.raises(ValueError,match='unsafe permissions: /tmp|unexpected owner: /tmp'):
        preflight.checked_target('/tmp/absent-runtime-dependency')
