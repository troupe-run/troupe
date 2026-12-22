# Proposal

## Why

GitHub gives troupe's `check` job a legs result of `abandoned` when a matrix leg never got a runner, and
`scripts/check_result.py` refuses it as an unknown value: "the legs' result `abandoned` isn't one of success, failure,
cancelled, skipped". troupe#889 dropped out of the merge queue twice on 2026-12-22 this way (merge-group runs
[50931727440](https://github.com/troupe-run/troupe/actions/runs/50931727440) and
[50935861235](https://github.com/troupe-run/troupe/actions/runs/50935861235)), as troupe#789 did in run 49677478414.
troupe-run/infrastructure#581 gave every aggregate one list of known results and one sentence for each in the delivered
`scripts/runner_capacity.py` (infrastructure change `know-abandoned-legs`, design D5). `check_result.py` is troupe's
own file, so this change moves it onto them (troupe#892).

## What Changes

- `scripts/check_result.py` imports the delivered `scripts/runner_capacity.py` and drops its own `RESULTS`. It keeps
  its `success` and `skipped` rules, and every other legs result fails with `runner_capacity.result_problem`'s
  sentence, so `abandoned` and `cancelled` say a leg named above never got a runner, `failure` points at the failing
  leg's own check, and any value GitHub isn't known to report (`timed_out`, `neutral`, an empty one) is still refused,
  named, with the known list.
- Its tests cover `abandoned`, `cancelled`, `failure`, `timed_out` and an empty value.

## Capabilities

### New Capabilities

### Modified Capabilities
- `ci-legs`: "One required check reports for every leg" says what `check` says when the legs didn't pass, `abandoned`
  included, and that a result GitHub isn't known to report is refused, named.

## Impact

- `scripts/check_result.py` and its unit tests (`scripts/tests/unit/test_check_result.py`).
- `check_result.py` now needs `runner_capacity.py` beside it. CI's `check` job checks out the whole repository, and
  `uv run --no-config --no-project` puts the script's directory on the path, so nothing in `ci.yml` changes.
- The words come from infrastructure; a change to them arrives by delivery, and runs the full check (the delivered file
  isn't in `check-paths.toml`'s `scripts` scope), which runs these tests.
