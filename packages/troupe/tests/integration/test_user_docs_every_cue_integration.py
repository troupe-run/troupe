"""Walk a flow through every cue, run as written (spec: user-docs, "A stagecraft page walks one flow
through every cue"; every-cue-page design D1-D6).

Every command the page gives runs in order, in a new git repository with no ``claude`` on the path:
troupe in process, git as git. The real GitHub source asks a stand-in for GitHub's GraphQL API,
through ``TROUPE_SOURCE_GITHUB_ENDPOINT``, the reader's own override; nothing reaches GitHub. Every
line the page shows a command printing is one it printed, with only ids and clock times masked."""

import io
import os
import re
import shlex
import subprocess
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from gitrepo import AUTHOR, make_repo
from graphql_stand_in import StandIn, data, event, pull_request, serving
from runtesting import ADA
from troupe.cli import main
from troupe.core.exit_codes import ExitCode
from troupe.core.policy import ALLOW_UNENFORCED_LOCAL_STAGE, env_name
from user_docs_pages_shared import EVERY_CUE_PAGE, blocks_in, sh_lines, shown_outputs, unprinted
from userdocs import DOCS

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

REPO = "octo-org/my-app"
TOKEN = "ghp_" + "d" * 36
PERFORM = "troupe perform release --input pr=12"
BUILT = 'troupe resume <performance> --now --reason "The build passed"'
"""The resume that lands the flow: the reader's own CHANGES.md is saved just before it."""
MERGE = "Merge the pull request, then resume again:"
"""The page's words where the reader merges the pull request on GitHub: the stand-in answers that
it merged from the command after them on."""

WAITING, REFUSED = ExitCode.WAITING, 1
LINES: list[tuple[str, int]] = [
    ("mkdir troupe-cues", 0),
    ("cd troupe-cues", 0),
    ("git init", 0),
    ("troupe init", 0),
    (
        "troupe config set actors.writer=@writer.yaml actors.reviewer=@reviewer.yaml "
        "flows.release=@release.yaml",
        0,
    ),
    ("git add .", 0),
    ("git commit -m 'Add a theatre that uses every cue'", 0),
    (PERFORM, WAITING),
    ("troupe status", 0),
    ('troupe resume <performance> --now --reason "The change is small"', WAITING),
    ("troupe question <performance>", 0),
    ('troupe answer <performance> maybe --reason "Not sure yet"', REFUSED),
    ('troupe answer <performance> ship --reason "It\'s one line"', WAITING),
    ("troupe diff <performance>", 0),
    ("troupe resume <performance>", REFUSED),
    ("troupe resume <performance>", WAITING),
    ('troupe resume <performance> --now --reason "The build passed"', WAITING),
    ("troupe status", 0),
    ("git clean -f CHANGES.md", 0),
    ("troupe diff <performance>", 0),
    ("troupe accept <performance>", 0),
    ("troupe logs <performance>", 0),
    ("git add CHANGES.md REVIEW.md", 0),
    ("git commit -m 'Faster start-up'", 0),
    (PERFORM, WAITING),
    ("troupe discard <performance>", 0),
    ("troupe status", 0),
]
"""The page's commands, in order, each with the exit code it gives there."""


def _text() -> str:
    return (DOCS / EVERY_CUE_PAGE).read_text(encoding="utf-8")


def _titled(title: str) -> bytes:
    """The page's block titled ``title``, as bytes, so it's the page's text on every platform."""
    (body,) = [body for _, meta, body in blocks_in(_text()) if meta == f'title="{title}"']
    return body.encode()


def _open() -> object:
    return data(pull_request(), REPO)


def _merged() -> object:
    at = "2026-12-14T10:31:00Z"
    merged = pull_request(
        state="MERGED", merged=True, mergedAt=at, mergedBy={"login": "ada"}, closeEvents=event(at)
    )
    return data(merged, REPO)


@pytest.fixture
def stand_in() -> Iterator[StandIn]:
    with serving() as served:
        yield served


@pytest.fixture
def reader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stand_in: StandIn) -> Path:
    """Where the reader starts: an empty folder, with git's identity and troupe's actor, the local
    stage allowed, UTC as the zone (design D5), no ``claude`` on the path, and the GitHub source
    pointed at the stand-in with a made-up token."""
    made = make_repo(tmp_path)  # for its HOME and git identity: the reader starts elsewhere
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv(env_name(ALLOW_UNENFORCED_LOCAL_STAGE), "true")
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("TROUPE_SOURCE_GITHUB_ENDPOINT", stand_in.endpoint)
    no_claude = [
        entry
        for entry in os.environ["PATH"].split(os.pathsep)
        if not any((Path(entry) / name).exists() for name in ("claude", "claude.exe", "claude.cmd"))
    ]
    monkeypatch.setenv("PATH", os.pathsep.join(no_claude))
    start = tmp_path / "work"
    start.mkdir()
    monkeypatch.chdir(start)
    return start


