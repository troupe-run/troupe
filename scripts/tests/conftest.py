"""Temporary git repositories for the tests of scripts/check.py, and stopping a process tree a test
gives up on. The guard's own tests live in troupe-run/infrastructure, where the guard is
maintained."""

import contextlib
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

import pytest
from allowance_shared import ALLOWANCE

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import python_versions  # noqa: E402  (found through the path above)

BOUND = python_versions.bound(REPO)
"""The root's requires-python. Tests read it, so widening the bound needs no test edits
(python-3-14-3-15 design D3)."""
SUPPORTED = python_versions.supported(REPO)
LOWEST, HIGHEST = SUPPORTED[0], SUPPORTED[-1]


def minor_after(version: str, steps: int = 1) -> str:
    """The minor version steps after version: 3.13 -> 3.14."""
    return f"3.{int(version.split('.')[1]) + steps}"


def listed(versions: list[str]) -> str:
    """Versions as prose: 3.12, 3.13 and 3.14."""
    return versions[0] if len(versions) == 1 else f"{', '.join(versions[:-1])} and {versions[-1]}"


def clean_env() -> dict[str, str]:
    """No inherited repository-location variables: tests may run inside a real pre-commit hook."""
    import guard

    return guard._git_env()


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=check, env=clean_env()
    )


