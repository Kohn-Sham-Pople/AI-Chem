"""Win32 owner and DACL inspection. No account lookups or privilege elevation."""
import ctypes as ct
from ctypes.wintypes import BOOL, BYTE, DWORD, HANDLE, LPCWSTR, LPWSTR, WORD
from functools import lru_cache
from . import check

PTR = ct.c_void_p
REF = ct.byref
kernel = ct.WinDLL('kernel32', use_last_error=True)
adv = ct.WinDLL('advapi32', use_last_error=True)


def function(lib, name, result, *args):
    f = getattr(lib,name)
    f.restype = result
    f.argtypes = args
    return f


class Attributes(ct.Structure):
    _fields_ = [('length',DWORD),('descriptor',PTR),('inherit',BOOL)]


class Ace(ct.Structure):
    _fields_ = [('kind',BYTE),('flags',BYTE),('size',WORD),('mask',DWORD)]


free = function(kernel,'LocalFree',PTR,PTR)
close = function(kernel,'CloseHandle',BOOL,HANDLE)
drive = function(kernel,'GetDriveTypeW',ct.c_uint,LPCWSTR)
process = function(kernel,'GetCurrentProcess',HANDLE)
mkdir = function(kernel,'CreateDirectoryW',BOOL,LPCWSTR,ct.POINTER(Attributes))
open_token = function(adv,'OpenProcessToken',BOOL,HANDLE,DWORD,PTR)
token_info = function(adv,'GetTokenInformation',BOOL,HANDLE,DWORD,PTR,DWORD,PTR)
to_string = function(adv,'ConvertSidToStringSidW',BOOL,PTR,PTR)
descriptor = function(adv,'ConvertStringSecurityDescriptorToSecurityDescriptorW',
                      BOOL,LPCWSTR,DWORD,PTR,PTR)
security = function(adv,'GetNamedSecurityInfoW',DWORD,LPCWSTR,DWORD,DWORD,PTR,PTR,PTR,PTR,PTR)
control = function(adv,'GetSecurityDescriptorControl',BOOL,PTR,PTR,PTR)
valid_acl = function(adv,'IsValidAcl',BOOL,PTR)
acl_info = function(adv,'GetAclInformation',BOOL,PTR,PTR,DWORD,DWORD)
get_ace = function(adv,'GetAce',BOOL,PTR,DWORD,PTR)


def fixed_disk(anchor):
    return drive(anchor) == 3


def sid(address):
    result = LPWSTR()
    check(address and to_string(address,REF(result)), 'ACL_SID')
    try:
        return result.value
    finally:
        free(ct.cast(result,PTR))


@lru_cache(maxsize=1)
def current():
    token = HANDLE()
    check(open_token(process(),8,REF(token)), 'ACL_TOKEN')
    try:
        size = DWORD()
        token_info(token,1,None,0,REF(size))
        check(0 < size.value <= 65536, 'ACL_TOKEN')
        buf = ct.create_string_buffer(size.value)
        check(token_info(token,1,buf,len(buf),REF(size)), 'ACL_TOKEN')
        return sid(PTR.from_buffer(buf).value)
    finally:
        close(token)


def create(path):
    # Protected, inheritable full control for the caller, SYSTEM and Administrators.
    sddl = 'D:P' + ''.join('(A;OICI;FA;;;'+s+')' for s in (current(),'SY','BA'))
    sd = PTR()
    check(descriptor(sddl,1,REF(sd),None), 'ACL_DESCRIPTOR')
    try:
        attrs = Attributes(ct.sizeof(Attributes),sd,False)
        if not mkdir(str(path),REF(attrs)):
            raise ct.WinError(ct.get_last_error())
    finally:
        free(sd)


def read(path):
    owner, acl, sd = PTR(), PTR(), PTR()
    # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
    check(security(str(path),1,5,REF(owner),None,REF(acl),None,REF(sd)) == 0, 'ACL_READ')
    try:
        flags, rev = WORD(), DWORD()
        info = (DWORD*3)()
        check(control(sd,REF(flags),REF(rev)) and flags.value & 4 and acl.value
              and valid_acl(acl) and acl_info(acl,info,ct.sizeof(info),2), 'ACL_DACL')
        entries = []
        for i in range(info[0]):
            address = PTR()
            check(get_ace(acl,i,REF(address)), 'ACL_ACE')
            a = Ace.from_address(address.value)
            check(a.kind==0 and a.size>=ct.sizeof(Ace)+8, 'ACL_ACE')
            entries.append((a.kind,a.flags,a.mask,sid(address.value+ct.sizeof(Ace))))
        return current(), sid(owner.value), entries, bool(flags.value & 0x1000)
    finally:
        free(sd)


def process_start(pid):
    # Win32 FILETIME. A recycled process ID does not preserve its creation time.
    open_process = function(kernel,'OpenProcess',HANDLE,DWORD,BOOL,DWORD)
    times = function(kernel,'GetProcessTimes',BOOL,HANDLE,PTR,PTR,PTR,PTR)
    handle = open_process(0x1000,False,pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    check(handle,'HOST_REQUIRED')
    try:
        fields = [ct.c_ulonglong() for _ in range(4)]
        check(times(handle,*(REF(v) for v in fields)), 'HOST_REQUIRED')
        return fields[0].value
    finally:
        close(handle)


def local_app_data():
    folder = function(ct.WinDLL('shell32'),'SHGetFolderPathW',ct.c_long,HANDLE,ct.c_int,
                      HANDLE,DWORD,LPWSTR)
    path = ct.create_unicode_buffer(260)
    check(folder(None,0x1c,None,0,path)==0 and path.value,'PERSISTENCE_ROOT')
    return path.value
