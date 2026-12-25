# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Tell a job that never got a runner from one that ran and failed, and act on it (spec:
runner-capacity; rerun-never-started-jobs design D1-D6, pace-capacity-retries design D4, D5).

GitHub cancels a job it couldn't get a hosted runner for, after 15 minutes or more, and the job's
check turns red as if its tests had failed. This holds the one definition of such a job, for every
workflow and OS, and what follows from it:

    uv run --no-config --no-project --python 3.15 scripts/runner_capacity.py rerun \\
        --repository R --run-id N --attempt K
        From .github/workflows/rerun-capacity.yml, when any run completes. Re-runs the run's
        failed jobs when every failure in it never started (or is a check that said so), up to
        attempt 3, while it's the newest run of its workflow on its branch. After that, the hourly
        sweep (runner_capacity_sweep.py) re-runs it until 24 hours after attempt 1. A merge-queue
        run isn't re-run: its pull request gets a comment saying auto-merge re-queues it. Says
        what it decided, and why, in the job's summary.

    uv run --no-config --no-project --python 3.15 scripts/runner_capacity.py legs \\
        --repository R --run-id N --attempt K --event E --head-branch B
        From a check that judges other jobs (an aggregate), before it decides. Names each job in
        its run that never started as runner capacity, not a test failure, with what happens
        next. Always exits 0: the aggregate's own decision is unchanged, so nothing here can turn
        a red check green.

An aggregate's own script imports `result_problem` to say why the result it judges fails, so every
aggregate knows the same results, `abandoned` among them, in the same words.

Standard library and gh only, reading GitHub with the job's GITHUB_TOKEN.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

# GitHub's annotation on a job it couldn't get a runner for reads "The job was not acquired by
# Runner of type hosted even after multiple attempts". Matched on its stable middle (design D1):
# if GitHub rewords it, nothing counts as never-started, and jobs are reported as cancelled, as
# they were before this existed.
NOT_ACQUIRED = "was not acquired by Runner"

# What an aggregate's `legs` step writes for each never-started job. A failed job whose
# annotations carry it is a check that failed because of those jobs, not for a reason of its own
# (design D4).
NO_RUNNER = "no runner (GitHub capacity)"
CAPACITY = f"{NO_RUNNER}, not a test failure"

# What GitHub gives a job as the result of a job it needs (`needs.<job>.result`). Its docs list the
# first four. It also gives `abandoned` to the jobs after a matrix when it couldn't get a runner for
# one of the matrix's legs, while that leg's own job is `cancelled`, as in any no-runner run (troupe
# runs 49677478414, 50931727440, 50935861235; #581). Every check that judges such a result uses
# these and `result_problem`, and any other value is refused (know-abandoned-legs design D1).
RESULTS = ("success", "failure", "cancelled", "skipped", "abandoned")
ABANDONED = "GitHub's result when one of them never got a runner"

# Attempts re-run at once when a run completes: at most two immediate re-runs (owner, 2026-12-02).
IMMEDIATE_ATTEMPTS = 3
# Then rerun-capacity's hourly sweep (runner_capacity_sweep.py) re-runs it, until this long after
# attempt 1 was created, and after that it's re-run by hand (owner, 2026-12-24; #655;
# pace-capacity-retries design D4). At most 3 + 24 attempts, under GitHub's limit of 50.
HOURLY_FOR = timedelta(hours=24)
# How long after an attempt finished the sweep leaves it: the completion judge's turn, or the last
# hourly re-run's. A schedule starts late, so a full hour would often skip one.
REST = timedelta(minutes=30)

PASSED = frozenset({"success", "skipped", "neutral"})
UNFINISHED = frozenset({"", "in_progress", "queued", "waiting", "pending", "requested"})
QUEUE_BRANCH = re.compile(r"^gh-readonly-queue/.+/pr-(\d+)-[0-9a-f]+$")

Gh = Callable[[list[str]], str]


class ReadError(Exception):
    """A read of GitHub that failed, or answered in a shape this doesn't expect."""


def gh(args: list[str]) -> str:
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ReadError(result.stderr.strip() or f"gh exited {result.returncode}")
    return result.stdout


def gh_json(gh_: Gh, path: str) -> Any:  # noqa: ANN401 (JSON)
    text = gh_(["api", path])
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ReadError(f"gh api {path} printed something that isn't JSON: {error}") from error


