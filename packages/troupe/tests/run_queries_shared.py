"""Helpers that test_run_queries.py shares with other test modules."""

import contextlib
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from gitrepo import Repo
from held_processes import HeldProcess
from recorded_limits import DEFAULT_LIMITS
from runtesting import PERFORMANCE, ensure_performance, request
from storetesting import (
    WITHIN,
)
from troupe.core.events import EventStore
from troupe.core.runs.aggregate import Run
from troupe_vcs_git.defaults import GIT_TIMEOUT_SECONDS

CHILD = Path(__file__).with_name("perform_child.py")
START_WITHIN = GIT_TIMEOUT_SECONDS + WITHIN
"""Seconds a perform child has to print STARTED before it dumps its stack and ends: past the limit
on one git call, which a slow runner can come close to before the run's first event (#613), plus
WITHIN for everything else (git-timeout-flake design D2)."""
STAGE = {
    "name": "local",
    "effects": "unenforced",
    "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
}


class Child:
    """perform running in another process."""

    def __init__(
        self,
        repo: Repo,
        options: dict[str, Any],
        *,
        appends: Path | None = None,
        shown: Path | None = None,
        stop: str | None = None,
        silence: float | None = None,
        start_within: float = START_WITHIN,
        **fields: Any,  # noqa: ANN401
    ) -> None:
        """``appends``: a file outside the theatre where the child notes when each segment
        append returned, and the run events it wrote. ``shown``: a file outside the theatre
        where the test lists each seq its follower has shown, and the child waits for each before
        recording the next (windows-follow-flake design D5). ``stop``: where the child announces the
        run instead of at its first event, and ``fields``: more of the request, such as its
        workspace (perform_child.py). ``silence``: the seconds after which its run announces a
        silence. ``start_within``: the seconds it has to start (START_WITHIN)."""
        self.process = subprocess.Popen(
            [
                sys.executable,
                str(CHILD),
                str(repo.path),
                json.dumps(repo.env),
                json.dumps(request(options, **fields)),
                *([str(appends)] if appends is not None else []),
            ],
            stdout=subprocess.PIPE,
            text=True,
            env={
                **os.environ,
                **({"TROUPE_TEST_STOP": stop} if stop is not None else {}),
                **({"TROUPE_TEST_SHOWN": str(shown)} if shown is not None else {}),
                **({"TROUPE_TEST_SILENCE_SECONDS": str(silence)} if silence is not None else {}),
                "TROUPE_TEST_START_WITHIN": str(start_within),
            },
        )
        line = self._first_line(start_within).split()
        assert line[:1] == ["STARTED"], line
        assert len(line) == 3, line
        self.run_id = line[1]
        self.pid = int(line[2])
        """The process running perform, which on Windows isn't ``self.process`` when that is the
        venv's python.exe: a launcher, whose child is the interpreter (#405)."""
        self.perform = HeldProcess(self.pid, may_have_ended=True)
        """perform's process, held from its STARTED line, which it prints mid-run, so its id can't
        name another process once it has ended (fix-queue-flakes design D3). A run that finishes on
        its own may end first; only ``kill`` relies on the hold, and it kills a perform that
        blocks. The hold lasts as long as the test's process, which ends soon after."""
        self.killed_in: float | None = None
        """Seconds from the kill until perform's own process had ended, once killed."""

    def _first_line(self, start_within: float) -> str:
        """The child's first line, or a failure saying why it never printed one. Its stderr isn't
        redirected, so what it wrote, such as the error it ended with or the stack it dumped when
        ``start_within`` passed, is in the test's captured output."""
        stdout = self.process.stdout
        assert stdout is not None
        lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=lambda: lines.put(stdout.readline()), daemon=True).start()
        try:
            line = lines.get(timeout=start_within + WITHIN)
        except queue.Empty:
            # Its own dump didn't end it: stop it here, so nothing is left running.
            self.process.kill()
            self.process.wait(timeout=30)
            raise AssertionError(
                f"perform's child was still running {start_within + WITHIN:g} s after it started, "
                "before it printed STARTED, and was killed; its stderr is in the captured output"
            ) from None
        if not line:
            status = self.process.wait(timeout=30)
            raise AssertionError(
                f"perform's child ended with exit status {status} before it printed STARTED (one "
                f"not started after {start_within:g} s dumps its stack and exits): its stderr, in "
                "the captured output, says why"
            )
        return line

    def kill(self) -> None:
        """Kill perform, and return once its own process has ended. Waiting on the process this
        started isn't enough on Windows: the launcher ends first, and perform, ended by the
        launcher's job a moment later, still holds its run's lease until it has (#405)."""
        started = time.monotonic()
        self.process.kill()
        self.process.wait(timeout=30)
        if not self.perform.ended():
            # The launcher's job normally ends it. If not, end it here: nothing should depend on
            # how the launcher is built. Held, the id is still perform's. OSError: perform ended
            # between the look and the kill, or is already ending, which Windows refuses (#777).
            with contextlib.suppress(OSError):
                os.kill(self.pid, signal.SIGTERM)
        assert self.perform.wait_ended(WITHIN), (
            f"perform's process {self.pid} didn't end within {WITHIN} s"
        )
        self.killed_in = time.monotonic() - started

    def ended(self) -> bool:
        """Whether perform's own process has ended, read through the hold, not the bare id."""
        return self.perform.ended()

    def finish(self) -> str:
        """perform's output once it has ended. If it hasn't within 60 s, it's killed before the
        failure is raised, so nothing outlives the test (fix-queue-flakes D3, D10)."""
        assert self.process.stdout is not None
        try:
            out, _ = self.process.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            self.kill()
            raise
        return out


def started(store: EventStore, workspace: dict[str, Any]) -> Run:
    """A run's start as perform records it."""
    run = Run(
        run_id="6f1d2c3b-0000-4000-8000-000000000002",
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace=workspace,
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step=1,
        approvers=(
            {"value": ["troupe", "director"], "source": "default"}
            if workspace.get("kind") == "worktree"
            else None
        ),
    )
    ensure_performance(store)
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    return run
