"""CI's workflow runs the full check on every merge group, so troupe's merge queue always gets a
`check` to land on (spec: ci-legs; ci-on-merge-queue design D1, D2). It runs no legs on a
draft and skips its `check`, runs them once the draft is marked ready, and asks the merge queue
before running them again on main (ci-once-per-commit design D1 to D4). These tests read the
workflow's structure, and each fails naming what would skip or narrow the check on the queue, or
let a draft's `check` narrow a later push. Every leg also runs the documented install after a full
check (spec: installation; install-with-uv design D5). The broken copies at the end show each one
can fail."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import LOWEST, REPO, SUPPORTED

CI = ".github/workflows/ci.yml"
CHANGES = "changes"
"""The job that answers what a pull request or a push to main needs, and so the only one that may
narrow."""
NOT_A_MERGE_GROUP = "github.event_name != 'merge_group'"

Check = Callable[[dict[Any, Any]], list[str]]
"""One of the checks below: the workflow's problems, each naming what to keep."""


def load(path: Path) -> dict[Any, Any]:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict), f"{path} isn't a YAML mapping"
    return workflow


def triggers(workflow: dict[Any, Any]) -> dict[Any, Any]:
    # PyYAML reads YAML 1.1, where the bare key `on` is the boolean true.
    on = workflow[True]
    assert isinstance(on, dict), f"{CI}'s `on` isn't a mapping of triggers"
    return on


def merge_group_problems(workflow: dict[Any, Any]) -> list[str]:
    if "merge_group" in triggers(workflow):
        return []
    return [
        f"{CI} doesn't run on `merge_group`: the merge queue would wait on `check` until it timed "
        "out. Keep `merge_group:` in `on`."
    ]


def path_filter_problems(workflow: dict[Any, Any]) -> list[str]:
    return [
        f"{CI}'s `{event}` trigger filters by `{key}`: a required check skipped by a path filter "
        "never reports, and the merge queue waits on it. Remove the filter; `changes` narrows "
        "pull requests instead."
        for event, filters in triggers(workflow).items()
        for key in ("paths", "paths-ignore")
        if isinstance(filters, dict) and key in filters
    ]


def event_condition_problems(workflow: dict[Any, Any]) -> list[str]:
    found: list[str] = []
    for name, job in workflow["jobs"].items():
        condition = str(job.get("if", ""))
        if name == CHANGES:
            if condition != NOT_A_MERGE_GROUP:
                found.append(
                    f"{CI}'s `{CHANGES}` job runs on `if: {condition}`: keep `if: "
                    f"{NOT_A_MERGE_GROUP}`, so a merge group gets no answer and runs the full "
                    "check, and a draft and a push to main still get one."
                )
        elif "github.event_name" in condition:
            found.append(
                f"{CI}'s `{name}` job reads the event in `if: {condition}`: only `{CHANGES}` may, "
                "or a merge group could skip a leg or `check`."
            )
    return found


PULL_REQUEST_TYPES = ["opened", "synchronize", "reopened", "ready_for_review"]


def pull_request_type_problems(workflow: dict[Any, Any]) -> list[str]:
    on = triggers(workflow).get("pull_request") or {}
    types = on.get("types") if isinstance(on, dict) else None
    if types == PULL_REQUEST_TYPES:
        return []
    return [
        f"{CI}'s `pull_request` types are {types}: keep {PULL_REQUEST_TYPES}. Naming a type "
        "replaces GitHub's defaults, and `ready_for_review` runs what a draft skipped."
    ]


def changes_step(workflow: dict[Any, Any], step_id: str) -> dict[Any, Any] | None:
    steps = workflow["jobs"][CHANGES]["steps"]
    return next((step for step in steps if step.get("id") == step_id), None)


DRAFT_CONDITION = "github.event_name == 'pull_request' && github.event.pull_request.draft"
DRAFT_ANSWERS = ("scope=none", "draft=true")