class Repo:
    """A throwaway git repository with one commit on main."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, relative: str, text: str) -> Path:
        target = self.path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target


def build_repo(path: Path) -> Repo:
    """make_repo's repository, built from scratch at ``path``: one commit on main."""
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "tester@example.com")
    git(path, "config", "user.name", "Tester")
    git(path, "config", "commit.gpgsign", "false")
    repo = Repo(path)
    repo.write("README.md", "test\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "chore: initial")
    return repo


@pytest.fixture(scope="session")
def _repo_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The repository make_repo copies, built once per test process (each xdist worker builds its
    own; theatre-template-and-guard-xdist design D1, D2). Only make_repo asks for it: a test
    given the template could change every later copy."""
    return build_repo(tmp_path_factory.mktemp("repo-template") / "repo").path


@pytest.fixture
def make_repo(tmp_path: Path, _repo_template: Path) -> Callable[[], Repo]:
    counter = iter(range(1000))

    def make() -> Repo:
        """A copy of the template, with new file times and its index refreshed to match them, as
        a fresh build has (design D3)."""
        path = tmp_path / f"repo{next(counter)}"
        # A git lock file is never part of a repository at rest, and the template's commit can
        # start git's background maintenance, whose lock comes and goes while it's copied.
        shutil.copytree(
            _repo_template,
            path,
            symlinks=True,
            copy_function=shutil.copy,
            ignore=shutil.ignore_patterns("*.lock"),
        )
        # Not -q: a template changed by mistake makes --refresh exit 1, failing every copy.
        git(path, "update-index", "--refresh")
        return Repo(path)

    return make


STOP_TREE_WITHIN = ALLOWANCE
"""Seconds for a killed process to be reaped once stop_tree has killed its tree: the shared
allowance (test-limits-allowance)."""


def _descendants(root: int) -> tuple[list[int], dict[int, int]]:
    """POSIX: ``root``'s descendants, from a snapshot of every process, and each one's group."""
    table = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid=,pgid="], capture_output=True, text=True, check=True
    ).stdout
    children: dict[int, list[int]] = {}
    groups: dict[int, int] = {}
    for line in table.splitlines():
        pid, ppid, pgid = (int(field) for field in line.split())
        children.setdefault(ppid, []).append(pid)
        groups[pid] = pgid
    found: list[int] = []
    waiting = [root]
    while waiting:
        for child in children.get(waiting.pop(), []):
            if child not in found:
                found.append(child)
                waiting.append(child)
    return found, groups


def stop_tree(process: subprocess.Popen[Any]) -> None:
    """Kill ``process`` and everything it started, for a test that gives up on it (#364).

    The tree is read before anything is killed: once a process dies its children are re-parented
    and can't be found from it. On POSIX each process group in the tree is killed (a flake hunt's
    rounds and load each run in a session of their own), then each pid; the test's own group is
    never touched. On Windows taskkill follows the parent links."""
    if sys.platform == "win32":
        if process.poll() is None:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
            )
    else:
        descendants, groups = _descendants(process.pid)
        ours = os.getpgrp()
        tree = [process.pid, *descendants]
        for group in {groups.get(pid, pid) for pid in tree} - {ours}:
            with contextlib.suppress(OSError):
                os.killpg(group, signal.SIGKILL)
        for pid in descendants:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.kill()
    process.wait(STOP_TREE_WITHIN)


def run_within(
    command: list[str],
    seconds: float,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``command`` to its end, as subprocess.run with captured output does, but give up after
    ``seconds`` by stopping its whole tree, then fail with what it wrote so far (#364)."""
    process = subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        stdout, stderr = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        stop_tree(process)
        stdout, stderr = process.communicate()
        shown = (stdout + stderr).decode("utf-8", errors="backslashreplace")[-4000:]
        raise AssertionError(
            f"{command[1] if len(command) > 1 else command[0]} didn't end within {seconds:g}s, "
            f"so its tree was stopped; its output so far:\n{shown}"
        ) from None
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def run_with_progress(
    command: list[str],
    each_within: float,
    *,
    waiting_for: str = "its next line",
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``command`` to its end with captured output, as run_within does, but bound the time
    between the lines it writes to standard output rather than its whole run (#397): a command
    that keeps writing them may take as long as it needs. When ``each_within`` seconds pass with no
    new line, stop its whole tree and fail naming ``waiting_for``, the last line it wrote, and its
    output so far."""
    process = subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert process.stdout is not None
    assert process.stderr is not None
    lines: queue.Queue[bytes | None] = queue.Queue()
    errors: list[bytes] = []

    def read_out(stream: IO[bytes]) -> None:
        for line in iter(stream.readline, b""):
            lines.put(line)
        lines.put(None)

    def read_err(stream: IO[bytes]) -> None:
        errors.append(stream.read())

    readers = [
        threading.Thread(target=read_out, args=(process.stdout,), daemon=True),
        threading.Thread(target=read_err, args=(process.stderr,), daemon=True),
    ]
    for reader in readers:
        reader.start()
    out: list[bytes] = []
    while True:
        try:
            line = lines.get(timeout=each_within)
        except queue.Empty:
            stop_tree(process)
            for reader in readers:
                reader.join(STOP_TREE_WITHIN)
            last = out[-1].decode("utf-8", errors="backslashreplace").rstrip() if out else None
            shown = (b"".join(out) + b"".join(errors)).decode("utf-8", errors="backslashreplace")
            name = command[1] if len(command) > 1 else command[0]
            raise AssertionError(
                f"{name} wrote no line within {each_within:g}s while the test waited for "
                f"{waiting_for} (its last line: {last!r}), so its tree was stopped; its output so "
                f"far:\n{shown[-4000:]}"
            ) from None
        if line is None:
            break
        out.append(line)
    # Its output has ended: it should exit, and its standard error close, within the bound too.
    try:
        process.wait(each_within)
    except subprocess.TimeoutExpired:
        stop_tree(process)
        name = command[1] if len(command) > 1 else command[0]
        raise AssertionError(
            f"{name} didn't end within {each_within:g}s of closing its output, so its tree was "
            f"stopped; its output:\n{b''.join(out).decode('utf-8', errors='backslashreplace')}"
        ) from None
    for reader in readers:
        reader.join(each_within)
        if reader.is_alive():  # a descendant still holds standard error open
            stop_tree(process)
            raise AssertionError(
                f"standard error of {command[1] if len(command) > 1 else command[0]} stayed "
                f"open {each_within:g}s after it ended, so its tree was stopped"
            )
    return subprocess.CompletedProcess(command, process.returncode, b"".join(out), b"".join(errors))
