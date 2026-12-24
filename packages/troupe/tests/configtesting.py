"""Config's test helpers: an actor, changes recorded on real git branches, and a second runner
with its own options schema (config-model design D3, D4)."""

import json
import subprocess
import sys
import textwrap
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from gitrepo import Repo
from runtesting import INIT, OK, script
from storetesting import WITHIN, git_service
from troupe.core import interim
from troupe.core.config.merge import Merged
from troupe.core.config.stream import read

TESTER: dict[str, Any] = {
    "runner": "scripted",
    "options": script(INIT, OK),
    "expect": ["out/hello.txt"],
    "effects": {"write": ["out/**"]},
    "character": "You are the tester.",
}

Operations = Sequence[tuple[Sequence[str], object]]


def config_of(repo: Repo) -> Merged:
    return read(git_service(repo))


def set_config(repo: Repo, operations: Operations, *, commit: str | None = None) -> None:
    """Record one command's change on the repository's current branch, and commit it."""
    record_change(git_service(repo), operations)
    repo.commit_all(commit or f"config: {[list(path) for path, _ in operations]}")


def branched(repo: Repo, base: Operations) -> None:
    """Record ``base`` on main, then make a branch ``feature`` from it, staying on main."""
    set_config(repo, base, commit="base")
    repo.git("branch", "feature")


def on(repo: Repo, branch: str, operations: Operations) -> None:
    repo.git("switch", "-q", branch)
    set_config(repo, operations)


def merged_feature(repo: Repo) -> Merged:
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--no-edit", "feature")
    return config_of(repo)


@pytest.fixture
def other_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A second runner, ``modelled``, whose options are only ``{"model": <string>}``."""
    package = tmp_path / "runner_modelled_for_tests"
    (package / "schemas").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    options = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://troupe.run/plugins/runner-modelled/options.schema.json",
        "title": "Modelled runner options",
        "description": "Only a model.",
        "type": "object",
        "additionalProperties": False,
        "properties": {"model": {"description": "The model.", "type": "string"}},
    }
    (package / "schemas" / "options.schema.json").write_text(json.dumps(options), "utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    runners = {
        **interim.RUNNERS,
        "modelled": interim.Runner(command=("false",), package="runner_modelled_for_tests"),
    }
    monkeypatch.setattr(interim, "RUNNERS", runners)
    return "modelled"


class HeldConfigLock:
    """Another process holding a theatre's config lock until the test lets it go, so a test can
    release it on the event it's about (a wait being announced) rather than after a fixed hold
    (#888 rows 7 and 8). Leaving ``held_config_lock`` lets it go too."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self._process = process
        self.released = False

    def release(self) -> None:
        """Let the lock go. Safe to call more than once, and from another thread."""
        if self.released:
            return
        self.released = True
        stdin = self._process.stdin
        assert stdin is not None
        stdin.write("go\n")
        stdin.flush()


@contextmanager
def held_config_lock(troupe_directory: Path) -> Iterator[HeldConfigLock]:
    """A process holding the config lock of ``troupe_directory`` (a theatre's .troupe), once it
    has said so, until ``release`` or the end of the block."""
    holder = textwrap.dedent(
        f"""
        import sys
        from pathlib import Path
        from troupe.core.config.projection import locked
        with locked(Path({str(troupe_directory)!r})):
            print("held", flush=True)
            sys.stdin.readline()
        """
    )
    child = subprocess.Popen(
        [sys.executable, "-c", holder], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    held = HeldConfigLock(child)
    try:
        assert child.stdout is not None
        assert child.stdout.readline().strip() == "held", "the holder never took the lock"
        yield held
    finally:
        held.release()
        child.wait(timeout=WITHIN)
