# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Suivi des applications « relais » sous Windows via les Job Objects.

Certains programmes lancent la vraie fenêtre dans un autre processus puis se
terminent aussitôt (mintty de Git for Windows, lanceurs de navigateurs…).
Chaque lancement est placé dans son propre Job Object : Windows y ajoute
automatiquement tous les processus descendants. L'instance est considérée
ouverte tant que le job contient au moins un processus.

Le processus est créé suspendu (CREATE_SUSPENDED), placé dans le job, puis
relancé : aucun descendant ne peut échapper au job. En cas d'échec, le processus
est relancé normalement et suivi comme avant (sans job).
"""
from __future__ import annotations

import subprocess
import sys
import time
from typing import Optional

IS_WINDOWS = sys.platform == "win32"
CREATE_SUSPENDED = 0x00000004

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")

    JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
    JobObjectBasicAccountingInformation = 1
    JobObjectExtendedLimitInformation = 9

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                               wintypes.DWORD, ctypes.c_void_p]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_long


def _create_job():
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        return None
    # Autoriser les programmes qui demandent à sortir du job (sinon leur lancement échouerait).
    # Pas de JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE : fermer le job ne tue rien.
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_BREAKAWAY_OK
    _k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                 ctypes.byref(info), ctypes.sizeof(info))
    return job


def _active_count(job) -> int:
    info = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
    if not _k32.QueryInformationJobObject(job, JobObjectBasicAccountingInformation,
                                          ctypes.byref(info), ctypes.sizeof(info), None):
        return 0
    return int(info.ActiveProcesses)


class JobProcess:
    """Enveloppe un subprocess.Popen et son Job Object, avec l'interface utile de
    Popen (pid, stdout, stderr, poll, wait, terminate, kill, returncode).
    Ouvert tant que le processus OU l'un de ses descendants tourne."""

    def __init__(self, popen: subprocess.Popen, job):
        self.popen = popen
        self._job = job
        self.pid = popen.pid
        self.stdout = popen.stdout
        self.stderr = popen.stderr

    @property
    def returncode(self):
        return self.popen.returncode if self._job is None else None

    @property
    def relayed(self) -> bool:
        """Le processus lancé est terminé mais des processus qu'il a lancés tournent encore."""
        return self.popen.poll() is not None and self.poll() is None

    def descendants_alive(self) -> int:
        return _active_count(self._job) if self._job else 0

    def _close_job(self):
        if self._job:
            _k32.CloseHandle(self._job)
            self._job = None

    def poll(self):
        if self.popen.poll() is None:
            return None
        if self._job and _active_count(self._job) > 0:
            return None
        self._close_job()
        return self.popen.returncode

    def wait(self, timeout=None):
        deadline = time.monotonic() + timeout if timeout is not None else None
        self.popen.wait(timeout)
        while self.poll() is None:
            if deadline is not None and time.monotonic() > deadline:
                raise subprocess.TimeoutExpired(cmd=str(self.pid), timeout=timeout)
            time.sleep(0.3)
        return self.popen.returncode

    def terminate(self):
        """Arrête le processus lancé uniquement : les fenêtres ouvertes par un relais
        (terminal, navigateur…) ne sont pas fermées."""
        if self.popen.poll() is None:
            self.popen.terminate()

    def kill(self):
        if self.popen.poll() is None:
            self.popen.kill()


def popen_tracked(args, creationflags: int = 0, **kwargs):
    """subprocess.Popen qui, sous Windows, suit aussi les descendants (JobProcess).
    Ailleurs, ou si le job ne peut pas être créé : Popen classique."""
    if not IS_WINDOWS:
        return subprocess.Popen(args, creationflags=creationflags, **kwargs)
    proc = subprocess.Popen(args, creationflags=creationflags | CREATE_SUSPENDED, **kwargs)
    job = None
    try:
        job = _create_job()
        if job and not _k32.AssignProcessToJobObject(job, int(proc._handle)):
            _k32.CloseHandle(job)
            job = None
    finally:
        _ntdll.NtResumeProcess(int(proc._handle))   # toujours relancer le processus
    return JobProcess(proc, job) if job else proc
