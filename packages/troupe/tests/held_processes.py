"""Processes a test holds, so the ids it uses keep naming them (fix-queue-flakes design D3).

On Windows a process id names its process only while some handle to the process is open. Once the
last one closes, the id is free, and a busy machine soon hands it to another process, which then
reads as running (troupe#779). A test that learns an id therefore holds the process from that
moment, while it is certainly running: ``HeldProcess`` opens a ``SYNCHRONIZE`` handle, the same
pinning ``platform_processes_shared._exit_of`` does for the platform tests. Linux and macOS reuse
an id only after the whole id space wraps, which a test's few milliseconds can't span, and a held
POSIX process (a zombie) would read as running, so there the id is used as it is.
"""

import contextlib
import subprocess
import sys
import time
import typing
from collections.abc import Iterator
from types import TracebackType
from typing import Self

import pytest

from storetesting import WITHIN
from troupe.platform import processes

ENDED_CHILD = "import os, sys; print(os.getpid(), flush=True); sys.stdin.read()"
"""A child that prints its own id, the interpreter's even behind the venv's launcher (#405), then
runs until its standard input closes: so it is certainly running while the test holds it."""


def _precondition(problem: str) -> typing.NoReturn:
    """Fail because the setup a test needs wasn't reached, which says nothing about troupe."""
    pytest.fail(f"precondition not reached: {problem}", pytrace=False)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _SYNCHRONIZE = 0x00100000
    _WAIT_OBJECT_0 = 0
    _WAIT_TIMEOUT = 0x102

    _ERROR_INVALID_PARAMETER = 87

    def _open(pid: int, *, may_have_ended: bool) -> int | None:
        """A handle to ``pid``; None when it may have ended and has (no such process)."""
        handle = _kernel32.OpenProcess(_SYNCHRONIZE, False, pid)
        if not handle:
            error = ctypes.get_last_error()
            if may_have_ended and error == _ERROR_INVALID_PARAMETER:
                return None
            _precondition(f"holding process {pid} failed: {ctypes.FormatError(error).strip()}")
        return int(handle)

    def _wait(handle: int, seconds: float) -> bool:
        """Whether the held process ended within ``seconds``: its handle is signalled."""
        waited = _kernel32.WaitForSingleObject(handle, int(seconds * 1000))
        if waited not in (_WAIT_OBJECT_0, _WAIT_TIMEOUT):
            error = ctypes.get_last_error()
            _precondition(f"waiting on a held process failed: {ctypes.FormatError(error).strip()}")
        return bool(waited == _WAIT_OBJECT_0)

    def _close(handle: int) -> None:
        _kernel32.CloseHandle(handle)

else:

    def _open(pid: int, *, may_have_ended: bool) -> int | None:
        return None

    def _wait(handle: int, seconds: float) -> bool:
        raise NotImplementedError("a POSIX process is waited for by its id")

    def _close(handle: int) -> None:
        pass


class HeldProcess:
    """A process held from when the test learned its id, while it was running, until ``close``.

    Hold it before anything can end it: once a Windows process has ended with no handle open, its
    id may already name another process. ``may_have_ended`` is for a process that can end on its
    own before it is held: one that has is recorded as ended, and nothing else may rely on it.
    """

    def __init__(self, pid: int, *, may_have_ended: bool = False) -> None:
        self.pid = pid
        self._handle = _open(pid, may_have_ended=may_have_ended)
        self._ended_unheld = sys.platform == "win32" and self._handle is None
        self._closed = False

    def ended(self) -> bool:
        """Whether the held process has ended."""
        return self.wait_ended(0)

    def wait_ended(self, within: float = WITHIN) -> bool:
        """Whether the held process ended within ``within`` seconds: on Windows, its handle is
        signalled; elsewhere, its id reads as ended."""
        if self._closed:
            raise RuntimeError(f"process {self.pid} is no longer held")
        if self._ended_unheld:
            return True
        if self._handle is not None:
            return _wait(self._handle, within)
        deadline = time.monotonic() + within
        while processes.is_running(self.pid):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def close(self) -> None:
        """Let go of the process. Its id may then be reused."""
        self._closed = True
        if self._handle is not None:
            _close(self._handle)
            self._handle = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


@contextlib.contextmanager
def ended_process() -> Iterator[int]:
    """The id of a process that has ended, which can't name another process until the block ends.

    The child prints its id and waits on its standard input. It is held while it waits, then its
    input is closed, and the block starts once the held process has ended (its handle signalled on
    Windows), not after a guess at how long ending takes.
    """
    child = subprocess.Popen(
        [sys.executable, "-c", ENDED_CHILD],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdin is not None
    assert child.stdout is not None
    try:
        pid = int(child.stdout.readline())
        with HeldProcess(pid) as held:
            child.stdin.close()
            child.wait(WITHIN)
            if not held.wait_ended(WITHIN):
                _precondition(f"process {pid} didn't end within {WITHIN} s of its input closing")
            yield pid
    finally:
        with contextlib.suppress(OSError):
            child.stdin.close()
        child.stdout.close()
        if child.poll() is None:
            child.kill()
            child.wait(WITHIN)
