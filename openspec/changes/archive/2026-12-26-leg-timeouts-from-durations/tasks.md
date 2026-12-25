# Tasks

## 1. Leg limits in one place

- [x] 1.1 In `.github/workflows/ci.yml`, add the `limits` matrix dimension, anchored as `&leg-limits`, with Linux 30,
  macOS 45 and Windows 45. Set the legs' `timeout-minutes` to `${{ fromJSON(matrix.limits)[matrix.os] }}`. Replace
  the timeout comment with the rule, each OS's measured range and the date (2026-12-25) (design D1). Verify: the
  workflow tests pass. The repository has no workflow linter, so GitHub accepting the expression is checked on the
  PR's ready run (the note after 4.1).
- [x] 1.2 Add tests to `scripts/tests/unit/test_ci_workflow.py` that pin the single source, with a broken copy for
  each (design D5): every leg's timeout comes from the expression, every OS has a limit that's a whole multiple of 5,
  the report step has the same object, and it runs before the decision, unless the legs were skipped, with
  `continue-on-error`. Verify: the new tests pass, and each broken copy is named.

## 2. The leg-time report

- [x] 2.1 Write `scripts/leg_times.py` (design D2-D4): read the attempt's jobs with `gh`, keep the legs that got a
  runner, and write the summary table to `GITHUB_STEP_SUMMARY` and a warning for each leg over 2/3 of its limit.
  Every read or input problem becomes a warning, and the script exits 0. Verify: `mypy --strict` and ruff pass on it.
- [x] 2.2 Unit tests in `scripts/tests/unit/test_leg_times.py`, with a fake `gh`, covering each spec scenario:
  every leg well within its limit (summary only), a leg over 2/3 (the warning text), exactly 2/3 (no warning), a leg
  cancelled at its limit, a never-started leg left out, a `gh` failure, JSON that isn't jobs, malformed `LEG_LIMITS`,
  and a leg whose OS has no limit. Each exits 0. Verify: the tests pass.
- [x] 2.3 Add the "How long each leg took" step to the `check` job, before "The legs' result", with `LEG_LIMITS:
  *leg-limits`, `if: ${{ !cancelled() && needs.check-legs.result != 'skipped' }}` and `continue-on-error: true`.
  Verify: the workflow tests from 1.2 pass.

## 3. Keep the comments true

- [x] 3.1 Update `pyproject.toml`'s `faulthandler_timeout` comment with the current slowest test and shard times and
  the new limits. Verify: the numbers match #951's measurements comment.
- [x] 3.2 Look for any other text that states the legs' 30-minute limit or their old durations (`grep` for
  "30-minute", "30 minutes", "timeout-minutes" in `contributing/`, `docs/`, `scripts/` and `openspec/specs/`), and
  bring each one up to date. Verify: the grep shows only true statements.

## 4. Verify

- [x] 4.1 Run the full `uv run scripts/check.py` (with the troupe slot). Verify: it passes.

The PR's ready run, which comes after the archive, shows `check`'s summary listing every leg with its time and limit.
That's checked before the PR is queued, and the PR body records it.
