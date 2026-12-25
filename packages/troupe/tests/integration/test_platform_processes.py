"""Tests for child processes (spec: platform).

Its tests that stay in their own process are in unit/test_platform_processes_unit.py."""

import asyncio
import contextlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
import types
import typing
from collections.abc import Callable
from pathlib import Path

import pytest

from platform_processes_shared import (
    LIMIT,
    WINDOWS,
    _exit_of,
    _precondition,
    gated_clock,
)
from storetesting import WITHIN
from troupe.platform import processes
from troupe.platform.errors import (
    LineTooLongError,
    OutputTooLargeError,
    ProcessTimeoutError,
)

ADDED_BY_THE_INTERPRETER = {"LC_CTYPE", "__CF_USER_TEXT_ENCODING", "__PYVENV_LAUNCHER__"}
"""Variables a Python child sets in its own environment at start-up (locale coercion, macOS
CoreFoundation, the Windows venv launcher), so they are not evidence of inheritance."""


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


async def _output(child: processes.ChildProcess) -> bytes:
    out = await child.stdout.read()
    await child.wait()
    child.release()
    return out


def _child_environment(env: dict[str, str]) -> dict[str, str]:
    async def main() -> bytes:
        child = await processes.start(
            _python("import json, os; print(json.dumps(dict(os.environ)))"),
            cwd=Path.cwd(),
            env=env,
            line_limit=LIMIT,
        )
        return await _output(child)

    seen: dict[str, str] = json.loads(asyncio.run(main()))
    return seen


# Requirement: Child processes start in their own group with an explicit environment


def test_a_child_sees_the_named_variable_and_none_of_the_parents_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TROUPE_TEST_HOST_SECRET", "must-not-leak")
    seen = _child_environment({"TROUPE_TEST_NAMED": "passed"})
    assert seen["TROUPE_TEST_NAMED"] == "passed"
    assert "TROUPE_TEST_HOST_SECRET" not in seen
    unexpected = set(seen) - {"TROUPE_TEST_NAMED", *processes.MINIMUM_ENVIRONMENT}
    assert unexpected <= ADDED_BY_THE_INTERPRETER


def test_a_python_child_starts_and_runs_with_no_named_variables() -> None:
    seen = _child_environment({})
    assert set(seen) - set(processes.MINIMUM_ENVIRONMENT) <= ADDED_BY_THE_INTERPRETER
    if WINDOWS:
        assert "SYSTEMROOT" in seen


# Requirement: Killing a child kills its whole process tree

GRANDPARENT = """
import subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(grandchild.pid, flush=True)
time.sleep(120)
"""


