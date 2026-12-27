"""Only explicit setup may download the pinned public time-zone wheel."""
import hashlib
from pathlib import Path
import sys

from ai_chem_agent import check
from ai_chem_agent.security import write_new, verify

WHEEL = 'tzdata-2025.2-py2.py3-none-any.whl'
URL = ('https://files.pythonhosted.org/packages/5c/23/'
       'c7abc0ca0a1526a0774eca151daeb8de62ec457e77262b66b359c3c7679e/'+WHEEL)
DIGEST = '1a403fada01ff9221ca8044d701868fa132215d84beb92242d9acd2147f667a8'


def check_wheel(raw):
    check(hashlib.sha256(raw).hexdigest()==DIGEST, 'TZDATA_HASH')


def provision(root, wheel, download):
    target = root/WHEEL
    if target.exists():
        activate(root)
        return
    if wheel:
        path = Path(wheel)
        check(path.is_file() and not path.is_symlink() and path.stat().st_size<2000000, 'WHEEL')
        data = path.read_bytes()
    else:
        check(download, 'TZDATA_REQUIRED')
        from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
        class Fixed(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                return None
        with build_opener(ProxyHandler({}),Fixed()).open(URL,timeout=30) as response:
            data = response.read(2000000)
    check_wheel(data)
    write_new(target,data)
    activate(root)


def activate(root):
    path = root/WHEEL
    verify(path)
    check(path.stat().st_size<2000000, 'WHEEL')
    check_wheel(path.read_bytes())
    sys.path.insert(0,str(path))