def draft_step_problems(workflow: dict[Any, Any]) -> list[str]:
    step = changes_step(workflow, "draft")
    if step is None:
        return [
            f"{CI}'s `{CHANGES}` job has no step with `id: draft`: a draft would run every leg "
            "before its review is clean."
        ]
    problems: list[str] = []
    if step.get("if") != DRAFT_CONDITION:
        problems.append(
            f"{CI}'s draft step runs on `if: {step.get('if')}`: keep `if: {DRAFT_CONDITION}`."
        )
    missing = [answer for answer in DRAFT_ANSWERS if answer not in str(step.get("run", ""))]
    if missing:
        problems.append(
            f"{CI}'s draft step doesn't answer {', '.join(missing)}: a draft must skip the legs, "
            "and `check` (ci-once-per-commit design D3)."
        )
    return problems


QUEUE_PASSED = "scripts/queue_passed.py"


def push_step_problems(workflow: dict[Any, Any]) -> list[str]:
    step = changes_step(workflow, "main")
    if step is None or QUEUE_PASSED not in str(step.get("run", "")):
        return [
            f"{CI}'s `{CHANGES}` job has no `id: main` step running {QUEUE_PASSED}: a push to main "
            "would get no answer and rerun the commit the merge queue passed."
        ]
    problems: list[str] = []
    if step.get("if") != "github.event_name == 'push'":
        problems.append(
            f"{CI}'s push step runs on `if: {step.get('if')}`: keep `if: github.event_name == "
            "'push'`."
        )
    if (step.get("env") or {}).get("SHA") != "${{ github.sha }}" or '--sha "$SHA"' not in str(
        step["run"]
    ):
        problems.append(
            f"{CI}'s push step doesn't pass `--sha` the pushed commit (`github.sha`): it must ask "
            "about the commit that landed."
        )
    return problems


CHECK_CONDITION = "${{ always() && needs.changes.outputs.draft != 'true' }}"


def check_condition_problems(workflow: dict[Any, Any]) -> list[str]:
    condition = workflow["jobs"]["check"].get("if")
    outputs = workflow["jobs"][CHANGES].get("outputs") or {}
    problems: list[str] = []
    if condition != CHECK_CONDITION:
        problems.append(
            f"{CI}'s `check` runs on `if: {condition}`: keep `if: {CHECK_CONDITION}`, so a draft's "
            "`check` is skipped and can never read as passed (ci-once-per-commit design D3)."
        )
    if outputs.get("draft") != "${{ steps.draft.outputs.draft }}":
        problems.append(
            f"{CI}'s `{CHANGES}` doesn't output `draft` from its draft step: `check` reads it."
        )
    return problems


LOOKUP = "check-runs?check_name=check&app_id=15368&filter=all"


def lookup_problems(workflow: dict[Any, Any]) -> list[str]:
    step = changes_step(workflow, "paths")
    if step is not None and LOOKUP in str(step.get("run", "")):
        return []
    return [
        f"{CI}'s paths step doesn't look up `{LOOKUP}`: with the default filter the API lists "
        "one `check` per workflow run in no promised order, so check_range.py must see them all "
        "and judge the latest (ci-once-per-commit design D3)."
    ]


CAPACITY_CONDITION = "needs.check-legs.result != 'success' && needs.check-legs.result != 'skipped'"
CAPACITY_COMMAND = (
    f"uv run --no-config --no-project --python {LOWEST} scripts/runner_capacity.py legs "
    '--repository "$GITHUB_REPOSITORY" --run-id "$GITHUB_RUN_ID" '
    '--attempt "$GITHUB_RUN_ATTEMPT" --event "$EVENT" --head-branch "$HEAD_BRANCH"'
)
# The merge-queue message names the pull request from the branch, so the branch is pinned too.
CAPACITY_ENV = {
    "GH_TOKEN": "${{ github.token }}",
    "EVENT": "${{ github.event_name }}",
    "HEAD_BRANCH": "${{ github.head_ref || github.ref_name }}",
}
CAPACITY_PERMISSIONS = {"contents": "read", "actions": "read", "checks": "read"}
DECIDES = "The legs' result"


