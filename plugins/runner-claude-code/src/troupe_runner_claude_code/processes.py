"""Claude Code's process: finding, starting and stopping it, and how it ended (design D6, D9).

The only module of the runner that imports ``signal`` or a Windows API, or branches on the
operating system: an import-linter contract keeps it so. The runner can't use troupe.platform,
because a plugin imports nothing from troupe.

Claude Code stays in the runner's process group on POSIX, so troupe's kill of the runner's group
reaches it too. On Windows it gets a job of its own, nested in the runner's, so stopping it ends
every process it started, a ``claude.cmd`` shim's ``node`` included.
"""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

WINDOWS = sys.platform == "win32"

_CREATE_SUSPENDED = 0x00000004

_WINDOWS_STOPPED_EXIT_CODE = 1
"""The exit code a stopped Claude Code gets on Windows, where there is no signal to report."""


def find_claude(path: str | None) -> Path | None:
    """The ``claude`` program on ``path`` (a ``PATH`` value), or None when there's none.

    Only absolute entries are searched: an empty or relative entry would resolve against the
    working directory, which is the workspace, so a file there could stand in for Claude Code. On
    Windows each ``PATHEXT`` extension is tried, as the shell does.
    """
    if not path:
        return None
    names = ["claude"]
    if WINDOWS:
        extensions = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(os.pathsep)
        names = [f"claude{ext.lower()}" for ext in extensions if ext]
    for entry in path.split(os.pathsep):
        directory = Path(entry)
        if not entry or not directory.is_absolute():
            continue
        for name in names:
            candidate = directory / name
            if candidate.is_file() and (WINDOWS or os.access(candidate, os.X_OK)):
                return candidate
    return None


class Claude:
    """A running Claude Code, with its pipes."""

    def __init__(self, process: subprocess.Popen[bytes], job: int | None) -> None:
        self.process = process
        self._job = job

    @property
    def pid(self) -> int:
        return self.process.pid

    def poll(self) -> int | None:
        return self.process.poll()

    def wait(self, timeout: float | None = None) -> int | None:
        """The exit status, or None if ``timeout`` passed first."""
        try:
            return self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def stop(self, grace: float) -> int:
        """Ask Claude Code to stop, kill it if it hasn't within ``grace`` seconds, and return its
        exit status once it has ended. On Windows the stop is a termination at once."""
        if (status := self.process.poll()) is not None:
            return status
        if WINDOWS:
            if self._job is not None:
                _terminate_job(self._job, grace)
            else:
                self.process.terminate()
            return self.process.wait()
        self.process.send_signal(signal.SIGTERM)
        if (status := self.wait(grace)) is not None:
            return status
        self.process.kill()
        return self.process.wait()

    def release(self) -> None:
        """Let go of the job, once Claude Code has ended. Closing it kills anything left in it."""
        if self._job is not None:
            _close_job(self._job)
            self._job = None