@dataclass(frozen=True)
class Job:
    id: int
    name: str
    conclusion: str
    runner_id: int
    steps: int

    @classmethod
    def from_api(cls, raw: Mapping[str, Any]) -> Job:
        return cls(
            id=int(raw["id"]),
            name=str(raw["name"]),
            conclusion=str(raw.get("conclusion") or ""),
            runner_id=int(raw.get("runner_id") or 0),
            steps=len(raw.get("steps") or []),
        )

    @property
    def runnerless(self) -> bool:
        """Cancelled before any runner took it. That's what a never-started job looks like, but
        also a job cancelled by a newer run, or a run cancelled before its matrix expanded: only
        the job's annotations tell them apart."""
        return self.conclusion == "cancelled" and self.runner_id == 0 and self.steps == 0

    @property
    def finished_unpassed(self) -> bool:
        return self.conclusion not in PASSED and self.conclusion not in UNFINISHED


@dataclass
class Classification:
    """One attempt's finished jobs that didn't pass, by why each didn't."""

    never_started: list[Job] = field(default_factory=list)
    # Checks that failed and said, through `legs`, that it was for never-started jobs.
    followers: list[Job] = field(default_factory=list)
    # Everything else: a failure, a timeout, a cancellation for another reason.
    other: list[Job] = field(default_factory=list)
    # Jobs whose annotations couldn't be read, which are in `other` too.
    unreadable: list[Job] = field(default_factory=list)

    @property
    def capacity_only(self) -> bool:
        """At least one job lost its runner, and every other unpassed job failed because of it."""
        return bool(self.never_started) and not self.other


def classify(jobs: Sequence[Job], annotations: Mapping[int, list[str] | None]) -> Classification:
    """Sort the finished jobs that didn't pass (design D1, D4). `annotations` holds each looked-up
    job's annotation messages, or None when they couldn't be read; a job missing from it has
    none."""
    found = Classification()
    for job in jobs:
        if not job.finished_unpassed:
            continue
        messages = annotations.get(job.id, [])
        if messages is None:
            found.unreadable.append(job)
            found.other.append(job)
        elif job.runnerless and any(NOT_ACQUIRED in message for message in messages):
            found.never_started.append(job)
        elif not job.runnerless and any(CAPACITY in message for message in messages):
            found.followers.append(job)
        else:
            found.other.append(job)
    return found


def read_jobs(gh_: Gh, repository: str, run_id: int, attempt: int) -> list[Job]:
    path = f"repos/{repository}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100"
    found = gh_json(gh_, path)
    if not isinstance(found, dict) or not isinstance(found.get("jobs"), list):
        raise ReadError(f"run {run_id}'s jobs came back in a shape this doesn't read")
    # One page holds them all for every workflow today. A run with more would be judged on part of
    # its jobs, and a failure past the page could be re-run as capacity, so it's a read error.
    total = found.get("total_count", len(found["jobs"]))
    if not isinstance(total, int) or total > len(found["jobs"]):
        raise ReadError(f"run {run_id} has {total} jobs, more than one page of 100 this reads")
    return [Job.from_api(raw) for raw in found["jobs"]]


def read_annotations(gh_: Gh, repository: str, jobs: Sequence[Job]) -> dict[int, list[str] | None]:
    """Each finished, unpassed job's annotation messages: None for a job whose read failed."""
    found: dict[int, list[str] | None] = {}
    for job in jobs:
        if not job.finished_unpassed:
            continue
        try:
            raw = gh_json(gh_, f"repos/{repository}/check-runs/{job.id}/annotations")
        except ReadError:
            raw = None
        if isinstance(raw, list):
            found[job.id] = [str(item.get("message", "")) for item in raw if isinstance(item, dict)]
        else:
            found[job.id] = None
    return found


def queued_pull_request(head_branch: str) -> int | None:
    """The pull request a merge-queue run tested, from `gh-readonly-queue/<base>/pr-<n>-<sha>`."""
    match = QUEUE_BRANCH.match(head_branch)
    return int(match.group(1)) if match else None


def requeue_command(repository: str, number: int) -> str:
    return f"gh pr merge {number} -R {repository} --auto --rebase"


def rerun_command(repository: str, run_id: int) -> str:
    return f"gh run rerun {run_id} -R {repository} --failed"


