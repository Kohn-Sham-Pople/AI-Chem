"""Workstation transport. B1 injection remains test-only. B2 uses a dedicated worker."""
from dataclasses import dataclass, field
import json
import time

from . import Stop, check

HOST = 'api.openai.com'
PATH = '/v1/responses'
COUNT = PATH+'/input_tokens'
ENVELOPE = 1024 * 1024


@dataclass(frozen=True)
class Reply:
    status: int
    raw: bytes = field(repr=False)
    request_id: str = field(repr=False)


def _live_credential():
    # The legacy test transport must never read a credential, including in B2.
    raise Stop('API_DISABLED')


def _https():
    secret = _live_credential()
    import http.client
    import ssl
    from functools import partial
    context = ssl.create_default_context()
    check(context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED, 'TLS')
    return partial(http.client.HTTPSConnection, context=context), lambda: secret


def log_headers():
    return {'Authorization':'[REDACTED]', 'Content-Type':'application/json'}


def _post(body, credential, connect, remaining, path=PATH, route=None):
    """One fresh http.client connection. No redirects, retries or proxy discovery."""
    check(HOST == 'api.openai.com' and path in ('/v1/responses','/v1/responses/input_tokens'), 'ENDPOINT')
    check(type(body) is bytes and 0 < len(body) <= ENVELOPE, 'SIZE')
    client = connect(HOST, timeout=remaining())
    try:
        client.set_debuglevel(0)
        client.connect()
        client.sock.settimeout(remaining())
        headers = {'Content-Type':'application/json','Authorization':'Bearer '+credential()}
        if route is not None:
            import re
            check(len(route)==2 and re.fullmatch('org[-_][A-Za-z0-9_-]{3,80}',route[0])
                  and re.fullmatch('proj_[A-Za-z0-9_-]{3,80}',route[1]),'CREDENTIAL_SCOPE')
            headers.update({'OpenAI-Organization':route[0],'OpenAI-Project':route[1]})
        client.request('POST',path,body=body,headers=headers)
        client.sock.settimeout(remaining())
        response = client.getresponse()
        length = response.getheader('Content-Length')
        if length is not None:
            check(length.isdecimal() and int(length) <= ENVELOPE, 'SIZE')
        from http.client import IncompleteRead
        try:
            data = response.read(ENVELOPE+1)
        except IncompleteRead:
            raise Stop('DISCONNECT') from None
        check(len(data) <= ENVELOPE, 'SIZE')
        check(length is None or len(data) == int(length), 'DISCONNECT')
        return Reply(response.status, data, response.getheader('x-request-id', ''))
    finally:
        client.close()


def _worker(body, seconds, factory, path=PATH, route=None):
    end = time.monotonic()+seconds

    def remaining():
        left = end-time.monotonic()
        check(left > 0, 'TIMEOUT')
        return left

    try:
        connect, credential = factory()
        reply = _post(body, credential, connect, remaining, path, route)
        meta = json.dumps([reply.status, reply.request_id]).encode()
        check(len(meta) <= 1024, 'TRANSPORT')
        data = meta+b'\n'+reply.raw
    except TimeoutError:
        data = b'TIMEOUT'
    except OSError:
        data = b'CONNECTION'
    except Stop as exc:
        data = str(exc).encode() if str(exc) in ('SIZE','DISCONNECT','API_DISABLED','TIMEOUT') else b'TRANSPORT'
    except BaseException:
        data = b'TRANSPORT'
    return data


# A fresh interpreter instead of inheriting the parent's environment, cwd,
# stdio or open descriptors via multiprocessing.spawn. The only supported
# injection is a trusted test factory, never selected by a provider or CLI.
_WORKER = """
import sys,json,importlib,functools
roots,module,name,args,seconds=json.loads(sys.stdin.buffer.readline())
sys.path[:0]=roots
from ai_chem_agent.transport import _worker
factory=functools.partial(getattr(importlib.import_module(module),name),*args)
data=_worker(sys.stdin.buffer.read(),seconds,factory)
sys.stdout.buffer.write(data)
"""


def _launch(factory, seconds):
    import functools
    import os
    from pathlib import Path
    import subprocess
    import sys
    import sysconfig
    fn, args = factory, ()
    if isinstance(factory, functools.partial):
        check(not factory.keywords, 'FACTORY')
        fn, args = factory.func, factory.args
    base = Path(__file__).resolve().parents[2]
    module = sys.modules[fn.__module__]
    location = Path(module.__file__).resolve().parent
    check(location == base/'tests'/'agent_host' and fn.__module__.isidentifier()
          and getattr(module, fn.__name__, None) is fn, 'FACTORY')
    roots = [str(base/'agent_host'), str(base/'src'), str(location), sysconfig.get_path('purelib')]
    info = json.dumps([roots,fn.__module__,fn.__name__,args,seconds]).encode()+b'\n'
    env = {'SystemRoot':os.environ['SystemRoot']} if os.name == 'nt' else {}
    return info, subprocess.Popen([sys.executable,'-I','-S','-B','-c',_WORKER],
        env=env, cwd=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, close_fds=True)


class IsolatedHTTP:
    """Single-flight fake HTTP. Deadline covers process startup and blocked pipe I/O."""
    def __init__(self, factory=_https):
        self.factory = factory
        self.outstanding = None

    def send(self, body, seconds, cancelled):
        check(self.factory is not _https, 'API_DISABLED')
        return self._exchange(body, seconds, cancelled, lambda: _launch(self.factory,seconds))

    def _exchange(self, body, seconds, cancelled, launch):
        from concurrent.futures import ThreadPoolExecutor
        check(type(body) is bytes and len(body)<=ENVELOPE, 'SIZE')
        check(self.outstanding is None and 0 < seconds <= 30, 'TIMEOUT')
        check(not cancelled(), 'CANCELLED')
        end = time.monotonic()+seconds
        with ThreadPoolExecutor(max_workers=1) as pool:
            info,worker = launch()
            self.outstanding = worker
            try:
                with worker:
                    try:
                        result = pool.submit(worker.communicate, info+body)
                        while not result.done():
                            check(not cancelled(), 'CANCELLED')
                            left = end-time.monotonic()
                            check(left > 0, 'TIMEOUT')
                            time.sleep(min(left,0.01))
                        check(not cancelled(), 'CANCELLED')
                        check(time.monotonic()<end, 'TIMEOUT')
                        raw,_ = result.result()
                        check(worker.returncode==0 and 0<len(raw)<=ENVELOPE+1025, 'TRANSPORT')
                    finally:
                        if worker.poll() is None:
                            worker.kill()
                        worker.wait()
                        pool.shutdown(wait=True)
            finally:
                self.outstanding = None
        if b'\n' not in raw:
            check(raw in (b'SIZE', b'DISCONNECT', b'API_DISABLED', b'TIMEOUT',
                          b'CONNECTION', b'TRANSPORT'), 'TRANSPORT')
            raise Stop(raw.decode('ascii'))
        meta, data = raw.split(b'\n',1)
        status, request_id = json.loads(meta)
        return Reply(status,data,request_id)
