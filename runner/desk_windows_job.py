"""One private Windows job per file-backed status or closeout command.

CreateProcessW enrolls the launcher before it can run. The job itself is never
inherited. Refuse to launch if Windows cannot enforce the requested containment.
"""
import _winapi as win
import ctypes as c
from ctypes import wintypes as w
from contextlib import ExitStack
import math
import os
import threading
import msvcrt
import subprocess
import time

from desk_process import BACKGROUND_FLAGS

SIZE = c.c_size_t
PTR = c.c_void_p
DWORD = w.DWORD
HANDLE = w.HANDLE
KERNEL = c.WinDLL('kernel32', use_last_error=True)
JOB_LIST = 0x0002000D
HANDLE_LIST = 0x00020002
KILL_ON_JOB_CLOSE = 0x2000
EXTENDED_LIMITS = 9
BASIC_ACCOUNTING = 1
EXTENDED_STARTUPINFO_PRESENT = 0x80000
CREATE_UNICODE_ENVIRONMENT = 0x400


class Limits(c.Structure):
    _fields_ = [('process_time', c.c_int64), ('job_time', c.c_int64), ('flags', DWORD),
                ('min_ws', SIZE), ('max_ws', SIZE), ('active_limit', DWORD),
                ('affinity', SIZE), ('priority', DWORD), ('scheduling', DWORD)]


class ExtendedLimits(c.Structure):
    _fields_ = [('basic', Limits), ('io_counters', c.c_uint64 * 6), ('memory', SIZE * 4)]


class Accounting(c.Structure):
    _fields_ = [('times', c.c_int64 * 4), ('faults', DWORD), ('total', DWORD),
                ('active', DWORD), ('terminated', DWORD)]


class StartupInfoEx(c.Structure):
    _fields_ = [('cb', DWORD), ('reserved', PTR), ('desktop', PTR), ('title', PTR),
                ('window', DWORD * 7), ('flags', DWORD), ('show', w.WORD),
                ('reserved_size', w.WORD), ('reserved_data', PTR),
                ('stdin', HANDLE), ('stdout', HANDLE), ('stderr', HANDLE), ('attributes', PTR)]


class ProcessInfo(c.Structure):
    _fields_ = [('process', HANDLE), ('thread', HANDLE), ('pid', DWORD), ('tid', DWORD)]


def _api(name, result, *args):
    fn = getattr(KERNEL, name)
    fn.restype = result
    fn.argtypes = args
    return fn


_create_job = _api('CreateJobObjectW', HANDLE, PTR, w.LPCWSTR)
_configure = _api('SetInformationJobObject', w.BOOL, HANDLE, c.c_int, PTR, DWORD)
_query = _api('QueryInformationJobObject', w.BOOL, HANDLE, c.c_int, PTR, DWORD, PTR)
_terminate = _api('TerminateJobObject', w.BOOL, HANDLE, w.UINT)
_init = _api('InitializeProcThreadAttributeList', w.BOOL, PTR, DWORD, DWORD, PTR)
_update = _api('UpdateProcThreadAttribute', w.BOOL, PTR, DWORD, SIZE, PTR, SIZE, PTR, PTR)
_delete = _api('DeleteProcThreadAttributeList', None, PTR)
_create = _api('CreateProcessW', w.BOOL, w.LPCWSTR, w.LPWSTR, PTR, PTR, w.BOOL, DWORD,
               PTR, w.LPCWSTR, PTR, PTR)


def _checked(ok):
    if not ok:
        raise c.WinError(c.get_last_error())
    return ok