@dataclass(frozen=True)
class Run:
    id: int
    name: str
    event: str
    status: str
    attempt: int
    number: int
    workflow_id: int
    head_branch: str
    html_url: str
    # Attempt 1's creation, kept across re-runs, and the latest attempt's last update. None when
    # GitHub gave none, which reads as past the hourly re-runs (the safe side).
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @classmethod
    def from_api(cls, raw: Any) -> Run:  # noqa: ANN401 (JSON)
        if not isinstance(raw, dict) or "id" not in raw:
            raise ReadError("the run came back in a shape this doesn't read")
        return cls(
            id=int(raw["id"]),
            name=str(raw.get("name") or ""),
            event=str(raw.get("event") or ""),
            status=str(raw.get("status") or ""),
            attempt=int(raw.get("run_attempt") or 1),
            number=int(raw.get("run_number") or 0),
            workflow_id=int(raw.get("workflow_id") or 0),
            head_branch=str(raw.get("head_branch") or ""),
            html_url=str(raw.get("html_url") or ""),
            created_at=timestamp(raw.get("created_at")),
            updated_at=timestamp(raw.get("updated_at")),
        )

    def hourly_until(self) -> datetime | None:
        """When the hourly re-runs end, or None if GitHub gave no creation time."""
        return self.created_at + HOURLY_FOR if self.created_at is not None else None


