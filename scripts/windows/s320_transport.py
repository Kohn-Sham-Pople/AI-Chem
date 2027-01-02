"""One TLS connection per request. No credential to a child process or IPC."""
import http.client
import os
import ssl
import threading
import time

from ai_chem_agent import Stop, check, transport


def exchange(path,body,secret,route,ready):
    # DNS and peer I/O cannot extend the caller deadline. No second send or redirect.
    check(not os.environ.get('SSLKEYLOGFILE'),'TLS')
    until = time.monotonic()+30
    expired = threading.Event()
    done = threading.Event()
    result = []
    connection = []

    def remaining():
        left = until-time.monotonic()
        check(not expired.is_set() and left>0,'NETWORK_TIMEOUT')
        return left

    class Single(http.client.HTTPSConnection):
        def request(self,*args,**kwargs):
            check(self.sock is not None,'CONNECTION')
            remaining()
            ready()
            self.sock.settimeout(remaining())
            self.auto_open = False
            super().request(*args,**kwargs)

    def connect(host,timeout):
        context = ssl.create_default_context()
        check(context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED,'TLS')
        client = Single(host,timeout=timeout,context=context)
        connection.append(client)
        return client

    def worker():
        try:
            reply = transport._post(body,lambda:secret,connect,remaining,path,route)
            remaining()
            result.append(reply)
        except TimeoutError:
            result.append('NETWORK_TIMEOUT')
        except Stop as exc:
            result.append(str(exc) if str(exc) in ('REVOKED','GRANT_MARGIN','SESSION_SEND_MARGIN',
                          'NETWORK_TIMEOUT','SIZE','DISCONNECT','TLS') else 'TRANSPORT')
        except BaseException:
            result.append('CONNECTION')
        finally:
            done.set()

    threading.Thread(target=worker,daemon=True).start()
    try:
        check(done.wait(remaining()),'NETWORK_TIMEOUT')
        if type(result[0]) is str:
            raise Stop(result[0])
        return result[0]
    finally:
        expired.set()
        secret = None
        if connection and not done.is_set():
            connection[0].close()
