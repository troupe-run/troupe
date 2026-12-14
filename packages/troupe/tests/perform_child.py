"""Runs perform in its own process, for tests that kill it mid-run or read its run from another
process. Arguments: the theatre's path, its isolated git environment as JSON, and the perform
request as JSON. Prints ``STARTED <run id> <pid>`` once the run's first event is recorded: the pid
is this process's own, which on Windows isn't the one the test started when that is the venv's
launcher (#405).

With TROUPE_TEST_STOP set in its environment, it prints the ``STARTED`` line at that point
instead, for tests that kill it before the run's first event (account-for-every-worktree design
D6): ``before-worktree`` blocks once the run's start is recorded and before git begins its
worktree; ``worktree-added`` blocks once git has added the worktree and before it is filled; and
``before-init`` goes on once the worktree is made and the shared state read, for a script that
hangs before its init.

An optional fourth argument names a file outside the theatre. For each segment append, the moment
it returns, a line is added to it: the wall-clock time, then the seq of each run event the append
wrote (watch-event-segments design D7: delays are timed from the write, not from the event's at).

With TROUPE_TEST_SHOWN set to a file outside the theatre, it waits after each run event is recorded
until that file lists the event's seq, one per line, so it records the next only once the test's
follower has shown this one (windows-follow-flake design D1, D5). A line ``stop`` ends the waiting:
it plays the rest of its script at once. If SHOWN_WITHIN passes first, it prints ``UNSHOWN <seq>``
and waits no more. Its run's time limits are raised to cover the waits, so a slow follower fails in
the test, never as a timed-out run.

With TROUPE_TEST_SILENCE_SECONDS set, its run announces a silence after that many seconds, so a test
can follow a run that records a run.silent notice without waiting the usual threshold.

With TROUPE_TEST_START_WITHIN set, if it hasn't printed ``STARTED`` after that many seconds it dumps
its stack to stderr and exits with status 1, so a test sees where it was stuck rather than waiting
on it (git-timeout-flake design D3). ``TROUPE_TEST_STOP=never`` blocks before perform starts, for
the test of that bound.
"""

import faulthandler
import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import troupe_store_text.store as text_store
from gitrepo import Repo
from runtesting import LIMITS, Harness
from storetesting import MEASURE_WITHIN, WITHIN, watch_only_seconds
from troupe.core.events import EventStore
from troupe.core.vcs import SharedState
from troupe_plugin_sdk.messages import Message

STOP = os.environ.get("TROUPE_TEST_STOP")
SHOWN = os.environ.get("TROUPE_TEST_SHOWN")

SHOWN_WITHIN = MEASURE_WITHIN + WITHIN
"""How long the handshake waits for the test to say an event was shown: as long as showing it may
lawfully take, the OS's report and following's WITHIN after it (MEASURE_WITHIN, fix-queue-flakes
D8), plus WITHIN for the test's own steps. Giving up sooner writes the next event before the test
has started timing it, so its delay can't be timed from the OS's report (D10)."""
SILENCE = os.environ.get("TROUPE_TEST_SILENCE_SECONDS")
START_WITHIN = os.environ.get("TROUPE_TEST_START_WITHIN")
BLOCK_SECONDS = 600  # far longer than any test waits: the test kills it first


def announce(run_id: str) -> None:
    """Tell the test the run has started, and which process is running its perform."""
    faulthandler.cancel_dump_traceback_later()
    print(f"STARTED {run_id} {os.getpid()}", flush=True)


class Stopping:
    """The theatre's VCS adapter, announcing the run at the point STOP names."""

    def __init__(self, inner: Any) -> None:  # noqa: ANN401
        self._inner = inner
        self._run_id = ""

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self._inner, name)

    def add_worktree(self, path: Path, at: str) -> None:
        self._run_id = path.name
        if STOP == "before-worktree":
            announce(self._run_id)
            time.sleep(BLOCK_SECONDS)
        self._inner.add_worktree(path, at)
        if STOP == "worktree-added":
            announce(self._run_id)
            time.sleep(BLOCK_SECONDS)

    def shared_state(self) -> SharedState:
        state: SharedState = self._inner.shared_state()
        if STOP == "before-init" and self._run_id:
            announce(self._run_id)
            self._run_id = ""  # the second read is after the run
        return state


