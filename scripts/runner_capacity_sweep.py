# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Re-run, once an hour, each run whose only failures are jobs GitHub couldn't get a runner for,
until 24 hours after its first attempt (spec: runner-capacity; pace-capacity-retries design
D2-D4, D7).

    uv run --no-config --no-project --python 3.15 scripts/runner_capacity_sweep.py sweep \\
        --repository R

From .github/workflows/rerun-capacity.yml: after each completion its judge takes, in the judge's
job, and on an hourly schedule, the net for a quiet repository, since GitHub thins this org's
hourly crons to a few runs a day (#664; event-driven-backstops design D2). The completion judge
(runner_capacity.py rerun) re-runs such a run at once, up to attempt 3, but a capacity outage
outlasts that (#655). This lists the runs created in the last HOURLY_FOR (and a little more, to say
when one's hourly re-runs have ended) that failed or were cancelled, and re-runs a run's failed jobs
when:

- it isn't a merge-queue run (auto-merge re-queues those), this workflow's own, or auto-merge's;
- its latest attempt finished at least REST ago: the judge, or the last hourly re-run, had its turn;
- it's the newest run of its workflow on its branch and event, and a pull request's run is still
  its open pull request's head;
- its latest attempt's only failures never got a runner, by runner_capacity.py's one rule;
- its first attempt was created less than HOURLY_FOR ago. Past that, it says to re-run by hand.

Any attempt counts, so this is also the backstop for a run the judge couldn't read, and it re-runs
Dependabot's runs, which the judge is given a read-only token for (owner, 2026-12-24). It reads
only GitHub's API and runs no pull request's code. Each run it judges gets one line in the job's
summary. Exits 1 when the listing or a re-run failed, after judging the rest. A re-run GitHub
refuses because the run is already running isn't a failure: another sweep, started by a completion
seconds earlier, re-ran it first (design D3).

Standard library and gh only, reading GitHub with the job's GITHUB_TOKEN.
"""

import argparse
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import runner_capacity
from runner_capacity import HOURLY_FOR, REST, Gh, ReadError, Run, gh_json, summarise

# Failed runs and cancelled ones: a run whose aggregate failed concludes `failure`, one whose only
# unpassed jobs were cancelled concludes `cancelled`.
CONCLUSIONS = ("failure", "cancelled")
PER_PAGE = 100
PAGES = 3
# Listed a little past the bound, so a run whose hourly re-runs have just ended says so, twice.
LISTED_FOR = HOURLY_FOR + timedelta(hours=2)
OWN_WORKFLOW = ".github/workflows/rerun-capacity.yml"
# GitHub's refusal of a re-run while the run's new attempt is queued or running, as gh reports it
# (fixtures/runner-capacity/rerun-already-running.stderr; event-driven-backstops design D3).
ALREADY_RUNNING = "This workflow is already running (HTTP 403)"
AUTO_MERGE = ".github/workflows/auto-merge.yml"
PULL_EVENTS = frozenset({"pull_request", "pull_request_target"})


def span(length: timedelta) -> str:
    """A length of time in words: "30 minutes", "26 hours"."""
    minutes = int(length.total_seconds() // 60)
    return (
        f"{minutes // 60} hours" if minutes % 60 == 0 and minutes >= 120 else f"{minutes} minutes"
    )


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_runs(gh_: Gh, repository: str, now: datetime) -> list[dict[str, Any]]:
    """The runs created in the last LISTED_FOR that failed or were cancelled, newest first per
    conclusion. Past PAGES pages, the oldest aren't listed, and a line says so."""
    since = quote(f">={stamp(now - LISTED_FOR)}", safe="")
    found: list[dict[str, Any]] = []
    for conclusion in CONCLUSIONS:
        for page in range(1, PAGES + 1):
            path = (
                f"repos/{repository}/actions/runs?status={conclusion}&created={since}"
                f"&per_page={PER_PAGE}&page={page}"
            )
            answer = gh_json(gh_, path)
            runs = answer.get("workflow_runs") if isinstance(answer, dict) else None
            if not isinstance(runs, list):
                raise ReadError(f"the {conclusion} runs came back in a shape this doesn't read")
            found.extend(run for run in runs if isinstance(run, dict))
            total = answer.get("total_count")
            if len(runs) < PER_PAGE:
                break
            if page == PAGES and isinstance(total, int) and total > PAGES * PER_PAGE:
                line = (
                    f"{total} {conclusion} runs in the last {span(LISTED_FOR)}, more than the "
                    f"{PAGES * PER_PAGE} this reads: the oldest aren't judged"
                )
                print(f"::warning::{runner_capacity.escape(line)}")
                summarise(line)
    return found


def passed_over(raw: Mapping[str, Any]) -> bool:
    """A run that can't hold a never-started job this sweep re-runs: a merge-queue run (auto-merge
    re-queues it), this workflow's own run, auto-merge's, or one not finished."""
    return (
        raw.get("event") == "merge_group"
        or raw.get("path") in (OWN_WORKFLOW, AUTO_MERGE)
        or raw.get("conclusion") == "startup_failure"
        or raw.get("status") != "completed"
    )


def head_of(raw: Mapping[str, Any]) -> tuple[str, str]:
    """The run's head commit and the owner of the repository its branch is in (a fork's owner for
    a fork's pull request)."""
    head = raw.get("head_repository")
    owner = head.get("owner") if isinstance(head, dict) else None
    login = owner.get("login") if isinstance(owner, dict) else None
    return str(raw.get("head_sha") or ""), str(login or "")


def open_at_head(gh_: Gh, repository: str, run: Run, raw: Mapping[str, Any]) -> bool:
    """Whether an open pull request has this pull request run's branch, at the run's head."""
    sha, owner = head_of(raw)
    if not sha or not owner:
        raise ReadError("its head or the owner of its branch's repository is missing")
    head = quote(f"{owner}:{run.head_branch}", safe="")
    pulls = gh_json(gh_, f"repos/{repository}/pulls?state=open&head={head}&per_page=10")
    if not isinstance(pulls, list):
        raise ReadError("its pull requests came back in a shape this doesn't read")
    heads = (pull.get("head") for pull in pulls if isinstance(pull, dict))
    return any(isinstance(head, dict) and head.get("sha") == sha for head in heads)


@dataclass(frozen=True)
class Verdict:
    """What the sweep does with one run: re-run it or not, and why, for the summary."""

    rerun: bool
    why: str


def judge(gh_: Gh, repository: str, raw: Mapping[str, Any], now: datetime) -> Verdict:
    """One listed run, cheap tests first (design D3). Raises ReadError on a read that failed."""
    run = Run.from_api(raw)
    if run.updated_at is not None and now - run.updated_at < REST:
        return Verdict(
            False, f"attempt {run.attempt} finished under {span(REST)} ago: the next sweep"
        )
    if runner_capacity.newest_run_number(gh_, repository, run) > run.number:
        return Verdict(False, f"a newer run of `{run.name}` exists for its branch")
    if run.event in PULL_EVENTS and not open_at_head(gh_, repository, run, raw):
        return Verdict(False, "no open pull request is at its head any more")
    jobs = runner_capacity.read_jobs(gh_, repository, run.id, run.attempt)
    found = runner_capacity.classify(jobs, runner_capacity.read_annotations(gh_, repository, jobs))
    if not found.never_started:
        return Verdict(False, "no job in its latest attempt lost its runner")
    if found.other:
        return Verdict(
            False, f"{runner_capacity.names(found.other)} didn't pass for another reason"
        )
    lost = runner_capacity.plural(len(found.never_started), "job")
    until = run.hourly_until()
    if until is None or now >= until:
        then = runner_capacity.later(repository, run.id, until, now)
        return Verdict(False, f"{lost} never got a runner, and {then}")
    return Verdict(
        True,
        f"{runner_capacity.NO_RUNNER}: re-ran {lost} as attempt {run.attempt + 1}, hourly until "
        f"{runner_capacity.when(until)} ({runner_capacity.names(found.never_started)})",
    )


def sweep(gh_: Gh, repository: str, now: datetime) -> int:
    """Judge each listed run and re-run the ones due (design D3). 1 if the listing or a re-run
    failed, after the rest were judged."""
    try:
        listed = list_runs(gh_, repository, now)
    except ReadError as error:
        summarise(f"Couldn't list the runs to judge, so none is re-run: {error}")
        return 1
    status, judged, seen = 0, 0, set()
    for raw in listed:
        ident = raw.get("id")
        if ident in seen or passed_over(raw):
            continue
        seen.add(ident)
        judged += 1
        name = f"**{raw.get('name') or ''}** run {ident}, attempt {raw.get('run_attempt')}"
        try:
            verdict = judge(gh_, repository, raw, now)
        except (ReadError, KeyError, TypeError, ValueError) as error:
            summarise(f"{name}: couldn't read it, so it isn't re-run: {error}.")
            continue
        summarise(f"{name} ({raw.get('event')}): {verdict.why}.")
        if not verdict.rerun:
            continue
        try:
            gh_(["api", "-X", "POST", f"repos/{repository}/actions/runs/{ident}/rerun-failed-jobs"])
        except ReadError as error:
            if ALREADY_RUNNING in str(error):
                summarise(f"Run {ident} is already re-running: another sweep re-ran it first.")
                continue
            summarise(f"Re-running run {ident} failed: {error}")
            status = 1
    summarise(f"Judged {judged} of {len(listed)} runs that failed or were cancelled.")
    return status


def main(
    argv: Sequence[str] | None = None, gh_: Gh = runner_capacity.gh, now: datetime | None = None
) -> int:
    top = argparse.ArgumentParser(prog="runner_capacity_sweep.py")
    sub = top.add_subparsers(dest="command", required=True)
    sub.add_parser("sweep").add_argument("--repository", required=True)
    args = top.parse_args(argv)
    return sweep(gh_, args.repository, now or datetime.now(UTC))


if __name__ == "__main__":
    sys.exit(main())
