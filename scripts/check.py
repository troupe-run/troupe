"""Run every quality gate, in order, stopping at the first failure.

Usage: uv run scripts/check.py [--scope NAME ...] [--shard K/N] [--base REV]
       uv run scripts/check.py --delivery

With --scope, every gate still runs, but the tests narrow to those marked with any of the scopes
declared in scripts/check-paths.toml. The guard passes scopes when a commit stages only paths
they cover (spec: check-scopes; troupe-run/infrastructure commit-check-paths design D8).

For troupe_unit and troupe_integration, core's two test directories, the tests narrow further, to
the test modules in the scope that the working tree changes against HEAD: at commit time, exactly
the commit. When it can't tell, it runs the whole scope and says why (spec: check-scopes;
core-test-scopes design D2, D3).

With --shard K/N, every gate still runs, but the tests narrow to shard K of N, chosen by a hash of
each test's node id (scripts/shard_pytest.py). CI's Windows legs each run one of two shards, and the
same --shard reruns a shard locally (spec: quality-check; windows-legs design D3).

The tests run in parallel, one pytest-xdist worker per CPU this process may use, unless
PYTEST_XDIST_AUTO_NUM_WORKERS names a count, which a CI leg may set above its CPUs when its tests
mostly wait (spec: quality-check; #587). Running pytest directly stays one process.

Every run measures the complexity of the functions the work adds or edits, and the size of the
files it adds or changes, since --base, or since where it left origin/main, and refuses a
release of the bundle at pins that lag its components against the same base (bundle-stale-pins
design D2). Coverage and the
dependency audit run only on CI's coverage leg, which sets QUALITY_GATES_LEG=true; never locally
(troupe-run/infrastructure spec: quality-gates; owner, 2026-11-18). The measures are
scripts/quality_gates.py, delivered from troupe-run/infrastructure.

Every run validates OpenSpec strictly with the version .github/workflows/guard.yml pins as
OPENSPEC_VERSION, from an `openspec` on PATH at that version or npx, and refuses when it can't
have that version; on GitHub Actions it leaves that to the guard job (spec: openspec-gate;
check-pinned-openspec design D4, D6). It needs Node (npx) or the pinned OpenSpec on PATH.

When the tests gate fails off GitHub Actions, and every failure is a test marked
`timing_sensitive` (scripts/timing_pytest.py), it re-runs only those tests, once, in one process. If
they pass, the gate passes and each is recorded in the clone's git directory, which `uv run
scripts/timing_reruns.py` reads; if one fails again, the gate fails naming it and its issue, or how
to file one. Any other failure fails the gate at once. On GitHub Actions nothing is re-run, and the
tests gate runs exactly as it did before (spec: quality-check; rerun-timing-flakes design D3-D5).

With --delivery, it runs the checks troupe-run/infrastructure runs on troupe's main with a
delivery written over it, uncommitted: lint and format, mypy on scripts/, and the tests of the
`scripts` scope. It uses no git history and changes nothing (spec: python-support;
delivered-file-lists design D5).

The same script runs locally and in CI on Linux, macOS and Windows, so the two can't
diverge. It is Python rather than shell for that reason.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(sys.executable).parent
sys.path.insert(0, str(ROOT / "scripts"))
import guard  # noqa: E402  (scripts/guard.py reads the declaration and activates the hooks)
import narrow_pytest  # noqa: E402  (the one place the narrowing options live)
import shard_pytest  # noqa: E402  (the one place the --shard form lives)
import timing_pytest  # noqa: E402  (the one place the timing_sensitive marker lives)
import timing_reruns  # noqa: E402  (the one place the re-runs' record lives)


def tool(name: str) -> str:
    """Find a console script installed in the same environment as this interpreter."""
    found = shutil.which(name, path=str(BIN))
    if found is None:
        sys.exit(f"check: {name} is not installed in {BIN}. Fix: run `uv sync`.")
    return found


def requested_scopes(names: Sequence[str], declaration: guard.CheckPaths | None) -> tuple[str, ...]:
    """The scopes to run, sorted and once each; exits naming any the declaration doesn't list."""
    declared = {name for name, _ in declaration.scopes} if declaration is not None else set()
    unknown = sorted(set(names) - declared)
    if unknown:
        listed = ", ".join(f"`{name}`" for name in unknown)
        sys.exit(
            f"check: scope {listed} isn't declared in {guard.CHECK_PATHS}. Fix: declare it "
            "there, or run the check without --scope."
        )
    return tuple(sorted(set(names)))