class Handshake:
    """Waits for the test to say its follower has shown each event (TROUPE_TEST_SHOWN)."""

    def __init__(self, shown: Path) -> None:
        self._shown = shown
        self._waiting = True

    def _lines(self) -> list[str]:
        """The file's complete lines: one being written is left until its line feed is."""
        try:
            text = self._shown.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return text[: text.rfind("\n") + 1].split()

    def wait(self, seq: int) -> None:
        deadline = time.monotonic() + SHOWN_WITHIN
        while self._waiting:
            lines = self._lines()
            if "stop" in lines:
                self._waiting = False
            elif str(seq) in lines:
                return
            elif time.monotonic() >= deadline:
                print(f"UNSHOWN {seq}", flush=True)
                self._waiting = False
            else:
                time.sleep(0.01)


HANDSHAKE = Handshake(Path(SHOWN)) if SHOWN is not None else None


class Announcing(Harness):
    def event_store(self, session: Any) -> EventStore:  # noqa: ANN401
        store = super().event_store(session)
        if STOP is not None:
            store.vcs = Stopping(store.vcs)
        return store

    def send(self, update: Message) -> None:
        data: dict[str, Any] = update.to_data()
        if STOP is None and data["kind"] == "event" and data["seq"] == 0:
            announce(data["runId"])
        if HANDSHAKE is not None and data["kind"] == "event":
            HANDSHAKE.wait(data["seq"])


SEQ = re.compile(rb'"seq":(\d+)')


def reported_seqs(data: bytes) -> list[int]:
    """The seq of each run event in appended lines (a line's keys are sorted, so its state, which
    holds the seq, comes before its topic)."""
    return [
        int(found.group(1))
        for line in data.splitlines()
        if b"Run.Reported" in line and (found := SEQ.search(line))
    ]


def time_appends(side: Path) -> None:
    # The store's own reference to the platform's append, replaced where the store looks it up.
    append: Callable[[Path, bytes], int] = vars(text_store)["append_bytes"]

    def timed(path: Path, data: bytes) -> int:
        result = append(path, data)
        appended = time.time()
        seqs = reported_seqs(data)
        with side.open("a", encoding="utf-8") as out:
            out.write(" ".join([repr(appended), *map(str, seqs)]) + "\n")
        return result

    vars(text_store)["append_bytes"] = timed


def main() -> None:
    path, env, request = sys.argv[1], json.loads(sys.argv[2]), json.loads(sys.argv[3])
    if START_WITHIN is not None:
        # Not started by then: dump this process's stack, the state a hang is diagnosed from, and
        # end, so the test fails at once with it (git-timeout-flake design D3).
        faulthandler.dump_traceback_later(float(START_WITHIN), exit=True)
    if STOP == "never":
        time.sleep(BLOCK_SECONDS)  # perform never starts (git-timeout-flake design D4)
    if len(sys.argv) > 4:
        time_appends(Path(sys.argv[4]))
    limits = LIMITS
    if HANDSHAKE is not None:
        # As long as the test can take, each measurement waiting up to SHOWN_WITHIN (design D5;
        # fix-queue-flakes D8, D10).
        waits = watch_only_seconds(SHOWN_WITHIN)
        limits = replace(
            LIMITS,
            run_timeout=LIMITS.run_timeout + waits,
            silence_announce=LIMITS.silence_announce + waits,
        )
    if SILENCE is not None:
        limits = replace(limits, silence_announce=float(SILENCE))
    result = Announcing(Repo(Path(path), env), limits=limits).perform(request)
    print(f"ENDED {result.run.outcome}", flush=True)


if __name__ == "__main__":
    main()
