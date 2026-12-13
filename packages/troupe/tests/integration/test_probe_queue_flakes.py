"""PROBE for fix-queue-flakes (troupe#777, #779, #780): never to merge (owner decision 2026-12-13).

Repeats the two Windows flakes' bodies with diagnostics, measures how soon Windows reuses an ended
process's id, and samples the kernel's boot time behind the namespace token. The reuse and boot
probes always fail, to put their report in the log: read it with `grep -a PROBE`."""

import asyncio
import itertools
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import pytest

from run_host_shared import _run
from troupe.core.errors import TroupeError
from troupe.core.files import directory_lock
from troupe.core.runners.limits import RunLimits
from troupe.core.runs.backends import PERFORM_PID_FILE, performance_lease_dir
from troupe.core.runs.queries import claim_performance
from troupe.platform import processes
from troupe_plugin_sdk import runner as p

TESTS_ROOT = next(q for q in Path(__file__).resolve().parents if q.name == "tests")
FAKE = TESTS_ROOT / "fake_runner.py"
PERFORMANCE = "0f8fad5b-d9cb-469f-a165-70867728950e"
WINDOWS = sys.platform == "win32"
pytestmark = pytest.mark.skipif(not WINDOWS, reason="a Windows probe (fix-queue-flakes)")


def _image(pid: int) -> str:
    """The image now holding ``pid``, or why it can't be read."""
    if sys.platform != "win32":
        return "n/a"
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    handle = k.OpenProcess(0x1000, False, pid)
    if not handle:
        return f"open failed: {ctypes.get_last_error()}"
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if not k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return f"query failed: {ctypes.get_last_error()}"
        return buffer.value
    finally:
        k.CloseHandle(handle)


def _boot_raw() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtQuerySystemInformation.restype = ctypes.c_long
    ntdll.NtQuerySystemInformation.argtypes = [
        wintypes.ULONG,
        ctypes.c_void_p,
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
    ]
    buffer = (ctypes.c_byte * 48)()
    returned = wintypes.ULONG(0)
    assert ntdll.NtQuerySystemInformation(3, buffer, len(buffer), ctypes.byref(returned)) == 0
    return ctypes.c_int64.from_buffer(buffer).value


@pytest.mark.parametrize("attempt", range(150))
def test_probe_779_lease_claim(tmp_path: Path, attempt: int) -> None:
    (tmp_path / ".troupe" / "local").mkdir(parents=True)
    token = processes.namespace_token()
    assert token is not None
    lease = performance_lease_dir(tmp_path, PERFORMANCE)
    lease.mkdir(parents=True)
    dead = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    with directory_lock(lease):
        (lease / PERFORM_PID_FILE).write_bytes(f"{dead}\n{token}\n".encode())
        running_at_claim = processes.is_running(int(dead))
        image = _image(int(dead)) if running_at_claim else "-"
        with pytest.raises(TroupeError) as refused, claim_performance(tmp_path, PERFORMANCE):
            pass
        token_after = processes.namespace_token()
    code = refused.value.code
    print(
        f"PROBE 779 attempt={attempt} code={code} dead={dead} running_at_claim={running_at_claim} "
        f"image={image!r} token_same={token == token_after}",
        flush=True,
    )
    assert code == "performance.lock-held", (
        f"PROBE 779 FAIL dead={dead} running_at_claim={running_at_claim} image={image!r} "
        f"token={token!r} token_after={token_after!r}"
    )