def _gone_within(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not processes.is_running(pid):
            return True
        time.sleep(0.05)
    return False


def test_killing_a_child_also_kills_the_grandchild_it_started() -> None:
    async def main() -> tuple[int, int]:
        child = await processes.start(
            _python(GRANDPARENT), cwd=Path.cwd(), env={}, line_limit=LIMIT
        )
        grandchild = int(await asyncio.wait_for(child.stdout.readline(), timeout=WITHIN))
        assert processes.is_running(grandchild)
        child.kill_tree()
        await asyncio.wait_for(child.wait(), timeout=WITHIN)
        child.kill_tree()  # a second kill is harmless
        child.release()
        return child.pid, grandchild

    child_pid, grandchild_pid = asyncio.run(main())
    assert _gone_within(child_pid, WITHIN)
    assert _gone_within(grandchild_pid, WITHIN)


ESCAPE_WINDOW = WITHIN
"""How long the hook holds the moment between starting a child and putting it in its job open,
waiting for the child to start a grandchild: the allowance, since the child's Python has to start
first (#888's second sweep, N13). On Windows the child is suspended until it is in its job, so it
can't start one in that moment, and the hook doesn't wait."""
WAIT_LIMIT = WITHIN
"""How long waiting for a killed child may take before the test fails instead of hanging (#187):
the shared allowance (test-limits-allowance)."""


def _early_grandparent(marker: Path) -> str:
    """A child whose first act is to start a grandchild that holds its output open, writing the
    grandchild's pid to ``marker`` and to standard output."""
    return (
        "import pathlib, subprocess, sys, time\n"
        'grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])\n'
        f"pathlib.Path({str(marker)!r}).write_text(str(grandchild.pid))\n"
        "print(grandchild.pid, flush=True)\n"
        "time.sleep(60)\n"
    )


def _hold_the_job_assignment_open(marker: Path) -> Callable[[int], None]:
    """A hook that waits, before the job is assigned, for the child to report a grandchild.

    On POSIX the child runs at once, so the grandchild starts before the job: the race the tests
    are named for. On Windows the child is suspended until it is in its job, so the hook returns
    at once and the grandchild starts after the job is assigned; the tests still assert that it is
    killed with the child, which is what the suspension is there to guarantee."""

    def hold(pid: int) -> None:
        if WINDOWS:  # suspended until it's in its job: the race can't happen, nothing to wait for
            return
        deadline = time.monotonic() + ESCAPE_WINDOW
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not marker.exists():  # the case wasn't set up: say so, rather than pass untested
            _precondition(f"the child didn't start its grandchild within {ESCAPE_WINDOW:g} s")

    return hold


def _end_if_running(pid: int) -> None:
    """Best-effort cleanup of a grandchild that escaped, so a failure doesn't leave it running."""
    if processes.is_running(pid):
        with contextlib.suppress(OSError):
            os.kill(pid, 9)  # SIGKILL on POSIX; TerminateProcess with code 9 on Windows


def test_a_grandchild_started_before_the_child_could_be_put_in_its_job_is_killed_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On Windows the grandchild starts once the child is in its job (_hold_the_job_assignment_open)
    # and the test asserts it is still killed with the child.
    marker = tmp_path / "grandchild.pid"
    monkeypatch.setattr(processes, "_before_job_assignment", _hold_the_job_assignment_open(marker))

    async def main() -> int:
        child = await processes.start(
            _python(_early_grandparent(marker)), cwd=Path.cwd(), env={}, line_limit=LIMIT
        )
        grandchild = int(await asyncio.wait_for(child.stdout.readline(), timeout=WAIT_LIMIT))
        child.kill_tree()
        try:
            await asyncio.wait_for(child.wait(), timeout=WAIT_LIMIT)
        except TimeoutError:
            _end_if_running(grandchild)
            pytest.fail(
                f"waiting for the killed child took over {WAIT_LIMIT:g}s: grandchild {grandchild} "
                f"is {'still running' if processes.is_running(grandchild) else 'gone'}, holding "
                "the child's output open"
            )
        finally:
            child.release()
        return grandchild

    grandchild = asyncio.run(main())
    gone = _gone_within(grandchild, WITHIN)
    _end_if_running(grandchild)
    assert gone, f"grandchild {grandchild} outlived the kill: it escaped the child's job"


def test_closing_stdin_lets_a_child_read_end_of_file() -> None:
    async def main() -> bytes:
        child = await processes.start(
            _python("import sys; print(len(sys.stdin.read()))"),
            cwd=Path.cwd(),
            env={},
            line_limit=LIMIT,
        )
        child.stdin.write(b"abc")
        await child.stdin.drain()
        child.close_stdin()
        return await asyncio.wait_for(_output(child), timeout=WITHIN)

    assert asyncio.run(main()).strip() == b"3"


# Requirement: A child's end says whether troupe's kill ended it

KILL_STATUS = processes.KILLED_EXIT_CODE if WINDOWS else -9
"""The exit status troupe's kill gives a child: its named code on Windows, SIGKILL elsewhere."""

ENDS_ITSELF_LIKE_A_KILL = (
    f"import os; os._exit({KILL_STATUS})"
    if WINDOWS
    else "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
)


def _ended(code: str, *, kill: bool) -> tuple[int, bool]:
    """Start a child, kill it once it has said it is running (when ``kill``), and return its exit
    code and whether the seam says the kill ended it."""

    async def main() -> tuple[int, bool]:
        child = await processes.start(_python(code), cwd=Path.cwd(), env={}, line_limit=LIMIT)
        try:
            await asyncio.wait_for(child.stdout.readline(), timeout=WITHIN)
            if kill:
                child.kill_tree()
            exit_code = await asyncio.wait_for(child.wait(), timeout=WITHIN)
            return exit_code, child.ended_by_kill(exit_code)
        finally:
            child.kill_tree()
            await child.wait()
            child.release()

    return asyncio.run(main())


def test_a_running_child_troupe_killed_was_ended_by_the_kill() -> None:
    exit_code, by_kill = _ended("import time; print('up', flush=True); time.sleep(120)", kill=True)
    assert (exit_code, by_kill) == (KILL_STATUS, True)


EXITS_WHEN_TOLD = f"""
import os, sys, time
print("up", flush=True)
deadline = time.monotonic() + {WITHIN / 2!r}
while not os.path.exists(sys.argv[1]):
    if time.monotonic() > deadline:
        sys.exit(3)
    time.sleep(0.01)
"""
"""A child that says it's running, then exits 0 once the file named by its argument exists, or 3
if it hasn't appeared within half the allowance. It exits when the test says, not after a sleep.
Half the allowance sits inside EXIT_BOUND_SECONDS (the allowance), so a child that's never told
ends with its own code first."""


@pytest.mark.timing_sensitive
def test_a_kill_sent_after_the_child_exited_but_before_asyncio_saw_it_did_not_end_it(
    tmp_path: Path,
) -> None:
    told = tmp_path / "exit-now"

    async def main() -> tuple[int, bool]:
        child = await processes.start(
            [*_python(EXITS_WHEN_TOLD), str(told)], cwd=Path.cwd(), env={}, line_limit=LIMIT
        )
        try:
            await asyncio.wait_for(child.stdout.readline(), timeout=WITHIN)
            if child.returncode is not None:
                _precondition(f"the child ended ({child.returncode}) before it was told to")
            with _exit_of(child.pid) as wait_for_exit:
                # Nothing from here awaits until the kill, so the loop can't record the exit the
                # file starts, however long the child takes to see it.
                told.touch()
                own_status = wait_for_exit()
            if child.returncode is not None:
                _precondition("asyncio saw the exit before the kill, so the race was not set up")
            child.kill_tree()
            exit_code = await asyncio.wait_for(child.wait(), timeout=WITHIN)
            if own_status != 0:
                _precondition(f"the child exited with {own_status} before the kill, not 0")
            return exit_code, child.ended_by_kill(exit_code)
        finally:
            child.kill_tree()
            await asyncio.wait_for(child.wait(), timeout=WITHIN)
            child.release()

    assert asyncio.run(main()) == (0, False)


def test_a_child_that_ends_itself_with_the_kills_status_was_not_ended_by_a_kill() -> None:
    exit_code, by_kill = _ended(f"print('up', flush=True); {ENDS_ITSELF_LIKE_A_KILL}", kill=False)
    assert (exit_code, by_kill) == (KILL_STATUS, False)


# Requirement: Child output lines are not limited to 64 KiB


def _first_line(size: int, limit: int) -> bytes:
    async def main() -> bytes:
        child = await processes.start(
            _python(f"import sys; sys.stdout.buffer.write(b'x' * {size} + b'\\n')"),
            cwd=Path.cwd(),
            env={},
            line_limit=limit,
        )
        try:
            return await processes.read_line(child.stdout, limit)
        finally:
            child.kill_tree()
            try:
                # Bounded: a refused line once left this wait hanging CI for good (#187).
                await asyncio.wait_for(child.wait(), timeout=WAIT_LIMIT)
            except TimeoutError:
                pytest.fail(f"waiting for the killed child took over {WAIT_LIMIT:g}s")
            finally:
                child.release()

    return asyncio.run(main())


def test_a_line_of_five_mebibytes_is_read_whole() -> None:
    line = _first_line(5 * 1024 * 1024, LIMIT)
    assert line == b"x" * (5 * 1024 * 1024) + b"\n"


def test_a_line_over_the_maximum_is_an_error_naming_the_maximum() -> None:
    with pytest.raises(LineTooLongError) as caught:
        _first_line(2 * 1024 * 1024, 1024 * 1024)
    assert caught.value.limit == 1024 * 1024
    assert "1048576" in str(caught.value)


# Requirement: Waiting for a child ends once it has exited, whatever output was left unread


async def _until_stdout_pauses(child: processes.ChildProcess) -> None:
    """Wait, within WAIT_LIMIT, until asyncio has stopped reading the child's standard output
    because its stream holds more than twice its limit unread."""
    transport = child._process._transport  # type: ignore[attr-defined]
    pipe = transport.get_pipe_transport(1)
    deadline = time.monotonic() + WAIT_LIMIT
    while pipe.is_reading():
        if time.monotonic() > deadline:
            pytest.fail(f"the child's output didn't pause within {WAIT_LIMIT:g}s")
        await asyncio.sleep(0.02)


def test_waiting_for_a_killed_child_whose_over_long_line_was_refused_ends() -> None:
    size, limit = 2 * 1024 * 1024, 1024 * 1024
    code = (
        f"import sys, time; sys.stdout.buffer.write(b'x' * {size} + b'\\n'); "
        "sys.stdout.flush(); time.sleep(60)"
    )

    async def main() -> tuple[int, bool, bytes]:
        child = await processes.start(_python(code), cwd=Path.cwd(), env={}, line_limit=limit)
        try:
            # The whole line arrives before it's read, so asyncio has paused the pipe (#187).
            await _until_stdout_pauses(child)
            with pytest.raises(LineTooLongError):
                await processes.read_line(child.stdout, limit)
            child.kill_tree()
            try:
                exit_code = await asyncio.wait_for(child.wait(), timeout=WAIT_LIMIT)
            except TimeoutError:
                pytest.fail(
                    f"waiting for the killed child took over {WAIT_LIMIT:g}s: its output was "
                    "left paused at the refused line, so its end was never read"
                )
            rest = await asyncio.wait_for(child.stdout.read(), timeout=WAIT_LIMIT)
            return exit_code, child.ended_by_kill(exit_code), rest
        finally:
            child.kill_tree()
            child.release()

    exit_code, by_kill, rest = asyncio.run(main())
    assert by_kill, f"exit code {exit_code} isn't the kill's"
    assert rest == b"x" * size + b"\n", f"{len(rest)} bytes of the {size + 1} the child wrote"


@pytest.mark.parametrize("read", ["at once", "once its output has paused"])
def test_waiting_for_a_child_that_exits_by_itself_after_an_over_long_line_ends(read: str) -> None:
    size, limit = 2 * 1024 * 1024, 1024 * 1024
    code = f"import sys; sys.stdout.buffer.write(b'x' * {size} + b'\\n')"

    async def main() -> tuple[int, bytes]:
        child = await processes.start(_python(code), cwd=Path.cwd(), env={}, line_limit=limit)
        try:
            if read != "at once":
                # The whole line arrives first, so asyncio pauses the pipe before its end (#187).
                await _until_stdout_pauses(child)
            with pytest.raises(LineTooLongError):
                await processes.read_line(child.stdout, limit)
            try:
                exit_code = await asyncio.wait_for(child.wait(), timeout=WAIT_LIMIT)
            except TimeoutError:
                pytest.fail(
                    f"waiting for the child that exited took over {WAIT_LIMIT:g}s: its output "
                    "was left paused at the refused line, so its end was never read"
                )
            rest = await asyncio.wait_for(child.stdout.read(), timeout=WAIT_LIMIT)
            return exit_code, rest
        finally:
            child.kill_tree()
            child.release()

    exit_code, rest = asyncio.run(main())
    assert exit_code == 0
    assert rest == b"x" * size + b"\n", f"{len(rest)} bytes of the {size + 1} the child wrote"


def test_reading_at_end_of_output_returns_the_unterminated_last_line_then_nothing() -> None:
    async def main() -> list[bytes]:
        child = await processes.start(
            _python("import sys; sys.stdout.buffer.write(b'a\\nlast')"),
            cwd=Path.cwd(),
            env={},
            line_limit=LIMIT,
        )
        lines = [await processes.read_line(child.stdout, LIMIT) for _ in range(3)]
        await child.wait()
        child.release()
        return lines

    assert asyncio.run(main()) == [b"a\n", b"last", b""]


# Requirement: A command can be run to completion within a bound


def _run(code: str, **overrides: object) -> processes.Completed:
    options: dict[str, object] = {
        "cwd": Path.cwd(),
        "env": {},
        "timeout": WITHIN,
        "max_output_bytes": LIMIT,
        "announce_after": WITHIN,
    }
    options.update(overrides)
    return processes.run_to_completion(_python(code), **options)  # type: ignore[arg-type]


def test_a_finished_command_returns_both_outputs_and_its_exit_code() -> None:
    done = _run("import sys; sys.stdout.write('out'); sys.stderr.write('err'); sys.exit(3)")
    assert (done.returncode, done.stdout, done.stderr) == (3, b"out", b"err")


def test_input_is_given_to_the_command_on_standard_input() -> None:
    done = _run("import sys; sys.stdout.write(sys.stdin.read().upper())", input=b"abc")
    assert done.stdout == b"ABC"


# The timeout (3 s) is the subject, but the command's Python has to start its grandchild inside it.
# A gated clock starts the timeout once the grandchild's pid is written, so a slow start can't use
# it up (#888 row 11; load-bound-flakes-sweep design D4).


def test_a_command_past_its_timeout_is_killed_with_its_children_and_keeps_its_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = tmp_path / "grandchild.pid"
    clock = gated_clock(monkeypatch, marker)
    with pytest.raises(ProcessTimeoutError) as caught:
        _run(_early_grandparent(marker), timeout=3.0)
    assert clock.consulted, "processes read another clock than the gated one"
    assert clock.waited_for_ready, "the grandchild's pid wasn't written within the allowance"
    error = caught.value
    assert error.timeout == 3.0
    assert error.command == sys.executable
    grandchild = int(error.stdout)
    assert _gone_within(grandchild, WITHIN)


def test_a_command_whose_grandchild_starts_before_the_job_is_killed_with_it_at_its_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On Windows the grandchild starts once the child is in its job (_hold_the_job_assignment_open)
    # and the test asserts it is still killed at the timeout.
    marker = tmp_path / "grandchild.pid"
    monkeypatch.setattr(processes, "_before_job_assignment", _hold_the_job_assignment_open(marker))
    clock = gated_clock(monkeypatch, marker)

    with pytest.raises(ProcessTimeoutError) as caught:
        _run(_early_grandparent(marker), timeout=3.0)

    assert clock.consulted, "processes read another clock than the gated one"
    assert clock.waited_for_ready, "the grandchild's pid wasn't written within the allowance"
    assert caught.value.timeout == 3.0
    grandchild = int(marker.read_text())
    gone = _gone_within(grandchild, WITHIN)
    _end_if_running(grandchild)
    assert gone, f"grandchild {grandchild} outlived the timeout's kill: it escaped the job"


def test_a_command_writing_past_the_output_limit_is_killed_and_the_limit_named() -> None:
    with pytest.raises(OutputTooLargeError) as caught:
        _run(
            "import sys, time\nwhile True: sys.stdout.write('x' * 65536)", max_output_bytes=100_000
        )
    assert caught.value.limit == 100_000
    assert "100000" in str(caught.value)


def test_a_command_run_from_inside_a_running_event_loop_completes_the_same_way() -> None:
    async def inside_a_loop() -> processes.Completed:
        return _run("print('from a loop')")

    assert asyncio.run(inside_a_loop()).stdout.strip() == b"from a loop"


def test_a_long_wait_is_announced_once_with_the_command_and_the_time_waited() -> None:
    waits: list[tuple[str, float]] = []
    _run(
        "import time; time.sleep(0.5)",
        announce_after=0.1,
        on_wait=lambda command, waited: waits.append((command, waited)),
    )
    assert len(waits) == 1
    assert waits[0][0] == sys.executable
    assert waits[0][1] >= 0.1


def test_a_command_that_exits_while_its_child_holds_its_output_open_still_times_out() -> None:
    code = (
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])"
    )
    with pytest.raises(ProcessTimeoutError):
        _run(code, timeout=2.0)


