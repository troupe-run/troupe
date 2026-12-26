"""Do a step yourself, run as written (person-steps task 9.1; spec: person-steps).

Every command the page gives runs in order, in a new git repository with no ``claude`` on the path:
troupe in process, git as git. Every line the page shows a command printing is one it printed,
with only ids and clock times masked."""

import io
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from gitrepo import AUTHOR, make_repo
from runtesting import ADA
from troupe.cli import main
from troupe.core.exit_codes import ExitCode
from troupe.core.policy import ALLOW_UNENFORCED_LOCAL_STAGE, env_name
from user_docs_pages_shared import PERSON_STEP_PAGE, blocks_in, sh_lines, shown_outputs, unprinted
from userdocs import DOCS

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

PERFORM = "troupe perform publish"
EDIT = "git commit -am 'Say how much faster'"
"""The commit the page has the reader make once they've edited post.md, as it says."""
EDITED = "# Our new release\n\nIt starts twice as fast.\n"

WAITING, REFUSED, WOULD_CHANGE = ExitCode.WAITING, 1, ExitCode.WOULD_CHANGE
LINES: list[tuple[str, int]] = [
    ("mkdir troupe-review", 0),
    ("cd troupe-review", 0),
    ("git init", 0),
    ("troupe init", 0),
    ('troupe config set roles.editor.description="Reads drafts before they\'re published"', 0),
    (
        "troupe config set 'people.ada.emails=[\"ada@example.com\"]' "
        "'people.ada.roles=[\"editor\"]'",
        0,
    ),
    ("troupe config set actors.writer=@writer.yaml flows.publish=@publish.yaml", 0),
    ("git add .", 0),
    ("git commit -m 'Add a flow with a step for a person'", 0),
    (PERFORM, WAITING),
    ("troupe status", 0),
    ("git switch -c review troupe/<performance>/review-1", 0),
    (EDIT, 0),
    ("git switch -", 0),
    (
        'troupe done <performance> --exit approve --message "Said how much faster" --commit review '
        "--rehearse",
        WOULD_CHANGE,
    ),
    (
        'troupe done <performance> --exit approve --message "Said how much faster" --commit review',
        0,
    ),
    ("troupe logs <performance>", 0),
    ("git branch --list 'troupe/*' review", 0),
    ("git add post.md", 0),
    ("git commit -m 'Publish the post'", 0),
    (PERFORM, WAITING),
    ("troupe resume <performance>", REFUSED),
    ('troupe done <performance> --exit reject --message "Not this week"', REFUSED),
]
"""The page's commands, in order, each with the exit code it gives there."""

EXAMPLES = ("3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "5378a22f-27e5-485e-9fc7-38bed341292a")
"""The ids the page shows for its two performances, read as each performance's own."""
COMMIT = "4e1f2a7"
"""The commit the page shows for the reader's edit, read as the one they made."""


def _text() -> str:
    return (DOCS / PERSON_STEP_PAGE).read_text(encoding="utf-8")


def _titled(title: str) -> bytes:
    (body,) = [body for _, meta, body in blocks_in(_text()) if meta == f'title="{title}"']
    return body.encode()


@pytest.fixture
def reader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the reader starts: an empty folder, with their git identity and troupe's actor (ada),
    the local stage allowed, UTC as the zone, and no ``claude`` on the path."""
    made = make_repo(tmp_path)  # for its HOME: the reader starts elsewhere
    # The page assumes git knows who the reader is, so their HOME's global config says: troupe's
    # commit on the step's branch is the reader's own (person-steps D12). git mustn't guess one
    # from this machine's account, as it can here and can't in CI, and a git that runs these
    # tests from its own hook exports its commit's identity, which would hide a missing one.
    made.git("config", "--global", "user.name", "Ada")
    made.git("config", "--global", "user.email", "ada@example.com")
    made.git("config", "--global", "user.useConfigOnly", "true")
    for name in (
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv(env_name(ALLOW_UNENFORCED_LOCAL_STAGE), "true")
    monkeypatch.setenv("TZ", "UTC")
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


def _performance(printed: str) -> str:
    match = re.search(r"^performance ([0-9a-f-]{36}):", printed, re.MULTILINE)
    assert match is not None, printed
    return match.group(1)


def test_the_person_step_page_runs_as_written_and_every_line_it_shows_was_printed_in_order(
    reader: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = _text()
    lines = sh_lines(text)
    assert lines == [line for line, _ in LINES]
    for example in EXAMPLES:
        assert example in text
    performances: list[str] = []
    printed: list[str] = []
    edit = ""
    for line, expected in LINES:
        if line == EDIT:
            (Path.cwd() / "post.md").write_text(EDITED, encoding="utf-8")
        performance = performances[-1] if performances else ""
        # A branch names its performance whole; a command takes its first 8 characters.
        ran = line.replace("troupe/<performance>/", f"troupe/{performance}/")
        code, out = _run(ran.replace("<performance>", performance[:8]), monkeypatch)
        if line == PERFORM:
            performances.append(_performance(out))
        for real, example in zip(performances, EXAMPLES, strict=False):
            out = out.replace(real, example).replace(real[:8], example[:8])
        if line == EDIT:
            _, head = _run("git rev-parse --short=7 HEAD", monkeypatch)
            edit = head.strip()
        if edit:
            out = out.replace(edit, COMMIT)
        printed.append(out)
        assert code == expected, (line, out)
        if line.startswith("troupe init"):
            for name in ("writer.yaml", "publish.yaml"):
                (Path.cwd() / name).write_bytes(_titled(name))

    keep = {*EXAMPLES, *(example[:8] for example in EXAMPLES)}
    for index, shown in shown_outputs(text):
        assert not unprinted(shown, printed[index], keep), (lines[index], printed[index])

    theatre = reader / "troupe-review"
    # The approved work landed, and the rejected one didn't.
    assert (theatre / "post.md").read_text(encoding="utf-8").replace("\r\n", "\n") == EDITED
    logs = printed[lines.index("troupe logs <performance>")]
    assert f"done by ada, as editor (holds it): commit {COMMIT}" in logs
    # troupe deleted both steps' branches and worktrees; the reader's own branch is theirs.
    branches = printed[lines.index("git branch --list 'troupe/*' review")]
    assert "troupe/" not in branches
    assert "review" in branches
    assert not list((theatre / ".troupe" / "local" / "worktrees").glob("*"))
