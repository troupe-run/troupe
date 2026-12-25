# Proposal

## Why

Every CI check leg has `timeout-minutes: 30`, and the suite has outgrown it unevenly (troupe-run/troupe#951). Passing
macOS legs now take 24 to 29.4 minutes, against 15 to 21 on 2026-12-04, which is about 3 minutes more each week. On
2026-12-25 one macOS leg hit 30 minutes in "Install check" after its tests had passed. That merge group failed
`check`, and the queue dropped troupe#946 as `failed_checks`. The Windows shards reach 26.9 minutes, and Linux reaches
17.3. The comment next to the timeout still gives three-week-old numbers ("Linux and macOS took 8-21"), and nothing
says when a leg is getting close to its limit. The measurements are in
[#951's comment](https://github.com/troupe-run/troupe/issues/951#issuecomment-8067283685).

## What Changes

- Each OS's legs get their own limit, set by one stated rule: **at least 1.5 times the slowest passing leg of the
  last two weeks, rounded up to 5 minutes**. Measured on 2026-12-25, that gives Linux 30 (slowest 17.3), macOS 45
  (29.6) and Windows 45 (26.9, per shard). The limits are written in one place in `ci.yml`. The comment next to them
  states the rule, each OS's measured range and the date it was measured.
- The required `check` job reports how long each leg that ran took, against its limit, in its step summary. For any
  leg over 2/3 of its limit, it also adds a warning annotation saying that the rule says to raise the leg's limit or
  shard it, for example "check (macos-latest, Python 3.15) took 31.2 of 45 min (69%)". It never changes whether
  `check` passes. 2/3 is 1/1.5, so the warning fires exactly when a leg outgrows the rule's headroom.
- `pyproject.toml`'s `faulthandler_timeout` comment is brought up to date with the measured test times and the new
  limits.
- Not in this change: re-queueing a merge-group pull request whose leg passed its tests but then hit its limit. That
  logic lives in the capacity re-run and auto-merge workflows, which are delivered from troupe-run/infrastructure. It's
  troupe-run/infrastructure#682, which is part of #951.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ci-legs`: each OS's legs have their own limit, set by the stated rule, and `check` reports each leg's time
  against its limit, warning when a leg passes 2/3 of it, without changing its outcome.

## Impact

- `.github/workflows/ci.yml`: the legs' `timeout-minutes` come from per-OS limits in one place, with the rule and
  the measurements beside them. The `check` job gets a new step that reports leg times.
- `scripts/leg_times.py` (new, standard library and `gh` only): reads the run's jobs and writes the report and the
  warnings, and its unit tests.
- `scripts/tests/unit/test_ci_workflow.py`: pins that every leg's limit comes from the one place, that every OS has a
  limit, and that the report step can't change `check`'s outcome.
- `pyproject.toml`: comment only. `scripts/tests/unit/test_check_parallel_unit.py`: the stall ceiling's docstring, which
  gave the old 30-minute room.
- A hung leg now runs up to 45 minutes on macOS and Windows before it's cancelled, instead of 30.
  `faulthandler_timeout` still prints a stuck test's stack after 300 s.