# Requirement: A command run to completion returns as soon as it has ended


class _Waits:
    """Every bounded wait run_to_completion makes, with when it was made (git-call-latency D2)."""

    def __init__(self, on_first_wait: Callable[[], None] | None = None) -> None:
        self.started = 0.0
        self.announced_at: float | None = None
        self.bounded: list[tuple[float, float]] = []
        """(seconds asked for, monotonic time of the call), for each wait with a timeout."""
        self.timed_out: list[float] = []
        """The seconds asked for, for each bounded wait that ran out rather than being woken."""
        self._on_first_wait = on_first_wait

    def record(self, timeout: float | None) -> None:
        if timeout is not None:
            self.bounded.append((timeout, time.monotonic()))
        if self._on_first_wait is not None:
            on_first_wait, self._on_first_wait = self._on_first_wait, None
            on_first_wait()

    def announced(self, command: str, waited: float) -> None:
        self.announced_at = time.monotonic()


def _record_the_waits(
    monkeypatch: pytest.MonkeyPatch,
    *,
    hold_after_set: float = 0.0,
    on_first_wait: Callable[[], None] | None = None,
) -> _Waits:
    """Stand in for the threading, subprocess and time modules processes uses, so that every
    bounded wait is recorded and a sleep in processes fails the test. With ``hold_after_set``, a
    thread other than the caller's stays alive that long after setting an event, as a drain thread
    is for a moment after its last set. ``on_first_wait`` runs once, when the first wait of either
    kind, bounded or not, is recorded and before it waits."""
    waits = _Waits(on_first_wait)

    class RecordingEvent(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            waits.record(timeout)
            woken = super().wait(timeout)
            if not woken and timeout is not None:
                waits.timed_out.append(timeout)
            return woken

        def set(self) -> None:
            super().set()
            if hold_after_set and threading.current_thread() is not threading.main_thread():
                time.sleep(hold_after_set)

    class RecordingPopen(subprocess.Popen):  # type: ignore[type-arg]
        def wait(self, timeout: float | None = None) -> int:
            waits.record(timeout)
            try:
                return super().wait(timeout)
            except subprocess.TimeoutExpired:
                if timeout is not None:
                    waits.timed_out.append(timeout)
                raise

    def no_sleep(seconds: float) -> None:
        raise AssertionError(f"run_to_completion slept for a fixed {seconds} s")

    fake_threading = types.SimpleNamespace(**vars(threading))
    fake_threading.Event = RecordingEvent
    fake_subprocess = types.SimpleNamespace(**vars(subprocess))
    fake_subprocess.Popen = RecordingPopen
    fake_time = types.SimpleNamespace(**vars(time))
    fake_time.sleep = no_sleep
    monkeypatch.setattr(processes, "threading", fake_threading)
    monkeypatch.setattr(processes, "subprocess", fake_subprocess)
    monkeypatch.setattr(processes, "time", fake_time)
    return waits


_SLACK = 0.05
"""How far a recorded wait may fall short of the time left to its deadline: the time between
reading the clock and making the call. A stall can't use it up: processes reads its clock before
the call is recorded, and starts its own after the test's, so a stall only adds to the wait asked
for compared with the time left (#888 row 6, checked and kept)."""

_ENDS_AT_ONCE = "pass"
_RUNS_ON = "import time; time.sleep(60)"
_OVERFLOWS = """
import os, sys, time
gate = {gate!r}
given_up = time.monotonic() + {given_up!r}
while not os.path.exists(gate):
    if time.monotonic() > given_up:
        sys.exit(0)
    time.sleep(0.005)
sys.stdout.write('x' * 200_000)
sys.stdout.flush()
time.sleep(60)
"""
"""Writes past the limit only once the gate file exists, which the test makes when run_to_completion
makes its first wait: written at once, the output could pass the limit before the loop's first
check, and the case would end without a wait to check (troupe-run/troupe#395). Without the gate
within the allowance it ends without writing, so a loop that never waits fails the case rather
than hanging it."""


@pytest.mark.parametrize(
    ("code", "timeout", "announce_after", "raises"),
    [
        pytest.param(_ENDS_AT_ONCE, WITHIN, WITHIN, None, id="ends at once"),
        pytest.param("import time; time.sleep(0.6)", WITHIN, 0.3, None, id="announced then ends"),
        pytest.param(_RUNS_ON, 0.8, 0.3, ProcessTimeoutError, id="passes its timeout"),
        pytest.param(_OVERFLOWS, WITHIN, WITHIN, OutputTooLargeError, id="passes its output limit"),
    ],
)
def test_every_wait_runs_to_the_next_deadline_and_none_is_a_fixed_tick(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    tmp_path: Path,
    code: str,
    timeout: float,
    announce_after: float,
    raises: type[Exception] | None,
) -> None:
    case = request.node.callspec.id
    gate = tmp_path / "gate"
    waits = _record_the_waits(monkeypatch, on_first_wait=gate.touch)
    waits.started = time.monotonic()
    with pytest.raises(raises) if raises is not None else contextlib.nullcontext():
        _run(
            code.format(gate=str(gate), given_up=WITHIN) if code == _OVERFLOWS else code,
            timeout=timeout,
            announce_after=announce_after,
            max_output_bytes=100_000,
            on_wait=waits.announced,
        )
    assert waits.bounded, f"{case}: no bounded wait was made"
    for asked, at in waits.bounded:
        announcing = waits.announced_at is None or at < waits.announced_at
        deadline = min(announce_after, timeout) if announcing else timeout
        left = deadline - (at - waits.started)
        assert asked >= left - _SLACK, (
            f"{case}: waited {asked:.3f} s when {left:.3f} s were left to the next deadline"
        )
        assert asked <= deadline, f"{case}: waited {asked:.3f} s, past the {deadline} s deadline"
    if code in (_ENDS_AT_ONCE, _OVERFLOWS):
        # Returned "at once" means every bounded wait was woken, none ran out: shown by what each
        # wait returned rather than by the time the whole run took, which includes the command's
        # Python starting (#888 row 6).
        assert waits.announced_at is None, f"{case}: announced a wait that never got long"
        assert waits.timed_out == [], (
            f"{case}: waits ran out rather than being woken: {waits.timed_out}"
        )


def test_a_drain_thread_still_alive_after_its_last_signal_does_not_delay_the_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The spike's loop asked whether the drain threads were alive after clearing its event; one
    # still alive for a moment after its set made it wait to the announce time (design D1). That
    # wait ran out rather than being woken, which the recorded waits show without timing the run,
    # whose Python start-up a loaded machine stretches (#888 row 12). The announce time and the
    # timeout are the allowance, so a slow start can't be announced either.
    waits = _record_the_waits(monkeypatch, hold_after_set=0.3)
    waits.started = time.monotonic()
    _run(_ENDS_AT_ONCE, timeout=WITHIN, announce_after=WITHIN, on_wait=waits.announced)
    assert waits.announced_at is None, "a finished command's wait was announced"
    assert waits.timed_out == [], f"waits ran out rather than being woken: {waits.timed_out}"


CLOSES_ITS_OUTPUT_THEN_RUNS_ON = """
import os, time
os.close(1)
os.close(2)
time.sleep(1.5)
"""


def test_a_command_that_closes_its_output_and_exits_after_the_announcement_returns_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Returning at once is shown by the waits, not by timing the run, whose Python start-up a
    # loaded machine stretches (#888 N21): only a wait to the announce time may run out. A wait
    # after the announcement that ran out would be one to the timeout, past the command's exit.
    announce_after = 0.5
    waits = _record_the_waits(monkeypatch)
    done = _run(
        CLOSES_ITS_OUTPUT_THEN_RUNS_ON,
        timeout=WITHIN,
        announce_after=announce_after,
        on_wait=waits.announced,
    )
    assert done.returncode == 0
    assert waits.announced_at is not None, (
        "a 1.5 s wait past a 0.5 s announce time wasn't announced"
    )
    assert all(seconds <= announce_after for seconds in waits.timed_out), (
        f"a wait after the announcement ran out rather than being woken: {waits.timed_out}"
    )


_END_RUNS = 30
_END_BATCHES = 3
_OLD_TICK = 0.020
_A_QUARTER_OF_THE_OLD_TICK = _OLD_TICK / 4

_ENDS_AND_STAMPS = """
import os, sys, time
time.sleep({sleep})
sys.stdout.write(repr(time.perf_counter()))
sys.stdout.flush()
os._exit(0)
"""
"""Stamps the time as it ends. time.perf_counter reads a system-wide clock on Linux, macOS and
Windows, so the stamp can be compared with the test's own clock."""


class _AfterTheEnd(typing.NamedTuple):
    """How long after a command's end each call returned, in seconds, run by run."""

    direct: list[float]
    bounded: list[float]

    def extra(self) -> float:
        return statistics.median(self.bounded) - statistics.median(self.direct)

    def measured(self) -> str:
        return (
            f"{self.extra() * 1000:.1f} ms (medians of {_END_RUNS}: "
            f"{statistics.median(self.bounded) * 1000:.1f} ms against "
            f"{statistics.median(self.direct) * 1000:.1f} ms)"
        )

    def describe(self) -> str:
        return (
            "run_to_completion returned later after the command ended than subprocess.run did "
            f"by {self.measured()}"
        )


def _time_after_the_end() -> _AfterTheEnd:
    """Time each call from the command's end, not its start: start-up is what load moves, and a
    tick costs time only after the command ends. The ends are spread across one old tick, so a tick
    that came back would cost about half of it in the median, whatever start-up takes
    (troupe-run/troupe#398)."""
    env = dict(os.environ)
    timed = _AfterTheEnd([], [])
    for run in range(_END_RUNS):  # interleaved, so load on the machine falls on both alike
        argv = _python(_ENDS_AND_STAMPS.format(sleep=_OLD_TICK * run / _END_RUNS))
        done = subprocess.run(argv, env=env, capture_output=True, check=True)
        timed.direct.append(time.perf_counter() - float(done.stdout))
        completed = processes.run_to_completion(
            argv,
            cwd=Path.cwd(),
            env=env,
            timeout=WITHIN,
            max_output_bytes=LIMIT,
            announce_after=WITHIN,
        )
        timed.bounded.append(time.perf_counter() - float(completed.stdout))
    assert min(timed.direct) >= 0, (
        f"a command's stamp is {-min(timed.direct) * 1000:.1f} ms after the test read the clock: "
        "the child's time.perf_counter isn't the test's clock on this platform"
    )
    return timed


@pytest.mark.timing_sensitive
def test_a_command_returns_as_soon_after_it_ends_as_one_started_directly() -> None:
    # A burst of load on a busy runner can push one batch past the bound; a tick that came back
    # is in the code, so it's in every batch. Pass at the first batch under the bound, and fail
    # only when every one is over (troupe-run/troupe#406). A tick passes a batch about 0.27% of
    # the time, so it would pass this test in under 1% of runs, on each leg. The bound isn't scaled
    # with the allowance: one that big couldn't tell a 20 ms tick (load-bound-flakes-sweep D12).
    batches: list[_AfterTheEnd] = []
    for _ in range(_END_BATCHES):
        batches.append(_time_after_the_end())
        if batches[-1].extra() < _A_QUARTER_OF_THE_OLD_TICK:
            return
    pytest.fail(
        "run_to_completion returned later after the command ended than subprocess.run did, "
        f"in each of {_END_BATCHES} batches: " + "; ".join(timed.measured() for timed in batches)
    )


@pytest.mark.timing_sensitive
def test_the_time_after_the_end_tells_a_20_ms_tick_put_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The test above is only worth its bound if a tick that came back would fail it on every
    # platform CI runs, Windows' coarser timers included. So put one back, as the loop was
    # before #360: each wait sleeps a fixed 20 ms, or less when a deadline is nearer, whatever
    # wakes the event. The test above fails with a tick only when all of its batches catch it,
    # so what matters is whether a typical batch does: go with the majority of three. This runs
    # on every leg of every run, the merge queue included, so one batch where the tick lands
    # under the bound by chance (about 0.27%) mustn't fail it; two of three (about 0.002%) may
    # (troupe-run/troupe#463).
    class TickingEvent(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            time.sleep(_OLD_TICK if timeout is None else min(_OLD_TICK, timeout))
            return self.is_set()

    ticking = types.SimpleNamespace(**vars(threading))
    ticking.Event = TickingEvent
    monkeypatch.setattr(processes, "threading", ticking)
    batches: list[_AfterTheEnd] = []
    caught = missed = 0
    while caught < 2 and missed < 2:
        batches.append(_time_after_the_end())
        if batches[-1].extra() >= _A_QUARTER_OF_THE_OLD_TICK:
            caught += 1
        else:
            missed += 1
    assert caught == 2, (
        "with a 20 ms tick put back, run_to_completion returned later after the command ended "
        f"than subprocess.run did by under {_A_QUARTER_OF_THE_OLD_TICK * 1000:.0f} ms in "
        f"{missed} of {len(batches)} batches, so the bound wouldn't catch the tick: "
        + "; ".join(timed.measured() for timed in batches)
    )


# Requirement: Whether a process has ended has one meaning on every platform

SLEEP_A_MINUTE = "import time; time.sleep(60)"


def _ended_by_kill(child: subprocess.Popen[bytes]) -> None:
    child.kill()
    child.wait(timeout=WITHIN)


def test_a_live_child_reads_as_running() -> None:
    child = subprocess.Popen(_python(SLEEP_A_MINUTE))
    try:
        assert processes.is_running(child.pid)
    finally:
        _ended_by_kill(child)


def test_a_child_that_has_exited_and_been_waited_for_reads_as_ended() -> None:
    child = subprocess.Popen(_python("pass"))
    child.wait(timeout=WITHIN)
    assert not processes.is_running(child.pid)


STILL_ACTIVE = 259
"""The exit code Windows reports for a running process. A process can also exit with it."""

DENY_EVERYONE_THEN_SLEEP = """
import ctypes, os, sys, time
from ctypes import wintypes
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
advapi32.SetSecurityInfo.restype = wintypes.DWORD
handle_kind_info = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD]
advapi32.SetSecurityInfo.argtypes = handle_kind_info + [ctypes.c_void_p] * 4
acl = ctypes.create_string_buffer(64)
if not advapi32.InitializeAcl(acl, 64, 2):  # ACL_REVISION: an ACL with no entries denies everyone
    sys.exit(f"InitializeAcl failed: {ctypes.get_last_error()}")
error = advapi32.SetSecurityInfo(
    kernel32.GetCurrentProcess(), 6, 4, None, None, acl, None  # kernel object, its DACL
)
if error:
    sys.exit(f"SetSecurityInfo failed: {error}")
print("denied", os.getpid(), flush=True)
time.sleep(60)
"""
"""A child that gives its own process an empty DACL, so opening it is refused to everyone not
holding an enabled SeDebugPrivilege, administrators included. It prints its own pid, because a
venv's python.exe on Windows is a launcher that runs the interpreter as a child of its own."""

ASK_WITHOUT_DEBUG_PRIVILEGE = """
import ctypes, json, sys
from ctypes import wintypes
pid = int(sys.argv[1])
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
token_out = ctypes.POINTER(wintypes.HANDLE)
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, token_out]

class Luid(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

class Privilege(ctypes.Structure):
    _fields_ = [("Luid", Luid), ("Attributes", wintypes.DWORD)]

class Privileges(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", Privilege * 1)]

token = wintypes.HANDLE()
if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x28, ctypes.byref(token)):
    sys.exit(f"OpenProcessToken failed: {ctypes.get_last_error()}")  # 0x28: adjust and query
luid = Luid()
if not advapi32.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(luid)):
    sys.exit(f"LookupPrivilegeValueW failed: {ctypes.get_last_error()}")
remove = Privileges(1)
remove.Privileges[0].Luid = luid
remove.Privileges[0].Attributes = 0x4  # SE_PRIVILEGE_REMOVED
if not advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(remove), 0, None, None):
    sys.exit(f"AdjustTokenPrivileges failed: {ctypes.get_last_error()}")
handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
open_error = 0 if handle else ctypes.get_last_error()
if handle:
    kernel32.CloseHandle(handle)

from troupe.platform import processes

print(json.dumps({"open_error": open_error, "running": processes.is_running(pid)}))
"""
"""Asks about a pid from a process that has given up SeDebugPrivilege, which lets an administrator
open any process whatever its DACL. Prints the error opening it (0 if it opened) and the answer."""


@pytest.mark.skipif(not WINDOWS, reason="a process's DACL is Windows' own")
def test_a_windows_process_that_refuses_to_be_opened_reads_as_running() -> None:
    child = subprocess.Popen(_python(DENY_EVERYONE_THEN_SLEEP), stdout=subprocess.PIPE)
    try:
        assert child.stdout is not None
        said, pid = child.stdout.readline().split()
        assert said == b"denied"
        asked = subprocess.run(
            [*_python(ASK_WITHOUT_DEBUG_PRIVILEGE), pid.decode()],
            capture_output=True,
            text=True,
            timeout=2 * WITHIN,
            check=False,
        )
        assert asked.returncode == 0, asked.stderr
        answer = json.loads(asked.stdout)
        # The refusal this test is about. If it didn't happen, say what the test process holds.
        assert answer["open_error"] == 5, (  # ERROR_ACCESS_DENIED
            f"opening process {pid.decode()} gave error {answer['open_error']}, not access denied; "
            f"privileges:\n{_privileges()}"
        )
        assert answer["running"] is True
    finally:
        _ended_by_kill(child)


def _privileges() -> str:
    whoami = shutil.which("whoami")
    if whoami is None:
        return "whoami not found"
    return subprocess.run(
        [whoami, "/priv"], capture_output=True, text=True, check=False
    ).stdout.strip()


def test_a_child_that_exited_with_the_still_active_code_reads_as_ended() -> None:
    """Held open by its parent on Windows, where the code is ambiguous; waited for elsewhere."""
    child = subprocess.Popen(_python(f"import sys; sys.exit({STILL_ACTIVE})"))
    if WINDOWS:
        _wait_until_exited_while_held(child)
        assert not processes.is_running(child.pid)
        assert child.wait(timeout=WITHIN) == STILL_ACTIVE
    else:
        child.wait(timeout=WITHIN)
        assert not processes.is_running(child.pid)


def _wait_until_exited_while_held(child: subprocess.Popen[bytes]) -> None:
    """Wait for the child to exit while ``child`` keeps its handle open.

    ``Popen.poll`` reads the exit code through the handle it keeps, and can't tell 259 from
    "still running" either, so this waits on the handle with ``Popen.wait``'s own primitive.
    """
    if sys.platform != "win32":
        raise AssertionError("only Windows holds a handle to an exited child")
    import _winapi

    handle = child._handle  # type: ignore[attr-defined,unused-ignore]  # Popen's own
    assert _winapi.WaitForSingleObject(handle, int(WITHIN * 1000)) == _winapi.WAIT_OBJECT_0


@pytest.mark.skipif(WINDOWS, reason="a zombie is a Linux and macOS state")
def test_an_unreaped_child_still_reads_as_running_on_posix_the_documented_limit() -> None:
    child = subprocess.Popen(_python("pass"))
    try:
        _wait_until_zombie(child.pid)
        assert processes.is_running(child.pid)
    finally:
        child.wait(timeout=WITHIN)


def _wait_until_zombie(pid: int) -> None:
    """Wait, without reaping, until ``ps`` shows the child as a zombie (state ``Z``)."""
    ps = shutil.which("ps")
    assert ps is not None
    deadline = time.monotonic() + WITHIN
    while time.monotonic() < deadline:
        state = subprocess.run(
            [ps, "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
        ).stdout.strip()
        if state.startswith("Z"):
            return
        time.sleep(0.05)
    raise AssertionError(f"process {pid} didn't become a zombie within {WITHIN:g}s")


# Requirement: A process id's namespace can be named


def test_a_child_gets_the_same_namespace_token_as_its_parent() -> None:
    token = processes.namespace_token()
    assert token is not None, "the OS couldn't say: every supported CI platform can"
    code = "from troupe.platform.processes import namespace_token; print(namespace_token())"
    done = subprocess.run(
        _python(code), capture_output=True, text=True, timeout=2 * WITHIN, check=True
    )
    assert done.stdout.rstrip("\n") == token
