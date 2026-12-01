# Proposal

## Why

troupe supports Python 3.12 to 3.15 today: a 12-leg CI matrix, and code that targets 3.12. On 2026-12-01 the owner
adopted a support rule ([#593](https://github.com/troupe-run/troupe/issues/593)): troupe supports the current CPython
release and the one before it ("current − 1"), which today is 3.14 and 3.15. `uv tool install` fetches a supported
Python for anyone who doesn't have one, so users lose nothing; CI halves its legs; and the code can target 3.14. Two
versions, not one, because a fresh x.0 has early bugs and current − 1 is the fallback.

## What Changes

- **BREAKING: the supported versions become 3.14 and 3.15.** `requires-python = ">=3.14,<3.16"` in the root and all
  fifteen workspace members, and `uv.lock` re-locked for the narrower range only (no dependency upgrades). Installing
  or syncing troupe on 3.12 or 3.13 is refused. Before 1.0 a breaking change bumps every component's minor version.
- **CI** tests `["3.14", "3.15"]` on Linux, macOS and Windows (6 legs, from 12), and so does the release install
  check. The coverage leg stays Linux, Python 3.15.
- **The lowest supported version moves to 3.14:** `.python-version`, ruff's `target-version` (`py314`) and mypy's
  `python_version`. Ruff's pyupgrade rules then apply: 105 quoted annotations (UP037) are unquoted, since 3.14
  defers annotations.
- **The rule is enforced.** The version check (`scripts/python_versions.py`, run by `scripts/check.py`) also fails when
  the bound allows anything but exactly two minor versions, naming the rule and where it's written. Every
  `python-version:` a workflow pins (the mutation and dependency-report jobs) must name a supported version.
- **One check for every place that names the versions.** The README's and the install page's "Python 3.X to 3.Y"
  are checked by the same version check, instead of by two tests in two suites. A new test moves each place alone
  (root bound, a member's bound, each matrix, the coverage leg, the pin, ruff, mypy, each doc) and shows the check
  fails naming it.
- **The rule is written down** in `contributing/releasing.md`, next to the pre-1.0 policy: each October one change
  adds the new CPython and drops the oldest, as a plain breaking change before 1.0.
- **Compatibility code for 3.12 and 3.13 goes:** the test helper's no-`waitid` branch (macOS on 3.12), the
  `sys.version_info >= (3, 14)` branch in the CLI tests, the flake hunt's `getattr(os, "process_cpu_count")`, and
  comments and docs that explain behaviour by 3.12 or 3.13 (the coarse Windows clock, python.org's 3.12 on macOS).
- **Docs** that name versions: the README, the install page, `contributing/flake-hunt.md`, the flake-hunt
  Dockerfile's default, the mistralrs runner's README, and `openspec/config.yaml`'s stack line.

Not changed here: troupe-run/infrastructure's CI tests the guard on troupe's versions (3.12 to 3.15). A follow-up
issue there moves it once this merges, since the guard runs from troupe's `scripts/`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `python-support`: adds the current − 1 rule (the bound allows exactly two versions), the docs and single-version
  workflow pins joining the versions the check keeps in step.
- `installation`: the install page's Python versions scenario names 3.14 to 3.15.

## Impact

- **Files:** the 16 `pyproject.toml` files, `uv.lock`, `.python-version`, `.github/workflows/ci.yml` and
  `release-install-check.yml`, `scripts/python_versions.py` and its tests, `scripts/tests/workspace/unit/
  test_install_docs.py`, `packages/troupe/tests/unit/test_user_docs_pages.py`, ~50 source and test files for UP037,
  the compatibility code above, and the docs above.
- **Users:** anyone on 3.12 or 3.13 gets a refusal naming the bound; `uv tool install` with uv-managed Pythons picks
  3.14 or 3.15 by itself.
- **CI:** 6 check legs instead of 12; the required `check` job reports for them as before.
- **Files delivered from troupe-run/infrastructure, and scripts run by the runner's own `python3`** (Ubuntu 24.04's
  is 3.12), stay 3.12-compatible: they aren't troupe, and ruff keeps targeting 3.12 for them, from a list the check
  derives (design D4).