NARROWED_SCOPES = frozenset({"troupe_unit", "troupe_integration"})
"""The scopes whose tests narrow to the changed test modules: core's two test directories, which
hold only test modules that nothing imports (core-test-scopes design D1, D2)."""


@dataclass(frozen=True)
class Narrowing:
    """What a narrowed scope runs: the changed test modules, or, with none, the whole scope."""

    scope: str
    entries: tuple[str, ...]
    """The scope's declared paths, which the narrowing applies within."""
    modules: tuple[str, ...]
    """The test modules to run, repository-relative and sorted; empty runs the whole scope."""
    reason: str
    """Why it runs what it does, for the log."""

    def describe(self) -> str:
        if self.modules:
            return f"narrowing `{self.scope}` to {', '.join(self.modules)} ({self.reason})"
        return f"running all of `{self.scope}`: {self.reason}"


def changed_paths(root: Path) -> tuple[str, ...] | str:
    """Every path the working tree changes against HEAD, staged or not, and every untracked file,
    repository-relative; or why they can't be listed. At commit time the guard has refused unstaged
    changes, so this is the commit, and untracked files only widen it (design D2)."""
    listings = (
        ["git", "diff", "--name-only", "--no-renames", "-z", "HEAD"],
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
    )
    paths: set[str] = set()
    for command in listings:
        try:
            result = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
        except OSError as error:
            return f"`{' '.join(command[:2])}` couldn't run ({error})"
        if result.returncode != 0:
            why = result.stderr.strip().splitlines()[-1:] or [f"exit {result.returncode}"]
            return f"`{' '.join(command[:2])}` failed ({why[0]})"
        paths.update(name for name in result.stdout.split("\0") if name)
    return tuple(sorted(paths))


