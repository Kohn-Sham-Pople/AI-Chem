"""Windows interactive input, never argv, persistent settings, inherited secrets or echo."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import Stop, check
from .transport import COUNT, PATH, IsolatedHTTP
from .smoke_policy import CountGrant
from .smoke_wire import reviewed_binding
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
    return hidden('실제 전용 비밀키만 입력. 표시명·공개 ID 금지. 비표시, Ctrl+U 전체 지우기, Esc 취소')


def hidden(prompt):
    import msvcrt
    check(os.name=='nt' and sys.stdin.isatty() and sys.stderr.isatty(), 'CONSOLE')
    print(prompt,file=sys.stderr,flush=True)
    chars = []
    overflow = False
    while True:
        c = msvcrt.getwch()
        if c in ('\x03','\x1b'):
            raise KeyboardInterrupt
        if c=='\r':
            if msvcrt.kbhit():
                while msvcrt.kbhit():
                    msvcrt.getwch()
                raise Stop('PRIVATE_INPUT')
            check(not overflow,'CREDENTIAL')
            return ''.join(chars)
        if c=='\x15':
            chars.clear()
            overflow = False
            print('입력 없음',file=sys.stderr,flush=True)
            continue
        if overflow:
            continue
        if c=='\b':
            if chars:
                chars.pop()
                if not chars:
                    print('입력 없음',file=sys.stderr,flush=True)
        else:
            if not chars:
                print('입력 있음',file=sys.stderr,flush=True)
            if len(chars)==512:
                overflow = True  # Drain until reset/Enter. Never spill into a later prompt.
            else:
                chars.append(c)


# Fixed imports only. A private pipe carries the single request. No proxy or
# SSLKEYLOGFILE inherited from the workstation, no stdout/stderr diagnostics.
_CHILD = """
import sys,json,ssl,http.client,functools
root,path,seconds,key,count_only,route=json.loads(sys.stdin.buffer.readline())
if count_only and path!='/v1/responses/input_tokens':
    raise ValueError
sys.path.insert(0,root)
from ai_chem_agent.transport import _worker
def factory():
    ctx=ssl.create_default_context()
    if not ctx.check_hostname or ctx.verify_mode!=ssl.CERT_REQUIRED:
        raise ValueError
    return functools.partial(http.client.HTTPSConnection,context=ctx),lambda:key