def capacity_problems(workflow: dict[Any, Any]) -> list[str]:
    """`check` names a leg that never got a runner before it decides, with the delivered script,
    so rerun-capacity.yml can tell its failure follows the lost leg (spec: ci-legs;
    capacity-legs design D1, D2)."""
    check = workflow["jobs"]["check"]
    names = [str(step.get("name", "")) for step in check["steps"]]
    capacity = next((step for step in check["steps"] if step.get("id") == "capacity"), None)
    if capacity is None or names.index(str(capacity.get("name"))) >= names.index(DECIDES):
        return [
            f"{CI}'s `check` doesn't run `runner_capacity.py legs` (`id: capacity`) before "
            f"{DECIDES!r}: a leg that never got a runner would fail `check` unnamed, and "
            "rerun-capacity.yml wouldn't re-run the run."
        ]
    problems: list[str] = []
    if capacity.get("if") != CAPACITY_CONDITION:
        problems.append(
            f"{CI}'s capacity step runs on `if: {capacity.get('if')}`: keep `if: "
            f"{CAPACITY_CONDITION}`."
        )
    command = " ".join(str(capacity.get("run", "")).split())
    if "${{" in command:
        problems.append(
            f"{CI}'s capacity step writes an expression into its command: pass it through env."
        )
    elif command != CAPACITY_COMMAND:
        problems.append(f"{CI}'s capacity step runs {command!r}: keep {CAPACITY_COMMAND!r}.")
    if capacity.get("env") != CAPACITY_ENV:
        problems.append(
            f"{CI}'s capacity step runs with {capacity.get('env')!r}: keep {CAPACITY_ENV!r}."
        )
    if check.get("permissions") != CAPACITY_PERMISSIONS:
        problems.append(
            f"{CI}'s `check` has permissions {check.get('permissions')!r}: keep "
            f"{CAPACITY_PERMISSIONS!r}, to read the run's jobs and their annotations."
        )
    return problems


@pytest.mark.parametrize(
    "check",
    [
        pull_request_type_problems,
        draft_step_problems,
        push_step_problems,
        check_condition_problems,
        lookup_problems,
        capacity_problems,
    ],
)
def test_drafts_wait_for_ready_and_main_asks_the_merge_queue(check: Check) -> None:
    assert check(load(REPO / CI)) == []


# The legs' limits (spec: ci-legs, "Each OS's legs have a limit with stated headroom" and
# "`check` reports each leg's time against its limit"; leg-timeouts-from-durations design D1-D5)

LIMIT_EXPRESSION = "${{ fromJSON(matrix.limits)[matrix.os] }}"
REPORT = "How long each leg took"
REPORT_CONDITION = "${{ !cancelled() && needs.check-legs.result != 'skipped' }}"
REPORT_COMMAND = (
    f"uv run --no-config --no-project --python {LOWEST} scripts/leg_times.py "
    '--repository "$GITHUB_REPOSITORY" --run-id "$GITHUB_RUN_ID" --attempt "$GITHUB_RUN_ATTEMPT"'
)


def limits_problems(workflow: dict[Any, Any]) -> list[str]:
    """Every leg's timeout comes from the one `limits` value, which gives every OS the legs run on
    a whole number of minutes, a multiple of 5 (design D1, D5)."""
    job = workflow["jobs"]["check-legs"]
    problems: list[str] = []
    if job.get("timeout-minutes") != LIMIT_EXPRESSION:
        problems.append(
            f"{CI}'s legs have `timeout-minutes: {job.get('timeout-minutes')}`: keep "
            f"`{LIMIT_EXPRESSION}`, so each OS's limit is the one `limits` gives it, the same one "
            "`check` reports against."
        )
    matrix = job["strategy"]["matrix"]
    values = matrix.get("limits")
    if not (isinstance(values, list) and len(values) == 1 and isinstance(values[0], str)):
        return [
            *problems,
            f"{CI}'s legs' matrix has `limits: {values!r}`: keep one value, a JSON object of OS "
            "to minutes, anchored as `&leg-limits`.",
        ]
    limits = json.loads(values[0])
    for os_ in matrix["os"]:
        minutes = limits.get(os_)
        if minutes is None:
            problems.append(
                f"{CI}'s legs run on {os_}, which `limits` gives no limit: give it one by the rule "
                "beside it (at least 1.5 times its slowest passing leg, rounded up to 5 minutes)."
            )
        elif isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
            problems.append(f"{CI}'s `limits` gives {os_} {minutes!r}, not whole minutes.")
        elif minutes % 5:
            problems.append(
                f"{CI}'s `limits` gives {os_} {minutes} minutes: the rule rounds up to a multiple "
                "of 5."
            )
    return problems


