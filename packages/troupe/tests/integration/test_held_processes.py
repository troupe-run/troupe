"""The test support that holds processes by more than their id (fix-queue-flakes design D3)."""

import subprocess
import sys

import pytest

from core_allowance import WITHIN
from held_processes import HeldProcess, ended_process
from troupe.platform import processes


def test_an_ended_process_reads_as_ended_for_the_whole_block() -> None:
    with ended_process() as pid:
        assert not processes.is_running(pid)
        assert not processes.is_running(pid)


def test_on_windows_an_ended_processs_id_still_opens_to_that_ended_process_inside_the_block() -> (
    None
):
    if sys.platform != "win32":
        pytest.skip("only a Windows handle pins an id")
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    with ended_process() as pid:
        # Held, the id still names the ended process: it opens, and its handle is signalled. Not
        # held, it would fail to open (no such process) or open a stranger that is running.
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        assert handle, f"process {pid} wasn't held: error {ctypes.get_last_error()}"
        try:
            assert kernel32.WaitForSingleObject(handle, 0) == 0  # WAIT_OBJECT_0: it has ended
        finally:
            kernel32.CloseHandle(handle)


def test_a_held_process_reads_as_running_until_it_ends_then_as_ended() -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", "import os, sys; print(os.getpid(), flush=True); sys.stdin.read()"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdin is not None
    assert child.stdout is not None
    pid = int(child.stdout.readline())
    with HeldProcess(pid) as held:
        assert not held.ended()
        child.stdin.close()
        child.wait(WITHIN)  # reaped, so a POSIX child isn't a zombie, which reads as running
        assert held.wait_ended()
        assert held.ended()
    child.stdout.close()
