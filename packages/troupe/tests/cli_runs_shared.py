"""What test_cli_runs.py, test_cli_runs_unit.py and the flows' CLI tests share."""

import dataclasses
import io
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from gitrepo import Repo
from runtesting import ADA, ALLOW, theatre
from troupe.cli import commands, main
from troupe.core.client.session import Session


def cli(*argv: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture(name="repo")
def repo_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    """A git theatre as the working directory, with ada acting and the local stage allowed."""
    made = theatre(tmp_path)
    for name, value in {**made.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def pin_clock(monkeypatch: pytest.MonkeyPatch, at: datetime) -> None:
    """Pin both clocks a waiting run's line depends on to ``at`` (aware, in UTC): the session the
    command line hands the core (``troupe.cli.commands._session``), whose clock a wait's end is
    set from, and the reader's (``troupe.cli.render._reader_now``), which tells whether that end
    is today and so shown without its date. Pinning one alone leaves the line on the real clock
    (troupe#742). If either name moves, the dotted ``setattr`` raises, so no test quietly reads
    the real clock again."""
    made = commands._session

    def session() -> Session:
        return dataclasses.replace(made(), clock=lambda: at)

    monkeypatch.setattr("troupe.cli.commands._session", session)
    monkeypatch.setattr("troupe.cli.render._reader_now", lambda now: now if now is not None else at)


def configure(
    repo: Repo,
    options: dict[str, Any],
    *,
    expect: list[str] | None = None,
    name: str = "actor.json",
    workspace: str = "theatre",
    effects: dict[str, list[str]] | None = None,
    approvers: list[str] | None = None,
) -> None:
    """Define the actor tester in config through the CLI, as a person would, working in the
    theatre unless ``workspace`` says otherwise."""
    actor = {
        "runner": "scripted",
        "options": options,
        "expect": expect or [],
        "effects": effects if effects is not None else {"write": list(expect or [])},
        "workspace": workspace,
        **({"approvers": approvers} if approvers is not None else {}),
    }
    (repo.path / name).write_text(json.dumps(actor), encoding="utf-8")
    code, _, err = cli("config", "set", f"actors.tester=@{name}")
    assert code == 0, err


TROUPE = [sys.executable, "-c", "import sys; from troupe.cli import main; sys.exit(main())"]


def with_cancel_grace(seconds: float) -> list[str]:
    """troupe as a process whose runners' cancel grace is ``seconds``, set by the test before the
    runner limits are read (owner, 2026-12-02: tests may inject a shorter grace; the default
    doesn't change). It refuses to start if the grace didn't take, so an import that reads the
    limits first fails loudly rather than waiting out the default."""
    program = (
        "import sys; from troupe.core import defaults; "
        f"defaults.RUNNER_CANCEL_GRACE_SECONDS = {seconds!r}; "
        "from troupe.core.runners.limits import RunLimits; "
        f"assert RunLimits().cancel_grace == {seconds!r}, 'grace read before it was set'; "
        "from troupe.cli import main; sys.exit(main())"
    )
    return [sys.executable, "-c", program]


class Process:
    """troupe running as a real process, its standard error read line by line as it comes."""

    def __init__(self, repo: Repo, *argv: str, program: list[str] = TROUPE) -> None:
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP
        self.process = subprocess.Popen(
            [*program, *argv],
            cwd=repo.path,
            env=dict(os.environ),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=flags,
        )
        self.lines: queue.Queue[str] = queue.Queue()
        self.seen: list[str] = []
        assert self.process.stderr is not None
        stderr = self.process.stderr
        threading.Thread(target=self._read, args=(stderr,), daemon=True).start()

    def _read(self, stream: Any) -> None:  # noqa: ANN401
        for line in stream:
            self.lines.put(line)

    def wait_for(self, text: str, timeout: float = 60) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = self.lines.get(timeout=0.5)
            except queue.Empty:
                continue
            self.seen.append(line)
            if text in line:
                return line
        raise AssertionError(f"{text!r} never appeared; saw {self.seen}")

    def interrupt(self) -> None:
        if sys.platform == "win32":
            self.process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            self.process.send_signal(signal.SIGINT)

    def finish(self, timeout: float = 60) -> tuple[int, str]:
        assert self.process.stdout is not None
        out = self.process.stdout.read()
        code = self.process.wait(timeout=timeout)
        while not self.lines.empty():
            self.seen.append(self.lines.get())
        return code, out