def report_problems(workflow: dict[Any, Any]) -> list[str]:
    """`check` reports the legs' times, against the same limits, before it decides, and the
    report can't change what it decides (design D2, D3)."""
    steps = workflow["jobs"]["check"]["steps"]
    names = [str(step.get("name", "")) for step in steps]
    if REPORT not in names or names.index(REPORT) >= names.index(DECIDES):
        return [
            f"{CI}'s `check` doesn't run {REPORT!r} before {DECIDES!r}: a leg near its limit "
            "would go unreported until it's cancelled."
        ]
    step = steps[names.index(REPORT)]
    limits = workflow["jobs"]["check-legs"]["strategy"]["matrix"].get("limits") or [None]
    wanted = {
        "if": REPORT_CONDITION,
        "continue-on-error": True,
        "env": {"GH_TOKEN": "${{ github.token }}", "LEG_LIMITS": limits[0]},
        "run": REPORT_COMMAND,
    }
    found = {**step, "run": " ".join(str(step.get("run", "")).split())}
    return [
        f"{CI}'s {REPORT!r} step has `{key}: {found.get(key)!r}`: keep {value!r}"
        + (", so the report can't fail `check`." if key == "continue-on-error" else ".")
        for key, value in wanted.items()
        if found.get(key) != value
    ]


def test_every_legs_limit_comes_from_one_value_that_covers_every_os() -> None:
    assert limits_problems(load(REPO / CI)) == []


def test_check_reports_the_legs_times_against_the_same_limits_before_it_decides() -> None:
    assert report_problems(load(REPO / CI)) == []


def test_the_limits_are_the_ones_the_rule_gave_on_2026_12_25() -> None:
    # spec: ci-legs, "The limits set on 2026-12-25". Change them only by the rule, with the
    # measured range and date in the comment beside them.
    [limits] = load(REPO / CI)["jobs"]["check-legs"]["strategy"]["matrix"]["limits"]
    assert json.loads(limits) == {"ubuntu-latest": 30, "macos-latest": 45, "windows-latest": 45}


def test_a_report_step_after_the_decision_is_named() -> None:
    workflow = load(REPO / CI)
    steps = workflow["jobs"]["check"]["steps"]
    steps.append(steps.pop(next(i for i, s in enumerate(steps) if s.get("name") == REPORT)))
    [problem] = report_problems(workflow)
    assert f"before {DECIDES!r}" in problem


INSTALL_CHECK = "scripts/install_check.py"
INSTALL_CONDITION = (
    "${{ needs.changes.outputs['check-args'] == '' && "
    "(matrix.shard == '' || startsWith(matrix.shard, '1/')) }}"
)
"""After a full check only, and on a sharded leg's first shard only (windows-legs design D5)."""
INSTALL_ARGUMENTS = ("--ref ${{ github.sha }}", "--python ${{ matrix.python }}")


def install_step_problems(workflow: dict[Any, Any]) -> list[str]:
    # spec: installation, "The documented install is checked on every platform" (design D5).
    steps = workflow["jobs"]["check-legs"]["steps"]
    found = [step for step in steps if INSTALL_CHECK in str(step.get("run", ""))]
    if not found:
        return [
            f"{CI}'s `check-legs` doesn't run {INSTALL_CHECK}: keep its install-check step, so the "
            "documented install is checked on every platform and Python."
        ]
    problems: list[str] = []
    for step in found:
        condition = str(step.get("if", ""))
        if condition != INSTALL_CONDITION:
            problems.append(
                f"{CI}'s install-check step runs on `if: {condition}`: keep `if: "
                f"{INSTALL_CONDITION}`, so it runs after every full check and no scoped one, "
                "once for each OS and Python."
            )
        missing = [argument for argument in INSTALL_ARGUMENTS if argument not in step["run"]]
        if missing:
            problems.append(
                f"{CI}'s install-check step doesn't pass {', '.join(missing)}: it must install the "
                "commit under test, on the leg's Python."
            )
    return problems


def test_every_check_leg_installs_the_commit_under_test_after_a_full_check() -> None:
    assert install_step_problems(load(REPO / CI)) == []


def test_ci_runs_on_merge_groups() -> None:
    assert merge_group_problems(load(REPO / CI)) == []


def test_no_trigger_filters_by_path() -> None:
    assert path_filter_problems(load(REPO / CI)) == []


def test_only_the_changes_job_reads_the_event_and_only_on_pull_requests() -> None:
    assert event_condition_problems(load(REPO / CI)) == []