def _spawn(cmd, files, env, job):
    # Keep both arrays and the attribute storage alive through CreateProcessW.
    with ExitStack() as setup:
        size = SIZE()
        _init(None, 2, 0, c.byref(size))
        _checked(size.value)
        attrs = c.create_string_buffer(size.value)
        _checked(_init(attrs, 2, 0, c.byref(size)))
        setup.callback(_delete, attrs)
        jobs = (HANDLE * 1)(job)
        handles = (HANDLE * 3)()
        current = win.GetCurrentProcess()
        for index, file in enumerate(files):
            handle = win.DuplicateHandle(current, msvcrt.get_osfhandle(file.fileno()),
                                         current, 0, True, win.DUPLICATE_SAME_ACCESS)
            setup.callback(win.CloseHandle, handle)
            handles[index] = handle
        for key, data in ((JOB_LIST, jobs), (HANDLE_LIST, handles)):
            _checked(_update(attrs, 0, key, data, c.sizeof(data), None, None))
        si = StartupInfoEx(cb=c.sizeof(StartupInfoEx), flags=subprocess.STARTF_USESTDHANDLES,
                           stdin=handles[0], stdout=handles[1], stderr=handles[2],
                           attributes=c.addressof(attrs))
        pi = ProcessInfo()
        line = c.create_unicode_buffer(subprocess.list2cmdline(cmd))
        block = c.create_unicode_buffer(''.join(k+'='+env[k]+'\0' for k in sorted(env,key=str.upper))+'\0')
        flags = EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT | BACKGROUND_FLAGS
        _checked(_create(None, line, None, None, True, flags, block, None, c.byref(si), c.byref(pi)))
        win.CloseHandle(pi.thread)
        return pi.process


def _drain(job):
    # A batch launcher can exit first. Fence leftover writers before reading any result.
    stats = Accounting()
    def active():
        _checked(_query(job, BASIC_ACCOUNTING, c.byref(stats), c.sizeof(stats), None))
        return stats.active
    if active():
        _checked(_terminate(job, 1))
        deadline = time.monotonic() + 2
        while active():
            if time.monotonic() >= deadline:
                raise TimeoutError('Local command cleanup unconfirmed')
            time.sleep(.01)


def run_query(cmd, src, out, err, env, timeout):
    with ExitStack() as scope:
        job = _checked(_create_job(None, None))
        scope.callback(win.CloseHandle, job)
        limits = ExtendedLimits()
        limits.basic.flags = KILL_ON_JOB_CLOSE
        _checked(_configure(job, EXTENDED_LIMITS, c.byref(limits), c.sizeof(limits)))
        process = _spawn(cmd, (src, out, err), env, job)
        scope.callback(win.CloseHandle, process)
        status = win.WaitForSingleObject(process, math.ceil(timeout * 1000))
        _drain(job)
        if status == win.WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(cmd, timeout)
        if status != win.WAIT_OBJECT_0:
            raise OSError('Unknown local command state')
        return subprocess.CompletedProcess(cmd, win.GetExitCodeProcess(process))


class ArcStream:
    """A single interactive channel. The OS job owns even az.cmd grandchildren."""
    def __init__(self,cmd,env):
        self.scope=ExitStack()
        self.closed=False
        self.guard=threading.Lock()
        try:
            self.job=_checked(_create_job(None,None))
            self.scope.callback(win.CloseHandle,self.job)
            limits=ExtendedLimits()
            limits.basic.flags=KILL_ON_JOB_CLOSE
            _checked(_configure(self.job,EXTENDED_LIMITS,c.byref(limits),c.sizeof(limits)))
            with ExitStack() as child:
                r,w=os.pipe()
                src=child.enter_context(os.fdopen(r,'rb',buffering=0))
                self.stdin=self.scope.enter_context(os.fdopen(w,'w',encoding='utf-8',newline=''))
                r,w=os.pipe()
                out=child.enter_context(os.fdopen(w,'wb',buffering=0))
                self.stdout=self.scope.enter_context(os.fdopen(r,'r',encoding='utf-8'))
                err=child.enter_context(open(os.devnull,'wb'))
                self.proc=_spawn(cmd,(src,out,err),env,self.job)
                self.scope.callback(win.CloseHandle,self.proc)
                self.scope.callback(_drain,self.job)
        except BaseException:
            self.scope.close()
            raise

    def kill(self):
        with self.guard:
            if not self.closed:
                _checked(_terminate(self.job,1))

    def wait(self,timeout):
        if win.WaitForSingleObject(self.proc,math.ceil(timeout*1000))!=win.WAIT_OBJECT_0:
            raise subprocess.TimeoutExpired('Arc',timeout)
        return win.GetExitCodeProcess(self.proc)

    def poll(self):
        if win.WaitForSingleObject(self.proc,0)==win.WAIT_OBJECT_0:
            return win.GetExitCodeProcess(self.proc)
        return None

    def close(self):
        with self.guard:
            if not self.closed:
                self.closed=True
                self.scope.close()