def _run(line: str, monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    """One of the page's lines as a reader runs it; its exit code and everything it printed."""
    program, *args = shlex.split(line)
    if program == "mkdir":
        (Path.cwd() / args[0]).mkdir()
        return 0, ""
    if program == "cd":
        monkeypatch.chdir(Path.cwd() / args[0])
        return 0, ""
    if program == "git":
        done = subprocess.run(
            ["git", *args],  # noqa: S607 - git from PATH
            env={**os.environ, **AUTHOR},
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout + "\n" + done.stderr
    assert program == "troupe", line
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(args, stdout=stdout, stderr=stderr)
    return code, stdout.getvalue() + "\n" + stderr.getvalue()


EXAMPLES = ("3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "5378a22f-27e5-485e-9fc7-38bed341292a")
"""The ids the page shows for its two performances. The test reads each performance's own id as
the page's, so a shown line must name the performance where troupe printed it, not a run."""


def _run_starting(printed: str, step: str) -> str:
    """The id of the run ``step`` (such as ``review``) started, from what it printed."""
    match = re.search(rf"step {step}: run ([0-9a-f-]{{36}}) starting", printed)
    assert match is not None, printed
    return match.group(1)


MOMENT = timedelta(seconds=5)
"""The most a due time may fall short of its wait, measured from when the pause was recorded."""


def _waits(start: str, end: str, wait: timedelta) -> bool:
    """Whether a pause recorded at ``start`` is due at ``end``, ``wait`` after the tool asked.

    The tool reads the clock as it asks, to the second, and adds the wait. The pause is
    recorded a moment later, at another read of the clock, with its milliseconds (troupe#776).
    So the due time is at most ``wait`` after ``start``, and short of it by the second dropped
    and the moment between the reads, which is a few seconds at most, so the wait's length is
    still pinned to within that."""
    span = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return wait - MOMENT < span <= wait


def _performance(printed: str) -> str:
    match = re.search(r"^performance ([0-9a-f-]{36}):", printed, re.MULTILINE)
    assert match is not None, printed
    return match.group(1)


def test_the_every_cue_page_runs_as_written_and_every_line_it_shows_was_printed_in_order(
    reader: Path, stand_in: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = _text()
    lines = sh_lines(text)
    assert lines == [line for line, _ in LINES]
    merge_at = text.index(MERGE)
    # The command after the page's merge sentence is the first the stand-in answers "merged" to.
    merged_from = len(sh_lines(text[:merge_at]))
    assert lines[merged_from] == "troupe resume <performance>"
    stand_in.answer_data(_open())
    for example in EXAMPLES:
        assert example in text
    performances: list[str] = []
    printed: list[str] = []
    worktrees = reader / "troupe-cues" / ".troupe" / "local" / "worktrees"
    for index, (line, expected) in enumerate(LINES):
        if index == merged_from:
            stand_in.answer_data(_merged())
        if line == "troupe discard <performance>":
            discarded = _run_starting(printed[-1], "write")
            assert (worktrees / discarded).is_dir()
        if line == BUILT:
            # The page has the reader save their own CHANGES.md while reviewer waits, so the
            # landing conflicts (remove-gates design D3).
            (Path.cwd() / "CHANGES.md").write_bytes(_titled("CHANGES.md"))
        performance = performances[-1] if performances else ""
        code, out = _run(line.replace("<performance>", performance[:8]), monkeypatch)
        if line == PERFORM:
            performances.append(_performance(out))
        # Each performance's own id is read as the one the page shows for it.
        for real, example in zip(performances, EXAMPLES, strict=False):
            out = out.replace(real, example).replace(real[:8], example[:8])
        printed.append(out)
        assert code == expected, (line, out)
        if line.startswith("troupe init"):
            for name in ("writer.yaml", "reviewer.yaml", "release.yaml"):
                (Path.cwd() / name).write_bytes(_titled(name))

    keep = {*EXAMPLES, *(example[:8] for example in EXAMPLES)}
    for index, shown in shown_outputs(text):
        assert not unprinted(shown, printed[index], keep), (lines[index], printed[index])

    # The discard removed the second performance's worktree.
    assert not (worktrees / discarded).exists()
    # The resume that cut reviewer's own wait short carried on the run that paused.
    reviewer = _run_starting(printed[merged_from], "review")
    after = printed[lines.index(BUILT)]
    assert f"run {reviewer} succeeded" in after
    assert "the landing conflicts in CHANGES.md" in after

    theatre = reader / "troupe-cues"
    assert (theatre / "CHANGES.md").read_bytes().replace(b"\r\n", b"\n") == b"Faster start-up.\n"
    assert (theatre / "REVIEW.md").read_bytes().replace(b"\r\n", b"\n") == b"Looks right.\n"
    logs = printed[lines.index("troupe logs <performance>")]
    assert "cut short: The change is small" in logs
    assert "answered ship by ada@example.com, as director" in logs
    # GitHub was asked once as the step started and once at each resume: open twice, then merged.
    assert logs.count(f"saw PR #12 in {REPO} open, not merged yet") == 2
    assert logs.count(f"saw PR #12 in {REPO} merged by ada at 2026-12-14T10:31:00Z") == 1
    # The wait step waited writer's settle, 10 minutes; reviewer's own wait, the 15 it asked for.
    waited = re.search(r"paused at (\S+), until (\S+)\n", logs)
    assert waited is not None, logs
    assert _waits(waited[1], waited[2], timedelta(minutes=10)), waited.groups()
    called = re.search(r"(\S+) paused on wait \S+ until (\S+)\n", logs)
    assert called is not None, logs
    assert _waits(called[1], called[2], timedelta(minutes=15)), called.groups()
    # The landing's conflict, and ada's accept in director's place once it applied.
    assert "landing: conflicts in CHANGES.md" in logs
    assert "accepted by ada@example.com" in logs
    # Every request reached the stand-in with the token, and none reached GitHub.
    assert stand_in.requests
    assert all(r.headers["Authorization"] == f"bearer {TOKEN}" for r in stand_in.requests)
