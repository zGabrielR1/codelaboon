"""Start automated browsers so that none of them outlives Codelaboon.

A browser left behind keeps the site's profile open, so every later request for
that site fails to start one, and it goes on using memory with nobody watching.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

# Codelaboon always asks for a free port.  A sign-in window has no debugging port
# at all, and a browser somebody started by hand for automation has a fixed one.
AUTOMATED = re.compile(r'--remote-debugging-port[= ]"?0"?(?=\s|$)')


def start(command: list[str], log: Any) -> subprocess.Popen:
    """Launch a browser that ends together with this process, however this one ends."""
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                               stderr=subprocess.STDOUT, close_fds=True)
    process.codelaboon_job = _job(process)
    return process


def release(process: Any) -> None:
    """Forget a browser that has been closed, ending anything it left running."""
    job = getattr(process, "codelaboon_job", None)
    if isinstance(job, int):
        process.codelaboon_job = None
        _kernel().CloseHandle(job)


def _kernel() -> Any:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel


def _job(process: Any) -> int | None:
    """Windows only: a job that Windows itself ends, with every process in it, when we are gone."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                        ("flags", wintypes.DWORD), ("minimum_set", ctypes.c_size_t),
                        ("maximum_set", ctypes.c_size_t), ("processes", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
                        ("scheduling", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        kernel = _kernel()
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            return None
        if kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)) and \
                kernel.AssignProcessToJobObject(job, int(process._handle)):
            return job
        kernel.CloseHandle(job)
    except Exception:
        pass  # The browser still works; it is only not tied to this process.
    return None


def _commands() -> Iterator[tuple[int, str]]:
    """Process ids and command lines of what is running."""
    if sys.platform.startswith("linux"):
        for entry in Path("/proc").iterdir():
            if entry.name.isdigit():
                try:
                    yield int(entry.name), (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
                except OSError:
                    continue
        return
    if os.name == "nt":
        listing = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
                   "Get-CimInstance Win32_Process -Filter \"CommandLine LIKE '%-debugging-port%'\" |"
                   " ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"]
        options = {"creationflags": subprocess.CREATE_NO_WINDOW}
    else:
        listing, options = ["ps", "-axww", "-o", "pid=,command="], {}
    try:
        output = subprocess.run(listing, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, **options).stdout
    except (OSError, subprocess.SubprocessError):
        return
    for line in (output or b"").decode("utf-8", "replace").splitlines():
        pid, _, command = line.strip().partition(" ")
        if pid.isdigit():
            yield int(pid), command


def locked(profile: Path) -> bool | None:
    """Whether a browser has this profile open; ``None`` where only ``holders`` can tell.

    Listing processes is slow on Windows, but there a browser keeps its lock file open to itself.
    """
    if os.name != "nt":
        return None
    for name in ("parent.lock", "lockfile"):  # Firefox, Chromium
        try:
            os.close(os.open(profile / name, os.O_RDWR))
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def holders(profile: Path) -> list[int]:
    """Browsers Codelaboon automates that have this profile open."""
    fold = str.lower if os.name == "nt" else str
    wanted = fold(str(profile))
    return [pid for pid, command in _commands()
            if pid != os.getpid() and wanted in fold(command) and AUTOMATED.search(command)]


def clear(profile: Path) -> int:
    """End the browsers an interrupted run left on ``profile``; returns how many there were.

    Only call this while holding the site's lock: then no live request is using them.
    """
    left = holders(profile)
    for pid in left:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.kill(pid, signal.SIGTERM)
        except (OSError, subprocess.SubprocessError):
            continue
    if left and os.name != "nt":
        deadline = time.monotonic() + 8.0
        while (alive := holders(profile)) and time.monotonic() < deadline:
            time.sleep(0.2)
        for pid in alive:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                continue
    if left:
        time.sleep(0.5)  # Let the system release the profile's lock file.
    return len(left)
