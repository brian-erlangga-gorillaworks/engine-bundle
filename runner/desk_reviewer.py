"""Authorize Notes QA on this single-user, loopback-only Windows dashboard."""
import os
from desk_tracker import NOTES


def reviewer(request, project):
    return local_owner(request) if project==NOTES else None


def local_owner(request):
    if os.name != 'nt' or request.client_address[0] != '127.0.0.1':
        return None
    client, server = request.client_address[1], request.server.server_port
    if not all(type(port) is int and 0 < port <= 65535 for port in (client,server)):
        return None
    try:
        return _owner(client, server)
    except (OSError,ValueError,AttributeError,OverflowError):
        return None


def _owner(client, server):
    # Match only this request's connection. No asserted browser identity, subprocess,
    # stored account credentials, or cached authorization between requests.
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE, BOOL, LPVOID
    from contextlib import ExitStack
    import socket

    def api(library, name, result, *types):
        call=getattr(c.WinDLL(library,use_last_error=True),name)
        call.restype=result
        call.argtypes=types
        return call

    ptr=c.POINTER(DWORD)
    tcp=api('iphlpapi','GetTcpTable2',DWORD,LPVOID,ptr,BOOL)
    open_process=api('kernel32','OpenProcess',HANDLE,DWORD,BOOL,DWORD)
    close=api('kernel32','CloseHandle',BOOL,HANDLE)
    current=api('kernel32','GetCurrentProcess',HANDLE)
    open_token=api('advapi32','OpenProcessToken',BOOL,HANDLE,DWORD,c.POINTER(HANDLE))
    info=api('advapi32','GetTokenInformation',BOOL,HANDLE,DWORD,LPVOID,DWORD,ptr)
    equal=api('advapi32','EqualSid',BOOL,LPVOID,LPVOID)
    well_known=api('advapi32','IsWellKnownSid',BOOL,LPVOID,DWORD)
    get_name=api('secur32','GetUserNameExW',c.c_ubyte,DWORD,c.c_wchar_p,ptr)

    class Row(c.Structure):  # MIB_TCPROW2
        _fields_=[(name,DWORD) for name in ('state','local','port','remote','dest','pid','offload')]

    def peer():
        length=DWORD(16384)
        loopback=int.from_bytes(socket.inet_aton('127.0.0.1'),'little')
        for _ in range(3):
            if not 4 <= length.value <= 16*1024*1024:
                break
            buf=c.create_string_buffer(length.value)
            error=tcp(buf,c.byref(length),False)
            if error==122:  # ERROR_INSUFFICIENT_BUFFER
                continue
            if error:break
            count=DWORD.from_buffer(buf).value
            match=None
            for row in (Row*count).from_buffer(buf,4):
                if (row.state==5 and row.local==row.remote==loopback and
                    (row.port & 65535)==socket.htons(client) and (row.dest & 65535)==socket.htons(server)):
                    if match is not None:return None
                    match=row.pid
            return match
        return None

    with ExitStack() as handles:
        def user(process):
            token=HANDLE()
            if not open_token(process,0x0008,c.byref(token)):  # TOKEN_QUERY
                raise OSError()
            handles.callback(close,token)
            # TokenUser only. Keep SID storage alive through the comparison.
            storage=c.create_string_buffer(512)
            length=DWORD()
            if not info(token,1,storage,len(storage),c.byref(length)):
                raise OSError()
            return storage

        pid=peer()
        if not pid:return None
        process=open_process(0x1000,False,pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:return None
        handles.callback(close,process)
        local,remote=user(current()),user(process)
        sid=LPVOID.from_buffer(local)
        if any(well_known(sid,k) for k in (13,22,23,24)):  # anonymous and service identities
            return None
        if not equal(sid,LPVOID.from_buffer(remote)) or peer()!=pid:
            return None
        name=c.create_unicode_buffer(512)
        size=DWORD(len(name))
        if get_name(2,name,c.byref(size)) and name.value and name.value.isprintable():
            return name.value
    return None