LEGS_CONDITION = "    if: ${{ !cancelled() && needs.changes.outputs.scope != 'none' }}\n"


# The Windows shards (spec: ci-legs, "CI runs each Windows Python's tests as two shards";
# windows-legs design D5)

SHARDED = {"windows-latest": 2}
"""Each OS whose legs are split, and into how many shards."""


def legs(workflow: dict[Any, Any]) -> list[dict[str, Any]]:
    """The matrix's jobs, expanded as GitHub does: the cross product, less `exclude`."""
    matrix = workflow["jobs"]["check-legs"]["strategy"]["matrix"]
    keys = [key for key in matrix if key not in ("include", "exclude")]
    jobs: list[dict[str, Any]] = [{}]
    for key in keys:
        jobs = [{**job, key: value} for job in jobs for value in matrix[key]]
    excluded = matrix.get("exclude", [])
    return [
        job
        for job in jobs
        if not any(all(job.get(k) == v for k, v in rule.items()) for rule in excluded)
    ]


def shard_problems(workflow: dict[Any, Any]) -> list[str]:
    """One problem for each OS whose Pythons don't each run exactly its shards."""
    shards: dict[str, dict[str, list[str]]] = {}
    for job in legs(workflow):
        by_python = shards.setdefault(job["os"], {})
        by_python.setdefault(job["python"], []).append(job.get("shard", ""))
    problems: list[str] = []
    for os_, by_python in sorted(shards.items()):
        count = SHARDED.get(os_)
        expected = [""] if count is None else [f"{k}/{count}" for k in range(1, count + 1)]
        wrong = {python: sorted(found) for python, found in by_python.items()}
        if any(found != expected for found in wrong.values()):
            runs = ", ".join(
                f"Python {python} as {found}" for python, found in sorted(wrong.items())
            )
            problems.append(
                f"{CI}'s `check-legs` runs {os_}'s legs with shards {runs}: each Python must run "
                f"{expected}, or a shard's tests never run. Fix the `shard` values and `exclude`."
            )
    return problems


def test_each_windows_python_runs_both_shards_and_every_other_leg_runs_unsharded() -> None:
    assert shard_problems(load(REPO / CI)) == []


def test_the_legs_are_two_shards_per_windows_python_and_one_job_per_other_os() -> None:
    jobs = legs(load(REPO / CI))
    # Linux 1, macOS 1 and Windows 2 per supported Python (python-3-15-only design D3).
    assert len(jobs) == 4 * len(SUPPORTED)
    windows = sorted(job["shard"] for job in jobs if job["os"] == "windows-latest")
    assert windows == sorted(["1/2", "2/2"] * len(SUPPORTED))


def test_the_windows_check_passes_the_legs_shard_and_the_name_shows_it() -> None:
    windows = next(s for s in check_steps() if s["if"] == "runner.os == 'Windows'")
    assert windows["env"]["SHARD"] == "${{ matrix.shard }}"
    assert "'--shard', $env:SHARD" in windows["run"]
    posix = next(s for s in check_steps() if s["if"] == "runner.os != 'Windows'")
    assert "SHARD" not in posix["env"]
    assert "format(', shard {0}', matrix.shard)" in legs_job()["name"]


