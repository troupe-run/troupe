# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Say which paths a pull request's CI scopes its check by (spec: ci-paths, "A ready pull request's
OpenSpec-only push runs only what that push changed"; archive-in-last-commit design D4).

    uv run --no-config --no-project --python 3.14 scripts/ci_paths.py \\
        --repository R --workflow ci.yml --job check \\
        --action A --base BASE --head HEAD --before BEFORE > "$RUNNER_TEMP/paths"

From a ready pull request's `changes` job. It prints one path a line, for `guard.py check-scope`
and the rest of the job to read as they read `git diff --name-only`:
- the diff from the previous head (BEFORE..HEAD) when the push is a `synchronize`, that diff is
  non-empty and touches only `openspec/`, the merge base with BASE hasn't moved (no rebase), and
  CI's workflow passed on BEFORE for a pull request with its JOB run, not skipped as on a draft.
  An OpenSpec change amended into the last commit then runs only what its moves and synced specs
  need, since everything else was checked on BEFORE;
- otherwise the pull request's whole diff (BASE...HEAD), as CI read it before this script.

What it chose, and why, goes to stderr as a notice, or a warning when a read failed. It exits 1
only when it can't list even the whole diff: `changes` then fails, and the jobs after it run
everything.

Standard library, git and gh only, reading GitHub with the job's GH_TOKEN.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

OPENSPEC = "openspec/"
READ_SECONDS = 30
"""How long each git or gh call may take before it counts as failed."""

Gh = Callable[[list[str]], Any]


class ReadError(Exception):
    """A read of git or GitHub that failed, or answered in a shape this doesn't expect."""


@dataclass(frozen=True)
class Answer:
    """The paths to scope by, whether they're the diff from the previous head, why, and whether
    the why is a warning (something couldn't be read)."""

    paths: list[str]
    since_before: bool
    why: str
    warning: bool = False


def gh(args: list[str]) -> Any:  # noqa: ANN401 (JSON)
    try:
        result = subprocess.run(
            ["gh", *args], capture_output=True, text=True, check=False, timeout=READ_SECONDS
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReadError(f"gh didn't answer: {error}") from error
    if result.returncode != 0:
        raise ReadError(result.stderr.strip() or f"gh exited {result.returncode}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ReadError(f"gh api printed something that isn't JSON: {error}") from error


def git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=READ_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReadError(f"git {args[0]} didn't answer: {error}") from error
    if result.returncode != 0:
        raise ReadError(result.stderr.strip() or f"git {args[0]} exited {result.returncode}")
    return result.stdout


def changed(root: Path, spec: str, *more: str) -> list[str]:
    """`git diff --name-only --no-renames`: a move counts its old path too."""
    return git(root, "diff", "--name-only", "--no-renames", spec, *more).splitlines()


def has_commit(root: Path, sha: str) -> bool:
    """Whether the checkout has the commit, fetching it by its SHA when it doesn't: a force-push
    leaves the previous head on no branch."""
    for attempt in range(2):
        try:
            git(root, "cat-file", "-e", f"{sha}^{{commit}}")
            return True
        except ReadError:
            if attempt:
                return False
            try:
                git(root, "fetch", "--quiet", "--no-tags", "origin", sha)
            except ReadError:
                return False
    return False


def ci_passed(gh_: Gh, repository: str, workflow: str, job: str, sha: str) -> bool:
    """Whether a pull_request run of the workflow succeeded on the commit with the job run and
    passed: a draft's run succeeds too, with the job skipped (design D4)."""
    runs = gh_(
        [
            "api",
            f"repos/{repository}/actions/workflows/{workflow}/runs?head_sha={sha}"
            "&event=pull_request&status=success&per_page=20",
        ]
    )
    found = runs.get("workflow_runs") if isinstance(runs, dict) else None
    if not isinstance(found, list):
        raise ReadError("the workflow runs answer has no list of workflow_runs")
    for run in found:
        number = run.get("id") if isinstance(run, dict) else None
        if not isinstance(number, int):
            raise ReadError("a workflow run has no numeric id")
        jobs = gh_(["api", f"repos/{repository}/actions/runs/{number}/jobs?per_page=100"])
        listed = jobs.get("jobs") if isinstance(jobs, dict) else None
        if not isinstance(listed, list):
            raise ReadError(f"run {number}'s jobs answer has no list of jobs")
        if any(
            isinstance(entry, dict)
            and entry.get("name") == job
            and entry.get("conclusion") == "success"
            for entry in listed
        ):
            return True
    return False


def decide(
    gh_: Gh,
    *,
    root: Path,
    repository: str,
    workflow: str,
    job: str,
    action: str,
    base: str,
    head: str,
    before: str,
) -> Answer:
    """Which paths CI scopes by. Raises ReadError only when the whole diff can't be listed."""
    everything = changed(root, f"{base}...{head}")

    def whole(why: str, *, warning: bool = False) -> Answer:
        return Answer(everything, False, f"the pull request's whole diff: {why}", warning)

    if action != "synchronize" or not before:
        return whole(f"the event is {action or 'unnamed'}, not a push to the pull request")
    if not has_commit(root, before):
        return whole(f"the previous head {before} isn't in the checkout and couldn't be fetched")
    try:
        since = changed(root, before, head)
        rebased = git(root, "merge-base", base, before) != git(root, "merge-base", base, head)
    except ReadError as error:
        return whole(f"the push couldn't be compared with {before}: {error}", warning=True)
    if not since:
        return whole(f"nothing changed since the previous head {before}")
    outside = [path for path in since if not path.startswith(OPENSPEC)]
    if outside:
        return whole(f"the push changes {outside[0]}, outside openspec/, since {before}")
    if rebased:
        return whole(f"the push moved the merge base with {base}, so it rebased")
    try:
        passing = ci_passed(gh_, repository, workflow, job, before)
    except ReadError as error:
        return whole(f"CI's runs on {before} couldn't be read: {error}", warning=True)
    if not passing:
        return whole(f"CI hasn't passed the previous head {before} with its {job} job run")
    why = f"only openspec/ changed since {before}, which CI passed, and the merge base is the same"
    return Answer(since, True, why)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--repository", required=True, help="owner/name")
    parser.add_argument("--workflow", required=True, help="CI's workflow file, such as ci.yml")
    parser.add_argument("--job", required=True, help="the job that runs the check, by name")
    parser.add_argument("--action", required=True, help="github.event.action")
    parser.add_argument("--base", required=True, help="the pull request's base SHA")
    parser.add_argument("--head", required=True, help="the pull request's head SHA")
    parser.add_argument("--before", default="", help="github.event.before, on a synchronize")
    args = parser.parse_args(argv)
    try:
        answer = decide(
            gh,
            root=Path.cwd(),
            repository=args.repository,
            workflow=args.workflow,
            job=args.job,
            action=args.action,
            base=args.base,
            head=args.head,
            before=args.before,
        )
    except ReadError as error:
        print(
            f"::error::ci_paths.py: the pull request's diff can't be listed: {error}",
            file=sys.stderr,
        )
        return 1
    # Only paths on stdout: the job reads it as it read `git diff --name-only`.
    for path in answer.paths:
        print(path)
    level = "warning" if answer.warning else "notice"
    print(f"::{level}::ci_paths.py scopes by {answer.why}.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