def timestamp(raw: object) -> datetime | None:
    """GitHub's UTC timestamp ("2026-12-23T12:15:46Z"), or None when it's missing or malformed."""
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def when(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def later(
    repository: str, run_id: int, until: datetime | None, now: datetime, tick: str = "`"
) -> str:
    """What follows the immediate re-runs: the hourly ones and when they end, or the hand re-run.
    `tick` quotes the command: a backtick for a summary, nothing for an annotation."""
    command = f"{tick}{rerun_command(repository, run_id)}{tick}"
    if until is not None and now < until:
        return (
            f"re-run hourly while it's the newest run, until {when(until)}, then by hand with "
            f"{command}"
        )
    return f"the hourly re-runs have ended: re-run by hand with {command}"


@dataclass(frozen=True)
class Decision:
    """What to do with a completed run: "rerun", "comment" (on the pull request a merge queue
    dropped) or "none", and why, in a sentence for the job's summary."""

    action: str
    why: str
    pull_request: int | None = None


def names(jobs: Sequence[Job]) -> str:
    return ", ".join(f"`{job.name}`" for job in jobs)


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def decide(
    run: Run, found: Classification, newest_number: int, repository: str, now: datetime
) -> Decision:
    """Whether a completed run is re-run, its pull request told, or neither (design D4, D5)."""
    if not found.never_started:
        return Decision("none", "no job in this run lost its runner to GitHub's capacity")
    if found.other:
        reason = f"{names(found.other)} didn't pass for another reason"
        if found.unreadable:
            reason += f" (the annotations of {names(found.unreadable)} couldn't be read)"
        return Decision("none", f"{reason}, so it isn't re-run")
    lost = plural(len(found.never_started), "job")
    if run.event == "merge_group":
        return queue_decision(run, lost, repository)
    # A superseded run is said so first: neither the judge nor the sweep re-runs it.
    if newest_number > run.number:
        return Decision(
            "none", f"{lost} never got a runner, but a newer run of `{run.name}` exists for it"
        )
    if run.attempt >= IMMEDIATE_ATTEMPTS:
        return Decision(
            "none",
            f"{lost} never got a runner on attempt {run.attempt}, and the immediate re-runs stop "
            f"at attempt {IMMEDIATE_ATTEMPTS}: "
            f"{later(repository, run.id, run.hourly_until(), now)}",
        )
    return Decision(
        "rerun",
        f"{NO_RUNNER}: re-ran {lost}, attempt {run.attempt + 1} of {IMMEDIATE_ATTEMPTS} "
        f"({names(found.never_started)})",
    )


def queue_decision(run: Run, lost: str, repository: str) -> Decision:
    """A merge-queue run is never re-run: the queue dropped its entry when the run failed, and a
    re-run doesn't add it back (design D5). Auto-merge re-queues its pull request (spec:
    auto-merge), which is told so, and how to re-queue it by hand if auto-merge says it didn't."""
    number = queued_pull_request(run.head_branch)
    if number is None:
        return Decision(
            "none",
            f"{lost} never got a runner in this merge-queue run, but its branch "
            f"`{run.head_branch}` names no pull request, so none is told",
        )
    return Decision(
        "comment",
        f"{lost} never got a runner, so the merge queue dropped #{number}. A merge-queue run "
        "isn't re-run: auto-merge re-queues it, or by hand: "
        f"`{requeue_command(repository, number)}`",
        number,
    )


def comment_text(repository: str, number: int, run: Run, found: Classification) -> str:
    return (
        "Dropped from the merge queue for runner capacity, not a test failure: "
        f"{names(found.never_started)} never got a GitHub-hosted runner in "
        f"[this merge-queue run]({run.html_url}). "
        "Auto-merge re-queues it automatically, the same head up to its limit, and says so here. "
        f"If it says it didn't, re-queue with `{requeue_command(repository, number)}`.\n\n"
        "(Posted by `rerun-capacity`; spec: runner-capacity.)"
    )


def newest_run_number(gh_: Gh, repository: str, run: Run) -> int:
    """The highest run number of this run's workflow for its branch and event."""
    query = f"branch={quote(run.head_branch, safe='')}&event={quote(run.event, safe='')}"
    path = f"repos/{repository}/actions/workflows/{run.workflow_id}/runs?{query}&per_page=20"
    found = gh_json(gh_, path)
    runs = found.get("workflow_runs") if isinstance(found, dict) else None
    if not isinstance(runs, list):
        raise ReadError(f"workflow {run.workflow_id}'s runs came back in a shape this doesn't read")
    numbers = (int(item.get("run_number") or 0) for item in runs if isinstance(item, dict))
    return max(numbers, default=0)


def summarise(line: str) -> None:
    """A line for the run's log and, in Actions, its job summary."""
    print(line, flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write(line + "\n")


def judge(gh_: Gh, repository: str, run_id: int, attempt: int) -> tuple[Run, Classification, int]:
    """The run, its attempt's unpassed jobs by kind, and its workflow's newest run number on its
    branch (0 when no job lost its runner, since nothing reads it then)."""
    run = Run.from_api(gh_json(gh_, f"repos/{repository}/actions/runs/{run_id}"))
    jobs = read_jobs(gh_, repository, run_id, attempt)
    found = classify(jobs, read_annotations(gh_, repository, jobs))
    newest = newest_run_number(gh_, repository, run) if found.capacity_only else 0
    return run, found, newest


def rerun(gh_: Gh, repository: str, run_id: int, attempt: int, now: datetime | None = None) -> int:
    """Judge a completed run and act (design D3-D5). Exits 0 unless the action it chose failed."""
    try:
        run, found, newest = judge(gh_, repository, run_id, attempt)
    except ReadError as error:
        summarise(f"Couldn't read run {run_id}, so it isn't re-run: {error}")
        return 0
    if run.status != "completed" or run.attempt != attempt:
        summarise(f"Run {run_id} has moved on from attempt {attempt}: someone re-ran it already.")
        return 0
    decision = decide(run, found, newest, repository, now or datetime.now(UTC))
    summarise(f"**{run.name}** run {run.id}, attempt {run.attempt} ({run.event}): {decision.why}.")
    try:
        if decision.action == "rerun":
            path = f"repos/{repository}/actions/runs/{run.id}/rerun-failed-jobs"
            gh_(["api", "-X", "POST", path])
        elif decision.action == "comment" and decision.pull_request is not None:
            body = comment_text(repository, decision.pull_request, run, found)
            gh_(["pr", "comment", str(decision.pull_request), "-R", repository, "--body", body])
    except ReadError as error:
        summarise(f"That failed: {error}")
        return 1
    return 0


def escape(text: str) -> str:
    """As the runner's toolkit escapes a workflow command's message, so no input starts a line."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


@dataclass(frozen=True)
class Leg:
    """Where the calling check's run stands, for the next step it names (design D5)."""

    repository: str
    run_id: int
    attempt: int
    event: str
    head_branch: str
    until: datetime | None = None


def next_step(leg: Leg, now: datetime) -> str:
    """What happens to a never-started job, for an aggregate's message (rerun-never-started-jobs
    design D6; pace-capacity-retries design D5)."""
    if leg.event == "merge_group":
        number = queued_pull_request(leg.head_branch)
        if number is None:
            return "the merge queue drops this entry, and auto-merge re-queues its pull request"
        # Unchanged wording: troupe's tests pin it, and auto-merge's own comment gives the pace
        # (pace-capacity-retries design D5).
        return (
            f"the merge queue drops this entry, and auto-merge re-queues #{number}; if it says it "
            f"didn't, re-queue with {requeue_command(leg.repository, number)}"
        )
    if leg.attempt >= IMMEDIATE_ATTEMPTS:
        return later(leg.repository, leg.run_id, leg.until, now, tick="")
    return (
        f"re-run automatically as attempt {leg.attempt + 1} of {IMMEDIATE_ATTEMPTS} if nothing "
        "else failed"
    )


def leg_line(name: str, then: str) -> str:
    """The error annotation `legs` prints for a job that never started: its name, the capacity
    marker the re-run looks for, and `then`, the next step. A target's test builds its expected
    line with this, so a rewording here needs no change there (delivered-wording design D2)."""
    return f"::error::{escape(f'{name}: {CAPACITY}; {then}')}"


def result_problem(whose: str, result: str) -> str:
    """Why a result that isn't a pass fails the check judging it, as a clause starting with `whose`,
    the jobs' possessive ("the legs'"). A check decides `success` and `skipped` itself, so either
    is refused here like any value GitHub isn't known to report (know-abandoned-legs design D1)."""
    capacity = (
        f'the jobs named above as "{NO_RUNNER}" never got a runner and aren\'t test failures, and '
        "that line says what happens next (spec: runner-capacity); any other's own check names "
        "what went wrong"
    )
    if result == "cancelled":
        return f"{whose} result is cancelled: {capacity}"
    if result == "abandoned":
        return f"{whose} result is abandoned, {ABANDONED}: {capacity}"
    if result == "failure":
        return f"{whose} result is failure: each one's own check names what went wrong"
    if not result:
        return f"{whose} result is empty: the check was given none"
    return f"{whose} result `{result}` isn't one GitHub is known to report ({', '.join(RESULTS)})"


def created_until(gh_: Gh, repository: str, run_id: int) -> datetime | None:
    """When the run's hourly re-runs end, read from the run, or None with a warning when it can't
    be: the next step then names the hand re-run, never one that won't happen (design D5)."""
    try:
        until = Run.from_api(
            gh_json(gh_, f"repos/{repository}/actions/runs/{run_id}")
        ).hourly_until()
    except ReadError as error:
        until, why = None, str(error)
    else:
        why = "GitHub gave it no creation time"
    if until is None:
        print(f"::warning::runner capacity: couldn't read when run {run_id} began: {escape(why)}")
    return until


def legs(
    gh_: Gh,
    repository: str,
    run_id: int,
    attempt: int,
    event: str,
    head_branch: str,
    now: datetime | None = None,
) -> int:
    """Name each job in this run that never started, as an error annotation on the calling
    check (design D6). Always 0."""
    try:
        jobs = [job for job in read_jobs(gh_, repository, run_id, attempt) if job.runnerless]
        found = classify(jobs, read_annotations(gh_, repository, jobs))
    except ReadError as error:
        print(f"::warning::runner capacity: couldn't read this run's jobs: {escape(str(error))}")
        return 0
    leg = Leg(repository, run_id, attempt, event, head_branch)
    if found.never_started and event != "merge_group" and attempt >= IMMEDIATE_ATTEMPTS:
        leg = Leg(
            repository, run_id, attempt, event, head_branch, created_until(gh_, repository, run_id)
        )
    then = next_step(leg, now or datetime.now(UTC))
    for job in found.never_started:
        print(leg_line(job.name, then))
    if found.unreadable:
        unread = escape(names(found.unreadable))
        print(f"::warning::runner capacity: couldn't read the annotations of {unread}")
    return 0


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="runner_capacity.py")
    sub = top.add_subparsers(dest="command", required=True)
    for name in ("rerun", "legs"):
        command = sub.add_parser(name)
        command.add_argument("--repository", required=True)
        command.add_argument("--run-id", type=int, required=True)
        command.add_argument("--attempt", type=int, required=True)
        if name == "legs":
            command.add_argument("--event", required=True)
            command.add_argument("--head-branch", default="")
    return top


def main(argv: Sequence[str] | None = None, gh_: Gh = gh) -> int:
    args = parser().parse_args(argv)
    if args.command == "rerun":
        return rerun(gh_, args.repository, args.run_id, args.attempt)
    return legs(gh_, args.repository, args.run_id, args.attempt, args.event, args.head_branch)


if __name__ == "__main__":
    sys.exit(main())
