# Design

## Context

`check-legs` is one matrix job: Linux and macOS run unsharded, and Windows runs shards 1/2 and 2/2. All of them share
`timeout-minutes: 30`. The required `check` job `needs` the legs. It has `actions: read` for the run's jobs, and it
already runs a step that names legs that never got a runner (`scripts/runner_capacity.py`, delivered from
troupe-run/infrastructure) before `scripts/check_result.py` decides. `ci.yml`, `check_result.py` and their tests are
troupe's own: neither file is listed in `.github/guard-delivery.json`.

Measured on 2026-12-25 ([#951](https://github.com/troupe-run/troupe/issues/951#issuecomment-8067283685)):

- The macOS leg is almost entirely its tests: 27:54 of a 28:57 leg, on 3 xdist workers.
- 23% of macOS legs since 2026-12-23 never got a runner. No Linux or Windows leg missed one.

The owner chose per-OS limits over sharding macOS, because sharding would double the demand on that scarce pool. They
also chose a warning that doesn't fail `check` (coordinator decisions, 2026-12-25).

## Goals / Non-Goals

**Goals:**

- Every leg's limit follows one rule that a reader can check against the numbers written beside it.
- A leg outgrowing that rule shows in the run that measured it, before the leg is cancelled.

**Non-Goals:**

- Re-queueing a merge-group pull request whose leg passed its tests but hit its limit: troupe-run/infrastructure#682.
- Making the suite faster, or sharding macOS. The warning says when the limit next needs to move. Sharding becomes
  worth it only if the macOS pool stops being scarce.
- Limits for jobs other than the check legs. Each of them uses under 2/3 of its limit (the slowest is mutation, at
  46 of 75 minutes). Most of them are delivered from troupe-run/infrastructure.

## Decisions

### D1. The limits are one JSON mapping, anchored in the legs' matrix and read by `check`

The legs' matrix gets one more dimension, `limits`, with a single value: a JSON object from OS to minutes, marked with
a YAML anchor (`&leg-limits`). Each leg sets `timeout-minutes: ${{ fromJSON(matrix.limits)[matrix.os] }}`. The
`check` job's report step takes the same object through `*leg-limits` in its `env`. So the limits are written once,
and the report can't disagree with what cancelled a leg. The rule and the measured ranges sit in the comment above
the anchor.

A dimension with one value doesn't multiply the jobs. The leg's `name:` is explicit, so the names don't change, and
the existing `include` and `exclude` entries still match, because they don't mention `limits`.

Alternatives:

- Per-OS `include` entries setting `timeout`. These are readable, but `check` can't see a leg's matrix values, so the
  report would need a second copy of the limits, kept in step by a test.
- `check` parses `ci.yml`. That needs PyYAML in a job that runs scripts with `--no-project`, and it would read the
  checked-out file rather than the limits that applied to the run.
- Workflow-level `env`. It isn't available to `timeout-minutes`.

GitHub Actions accepts YAML anchors, and `claude-review.yml` already uses them. PyYAML resolves them, so the
workflow tests see the same value in both places.

### D2. The report is a new script, `scripts/leg_times.py`, run before `check` decides

It uses the standard library and `gh` only, like `runner_capacity.py`, and is called the same way:
`uv run --no-config --no-project --python 3.15 scripts/leg_times.py --repository … --run-id … --attempt …`, with the
limits in `LEG_LIMITS`. It reads `actions/runs/<id>/attempts/<n>/jobs`. It counts a job as a leg when its name starts
with `check (`. It finds the leg's OS as the first word inside the parentheses, and its time as `completed_at` minus
`started_at`.

A job with no started step never got a runner. Its `started_at` is when it was queued, so the report leaves it out,
and `runner_capacity.py` names it.

The step runs when the legs weren't skipped, so it covers a run whose legs failed or were cancelled. A leg cancelled
at its limit is the case the report most needs to show. It's ordered before "The legs' result".

### D3. The report can't change `check`'s outcome

The script exits 0 whatever it finds or fails to read: a `gh` error, JSON that isn't the expected shape, malformed
`LEG_LIMITS`, or a leg whose OS has no limit. Each of these becomes a warning that names what was wrong. The step also
has `continue-on-error: true`, so even a crash in the script can't fail `check`.

This is a report, not a gate. A malformed limits value would already have stopped the legs, through
`fromJSON(...)[matrix.os]`, and a leg with no limit is caught by the workflow test (D5). So a warning loses nothing.

### D4. The output: a summary line for every leg, a warning only over 2/3

The step summary gets a table with each leg's name, its minutes to one decimal place, its limit and the percentage of
the limit used. That gives the next person who applies the rule the measurement it needs.

Each leg over 2/3 gets a `::warning title=Leg near its limit::` line, for example: `check (macos-latest, Python 3.15)
took 31.2 of 45 min (69%): over 2/3 of its limit, so by ci.yml's rule raise the limit to at least 1.5 times the
slowest passing leg, or shard the leg`.

The threshold is "over 2/3" (`minutes * 3 > limit * 2`), worked out in exact arithmetic on seconds, so a leg at
exactly 30:00 of 45 doesn't warn.

### D5. The workflow tests pin the single source

`test_ci_workflow.py` gains these checks:

- Every leg's `timeout-minutes` is the `fromJSON(matrix.limits)[matrix.os]` expression.
- `limits` has exactly one value, a JSON object with a positive whole number of minutes, each a multiple of 5, for
  every OS in the matrix.
- The `check` job's report step has the same object, runs before the decision, runs unless the legs were skipped,
  and has `continue-on-error: true`.

Each check gets a broken copy that shows it fails, as the file's other checks do.

## Risks / Trade-offs

- [A hang on macOS or Windows takes 45 minutes to cancel, not 30] → faulthandler still dumps a stuck test's stack at
  300 s, so the cause is named as soon as before. Only the runner time is longer.
- [The macOS leg grows about 3 minutes a week] → the warning starts at 30 minutes, which recent runs nearly reach
  (29.6 on 2026-12-12, 29.4 on 2026-12-25). The warning is the signal to move the limit again. At this rate the slowest macOS leg reaches 45 minutes
  in about 5 weeks (early February 2027). By then the choice is a 50-minute limit by the rule, sharding (if macOS
  runners allow it), or a faster suite. The PR body says so.
- [Annotations are easy to miss] → the warning also shows on the run's summary page, and in the `check` job's
  annotations, which the merge queue's run links to. Whoever next applies the rule reads the summary table.
- [GitHub's job times include setup] → that's what `timeout-minutes` counts too, so the report measures the same
  thing as the limit.

## Migration Plan

This is a single PR. Its own ready run is the first to report leg times. Rolling back means reverting the commit.