@pytest.mark.parametrize(
    ("before", "after", "check", "expected"),
    [
        pytest.param(
            "  merge_group:\n",
            "",
            merge_group_problems,
            "doesn't run on `merge_group`",
            id="merge_group removed",
        ),
        pytest.param(
            "  pull_request:\n",
            "  pull_request:\n    paths: ['src/**']\n",
            path_filter_problems,
            "`pull_request` trigger filters by `paths`",
            id="path filter on pull_request",
        ),
        pytest.param(
            f"    if: {NOT_A_MERGE_GROUP}\n",
            "    if: ${{ always() }}\n",
            event_condition_problems,
            "`changes` job runs on",
            id="changes widened to merge groups",
        ),
        pytest.param(
            f"    if: {NOT_A_MERGE_GROUP}\n",
            "    if: github.event_name == 'pull_request'\n",
            event_condition_problems,
            "`changes` job runs on",
            id="changes confined to pull requests again",
        ),
        pytest.param(
            "    types: [opened, synchronize, reopened, ready_for_review]\n",
            "    types: [opened, synchronize, reopened]\n",
            pull_request_type_problems,
            "keep ['opened', 'synchronize', 'reopened', 'ready_for_review']",
            id="ready_for_review dropped",
        ),
        pytest.param(
            "        id: draft\n",
            "        id: drafts\n",
            draft_step_problems,
            "no step with `id: draft`",
            id="draft step removed",
        ),
        pytest.param(
            "scope=none\\ncheck-args=\\ndraft=true",
            "scope=none\\ncheck-args=",
            draft_step_problems,
            "doesn't answer draft=true",
            id="draft step without its draft answer",
        ),
        pytest.param(
            f"{QUEUE_PASSED} ",
            "true ",
            push_step_problems,
            f"running {QUEUE_PASSED}",
            id="push step without the merge-queue lookup",
        ),
        pytest.param(
            "          SHA: ${{ github.sha }}\n",
            "          SHA: ${{ github.event.before }}\n",
            push_step_problems,
            "the pushed commit",
            id="push step asks about the wrong commit",
        ),
        pytest.param(
            f"    if: {CHECK_CONDITION}\n",
            "    if: ${{ always() }}\n",
            check_condition_problems,
            "a draft's `check` is skipped",
            id="check runs on drafts",
        ),
        pytest.param(
            "&filter=all",
            "",
            lookup_problems,
            "judge the latest",
            id="lookup back to the default filter",
        ),
        pytest.param(
            LEGS_CONDITION,
            LEGS_CONDITION.replace("${{ ", "${{ github.event_name != 'merge_group' && "),
            event_condition_problems,
            "`check-legs` job reads the event",
            id="legs skip merge groups",
        ),
        pytest.param(
            f"        run: uv run {INSTALL_CHECK} --ref ${{{{ github.sha }}}} --python "
            "${{ matrix.python }}\n",
            "        run: echo skipped\n",
            install_step_problems,
            f"`check-legs` doesn't run {INSTALL_CHECK}",
            id="install check removed",
        ),
        pytest.param(
            f"        if: {INSTALL_CONDITION}\n",
            "        if: ${{ always() }}\n",
            install_step_problems,
            "install-check step runs on `if: ${{ always() }}`",
            id="install check on scoped runs",
        ),
        pytest.param(
            " --ref ${{ github.sha }}",
            "",
            install_step_problems,
            "doesn't pass --ref ${{ github.sha }}",
            id="install check of HEAD rather than the commit under test",
        ),
        pytest.param(
            'shard: ["", "1/2", "2/2"]',
            'shard: ["", "1/2"]',
            shard_problems,
            "windows-latest's legs with shards "
            + ", ".join(f"Python {version} as ['1/2']" for version in SUPPORTED),
            id="a windows shard dropped",
        ),
        pytest.param(
            '          - { os: ubuntu-latest, shard: "2/2" }\n',
            "",
            shard_problems,
            f"ubuntu-latest's legs with shards Python {LOWEST} as ['', '2/2']",
            id="linux sharded by mistake",
        ),
        pytest.param(
            "        id: capacity\n",
            "",
            capacity_problems,
            "doesn't run `runner_capacity.py legs`",
            id="capacity step removed",
        ),
        pytest.param(
            f"        if: {CAPACITY_CONDITION}\n",
            "        if: always()\n",
            capacity_problems,
            "capacity step runs on `if: always()`",
            id="capacity step on every run",
        ),
        pytest.param(
            ' --head-branch "$HEAD_BRANCH"',
            "",
            capacity_problems,
            "capacity step runs 'uv run",
            id="capacity step without the branch",
        ),
        pytest.param(
            '--event "$EVENT"',
            "--event ${{ github.event_name }}",
            capacity_problems,
            "pass it through env",
            id="expression in the capacity command",
        ),
        pytest.param(
            "          HEAD_BRANCH: ${{ github.head_ref || github.ref_name }}\n",
            "          HEAD_BRANCH: ${{ github.ref_name }}\n",
            capacity_problems,
            "capacity step runs with",
            id="capacity branch without the pull request's head",
        ),
        pytest.param(
            "      actions: read\n      checks: read\n",
            "      actions: read\n",
            capacity_problems,
            "`check` has permissions",
            id="check can't read annotations",
        ),
        pytest.param(
            "    timeout-minutes: ${{ fromJSON(matrix.limits)[matrix.os] }}\n",
            "    timeout-minutes: 30\n",
            limits_problems,
            "legs have `timeout-minutes: 30`",
            id="a fixed leg timeout",
        ),
        pytest.param(
            ', "macos-latest": 45,',
            ",",
            limits_problems,
            "run on macos-latest, which `limits` gives no limit",
            id="an OS with no limit",
        ),
        pytest.param(
            '"windows-latest": 45}',
            '"windows-latest": 42}',
            limits_problems,
            "gives windows-latest 42 minutes",
            id="a limit not rounded to 5",
        ),
        pytest.param(
            '"ubuntu-latest": 30,',
            '"ubuntu-latest": "30",',
            limits_problems,
            "gives ubuntu-latest '30', not whole minutes",
            id="a limit that isn't a number",
        ),
        pytest.param(
            "        continue-on-error: true\n",
            "",
            report_problems,
            "`continue-on-error: None`",
            id="a report that could fail check",
        ),
        pytest.param(
            "          LEG_LIMITS: *leg-limits\n",
            "          LEG_LIMITS: '{\"ubuntu-latest\": 30}'\n",
            report_problems,
            "`env:",
            id="a report against other limits",
        ),
        pytest.param(
            f"        if: {REPORT_CONDITION}\n",
            "        if: needs.check-legs.result == 'success'\n",
            report_problems,
            "`if: \"needs.check-legs.result == 'success'\"`",
            id="a report only when every leg passed",
        ),
    ],
)
def test_a_broken_copy_of_the_workflow_is_named(
    tmp_path: Path, before: str, after: str, check: Check, expected: str
) -> None:
    text = (REPO / CI).read_text(encoding="utf-8")
    assert text.count(before) == 1, f"{CI} no longer holds exactly one {before!r}: update the case"
    broken = tmp_path / "ci.yml"
    broken.write_text(text.replace(before, after), encoding="utf-8")
    [problem] = check(load(broken))
    assert expected in problem


