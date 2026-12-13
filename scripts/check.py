"""Run every quality gate, in order, stopping at the first failure.

Usage: uv run scripts/check.py [--scope NAME ...] [--shard K/N] [--base REV]
       uv run scripts/check.py --delivery

With --scope, every gate still runs, but the tests narrow to those marked with any of the scopes
declared in scripts/check-paths.toml. The guard passes scopes when a commit stages only paths
they cover (spec: quality-check; troupe-run/infrastructure commit-check-paths design D8).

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
have that version; on GitHub Actions it leaves that to the guard job (spec: quality-check;
check-pinned-openspec design D4, D6). It needs Node (npx) or the pinned OpenSpec on PATH.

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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(sys.executable).parent
sys.path.insert(0, str(ROOT / "scripts"))
import guard  # noqa: E402  (scripts/guard.py reads the declaration and activates the hooks)
import shard_pytest  # noqa: E402  (the one place the --shard form lives)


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
change the guard would refuse is refused here first (spec: quality-check; check-pinned-openspec)."""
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
) -> list[tuple[str, list[str]]]:
    pytest = [tool("pytest"), *PARALLEL, *DURATIONS]
    if scopes:
        pytest += ["-m", guard.marker_expression(scopes)]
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
        report = str(coverage_report())
        steps.append(
            ("coverage", [sys.executable, QUALITY_GATES, "coverage", "--coveragepy", report])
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


def delivery_gates(root: Path = ROOT) -> list[tuple[str, list[str]]]:
    """The checks for a delivery written over main (delivered-file-lists design D5)."""
    marker = guard.marker_expression((DELIVERY_SCOPE,))
    return [
        *ruff_gates(root),
        ("mypy --strict scripts", [tool("mypy"), "scripts"]),
        ("tests", [tool("pytest"), *PARALLEL, *DURATIONS, "-m", marker]),
    ]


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
) -> int:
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
        if result.returncode != 0:
            code = result.returncode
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
        return run_gates(delivery_gates(root), root)
    shard = None
    if args.shard is not None:
        try:
            shard = shard_pytest.parse_shard(args.shard)
        except shard_pytest.ShardError as error:
            sys.exit(f"check: {error}")
    scopes: tuple[str, ...] = ()
    if names:
        scopes = requested_scopes(names, declaration(root))
    activated = activate_git_hooks(root)
    if activated is not None:
        print(f"check: {activated}", flush=True)
    steps = gates(scopes, args.base, on_leg(os.environ), root, shard)
    return run_gates(steps, root, scopes, shard)


if __name__ == "__main__":
    sys.exit(main())