def test_probe_pid_reuse_rate() -> None:
    """How often an id printed by an ended child reads as running at once, and to what image."""
    reused: list[str] = []
    for _ in range(300):
        pid = int(
            subprocess.run(
                [sys.executable, "-c", "import os; print(os.getpid())"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        if processes.is_running(pid):
            reused.append(f"{pid}:{_image(pid)}")
    pytest.fail(f"PROBE reuse 300 children, {len(reused)} read running at once: {reused[:20]}")


def test_probe_boot_time_moves() -> None:
    if not WINDOWS:
        pytest.skip("Windows only")
    seen: list[int] = []
    end = time.monotonic() + 90
    while time.monotonic() < end:
        value = _boot_raw()
        assert value is not None
        if not seen or seen[-1] != value:
            seen.append(value)
        time.sleep(0.05)
    tokens = {v // 10_000_000 for v in seen}
    pytest.fail(
        f"PROBE boot raw values over 90 s: {len(seen)} distinct, steps (100 ns) "
        f"{[b - a for a, b in itertools.pairwise(seen)][:30]}, seconds {sorted(tokens)}"
    )


@pytest.mark.parametrize("attempt", range(40))
def test_probe_777_held_stderr_cleanup(tmp_path: Path, attempt: int) -> None:
    ran = _run(
        tmp_path,
        argv=[sys.executable, str(FAKE), "stderr-held-open"],
        env={
            "FAKE_LATE_AFTER": "0.3",
            "FAKE_HELD_FOR": "30",
            "FAKE_RELEASE": str(tmp_path / "never"),  # the old test's holder: never released
        },
        limits=RunLimits(cancel_grace=3.0),
    )
    holder = int(next(e for e in ran.events if isinstance(e, p.LogEvent)).message)
    looked = time.monotonic()
    running = processes.is_running(holder)
    image = _image(holder) if running else "-"
    outcome = "not running"
    if running:
        try:
            os.kill(holder, signal.SIGTERM)
            outcome = "killed"
        except PermissionError as error:
            later = processes.is_running(holder)
            outcome = (
                f"PermissionError {error} {time.monotonic() - looked:.4f}s after the look; "
                f"running afterwards={later}"
            )
    print(f"PROBE 777 attempt={attempt} holder={holder} image={image!r} {outcome}", flush=True)
    assert not outcome.startswith("PermissionError"), f"PROBE 777 FAIL {outcome}"


# After the fix: the real fixed tests, loaded from their files and repeated.


def _module(name: str) -> Any:  # noqa: ANN401 - a module loaded by path
    import importlib.util

    path = TESTS_ROOT / "integration" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"probe_{name}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LEASE = _module("test_performance_lease")
HOST = _module("test_run_host")


@pytest.mark.parametrize("attempt", range(150))
def test_probe_after_779_fixed_lease_test(tmp_path: Path, attempt: int) -> None:
    (tmp_path / ".troupe" / "local").mkdir(parents=True)
    LEASE.test_a_claim_on_a_lease_locked_by_an_ended_holder_is_refused_naming_it(tmp_path)


@pytest.mark.parametrize("attempt", range(40))
def test_probe_after_777_fixed_host_test(tmp_path: Path, attempt: int) -> None:
    HOST.test_standard_error_held_open_after_the_runner_exits_is_read_for_its_cancel_grace_only(
        tmp_path
    )


ANSWER = _module("test_flows_answer")
repo = ANSWER.repo


def _refusal(error: TroupeError) -> str:
    """The refusal as the probe reports it: its code, its path, and where the lock was taken."""
    stack = "".join(traceback.format_exception(error))
    return f"PROBE 780 code={error.code} path={error.path} problem={error.problem}\n{stack}"


@pytest.mark.parametrize("attempt", range(60))
def test_probe_780_two_answers_at_once(repo: Any, attempt: int) -> None:  # noqa: ANN401
    """The #780 test's body, failing with the refusal's lock path and the stack that took it."""
    from troupe.core.client import messages as m
    from troupe.core.runs.answer import answer

    made, performance, ask = ANSWER._asked(repo)
    start = threading.Barrier(2)
    outcomes: list[object] = []

    def answering(value: str) -> None:
        request = m.AnswerRequest.from_data({"run": performance, "value": value, "reason": "go"})
        start.wait()
        try:
            outcomes.append(
                asyncio.run(answer(request, made.session(), made.send, backends=made.backends()))
            )
        except TroupeError as error:
            outcomes.append(error)

    threads = [threading.Thread(target=answering, args=(value,)) for value in ("yes", "no")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    refused = [o for o in outcomes if isinstance(o, TroupeError)]
    wrong = [r for r in refused if r.code != "performance.not-asking"]
    assert not wrong, "\n".join(_refusal(r) for r in wrong)
    assert len(refused) == 1, f"PROBE 780 outcomes={outcomes!r}"
    assert ANSWER._topics(made, ask).count("Run.Answered") == 1
