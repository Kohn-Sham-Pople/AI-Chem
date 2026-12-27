"""Private append-only-in-session metadata. No caller-controlled log fields or filenames."""
import os
from pathlib import Path
import stat

from ..config import loads
from ..provenance import canonical, sha256
from .contracts import BASE, VERSION, PIN, TOOLS


class Audit:
    """An in-memory log by default. A trusted host may supply an existing private folder."""
    def __init__(self, directory=None):
        self._events = []
        self._fd = None
        self._disk = directory is not None
        if self._disk:
            path = Path(directory)
            if path.anchor != '/' or '..' in path.parts:
                raise ValueError('AUDIT_PATH')
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            root = os.open('/', flags)
            try:
                for part in path.parts[1:]:
                    child = os.open(part, flags, dir_fd=root)
                    os.close(root)
                    root = child
                st = os.fstat(root)
                if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
                    raise ValueError('AUDIT_PRIVATE')
                name = 'ei-' + os.urandom(16).hex() + '.jsonl'
                self._fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW,
                                   0o600, dir_fd=root)
                os.fsync(root)
            except Exception:
                self.close()
                raise
            finally:
                os.close(root)

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    @property
    def events(self):
        return tuple(loads(row) for row in self._events)

    def record(self, *, trace, session, policy, snapshot, sequence, name, args, result, latency_ns, as_of):
        event = dict(trace_ref=trace, session_ref=session, mode='LOCAL_OFF',
                     model_id=None, model_version=None, effort=None, tokens=0, cost=0, cost_unknown=False,
                     contract_version=VERSION, contract_sha256=PIN, policy_ref=policy,
                     code_version='ei-b-1', base_sha=BASE, snapshot_ref=snapshot, as_of=as_of,
                     sequence=sequence, tool=name if type(name) is str and name in TOOLS else 'UNREGISTERED',
                     arguments_digest=sha256(canonical(args)) if args is not None else None,
                     result_digest=sha256(canonical(result)), latency_ns=latency_ns,
                     evidence_refs=[v['ref'] for v in result.get('evidence', [])],
                     status=result['status'], block_codes=result.get('reasons', [result.get('reason')]))
        self._append(event)

    def _append(self, event):
        line = canonical(event) + b'\n'
        if self._disk:
            if self._fd is None or os.write(self._fd, line) != len(line):
                raise OSError('AUDIT_WRITE')
            os.fsync(self._fd)
        self._events.append(line)

    def agent(self, **event):
        """Host-constructed metadata only, distinct from local tool audit rows."""
        self._append(dict(event, mode='SCRIPTED', model_id='scripted', model_version='1',
                          effort='medium', code_version='ei-c1-1', contract_version=VERSION,
                          contract_sha256=PIN, base_sha=BASE, policy_version='ei-c1-1',
                          tokens=0, cost=0, cost_unknown=False))