def _test_module(root: Path, path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name.startswith("test_") and name.endswith(".py") and (root / path).is_file()


def narrowing(
    scope: str,
    declaration: guard.CheckPaths,
    changed: tuple[str, ...] | str,
    root: Path,
) -> Narrowing:
    """The changed test modules in the scope, or the whole scope when they can't stand for the
    change: it couldn't be listed, nothing in the scope changed, or a changed path in the scope
    isn't an existing test module (a deleted or moved one, a data file) (design D2)."""
    entries = dict(declaration.scopes)[scope]
    if changed == ON_CI:
        return Narrowing(scope, entries, (), ON_CI)
    if isinstance(changed, str):
        return Narrowing(
            scope, entries, (), f"the working tree's changes can't be listed: {changed}"
        )
    within = [path for path in changed if scope in guard.check_scope([path], declaration).names]
    if not within:
        return Narrowing(scope, entries, (), "nothing in it is changed against HEAD")
    others = [path for path in within if not _test_module(root, path)]
    if others:
        listed = ", ".join(others)
        return Narrowing(scope, entries, (), f"{listed} changed, and isn't an existing test module")
    return Narrowing(scope, entries, tuple(within), "the test modules changed against HEAD")


ON_CI = "on GitHub Actions, which runs every scope whole"
"""Why CI never narrows: its checkout has no change of its own, so anything listed there (a file a
step wrote, a line-ending difference) would narrow the scope by mistake (design D2, D6)."""


def narrowings(
    scopes: tuple[str, ...],
    declaration: guard.CheckPaths | None,
    root: Path,
    env: Mapping[str, str] = os.environ,
) -> tuple[Narrowing, ...]:
    """A Narrowing for each requested scope that narrows, in the scopes' order."""
    wanted = [scope for scope in scopes if scope in NARROWED_SCOPES]
    if not wanted or declaration is None:
        return ()
    changed = ON_CI if env.get("GITHUB_ACTIONS") == "true" else changed_paths(root)
    return tuple(narrowing(scope, declaration, changed, root) for scope in wanted)


def narrow_options(scopes: tuple[str, ...], plan: tuple[Narrowing, ...]) -> list[str]:
    """narrow_pytest's options for the plan: the modules each narrowed scope runs, the paths it
    narrows within, and every other requested scope, whose tests all still run (design D3)."""
    narrowed = [item for item in plan if item.modules]
    if not narrowed:
        return []
    names = {item.scope for item in narrowed}
    options: list[str] = []
    for item in narrowed:
        for entry in item.entries:
            options += [narrow_pytest.WITHIN, f"{item.scope}={entry}"]
        for module in item.modules:
            options += [narrow_pytest.OPTION, f"{item.scope}={module}"]
    for scope in scopes:
        if scope not in names:
            options += [narrow_pytest.BESIDE, scope]
    return options


PARALLEL = ["-n", "auto", "--dist", "worksteal"]
"""How the tests gate runs the suite: a worker per CPU, and an idle worker takes work from a busy
one, because a few tests wait for seconds while most take milliseconds (parallel-tests D1-D3)."""

DURATIONS = ["--durations=25"]
"""The tests gate prints its 25 slowest tests on every run, full or scoped, so a slowdown shows in
the log with its cause (spec: quality-check; shorten-slow-tests design D4)."""


LEG = "QUALITY_GATES_LEG"
"""Set to `true` by CI's coverage leg, under GitHub Actions only, to run coverage and the audit
(quality-gates design D3)."""

QUALITY_GATES = str(ROOT / "scripts" / "quality_gates.py")
OPENSPEC_GATE = str(ROOT / "scripts" / "openspec_pinned.py")
"""OpenSpec's strict validation at the version the guard pins on GitHub, read from guard.yml, so a
change the guard would refuse is refused here first (spec: openspec-gate; check-pinned-openspec)."""
BUNDLE_GATE = str(ROOT / "scripts" / "bundle_gate.py")
"""Refuses work that releases the bundle at pins that lag its components, against the same base
(spec: releases; bundle-stale-pins design D2): the safety net behind the release workflow's gate."""


def on_leg(env: Mapping[str, str]) -> bool:
    """Whether this run is CI's coverage leg. Set anywhere else, or to anything but `true`, the
    variable stops the check: it is not a way to measure coverage locally."""
    value = env.get(LEG, "")
    if value == "":
        return False
    if value != "true":
        sys.exit(
            f"check: {LEG}={value!r} isn't valid. Fix: unset it; CI's coverage leg sets it to true."
        )
    if env.get("GITHUB_ACTIONS") != "true":
        sys.exit(
            f"check: {LEG} is set, but this isn't GitHub Actions. Coverage and the dependency "
            f"audit run on CI's coverage leg only (quality-gates design D3). Fix: unset {LEG}."
        )
    return True


def coverage_report() -> Path:
    """Where the coverage leg's report goes: the runner's temporary directory."""
    folder = os.environ.get("RUNNER_TEMP", tempfile.gettempdir())
    return Path(folder) / "quality-gates-coverage.json"


DELIVERY = ".github/guard-delivery.json"
"""The files troupe-run/infrastructure delivers, written by its delivery with them."""


def delivered_python(root: Path) -> list[str]:
    """The delivered Python files, which ruff leaves to their source (spec: python-support;
    delivered-file-lists design D1). They're read on every run, never listed by hand, so a new
    one needs no edit here. No manifest means nothing is delivered; one that can't be read stops
    the check rather than counting as "nothing"."""
    path = root / DELIVERY
    fix = "It's written by infrastructure's delivery: fix it there, never by hand."
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        sys.exit(f"check: couldn't read {DELIVERY}: {error}. {fix}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        sys.exit(f"check: {DELIVERY} isn't valid JSON: {error}. {fix}")
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list) or not all(isinstance(name, str) for name in files):
        sys.exit(f"check: {DELIVERY} must be an object whose `files` is a list of paths. {fix}")
    return [name for name in files if name.endswith(".py")]


def ruff_gates(root: Path) -> list[tuple[str, list[str]]]:
    """Lint and format, leaving out the delivered Python the manifest lists (design D1)."""
    delivered = [arg for name in delivered_python(root) for arg in ("--extend-exclude", name)]
    return [
        ("ruff lint", [tool("ruff"), "check", *delivered, "."]),
        ("ruff format", [tool("ruff"), "format", "--check", *delivered, "."]),
    ]


def gates(
    scopes: tuple[str, ...] = (),
    base: str | None = None,
    leg: bool = False,
    root: Path = ROOT,
    shard: shard_pytest.Shard | None = None,
    plan: tuple[Narrowing, ...] = (),
    report: Path | None = None,
) -> list[tuple[str, list[str]]]:
    pytest = [tool("pytest"), *PARALLEL, *DURATIONS, *report_options(report)]
    if scopes:
        pytest += ["-m", guard.marker_expression(scopes), *narrow_options(scopes, plan)]
    if shard is not None:
        pytest += [shard_pytest.OPTION, str(shard)]
    measure = leg and not scopes and shard is None
    if measure:
        pytest += ["--cov", "--cov-report=", f"--cov-report=json:{coverage_report()}"]
    on_base = ["--base", base] if base else []
    steps = [
        *ruff_gates(root),
        ("mypy --strict", [tool("mypy")]),
        ("import contracts", [tool("lint-imports")]),
        ("complexity", [sys.executable, QUALITY_GATES, "complexity", *on_base]),
        ("size", [sys.executable, QUALITY_GATES, "size", *on_base]),
        ("bundle pins", [sys.executable, BUNDLE_GATE, *on_base]),
        ("openspec strict", [sys.executable, OPENSPEC_GATE]),
        ("tests", pytest),
    ]
    if measure:
        coverage = str(coverage_report())
        steps.append(
            ("coverage", [sys.executable, QUALITY_GATES, "coverage", "--coveragepy", coverage])
        )
    elif leg:
        note = "print('coverage not measured: the tests were scoped or sharded')"
        steps.append(("coverage", [sys.executable, "-c", note]))
    if leg:
        steps.append(("audit", [sys.executable, QUALITY_GATES, "audit", *on_base]))
    return steps


DELIVERY_SCOPE = "scripts"
"""The scope whose tests a delivery needs: every delivered Python file is repository tooling under
scripts/, and the scope already holds every test of it, so no list of tests can fall behind
(delivered-file-lists design D5)."""


def delivery_gates(root: Path = ROOT, report: Path | None = None) -> list[tuple[str, list[str]]]:
    """The checks for a delivery written over main (delivered-file-lists design D5)."""
    marker = guard.marker_expression((DELIVERY_SCOPE,))
    tests = [tool("pytest"), *PARALLEL, *DURATIONS, *report_options(report), "-m", marker]
    return [
        *ruff_gates(root),
        ("mypy --strict scripts", [tool("mypy"), "scripts"]),
        ("tests", tests),
    ]


def timing_report(folder: Path, env: Mapping[str, str] = os.environ) -> Path | None:
    """Where the tests gate writes its failure report: in folder, off GitHub Actions; None on it,
    so CI's legs and the merge queue run the tests exactly as before (rerun-timing-flakes D4)."""
    return None if env.get("GITHUB_ACTIONS") == "true" else folder / "timing-report.json"


def report_options(report: Path | None) -> list[str]:
    return [] if report is None else [timing_pytest.OPTION, str(report)]


TESTS_FAILED = 1
"""pytest's exit code when tests ran and some failed."""


@dataclass(frozen=True)
class Rerun:
    """The failed tests to re-run once: every failure was in a marked test (design D3)."""

    failures: tuple[timing_pytest.Failure, ...]
    """Each test's first failure, in the report's order."""

    @property
    def tests(self) -> tuple[str, ...]:
        return tuple(failure.test for failure in self.failures)


@dataclass(frozen=True)
class NoRerun:
    """Why nothing is re-run, and the gate fails at once."""

    reason: str


def _listed(names: Sequence[str]) -> str:
    return ", ".join(names)


def rerun_decision(code: int, report: timing_pytest.Report | str) -> Rerun | NoRerun:
    """Whether a failed tests gate re-runs, from pytest's exit code and its failure report (or why
    the report couldn't be read). Only failing tests, every one marked, re-run (design D3)."""
    if code != TESTS_FAILED:
        return NoRerun(f"pytest exited {code}, not with failing tests")
    if isinstance(report, str):
        return NoRerun(f"its failure report can't be read: {report}")
    if report.exitstatus != TESTS_FAILED:
        return NoRerun(f"its failure report says pytest exited {report.exitstatus}")
    if report.unattributed:
        return NoRerun(f"{_listed(report.unattributed)} failed to collect")
    if not report.failures:
        return NoRerun("pytest failed with no failing test to re-run")
    unmarked = sorted({failure.test for failure in report.failures if not failure.marked})
    if unmarked:
        verb = "isn't" if len(unmarked) == 1 else "aren't"
        return NoRerun(f"{_listed(unmarked)} {verb} marked timing_sensitive")
    first: dict[str, timing_pytest.Failure] = {}
    for failure in report.failures:
        first.setdefault(failure.test, failure)
    return Rerun(tuple(first.values()))


def rerun_command(tests: Sequence[str], report: Path) -> list[str]:
    """The re-run: only these tests, in one process, with no selection but their node ids, so
    every other plugin checks them as strictly as the first run did (design D3)."""
    return [tool("pytest"), "-n", "0", *report_options(report), *tests]


def failed_twice(failure: timing_pytest.Failure) -> str:
    """What to do about a marked test that failed again when re-run (design D3)."""
    head = f"check: {failure.test} failed twice, so it isn't a one-off."
    if failure.issue is not None:
        url = f"https://github.com/troupe-run/troupe/issues/{failure.issue}"
        return (
            f"{head} Fix it, or, if the code is right and the machine's load failed it, add "
            f"this failure to #{failure.issue}, which its marker names ({url})."
        )
    return (
        f"{head} Fix it, or, if the code is right and the machine's load failed it, file it as "
        f'flaky: `gh issue create -R troupe-run/troupe --project "troupe roadmap" --title '
        f'"Flaky: {failure.test}"`, and name the issue in its marker '
        "(`@pytest.mark.timing_sensitive(issue=<n>)`)."
    )


def entries(
    rerun: Rerun,
    scopes: tuple[str, ...],
    at: tuple[str, str, str],
    now: datetime,
) -> list[timing_reruns.Entry]:
    """The record's lines for a re-run that passed: one per test, at (branch, commit, worktree)."""
    branch, commit, worktree = at
    time = now.astimezone(UTC).isoformat(timespec="seconds")
    return [
        timing_reruns.Entry(
            time, branch, commit, worktree, failure.test, failure.issue, failure.failure, scopes
        )
        for failure in rerun.failures
    ]


def record(root: Path, rerun: Rerun, scopes: tuple[str, ...], now: datetime) -> Path:
    """Add a passing re-run to the clone's record; returns its path, or raises RecordError."""
    path = timing_reruns.record_path(root)
    branch, commit = timing_reruns.where(root)
    timing_reruns.append(path, entries(rerun, scopes, (branch, commit, str(root)), now))
    return path


def read_report(path: Path) -> timing_pytest.Report | str:
    try:
        return timing_pytest.read_report(path)
    except timing_pytest.ReportError as error:
        return str(error)


UNCHECKED_CODES = (
    "check: the catalogued-codes check didn't run in this check: protocol_guard makes it only on a "
    "full run that passes, the first run failed, and a re-run of node ids isn't a full run. CI's "
    "full run still makes it."
)
"""Said after a passing re-run in a full check (rerun-timing-flakes design D3)."""


def rerun_flakes(
    code: int, report: Path, cwd: Path, scopes: tuple[str, ...] = (), full: bool = False
) -> int:
    """After the tests gate failed with code: re-run its failed marked tests once, and the gate's
    code from that, 0 when they passed and were recorded (design D3, D5). full says the gate was
    a full run, whose catalogued-codes check the re-run can't make."""
    decision = rerun_decision(code, read_report(report))
    if isinstance(decision, NoRerun):
        print(f"check: nothing re-run: {decision.reason}", flush=True)
        return code
    listed = _listed(decision.tests)
    count = len(decision.tests)
    noun = "test" if count == 1 else "tests"
    print(
        f"check: {count} timing-sensitive {noun} failed; re-running only them, once: {listed}",
        flush=True,
    )
    again = report.with_name("timing-rerun.json")
    result = subprocess.run(rerun_command(decision.tests, again), cwd=cwd, check=False)
    if result.returncode != 0:
        second = read_report(again)
        failed = (
            {failure.test for failure in second.failures}
            if not isinstance(second, str)
            else set(decision.tests)
        )
        twice = [failure for failure in decision.failures if failure.test in failed]
        for failure in twice:
            print(failed_twice(failure), flush=True)
        if not twice:
            print(
                f"check: the re-run of {listed} failed (exit {result.returncode}) without a "
                "failing test, so the first failures stand",
                flush=True,
            )
        return result.returncode
    try:
        path = record(cwd, decision, scopes, datetime.now(UTC))
    except timing_reruns.RecordError as error:
        print(
            f"check: the re-run of {listed} passed, but couldn't be recorded: {error}. "
            "Fix that, then run the check again.",
            flush=True,
        )
        return 1
    print(
        f"check: {listed} failed once and passed when re-run, a timing flake: recorded in "
        f"{path} (read it with `uv run scripts/timing_reruns.py`)",
        flush=True,
    )
    if full:
        print(UNCHECKED_CODES, flush=True)
    return 0


def activate_git_hooks(root: Path) -> str | None:
    """Turn the repository's git hooks on by default (spec: development-workflow).

    Git never runs hooks from a fresh clone, so the project's own tooling turns them on. The
    logic lives in guard.py, next to the hooks it activates. The spec and the guard's source are in
    troupe-run/infrastructure, which delivers guard.py here.
    """
    if not (root / ".git").exists():
        return None  # not a git checkout (for example, an unpacked source archive)
    return guard.activate_hooks(root)


NO_TESTS_RAN = 5
"""pytest's exit code when it selected no tests, as `-m` does for a scope no test is tagged with."""


def run_gates(
    steps: list[tuple[str, list[str]]],
    cwd: Path,
    scopes: tuple[str, ...] = (),
    shard: shard_pytest.Shard | None = None,
    report: Path | None = None,
    full: bool = False,
) -> int:
    """Run each gate in turn, stopping at the first that fails. full says the tests gate runs the
    whole suite, so a passing re-run says the catalogued-codes check didn't run."""
    for label, command in steps:
        print(f"==> {label}", flush=True)
        started = time.monotonic()
        result = subprocess.run(command, cwd=cwd, check=False)
        elapsed = time.monotonic() - started
        if scopes and label == "tests" and result.returncode == NO_TESTS_RAN:
            # Safe: guard_pytest fails any test that reads a scope's paths untagged, so no tagged
            # tests means no test reads them (commit-check-paths design D8). An unscoped shard
            # that selects nothing still fails, as the full check does (windows-legs design D3).
            tags = " or ".join(f"`{name}`" for name in scopes)
            if shard is None:
                print(f"    no test is tagged {tags}, so there was nothing to test", flush=True)
            else:
                print(f"    no test tagged {tags} falls in shard {shard}", flush=True)
            continue
        code = result.returncode
        if code != 0 and label == "tests" and report is not None:
            code = rerun_flakes(code, report, cwd, scopes, full)
            elapsed = time.monotonic() - started
        if code != 0:
            print(f"check: {label} failed (exit {code}) after {elapsed:.1f}s", flush=True)
            return code
        print(f"    {label} passed in {elapsed:.1f}s", flush=True)
    print("check: all gates passed", flush=True)
    return 0


def declaration(root: Path) -> guard.CheckPaths | None:
    """check-paths.toml as the working tree has it; exits if it can't be read."""
    text = guard.read_working_tree(root)(guard.CHECK_PATHS)
    try:
        return None if text is None else guard.check_paths(text)
    except guard.CheckPathsError as error:
        sys.exit(f"check: {error.decision().text()}")


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--scope", action="append", default=[], help="a declared scope")
    parser.add_argument("--base", help="the commit the complexity and audit gates compare with")
    parser.add_argument(
        "--delivery",
        action="store_true",
        help="the checks for a delivery from troupe-run/infrastructure, written over main",
    )
    parser.add_argument(
        shard_pytest.OPTION, metavar="K/N", help="run only the tests in shard K of N"
    )
    args = parser.parse_args(argv)
    names = args.scope
    if args.delivery:
        if names or args.base or args.shard is not None:
            given = "--scope" if names else "--base" if args.base else shard_pytest.OPTION
            why = "runs its own gates on the working tree"
            if given == shard_pytest.OPTION:
                why += ", and a delivery's checks aren't split"
            sys.exit(
                f"check: --delivery {why}, so it takes no {given}. Fix: run "
                "`uv run scripts/check.py --delivery` alone."
            )
        requested_scopes([DELIVERY_SCOPE], declaration(root))
        with tempfile.TemporaryDirectory(prefix="check-") as folder:
            report = timing_report(Path(folder))
            return run_gates(delivery_gates(root, report), root, report=report)
    shard = None
    if args.shard is not None:
        try:
            shard = shard_pytest.parse_shard(args.shard)
        except shard_pytest.ShardError as error:
            sys.exit(f"check: {error}")
    scopes: tuple[str, ...] = ()
    plan: tuple[Narrowing, ...] = ()
    if names:
        declared = declaration(root)
        scopes = requested_scopes(names, declared)
        plan = narrowings(scopes, declared, root)
    activated = activate_git_hooks(root)
    if activated is not None:
        print(f"check: {activated}", flush=True)
    for item in plan:
        print(f"check: {item.describe()}", flush=True)
    leg = on_leg(os.environ)
    with tempfile.TemporaryDirectory(prefix="check-") as folder:
        report = timing_report(Path(folder))
        steps = gates(scopes, args.base, leg, root, shard, plan, report)
        return run_gates(steps, root, scopes, shard, report, not scopes and shard is None)


if __name__ == "__main__":
    sys.exit(main())