def start(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Claude:
    """Start Claude Code with piped standard streams. Raises OSError when it can't be started."""
    process = subprocess.Popen(  # noqa: S603 - argv is built by command.py from checked options
        list(argv),
        cwd=cwd,
        env=dict(env),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        # On Windows Claude Code starts suspended, so it is in its job before it can start a
        # process of its own: a child started before the assignment would be outside the job.
        creationflags=_CREATE_SUSPENDED if WINDOWS else 0,
    )
    job = None
    if WINDOWS:
        try:
            job = _new_job_for(process.pid)
        except OSError:
            # stop() then falls back to terminating the process, and troupe's own job still
            # holds whatever it starts.
            job = None
        try:
            _resume(process.pid)
        except OSError:
            # A process that can't be resumed would wait forever: end it, and say it didn't start.
            process.kill()
            process.wait()
            if job is not None:
                _close_job(job)
            raise
    return Claude(process, job)


def claude_version(
    claude: Path, cwd: Path, env: Mapping[str, str], timeout: float, grace: float
) -> str | None:
    """What ``claude --version`` prints, stripped, or None when it can't be started, doesn't
    answer within ``timeout`` seconds (it's then stopped, with ``grace``, as a run's Claude Code
    is), or exits non-zero (claude-code-resume design D8)."""
    try:
        claude_process = start([str(claude), "--version"], cwd, env)
    except OSError:
        return None
    try:
        try:
            out, _ = claude_process.process.communicate(b"", timeout)
        except subprocess.TimeoutExpired:
            claude_process.stop(grace)
            claude_process.process.communicate()
            return None
    finally:
        claude_process.release()
    if claude_process.process.returncode != 0:
        return None
    return out.decode("utf-8", "replace").strip()


def exit_code(status: int) -> int:
    """The runner's exit code for Claude Code's exit status (design D7): 0 for 0, the status itself
    from 1 to 255, 128 + n for POSIX signal n, and 1 for anything else."""
    if 0 <= status <= 255:
        return status
    if -64 < status < 0:
        return 128 - status
    return 1


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    _PROCESS_TERMINATE = 0x0001
    _PROCESS_SET_QUOTA = 0x0100

    class _BasicLimits(ctypes.Structure):
        _fields_ = [  # the layout of JOBOBJECT_BASIC_LIMIT_INFORMATION
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [  # the layout of IO_COUNTERS
            (name, ctypes.c_uint64)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [  # the layout of JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]

    _JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS = 3
    _MAX_LISTED = 4096
    _SYNCHRONIZE = 0x00100000

    class _ProcessIds(ctypes.Structure):
        _fields_ = [  # the layout of JOBOBJECT_BASIC_PROCESS_ID_LIST, with room for _MAX_LISTED
            ("NumberOfAssignedProcesses", wintypes.DWORD),
            ("NumberOfProcessIdsInList", wintypes.DWORD),
            ("ProcessIdList", ctypes.c_size_t * _MAX_LISTED),
        ]

    _kernel32.QueryInformationJobObject.restype = wintypes.BOOL
    _kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]

    def _job_pids(job: int) -> list[int]:
        ids = _ProcessIds()
        _check(
            _kernel32.QueryInformationJobObject(
                job,
                _JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS,
                ctypes.byref(ids),
                ctypes.sizeof(ids),
                None,
            )
        )
        return [int(ids.ProcessIdList[i]) for i in range(ids.NumberOfProcessIdsInList)]

    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def _check(ok: object) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def _new_job_for(pid: int) -> int:
        job = _kernel32.CreateJobObjectW(None, None)
        _check(job)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            _check(
                _kernel32.SetInformationJobObject(
                    job,
                    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                    ctypes.byref(limits),
                    ctypes.sizeof(limits),
                )
            )
            process = _kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
            _check(process)
            try:
                _check(_kernel32.AssignProcessToJobObject(job, process))
            finally:
                _kernel32.CloseHandle(process)
        except OSError:
            _kernel32.CloseHandle(job)
            raise
        return int(job)

    _TH32CS_SNAPTHREAD = 0x00000004
    _THREAD_SUSPEND_RESUME = 0x0002
    _INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [  # the layout of THREADENTRY32
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", wintypes.LONG),
            ("tpDeltaPri", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
        ]

    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.Thread32First.restype = wintypes.BOOL
    _kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
    _kernel32.Thread32Next.restype = wintypes.BOOL
    _kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
    _kernel32.OpenThread.restype = wintypes.HANDLE
    _kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.ResumeThread.restype = wintypes.DWORD
    _kernel32.ResumeThread.argtypes = [wintypes.HANDLE]

    def _resume(pid: int) -> None:
        """Resume the threads of a process started suspended. Popen closes the thread handle
        CreateProcess returned, so the threads are found through a Toolhelp snapshot."""
        snapshot = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
        if snapshot == _INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            entry = _ThreadEntry()
            entry.dwSize = ctypes.sizeof(_ThreadEntry)
            more = _kernel32.Thread32First(snapshot, ctypes.byref(entry))
            while more:
                if entry.th32OwnerProcessID == pid:
                    thread = _kernel32.OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                    _check(thread)
                    try:
                        _kernel32.ResumeThread(thread)
                    finally:
                        _kernel32.CloseHandle(thread)
                more = _kernel32.Thread32Next(snapshot, ctypes.byref(entry))
        finally:
            _kernel32.CloseHandle(snapshot)

    def _terminate_job(job: int, grace: float) -> None:
        """Terminate every process in the job, and wait up to ``grace`` seconds until each has
        ended: TerminateJobObject only starts the termination, and waiting for Claude Code's own
        process doesn't wait for a shim's child."""
        # The job's counts drop as soon as its processes are marked for termination, before they
        # have ended (seen on Windows CI), so wait on each process itself. Its handle is taken
        # before the termination, while it is still listed, and the job is listed again after,
        # for a process started in between.
        handles = _open_all(_job_pids(job))
        try:
            _kernel32.TerminateJobObject(job, _WINDOWS_STOPPED_EXIT_CODE)
            handles += _open_all(_job_pids(job))
            deadline = time.monotonic() + grace
            for process in handles:
                left = max(0.0, deadline - time.monotonic())
                _kernel32.WaitForSingleObject(process, int(left * 1000))
        finally:
            for process in handles:
                _kernel32.CloseHandle(process)

    def _open_all(pids: list[int]) -> list[int]:
        """A handle to wait on for each of ``pids`` still running."""
        handles = []
        for pid in pids:
            process = _kernel32.OpenProcess(_SYNCHRONIZE, False, pid)
            if process:
                handles.append(int(process))
        return handles

    def _close_job(job: int) -> None:
        _kernel32.CloseHandle(job)

else:

    def _new_job_for(pid: int) -> int:
        raise NotImplementedError("POSIX children stay in the runner's process group")

    def _resume(pid: int) -> None:
        raise NotImplementedError("POSIX children aren't started suspended")

    def _terminate_job(job: int, grace: float) -> None:
        raise NotImplementedError("POSIX children are stopped with signals")

    def _close_job(job: int) -> None:
        raise NotImplementedError("POSIX children have no job")


__all__ = ["WINDOWS", "Claude", "claude_version", "exit_code", "find_claude", "start"]