sys.stdout.buffer.write(_worker(sys.stdin.buffer.read(),seconds,factory,path,route))
"""


def _pipe(path,seconds,secret,*,count_only=False,route=None):
    import json
    check(path in (COUNT,PATH) and (not count_only or
          path==COUNT=='/v1/responses/input_tokens'), 'ENDPOINT')
    root=Path(__file__).resolve().parents[1]
    info=json.dumps([str(root),path,seconds,validate(secret),count_only,route]).encode()+b'\n'
    child=subprocess.Popen([sys.executable,'-I','-S','-B','-c',_CHILD],cwd=root,
                           env={'SystemRoot':os.environ['SystemRoot']} if os.name=='nt' else {},
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           close_fds=True)
    return info,child


class WindowsChannel:
    """Created only inside an explicitly confirmed live stage. No public raw-send CLI."""
    def __init__(self, grant, journal, confirm):
        check(os.name=='nt' and not journal.simulated and type(grant) is CountGrant
              and grant.mode=='API_SYNTHETIC' and journal.root.parent.name=='AI-Chem-B3-A', 'LIVE_DISABLED')
        self.grant,self.journal,self.confirm = grant,journal,confirm
        self.http = IsolatedHTTP()
        self._issued = set()
        self._key = self._permit = None

    def authorize(self):
        import time
        self.grant.verify(self.journal.context,int(time.time()),False)
        check(self.journal.read().installation==self.grant.journal_id, 'INSTALLATION_CHANGED')
        self.confirm()
        if self._key is None:
            self._key = inject(_console)

    def permit(self,attempt,seq,path,body):
        check(path==COUNT=='/v1/responses/input_tokens','ENDPOINT')
        check(seq not in self._issued and self._permit is None,'REPLAY')
        row = self.journal.read().calls[-1]
        self.grant.permits('count',row['stage'])
        check(row['attempt']==attempt and row['seq']==seq and row['category']=='count'
              and row['dispatch']=='POSSIBLE' and row['cost_status']=='USAGE_UNKNOWN'
              and row['binding']==reviewed_binding(row['model'])
              and row['binding']['count']==sha256(body),'DISPATCH_BINDING')
        self.authorize()
        self._issued.add(seq)
        self._permit = (path,sha256(body))

    def send(self,path,body,seconds,cancelled):
        check(path==COUNT=='/v1/responses/input_tokens','ENDPOINT')
        self.grant.permits('count',self.journal.read().steps[-1]['stage'])
        check(self._key is not None and self._permit==(path,sha256(body)),'CREDENTIAL')
        self._permit = None
        # permit() has just revalidated the grant, installation and exact body.
        return self.http._exchange(body,seconds,cancelled,
                                   lambda:_pipe(COUNT,seconds,self._key,count_only=True))

    def close(self):
        self._key = self._permit = None


class S2Channel(WindowsChannel):
    """Independent permit for each side of one reserved G4 pair."""
    def __init__(self, grant, journal, confirm, *, desk=None):
        from .smoke_policy import ManagedGrant, S2Grant
        self.desk = desk
        self.wall = time.time
        if type(grant) is ManagedGrant:
            from .operations import Desk
            check(type(desk) is Desk and desk.db is journal and confirm==desk.confirm
                  and desk.active and desk.active[0]==grant
                  and grant.lane==journal.root.name,'LIVE_DISABLED')
            self.wall = desk.io.wall
        else:
            check(desk is None and os.name=='nt' and type(grant) is S2Grant
                  and journal.root.name=='live' and journal.root.parent.name=='AI-Chem-B3-C-1',
                  'LIVE_DISABLED')
        check(not journal.simulated and grant.mode=='API_SYNTHETIC','LIVE_DISABLED')
        self.grant,self.journal,self.confirm = grant,journal,confirm
        self.http = IsolatedHTTP()
        self._issued = set()
        self._key = self._permit = None

    def authorize(self):
        if self.desk is None:
            return super().authorize()
        self.confirm()
        if self._key is None:
            reader = self.desk.io.credential if self.desk.isolated else _console
            key = inject(reader)
            self.desk.check_key(key)
            self.confirm()
            self._key = key

    def _match(self,attempt,seq,path,body):
        from dataclasses import asdict
        from .smoke_store import day, verify_s2_count
        from .smoke_policy import digest, authorized_plan, reservation_basis, reservation_amount
        h = self.journal.read()
        check(1<=seq==len(h.calls)<=8,'ORDER')
        req = authorized_plan(self.grant)[seq-1]
        row = h.calls[-1]
        now = int(self.wall())
        tariffs = self.grant.verify(self.journal.context,now,False)
        self.grant.permits(req['category'],'S2')
        check(h.installation==self.grant.journal_id and
              h.manifest==digest([asdict(self.grant),[asdict(t) for t in tariffs]])
              and h.last_time<=now and day(row['reserved_at'])==day(now)
              and h.steps[-1]['status']=='INTERRUPTED_OR_RUNNING'
              and row['attempt']==attempt and row['seq']==seq and row['key']=='G4'
              and row['stage']=='S2' and row['turn']==1 and row['dispatch']=='POSSIBLE'
              and row['cost_status']=='USAGE_UNKNOWN' and req['path']==path
              and all(req[k]==row[k] for k in ('model','category','binding'))
              and sha256(body)==req['binding']['count' if path==COUNT else 'create'],
              'DISPATCH_BINDING')
        tariff = tariffs[(seq-1)//2]
        check(row['tariff']==digest(asdict(tariff)),'PRICE_EVIDENCE')
        maximum = tariff.count_fee
        if path==PATH:
            prev = h.calls[-2]
            verify_s2_count(prev)
            check(prev['attempt']==attempt and prev['cost_status']=='SETTLED'
                  and prev['binding']==row['binding'] and prev['tariff']==row['tariff']
                  and prev['count_receipt']==row['bound']['receipt']
                  and prev['verified_input_tokens']==row['counted_input_tokens'],'COUNT_BINDING')
            basis,cap = reservation_basis(self.grant,tariff,row['counted_input_tokens'],False,now)
            check(row['bound']['basis']==basis and row['bound']['input_ceiling']==cap,'COST')
            maximum = reservation_amount(self.grant,row['model'],cap,1024,False)
        check(maximum==row['reserved_maximum_cost'],'COST')
        # Check remaining headroom excluding this very reservation.
        h.calls.pop()
        h.budget(self.grant,row['model'],row['category'],maximum,now)

    def permit(self,attempt,seq,path,body):
        check(seq not in self._issued and self._permit is None,'REPLAY')
        if self.desk is not None and self.desk.personal:
            self.confirm()
        self._match(attempt,seq,path,body)
        self._issued.add(seq)
        self._permit = (attempt,seq,path,sha256(body))

    def send(self,path,body,seconds,cancelled):
        check(self._key is not None and self._permit is not None,'CREDENTIAL')
        attempt,seq,endpoint,wire = self._permit
        self._permit = None
        check(endpoint==path and sha256(body)==wire,'DISPATCH_BINDING')
        started = time.monotonic()
        self.confirm()
        self._match(attempt,seq,path,body)
        left = min(seconds-(time.monotonic()-started),self.grant.expires-self.wall())
        if self.desk is not None:
            from .operations import MIN_SEND
            if self.desk.capacity:
                self.desk.book.guard()
                self.confirm()
            self.desk.check_key(self._key)
            check(self.grant.expires-self.desk.now()>=MIN_SEND,'EXPIRED')
            check(not self.desk.exists('revoked'),'REVOKED')
            if self.desk.personal:
                left = min(left,seconds-(time.monotonic()-started))
                if self.desk.isolated:
                    return self.http._exchange(body,left,cancelled,
                        lambda:self.desk.io.pipe(path,left,self._key,self.desk.route))
                check(self.journal.root.name=='live' and os.name=='nt','LIVE_DISABLED')
                return self.http._exchange(body,left,cancelled,
                    lambda:_pipe(path,left,self._key,route=self.desk.route))
            if self.desk.isolated:
                return self.http._exchange(body,left,cancelled,
                    lambda:self.desk.io.pipe(path,left,self._key))
            check(self.journal.root.name=='live' and os.name=='nt','LIVE_DISABLED')
        return self.http._exchange(body,left,cancelled,lambda:_pipe(path,left,self._key))
