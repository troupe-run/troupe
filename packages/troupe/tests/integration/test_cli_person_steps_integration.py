"""A person's step through troupe's own command line (spec: person-steps, "troupe done finishes
a person step"; status-and-logs; person-steps design D6, D7, D16): perform stops at it with exit
4 and says where to work and how to finish; status tells the role's holder, marked; troupe done
finishes it; logs show the done; and troupe done --help names every flag."""

from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from configrecording import record_change
from flowtesting import ADA, actor
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

SAM = {"TROUPE_ACTOR": "human:sam@example.com"}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    harness = Harness(made)
    actor(harness, "writer", INIT, write("post.md", "# post\n"), OK)
    store = git_service(made, env={**ADA, **harness.env})
    flow: dict[str, Any] = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}},
        },
    }
    record_change(
        store,
        [
            (["roles"], {"editor": {"description": "Edits drafts"}}),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
            (["flows", "publish"], flow),
        ],
    )
    flush(made.path, read_config(store).config, {})
    made.commit_all("config")
    for name, value in {**harness.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def _performed() -> tuple[str, str]:
    code, out, err = cli("perform", "publish")
    assert code == 4, err
    performance = out.split("performance ", 1)[1].split(":", 1)[0]
    return performance, out + err


def test_perform_stops_at_a_person_step_saying_where_to_work(repo: Repo) -> None:
    performance, said = _performed()
    branch = f"troupe/{performance}/review-1"
    assert "waits for a person who holds editor" in said
    assert f"on the branch {branch}, or in your checkout" in said
    assert f"git switch -c review {branch}" in said
    assert f"troupe done {performance[:8]} --exit approve|reject" in said
    assert "exit 4 means the performance waits for a person to do a step" in said


def test_status_marks_the_step_for_its_holder_and_done_finishes_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    performance, _ = _performed()
    short = performance[:8]
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    code, out, err = cli("status")
    assert code == 0, err
    assert f"→ {short}  publish  step review waits for you to do it, as editor" in out
    code, out, err = cli(
        "done", short, "--exit", "approve", "--message", "Reads well", "--rehearse"
    )
    assert code == 3, err
    # What it would record (design D6): who, as which role, the changes and where the exit goes.
    assert (
        f"troupe: rehearsal: troupe done {short} would record step review as done by sam, as "
        "editor (holds it)." in out
    )
    assert "  changes: none: the step changed nothing" in out
    assert "  exit: approve → land: the landing would apply cleanly to your files" in out
    code, out, err = cli("done", short, "--exit", "approve", "--message", "Reads well")
    assert code == 0, err
    # Its exit lands the work, and done says where the work is now, not where it was.
    assert "changes landed, unstaged: post.md" in err
    assert "not yet in your files" not in err
    code, out, err = cli("logs", performance)
    assert code == 0, err
    assert f"step review (editor): for a person who holds editor, on troupe/{performance}" in out
    assert 'exit: approve ("Reads well") to land' in out
    assert "done by sam, as editor (holds it): no commit" in out
    assert "a person's work isn't checked against declared effects" in out
    code, out, err = cli("done", short, "--exit", "approve", "--message", "again")
    assert code == 1
    assert "was already done by sam" in err


def test_discarding_the_step_says_it_deleted_its_branch_and_only_what_stays(repo: Repo) -> None:
    performance, _ = _performed()
    branch = f"troupe/{performance}/review-1"
    code, out, err = cli("discard", performance[:8])
    assert code == 0, err
    assert out.splitlines()[-1] == f"deleted branch {branch}"
    assert "and the person's step branch above, which troupe made, but no other git state" in err
    assert "any other branches, tags, stashes" in err
    assert repo.git("branch", "--list", "troupe/*").strip() == ""


def test_done_help_names_every_flag(repo: Repo) -> None:
    code, out, _ = cli("done", "--help")
    assert code == 0
    for flag in ("--commit", "--exit", "--message", "--override", "--rehearse"):
        assert flag in out


def test_a_rehearsed_done_says_a_discard_an_override_and_a_landing_that_would_conflict(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    performance, _ = _performed()
    short = performance[:8]
    # ada, who isn't among the people, doesn't hold editor: with --override, it's recorded so.
    code, out, err = cli(
        "done", short, "--exit", "reject", "--message", "No", "--override", "--rehearse"
    )
    assert code == 3, err
    assert "as done by ada@example.com, as editor (doesn't hold it: an override)." in out
    assert "  exit: reject → discard: the work would be thrown away" in out
    # Your own post.md, saved while the step waits: writer's would conflict with it.
    (repo.path / "post.md").write_text("# mine\n", "utf-8")
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    code, out, err = cli("done", short, "--exit", "approve", "--message", "Ok", "--rehearse")
    assert code == 3, err
    assert "  exit: approve → land: the landing would conflict in post.md" in out


def test_rehearsing_the_flow_shows_the_person_step_who_does_it_and_its_deadline(
    repo: Repo,
) -> None:
    code, out, err = cli(
        "config", "set", "flows.publish.steps.review.timeout=1d", "--reason", "a deadline"
    )
    assert code == 0, err
    code, out, err = cli("perform", "publish", "--rehearse")
    assert code == 3, out + err  # a rehearsal exits 3: performing would change something
    assert "step review: would wait for a person to do it" in out
    assert "  performer: editor (done by a person who holds it: sam)" in out
    assert "  timeout: 1d (step), then exits timeout" in out
    assert "  exits: approve → land, reject → discard, failed → ends failed" in out


def test_status_of_the_performance_shows_what_the_step_is_told(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, _, err = cli(
        "config",
        "set",
        "flows.publish.steps.review.direction=Check the post reads well",
        "--reason",
        "a direction",
    )
    assert code == 0, err
    performance, _ = _performed()
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    code, out, err = cli("status", performance[:8])
    assert code == 0, err
    assert "step review waits for you to do it, as editor (held by you)" in out
    assert f"git switch -c review troupe/{performance}/review-1" in out
    assert "/.troupe/performance/):" in out
    assert "Check the post reads well" in out
    # write ran before it: its brief is among what the step is told.
    told = out.split("what the step is told", 1)[1]
    assert "Step write (writer): succeeded." in told
    # A person picks the exit with troupe done: they aren't told to call an agent's Finish tool.
    assert "Finish" not in told


def test_done_without_a_message_or_with_a_blank_one_is_a_usage_error(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    performance, _ = _performed()
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    code, _, err = cli("done", performance[:8], "--exit", "approve")
    assert code == 2, err
    assert "--message" in err
    code, _, err = cli("done", performance[:8], "--exit", "approve", "--message", " ")
    assert code == 2, err
    assert "can't use ` ` for --message" in err
    # Nothing was recorded: the step still waits for sam.
    code, out, _ = cli("status")
    assert "step review waits for you to do it" in out
