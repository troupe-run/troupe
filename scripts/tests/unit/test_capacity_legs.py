"""`check` names a leg that never got a runner, so the delivered rerun-capacity.yml re-runs the run
(spec: ci-legs; capacity-legs design D3).

A capacity drop can't be caused on demand, so these run the command `ci.yml`'s capacity step
writes, with its `env` resolved as GitHub would, through the delivered scripts/runner_capacity.py,
against GitHub's recorded payloads for troupe's own drop (fixtures/runner-capacity/README.md). The
line it prints becomes `check`'s annotation, and the delivered re-run then judges the run as
rerun-capacity.yml does."""

import json
import re
import shlex
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO

import runner_capacity

FIXTURES = Path(__file__).parent.parent / "fixtures" / "runner-capacity"
REPOSITORY = "troupe-run/troupe"
RUN_ID = 46865431013  # troupe#608's queue run
QUEUE_BRANCH = "gh-readonly-queue/main/pr-608-5182972f32d87b777b76e53887aec0163c790bab"
LOST_LEG = 143405431483  # check (macos-latest, Python 3.14): not acquired by a runner
CHECK = 143426897481  # check: "Process completed with exit code 1."
LOST_NAME = "check (macos-latest, Python 3.14)"


def load(name: str) -> Any:  # noqa: ANN401 (JSON)
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeGh:
    """Serves the recorded run, jobs and annotations, as `gh api` prints them, and records every
    write."""

    def __init__(self, event: str, head_branch: str) -> None:
        self.run = {**load(f"troupe-{RUN_ID}-run.json"), "event": event, "head_branch": head_branch}
        self.jobs = load(f"troupe-{RUN_ID}-jobs.json")
        self.annotations = {
            job: load(f"troupe-annotations-{job}.json") for job in (LOST_LEG, CHECK)
        }
        self.writes: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        if args[0] != "api" or "-X" in args:
            self.writes.append(args)
            return ""
        rest = args[-1].removeprefix(f"repos/{REPOSITORY}/")
        if rest == f"actions/runs/{RUN_ID}":
            return json.dumps(self.run)
        if re.fullmatch(rf"actions/runs/{RUN_ID}/attempts/1/jobs\?per_page=100", rest):
            return json.dumps(self.jobs)
        if match := re.fullmatch(r"check-runs/(\d+)/annotations", rest):
            return json.dumps(self.annotations.get(int(match.group(1)), []))
        if rest.startswith(f"actions/workflows/{self.run['workflow_id']}/runs?"):
            return json.dumps({"workflow_runs": [{"run_number": self.run["run_number"]}]})
        raise AssertionError(f"an API path the recordings don't hold: {args}")


def capacity_step() -> dict[str, Any]:
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    steps: list[dict[str, Any]] = workflow["jobs"]["check"]["steps"]
    return next(step for step in steps if step.get("id") == "capacity")


def resolve(expression: str, github: dict[str, str]) -> str:
    """A `${{ github.a || github.b }}` value as GitHub resolves it: the first that isn't empty."""
    match = re.fullmatch(r"\$\{\{ (.+) \}\}", expression)
    assert match, f"the capacity step's env holds {expression!r}, which this can't resolve"
    names = [part.strip().removeprefix("github.") for part in match.group(1).split("||")]
    return next((github[name] for name in names if github[name]), "")


def legs_line(fake: FakeGh, github: dict[str, str], capsys: pytest.CaptureFixture[str]) -> str:
    """Run the capacity step's command, as the runner would, and return what it printed."""
    step = capacity_step()
    env = {
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_RUN_ID": str(RUN_ID),
        "GITHUB_RUN_ATTEMPT": "1",
        **{name: resolve(value, github) for name, value in step["env"].items()},
    }
    words = shlex.split(" ".join(str(step["run"]).split()))
    script = words.index("scripts/runner_capacity.py")
    argv = [env[word[1:]] if word.startswith("$") else word for word in words[script + 1 :]]
    assert runner_capacity.main(argv, fake) == 0
    return capsys.readouterr().out


def expected_line(event: str, head_branch: str) -> str:
    """The line `legs` prints for the lost leg, built by the delivered script from troupe's values,
    so a rewording there needs no change here (delivered-wording design D2)."""
    leg = runner_capacity.Leg(REPOSITORY, RUN_ID, 1, event, head_branch)
    return runner_capacity.leg_line(LOST_NAME, runner_capacity.next_step(leg, datetime.now(UTC)))


def annotate_check(fake: FakeGh, printed: str) -> None:
    """GitHub turns each `::error::` line into an annotation on the job that printed it."""
    for line in printed.splitlines():
        if line.startswith("::error::"):
            message = line.removeprefix("::error::")
            message = message.replace("%0A", "\n").replace("%0D", "\r").replace("%25", "%")
            fake.annotations[CHECK].append({"annotation_level": "failure", "message": message})


PULL_REQUEST = {
    "token": "a token",
    "event_name": "pull_request",
    "head_ref": "capacity-legs",
    "ref_name": "612/merge",
}
MERGE_GROUP = {
    "token": "a token",
    "event_name": "merge_group",
    "head_ref": "",
    "ref_name": QUEUE_BRANCH,
}


def test_a_pull_requests_lost_leg_is_named_and_its_run_re_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeGh("pull_request", "capacity-legs")
    printed = legs_line(fake, PULL_REQUEST, capsys)
    assert printed == expected_line("pull_request", "capacity-legs") + "\n"
    assert LOST_NAME in printed
    assert runner_capacity.CAPACITY in printed
    assert "gh pr merge" not in printed  # a pull request's run is re-run, not re-queued
    annotate_check(fake, printed)
    assert runner_capacity.rerun(fake, REPOSITORY, RUN_ID, 1) == 0
    assert fake.writes == [
        ["api", "-X", "POST", f"repos/{REPOSITORY}/actions/runs/{RUN_ID}/rerun-failed-jobs"]
    ]


def test_a_merge_groups_lost_leg_gives_the_re_queue_command_and_its_pr_is_told(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeGh("merge_group", QUEUE_BRANCH)
    printed = legs_line(fake, MERGE_GROUP, capsys)
    assert printed == expected_line("merge_group", QUEUE_BRANCH) + "\n"
    assert LOST_NAME in printed
    assert "#608" in printed
    assert f"gh pr merge 608 -R {REPOSITORY} --auto --rebase" in printed  # a command: as written
    annotate_check(fake, printed)
    assert runner_capacity.rerun(fake, REPOSITORY, RUN_ID, 1) == 0
    [comment] = fake.writes
    assert comment[:4] == ["pr", "comment", "608", "-R"]


def test_without_the_name_check_failed_for_nothing_it_said_and_the_run_isnt_re_run() -> None:
    # What troupe's `check` said before this change: only its exit code.
    fake = FakeGh("pull_request", "capacity-legs")
    assert runner_capacity.rerun(fake, REPOSITORY, RUN_ID, 1) == 0
    assert fake.writes == []


def test_a_leg_that_ran_and_failed_isnt_named(capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeGh("pull_request", "capacity-legs")
    leg = next(job for job in fake.jobs["jobs"] if job["id"] == LOST_LEG)
    leg.update({"conclusion": "failure", "runner_id": 1000043999, "steps": [{"name": "Check"}]})
    fake.annotations[LOST_LEG] = [
        {"annotation_level": "failure", "message": "Process completed with exit code 1."}
    ]
    assert legs_line(fake, PULL_REQUEST, capsys) == ""
