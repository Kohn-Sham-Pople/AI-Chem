"""Private Agent storage. The decision logic is testable without claiming Windows evidence."""
import os
from pathlib import Path
import stat

from . import check

SYSTEM = 'S-1-5-18'
ADMINS = 'S-1-5-32-544'
FULL = 0x1f01ff
# Reject links, reparse points, offline and recall-on-access objects.
UNSAFE_ATTRIBUTES = 0x400 | 0x1000 | 0x40000 | 0x80000 | 0x100000 | 0x400000


def check_acl(user, owner, entries, directory, protected, root):
    check(user and user == owner and user not in (SYSTEM, ADMINS) and entries, 'ACL_OWNER')
    check(not root or protected, 'ACL_INHERITANCE')
    self_access = False
    for kind, flags, mask, sid in entries:
        # Only ordinary ACCESS_ALLOWED_ACE. Reject unknown, conditional, object
        # and inherit-only entries, even when the current file looks private.
        check(kind == 0 and not flags & ~0x13 and sid in (user, SYSTEM, ADMINS), 'ACL_TRUST')
        check(not root or not flags & 0x10, 'ACL_INHERITANCE')
        if sid == user and mask & FULL == FULL and (not directory or flags & 3 == 3):
            self_access = True
    check(self_access, 'ACL_ACCESS')


def check_windows_path(path):
    check(path.is_absolute() and len(path.drive)==2 and path.drive[1]==':'
          and all(x not in ('.','..') and ':' not in x and not x.endswith((' ','.'))
                  and x.casefold() not in ('public','dropbox','google drive','icloud drive')
                  and not x.casefold().startswith('onedrive') for x in path.parts[1:]), 'LOCAL_PATH')


def windows_location(path):
    from . import winacl
    check_windows_path(path)
    check(winacl.fixed_disk(path.anchor), 'LOCAL_DISK')
    for part in reversed((path, *path.parents)):
        info = part.lstat()
        check(not info.st_file_attributes & UNSAFE_ATTRIBUTES, 'REPARSE')


def verify(path, directory=False, root=False):
    path = Path(path)
    check(path.is_absolute() and '..' not in path.parts, 'PRIVATE')
    if os.name == 'nt':
        windows_location(path)
    st = path.lstat()
    check(stat.S_ISDIR(st.st_mode) if directory else
          stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'PRIVATE')
    check(path.resolve(strict=True) == path, 'PRIVATE')
    if os.name == 'nt':
        from . import winacl
        user, owner, entries, protected = winacl.read(path)
        check_acl(user, owner, entries, directory, protected, root)
    else:
        check(st.st_uid == os.getuid() and
              (stat.S_IMODE(st.st_mode) == 0o700 if directory else not st.st_mode & 0o077),
              'PRIVATE')


def create_private(path):
    path = Path(path)
    check(path.is_absolute() and '..' not in path.parts, 'PRIVATE')
    if os.name == 'nt':
        from . import winacl
        check_windows_path(path)
        windows_location(path.parent)
        winacl.create(path)
    else:
        check(path.parent.resolve(strict=True) == path.parent, 'PRIVATE')
        path.mkdir(mode=0o700)
    verify(path, directory=True, root=True)


def write_new(path, data):
    verify(path.parent, directory=True)
    if os.name == 'nt':
        # Same-directory rename on Windows never replaces a competing file.
        # A crash leaves only a private staging file, never a partial destination.
        import uuid
        check(not os.path.lexists(path), 'EXISTS')
        stage = path.with_name('.pending-'+uuid.uuid4().hex)
        _write(stage, data)
        os.rename(stage, path)
        verify(path)
    else:
        _write(path, data)


def _write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    try:
        verify(path)
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            check(written > 0, 'WRITE')
            view = view[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    verify(path)
