"""Windows interactive input, never argv, persistent settings, inherited secrets or echo."""
import os
import re
import subprocess
import sys
from pathlib import Path

from . import Stop, check
from .transport import COUNT, PATH, IsolatedHTTP
from ai_chem_input.provenance import sha256


def validate(value):
    check(type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{20,512}',value), 'CREDENTIAL')
    return value


def inject(read):
    try:
        return validate(read())
    except (KeyboardInterrupt, EOFError):
        raise Stop('CANCELLED') from None
    except Exception:
        raise Stop('CREDENTIAL') from None


def _console():
    import msvcrt
    check(os.name=='nt' and sys.stdin.isatty() and sys.stderr.isatty(), 'CONSOLE')
    print('Private API credential (no echo, Esc cancels)',file=sys.stderr,flush=True)
    chars = []
    while len(chars)<=512:
        c = msvcrt.getwch()
        if c in ('\x03','\x1b'):
            raise KeyboardInterrupt
        if c=='\r':
            return ''.join(chars)
        if c=='\b':
            if chars:
                chars.pop()
        else:
            chars.append(c)
    raise Stop('CREDENTIAL')


# Fixed imports only. A private pipe carries the single request. No proxy or
# SSLKEYLOGFILE inherited from the workstation, no stdout/stderr diagnostics.
_CHILD = """
import sys,json,ssl,http.client,functools
root,path,seconds,key=json.loads(sys.stdin.buffer.readline())
sys.path.insert(0,root)
from ai_chem_agent.transport import _worker
def factory():
    ctx=ssl.create_default_context()
    if not ctx.check_hostname or ctx.verify_mode!=ssl.CERT_REQUIRED:
        raise ValueError
    return functools.partial(http.client.HTTPSConnection,context=ctx),lambda:key
sys.stdout.buffer.write(_worker(sys.stdin.buffer.read(),seconds,factory,path))
"""


def _pipe(path,seconds,secret):
    import json
    check(path in (COUNT,PATH),'ENDPOINT')
    root=Path(__file__).resolve().parents[1]
    info=json.dumps([str(root),path,seconds,validate(secret)]).encode()+b'\n'
    child=subprocess.Popen([sys.executable,'-I','-S','-B','-c',_CHILD],cwd=root,
                           env={'SystemRoot':os.environ['SystemRoot']} if os.name=='nt' else {},
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           close_fds=True)
    return info,child


class WindowsChannel:
    """Created only inside an explicitly confirmed live stage. No public raw-send CLI."""
    def __init__(self, grant, journal, confirm):
        check(os.name=='nt' and not journal.simulated and grant.mode=='API_SYNTHETIC','LIVE_DISABLED')
        self.grant,self.journal,self.confirm = grant,journal,confirm
        self.http = IsolatedHTTP()
        self._key = self._permit = None

    def authorize(self):
        import time
        self.grant.verify(self.journal.context,int(time.time()),False)
        self.confirm()
        if self._key is None:
            self._key = inject(_console)

    def permit(self,attempt,seq,path,body):
        self.authorize()
        row = self.journal.read().calls[-1]
        category,key = ('count','count') if path==COUNT else ('generation','create')
        self.grant.permits(category,row['stage'])
        check(row['attempt']==attempt and row['seq']==seq and row['category']==category
              and row['dispatch']=='POSSIBLE' and row['cost_status']=='USAGE_UNKNOWN'
              and row['binding'][key]==sha256(body),'DISPATCH_BINDING')
        self._permit = (path,sha256(body))

    def send(self,path,body,seconds,cancelled):
        self.grant.permits('count' if path==COUNT else 'generation',self.journal.read().steps[-1]['stage'])
        check(self._key is not None and self._permit==(path,sha256(body)),'CREDENTIAL')
        self._permit = None
        return self.http._exchange(body,seconds,cancelled,lambda:_pipe(path,seconds,self._key))

    def close(self):
        self._key = self._permit = None