def test_a_capacity_step_after_the_decision_is_named() -> None:
    workflow = load(REPO / CI)
    steps = workflow["jobs"]["check"]["steps"]
    steps.append(steps.pop(next(i for i, s in enumerate(steps) if s.get("id") == "capacity")))
    [problem] = capacity_problems(workflow)
    assert f"before {DECIDES!r}" in problem


# The coverage leg (spec: ci-legs, "One CI leg measures coverage and audits the lock file";
# quality-gates design D3)


def legs_job() -> dict[Any, Any]:
    job: dict[Any, Any] = load(REPO / CI)["jobs"]["check-legs"]
    return job


def check_steps() -> list[dict[Any, Any]]:
    return [s for s in legs_job()["steps"] if str(s.get("name", "")).startswith("Check (")]


def test_only_the_linux_3_15_leg_is_the_coverage_leg() -> None:
    include = legs_job()["strategy"]["matrix"]["include"]
    assert include == [{"os": "ubuntu-latest", "python": "3.15", "gates": True}]
    posix = next(s for s in check_steps() if s["if"] == "runner.os != 'Windows'")
    assert posix["env"]["QUALITY_GATES_LEG"] == "${{ matrix.gates && 'true' || '' }}"
    windows = next(s for s in check_steps() if s["if"] == "runner.os == 'Windows'")
    assert "QUALITY_GATES_LEG" not in windows["env"]


def test_every_leg_fetches_history_and_passes_each_events_base() -> None:
    checkout = next(s for s in legs_job()["steps"] if "checkout" in str(s.get("uses", "")))
    assert checkout["with"]["fetch-depth"] == 0
    for step in check_steps():
        assert step["env"]["MERGE_GROUP_BASE"] == "${{ github.event.merge_group.base_sha }}"
        assert step["env"]["BEFORE"] == "${{ github.event.before }}"
        assert "HEAD^1" in step["run"]
        assert "--base" in step["run"]


def test_the_coverage_leg_keeps_its_report() -> None:
    keep = next(s for s in legs_job()["steps"] if s.get("name") == "Keep the coverage report")
    assert keep["if"] == "${{ !cancelled() && matrix.gates }}"
    assert keep["with"]["path"] == "${{ runner.temp }}/quality-gates-coverage.json"
