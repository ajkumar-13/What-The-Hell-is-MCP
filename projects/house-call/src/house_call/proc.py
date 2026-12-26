"""Start a server as a host would, and leave nothing of it behind.

A host starts a server in a folder that nobody chose and with a small part of the environment. Both are imitated here.
And a server may start other programs, or ignore the end of its input. So each one gets a kill scope of its own, a job
object on Windows and a process group elsewhere, and everything in the scope is ended at the end of a visit.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import anyio
from anyio.abc import Process
from mcp.client.stdio import get_default_environment


@dataclass(frozen=True)
class Place:
    """Where a server is started: its folder and its environment."""

    folder: Path
    env: Mapping[str, str]


def small_environment(extra: Mapping[str, str]) -> dict[str, str]:
    """What the SDK's client hands to a server: a dozen harmless variables, and those that the entry names."""
    return get_default_environment() | dict(extra)


def find(program: str, place: Place) -> str | None:
    """The full path of a program. A name with a slash belongs to the folder where the server will run.

    `shutil.which` alone would also look into *our* folder on Windows, and find a program that a host does not have.
    """
    if os.path.dirname(program):
        return _runnable(str(place.folder / program))
    for folder in place.env.get("PATH", place.env.get("Path", "")).split(os.pathsep):
        if os.path.isabs(folder) and (hit := _runnable(os.path.join(folder, program))):
            return hit
    return None


def _runnable(path: str) -> str | None:
    """The file that Windows would run for `npx` is npx.cmd, also if a script for another shell lies beside it as npx."""
    endings = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").lower().split(";") if sys.platform == "win32" else []
    tries = [path] if os.path.splitext(path)[1].lower() in endings else [*(path + ending for ending in endings), path]
    return next((hit for one in tries if (hit := shutil.which(one))), None)


# Every scope that is still open. `end_all` closes them if a visit is torn down in a way that skips its own clean-up.
OPEN: set[Scope] = set()


async def start(argv: Sequence[str], place: Place) -> tuple[Process, Scope]:
    """Raises OSError if the program cannot be started."""
    if not place.folder.is_dir():
        raise FileNotFoundError(f"The folder {place.folder} does not exist.")
    program = find(argv[0], place)
    if program is None:
        raise FileNotFoundError(f"The program {argv[0]!r} was not found.")
    with anyio.CancelScope(shield=True):  # an interrupt between the start and the scope would lose the process
        process = await anyio.open_process([program, *argv[1:]], cwd=place.folder, env=dict(place.env), **Scope.OPTIONS)
        try:
            scope = Scope(process.pid)
        except OSError:
            process.kill()
            raise
        OPEN.add(scope)
        return process, scope
    raise AssertionError  # a shielded scope does not end early; only a type checker needs this line


def end_all() -> None:
    for scope in list(OPEN):
        scope.end()


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    HANDLE = wintypes.HANDLE
    kernel32.CreateJobObjectW.restype = HANDLE
    kernel32.OpenProcess.restype = HANDLE
    for name, types in {
        "OpenProcess": [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD],
        "SetInformationJobObject": [HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
        "QueryInformationJobObject": [HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p],
        "AssignProcessToJobObject": [HANDLE, HANDLE],
        "TerminateJobObject": [HANDLE, wintypes.UINT],
        "CloseHandle": [HANDLE],
    }.items():
        getattr(kernel32, name).argtypes = types
    ntdll.NtResumeProcess.argtypes = [HANDLE]
    KILL_ON_CLOSE, LIMITS, COUNTS = 0x2000, 9, 1
    TERMINATE_QUOTA_RESUME = 0x0001 | 0x0100 | 0x0800

    class Scope:
        """A job object holds the server and all its descendants, also those whose parent has already ended.

        Windows ends the job when its last handle is closed, so nothing survives a house-call that is killed.
        """

        # The server starts asleep, so that it cannot start another program before it belongs to the job.
        OPTIONS: ClassVar[dict[str, Any]] = {"creationflags": 0x4 | subprocess.CREATE_NO_WINDOW}

        def __init__(self, pid: int) -> None:
            self.job = kernel32.CreateJobObjectW(None, None)
            limits = (ctypes.c_ubyte * (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112))()
            ctypes.c_uint32.from_buffer(limits, 16).value = KILL_ON_CLOSE  # LimitFlags, after two 64-bit numbers
            handle = kernel32.OpenProcess(TERMINATE_QUOTA_RESUME, False, pid)
            ready = kernel32.SetInformationJobObject(self.job, LIMITS, limits, len(limits))
            if not (handle and ready and kernel32.AssignProcessToJobObject(self.job, handle)):
                kernel32.CloseHandle(handle)
                kernel32.CloseHandle(self.job)
                raise OSError("Windows did not put the program into a job object, so it could not be ended safely.")
            ntdll.NtResumeProcess(handle)
            kernel32.CloseHandle(handle)

        def alive(self) -> int:
            counts = (ctypes.c_uint32 * 12)()  # the number of living processes is at byte 40
            kernel32.QueryInformationJobObject(self.job, COUNTS, counts, 48, None)
            return counts[10]

        def end(self) -> None:
            if self not in OPEN:
                return
            OPEN.discard(self)
            kernel32.TerminateJobObject(self.job, 1)
            for _ in range(100):  # until the files that they held are free again
                if not self.alive():
                    break
                time.sleep(0.05)
            kernel32.CloseHandle(self.job)

else:

    class Scope:
        """A session of its own holds the server and its descendants, except one that starts a session for itself."""

        OPTIONS: ClassVar[dict[str, Any]] = {"start_new_session": True}

        def __init__(self, pid: int) -> None:
            self.group = pid

        def alive(self) -> int:
            try:
                os.killpg(self.group, 0)
            except (ProcessLookupError, PermissionError):  # macOS says it in the second way
                return 0
            return 1

        def end(self) -> None:
            if self not in OPEN:
                return
            OPEN.discard(self)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.group, signal.SIGKILL)  # the group outlives its first process
