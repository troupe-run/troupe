# Design

## Context

`scripts/python_versions.py` (python-version-bounds) already makes the root `requires-python` the one decision and
fails `scripts/check.py` when a member's bound, either workflow's matrix, `.python-version`, ruff's target or mypy's
version disagrees. The README's "Python 3.X to 3.Y" is checked by `scripts/tests/workspace/unit/test_install_docs.py`,
and the install page's by core's `test_user_docs_pages.py`. The single-version pins (the coverage leg's `include`, the
mutation and dependency-report jobs' `python-version: "3.15"`) are checked by nothing.

## Goals / Non-Goals

**Goals:** support exactly 3.14 and 3.15; make every place that names versions fail the check when it moves alone;
enforce "current − 1" as a two-version window; write the rule down; delete what only existed for 3.12 and 3.13.

**Non-goals:** upgrading any dependency (the lock changes only what the narrower range needs); changing what the
coverage leg measures; moving troupe-run/infrastructure's CI (a follow-up issue there, D8).

## Decisions

### D1. The rule is enforced as a two-version window

The check fails when the bound allows anything but two minor versions. It can't know which CPython is "current"
without the network, and it doesn't need to: the October change is a person's trigger, and the window stops that
change from adding the new version without dropping the oldest (or the reverse). The message names
`contributing/releasing.md`, where the rule is written. The window lives in `problems()`, not `parse_bound()`, so
`scripts/on.py` and the flake campaign still read any well-formed bound, and the tests that build three-version
bounds to test other properties still can.

*Alternative:* a hard-coded "3.14 and 3.15". Rejected: next October would need a code edit as well as the bound.

### D2. One checker names every place

The docs checks move into `python_versions.problems()`: the README and the install page must hold
`Python {lowest} to {highest}`. The two separate checks (one in the scripts suite, one in core's docs tests) are
removed, so one file lists every place that names versions, and one test can move each alone. The wording stays
"3.14 to 3.15": it reads correctly for two versions and needs no doc rewording next year.

The agreement test (`test_each_place_moved_alone_is_named`) is parametrized over every place: the root bound, a
member's bound, each matrix, the coverage leg, a single-version workflow pin, `.python-version`, ruff, mypy, the
README and the install page. Each case edits that one place in a copy of the real files and asserts the check names
that file. Changing the bound alone is covered by the same test (every other place then disagrees).

### D3. Single-version workflow pins must be supported

Every `python-version: "3.X"` in `.github/workflows/*.yml`, and every `python: "3.X"` in a matrix's `include`, must be
a supported version. "Supported", not "the highest": the coverage leg and the mutation job choose the highest today
for their own reasons (quality-gates design D3), and the spec shouldn't take that choice from them. A
`python-version: ${{ ... }}` expression isn't a literal and is skipped.

### D4. Scripts the runner's own python3 runs stay 3.12-compatible

Several scripts run as `python3 scripts/<name>.py` on `ubuntu-latest` (Ubuntu 24.04, Python 3.12) before uv is set
up: `queue_passed`, `check_range`, `check_result`, `mutation_pr`, `mutation_run`, `release_check_report`,
`release_notes`, `release_tags` and the modules they import. They're CI tooling, not troupe, so troupe's support
range doesn't apply to them. Ruff's `per-file-target-version` keeps them at `py312`, so pyupgrade never rewrites them
into 3.14-only syntax and ruff reports 3.13+ syntax there. mypy has one `python_version` for the run, so a 3.13+
standard-library call in them would not be caught; that gap is named in the files' docstrings, which already say
"Python 3.12+".

*Alternative:* run them with `uv run` after setup-uv. Rejected here: it adds setup steps to jobs that run before
anything is installed, for a risk no change has hit.

### D5. The lock is re-resolved for the range only

`uv lock` (no `--upgrade`) re-locks with every package at its locked version; only `requires-python`, the resolution
markers and the 3.12/3.13 wheels drop. The lock is diffed by package (names and versions from `[[package]]`) against
main's: no version may change. If uv must change one, it's named in the PR.

### D6. What goes, and what stays

Goes:
- `platform_processes_shared.py`'s no-`waitid` branch (macOS on 3.12), and its 3.13 comment.
- `test_cli.py`'s `sys.version_info >= (3, 14)` branch: the warning is always expected.
- `flake_hunt.py`'s `getattr(os, "process_cpu_count", None)`: it's always there.
- Explanations by 3.12 in tests' comments and docstrings: the warm-up and mistralrs tests' "python.org's 3.12" (the
  tests still accept the refusal, since Homebrew's Pythons on macOS 27 refuse too), the mistralrs runner's message
  and error-schema description, and the README's mention of python.org's 3.12.

Stays, with the 3.12 reasoning reworded:
- The fakes' `pause()` (sleep until `time.monotonic` says the time has passed). It holds under any clock, and its
  unit test is renamed from "as coarse as Windows on 3.12" to what it checks: a coarse monotonic clock.
- The plugin SDK's own path matcher. `PurePath.full_match` (3.13) is now available, but it matches case-insensitively
  on Windows paths, and the matcher shares one language with the Glob tool. Only the docstring's 3.13 reason goes.
- `guard.py`'s note on cp1252: Windows' default encoding is still cp1252 on 3.14.
- `contributing/event-store.md`'s benchmark, which records the Python it was measured on.

### D7. Ruff's pyupgrade applies

With `target-version = "py314"`, ruff reports 105 UP037 quoted annotations (3.14 evaluates annotations lazily) and
one UP036 outdated version block (D6's `test_cli.py`). `ruff check --fix` unquotes the annotations; the version block
is removed by hand. The full check (mypy strict, the import contracts, the tests on 3.14) is the verification.

### D8. troupe-run/infrastructure follows

Infrastructure's CI tests the guard on "every version troupe supports" (`["3.12", "3.13", "3.14", "3.15"]`). A
follow-up issue there, on the roadmap board, moves it to 3.14 and 3.15 once this merges; until then it tests two
extra versions, which is harmless.

## Risks / Trade-offs

- **A dependency without 3.14 wheels on a platform.** 3.14 and 3.15 already run in CI on every OS, so nothing new
  is needed; the lock only drops wheels.
- **macOS CI's mistralrs refusal path may no longer run** if setup-uv picks uv-managed Pythons for 3.14 and 3.15. The
  tests accept both outcomes, and the refusal stays covered by its unit tests.
- **Breaking release of every component.** Intended (pre-1.0 rule): the `requires-python` commit is `feat!:` with a
  `BREAKING CHANGE:` footer.
