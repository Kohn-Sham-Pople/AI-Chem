"""Workstation transport. The real HTTPS factory is unreachable in this release."""
from dataclasses import dataclass, field
import json
import time

from . import Stop, check

HOST = 'api.openai.com'
PATH = '/v1/responses'
ENVELOPE = 1024 * 1024


@dataclass(frozen=True)
class Reply:
    status: int
    raw: bytes = field(repr=False)
    request_id: str = field(repr=False)


def _live_credential():
    # No credential lookup or operational approval source in this release.
    raise Stop('API_DISABLED')


def _https():
    secret = _live_credential()
    import http.client
    return http.client.HTTPSConnection, lambda: secret


def log_headers():
    return {'Authorization':'[REDACTED]', 'Content-Type':'application/json'}


def _post(body, credential, connect, remaining):
    """One fresh http.client connection. Only fake factories can run in C2-A."""
    client = connect(HOST, timeout=remaining())
    try:
        client.set_debuglevel(0)
        client.connect()
        client.sock.settimeout(remaining())
        client.request('POST', PATH, body=body, headers={
            'Content-Type': 'application/json', 'Authorization': 'Bearer '+credential()})
        client.sock.settimeout(remaining())
        response = client.getresponse()
        length = response.getheader('Content-Length')
        if length is not None:
            check(length.isdecimal() and int(length) <= ENVELOPE, 'SIZE')
        data = response.read(ENVELOPE+1)
        check(len(data) <= ENVELOPE, 'SIZE')
        check(length is None or len(data) == int(length), 'DISCONNECT')
        return Reply(response.status, data, response.getheader('x-request-id', ''))
    finally:
        client.close()


def _worker(shared, body, seconds, factory):
    end = time.monotonic()+seconds

    def remaining():
        left = end-time.monotonic()
        check(left > 0, 'TIMEOUT')
        return left

    try:
        connect, credential = factory()
        reply = _post(body, credential, connect, remaining)
        meta = json.dumps([reply.status, reply.request_id]).encode()
        check(len(meta) <= 1024, 'TRANSPORT')
        data = meta+b'\n'+reply.raw
    except TimeoutError:
        data = b'TIMEOUT'
    except Stop as exc:
        data = str(exc).encode() if str(exc) in ('SIZE','DISCONNECT','API_DISABLED','TIMEOUT') else b'TRANSPORT'
    except BaseException:
        data = b'TRANSPORT'
    shared[4:4+len(data)] = data
    shared[:4] = len(data).to_bytes(4, 'big')


class IsolatedHTTP:
    """No pool, redirects, proxy lookup, SDK or retries. Kill a blocked DNS/read/write worker."""
    def __init__(self, factory=_https):
        self.factory = factory
        self.outstanding = None

    def send(self, body, seconds, cancelled):
        check(self.factory is not _https, 'API_DISABLED')
        check(self.outstanding is None and 0 < seconds <= 30, 'TIMEOUT')
        check(not cancelled(), 'CANCELLED')
        import multiprocessing
        end = time.monotonic()+seconds
        ctx = multiprocessing.get_context('spawn')
        shared = ctx.RawArray('B', ENVELOPE+2048)
        worker = ctx.Process(target=_worker, args=(shared, body, seconds, self.factory))
        worker.start()
        self.outstanding = worker
        try:
            while worker.is_alive():
                check(not cancelled(), 'CANCELLED')
                left = end-time.monotonic()
                check(left > 0, 'TIMEOUT')
                worker.join(min(left, 0.025))
            check(not cancelled(), 'CANCELLED')
            check(time.monotonic() < end, 'TIMEOUT')
            length = int.from_bytes(bytes(shared[:4]), 'big')
            check(worker.exitcode == 0 and 0 < length <= len(shared)-4, 'TRANSPORT')
            raw = bytes(shared[4:4+length])
            if b'\n' not in raw:
                raise Stop(raw.decode('ascii'))
            meta, data = raw.split(b'\n', 1)
            status, request_id = json.loads(meta)
            return Reply(status, data, request_id)
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join()
            worker.close()
            self.outstanding = None
