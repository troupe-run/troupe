"""Report how long each CI check leg took against its limit, for the one required `check` (spec:
ci-legs; leg-timeouts-from-durations design D2-D4).

Usage: LEG_LIMITS='{"ubuntu-latest": 30, ...}' uv run scripts/leg_times.py --repository OWNER/REPO
           --run-id ID --attempt N

LEG_LIMITS is the matrix's `limits` value from .github/workflows/ci.yml, the same object each leg's
timeout-minutes reads, as a JSON object of OS to minutes. This reads the run attempt's jobs, keeps
each `check (<os>, ...)` leg that got a runner, and writes a table of each leg's time, limit and
share of it to the step summary ($GITHUB_STEP_SUMMARY, when set). For a leg over 2/3 of its limit,
it also prints a warning annotation: by ci.yml's rule, a limit is at least 1.5 times the slowest
passing leg, so a leg past 2/3 has outgrown it. A leg that never got a runner is left out:
runner_capacity.py names it.

A report, never a gate: it exits 0 whatever it finds, and turns anything it can't read or use into a
warning that names it (design D3). Standard library and gh only: CI runs it with `uv run
--no-config --no-project`, which installs nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

import runner_capacity
from runner_capacity import Gh, ReadError

LEG_PREFIX = "check ("
NEAR = Fraction(2, 3)
"""The share of its limit past which a leg is warned about: 1/1.5, the rule's headroom."""
NEAR_TITLE = "Leg near its limit"
NO_LIMIT_TITLE = "Leg with no limit"
UNREPORTED_TITLE = "Leg times not reported"

Warning = tuple[str, str]
"""A warning annotation's title and message."""
RULE = (
    "by ci.yml's rule raise the limit to at least 1.5 times the slowest passing leg, rounded up "
    "to 5 minutes, or shard the leg"
)


class LimitsError(Exception):
    """LEG_LIMITS isn't a JSON object of OS names to whole, positive minutes."""


@dataclass(frozen=True)
class Leg:
    name: str
    os: str
    seconds: int
    conclusion: str


def parse_limits(text: str) -> dict[str, int]:
    """Each OS's limit in minutes, from LEG_LIMITS."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise LimitsError(f"LEG_LIMITS isn't JSON ({error}): {text!r}") from error
    if not isinstance(value, dict) or not value:
        raise LimitsError(f"LEG_LIMITS isn't a JSON object of OS to minutes: {text!r}")
    limits: dict[str, int] = {}
    for os_, minutes in value.items():
        # bool is an int to Python, and true isn't a number of minutes.
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
            raise LimitsError(f"LEG_LIMITS gives {os_} {minutes!r}, not a whole number of minutes")
        limits[str(os_)] = minutes
    return limits


def moment(text: object) -> datetime:
    if not isinstance(text, str):
        raise ReadError(f"a job's time is {text!r}, not a timestamp")
    try:
        return datetime.fromisoformat(text)
    except ValueError as error:
        raise ReadError(f"a job's time {text!r} isn't a timestamp") from error


def legs_of(jobs: object) -> list[Leg]:
    """The finished legs that got a runner, from the jobs API's answer."""
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        raise ReadError("the jobs API's answer has no `jobs` list")
    legs: list[Leg] = []
    for raw in jobs["jobs"]:
        if not isinstance(raw, dict):
            raise ReadError(f"a job is {raw!r}, not an object")
        name = str(raw.get("name", ""))
        if not name.startswith(LEG_PREFIX):
            continue
        # A job no step started on never got a runner; its started_at is when it was queued.
        if not any(
            isinstance(step, dict) and step.get("started_at") for step in raw.get("steps") or []
        ):
            continue
        start, end = moment(raw.get("started_at")), moment(raw.get("completed_at"))
        os_ = name[len(LEG_PREFIX) :].split(",")[0].split(")")[0].strip()
        legs.append(Leg(name, os_, int((end - start).total_seconds()), str(raw.get("conclusion"))))
    return legs


def minutes(seconds: int) -> str:
    return f"{seconds / 60:.1f}"


def report(legs: Sequence[Leg], limits: Mapping[str, int]) -> tuple[list[str], list[Warning]]:
    """The summary's lines, and the warning annotations."""
    lines = [
        "### How long each leg took",
        "",
        "| Leg | Minutes | Limit | Used | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    warnings: list[Warning] = []
    for leg in sorted(legs, key=lambda leg: leg.name):
        limit = limits.get(leg.os)
        if limit is None:
            lines.append(f"| {leg.name} | {minutes(leg.seconds)} | none | | {leg.conclusion} |")
            warnings.append(
                (
                    NO_LIMIT_TITLE,
                    f"{leg.name} ran on {leg.os}, which LEG_LIMITS gives no limit: give it one in "
                    "ci.yml's `limits`, by the rule beside it",
                )
            )
            continue
        used = Fraction(leg.seconds, limit * 60)
        share = f"{round(used * 100)}%"
        lines.append(
            f"| {leg.name} | {minutes(leg.seconds)} | {limit} | {share} | {leg.conclusion} |"
        )
        if used > NEAR:
            warnings.append(
                (
                    NEAR_TITLE,
                    f"{leg.name} took {minutes(leg.seconds)} of {limit} min ({share}): "
                    f"over 2/3 of its limit, so {RULE}",
                )
            )
    if not legs:
        lines.append("| no leg got a runner | | | | |")
    return lines, warnings


def annotate(warning: Warning) -> str:
    """A warning annotation's workflow command, its message escaped as GitHub requires."""
    title, message = warning
    escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::warning title={title}::{escaped}"


def run(
    args: argparse.Namespace, environ: Mapping[str, str], gh_: Gh
) -> tuple[list[str], list[Warning]]:
    try:
        limits = parse_limits(environ.get("LEG_LIMITS", ""))
    except LimitsError as error:
        fix = "Fix: pass ci.yml's `limits` as LEG_LIMITS"
        return [], [(UNREPORTED_TITLE, f"leg times weren't reported: {error}. {fix}")]
    path = (
        f"repos/{quote(args.repository, safe='/')}/actions/runs/{args.run_id}"
        f"/attempts/{args.attempt}/jobs?per_page=100"
    )
    try:
        legs = legs_of(runner_capacity.gh_json(gh_, path))
    except ReadError as error:
        return [], [(UNREPORTED_TITLE, f"leg times weren't read: {error}")]
    return report(legs, limits)


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    gh_: Gh = runner_capacity.gh,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", required=True, type=int)
    parser.add_argument("--attempt", required=True, type=int)
    args = parser.parse_args(argv)
    env: Mapping[str, str] = os.environ if environ is None else environ
    lines, warnings = run(args, env, gh_)
    for line in lines:
        print(line)
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary and lines:
        try:
            with Path(summary).open("a", encoding="utf-8") as file:
                file.write("\n".join(lines) + "\n")
        except OSError as error:
            warnings.append(
                (UNREPORTED_TITLE, f"the step summary {summary} wasn't written: {error}")
            )
    for warning in warnings:
        print(annotate(warning))
    return 0


if __name__ == "__main__":
    sys.exit(main())
