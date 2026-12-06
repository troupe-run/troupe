# Tasks

## 1. pytest's `--shard` (D1, D2, D4)

- [x] 1.1 Add `scripts/shard_pytest.py` with `parse_shard`, the `--shard` option, its `UsageError` for a malformed
  value, and the selection by SHA-256 of the node id. Register it with `-p shard_pytest` in `pyproject.toml`'s
  `addopts`. Verify with unit tests: `parse_shard` accepts `1/1`, `1/2` and `2/2`, and refuses `0/2`, `3/2`, `2`,
  `a/b`, `1/0`, `-1/2` and `1/2/3`, each naming the value and the form. A Hypothesis property over generated node ids
  and N from 1 to 8 checks that each id falls in exactly one shard, and that its shard is the same across calls.
- [x] 1.2 Integration test with pytester or a subprocess: a small suite run with `--shard 1/2` and with `--shard 2/2`
  runs disjoint sets whose union is the whole suite, the same under `-n 2` as in one process, and the summary counts
  the rest as deselected. `--shard 2` fails before any test runs, naming `2`. Verify: the tests pass.
- [x] 1.3 In `protocol_guard._is_full_run`, treat `shard` as selecting. Verify: a test beside
  `test_protocol_guard_workers.py` shows that a run with `--shard 1/2`, which raises no codes, passes, and the existing
  full-run test still fails when a code is missing.

## 2. check.py's `--shard` (D3)

- [x] 2.1 Add `--shard` to `scripts/check.py`. Validate it with `parse_shard` before any gate, append it to the tests
  gate, refuse it with `--delivery`, and add a pass message for a scoped shard that selects nothing. Update the module
  docstring. Verify with unit tests in `scripts/tests/unit/`: `gates(..., shard=...)` puts `--shard 1/2` in the tests
  command only, a bad value exits before the first gate naming the value, `--delivery --shard 1/2` exits naming
  `--shard`, a scoped shard's exit 5 passes with the "falls in shard" message, and an unscoped shard's exit 5 fails.
- [x] 2.2 Document re-running one CI shard locally (`uv run scripts/check.py --shard 2/2`, or `uv run pytest --shard
  2/2`) in `contributing/testing.md`'s Windows CI section. Verify: the docs tests pass.

## 3. CI's Windows shards (D5)

- [x] 3.1 In `.github/workflows/ci.yml`, add the `shard` dimension, the excludes, the job name, `--shard` on the
  Windows step, and the install step's condition (unsharded or shard `1/`). Keep `timeout-minutes` at 45 for Windows for
  now. Update the comments. Verify: `test_ci_workflow.py` passes after updating `INSTALL_CONDITION`, the coverage-leg
  test and the broken-copy cases, and a new test shows that each OS and Python has either one unsharded leg or exactly
  shards `1/N` to `N/N`, that only Windows is sharded, and that a broken copy missing `2/2` is named.
- [ ] 3.2 Run the full `scripts/check.py` locally through the slot, commit and open the draft PR. Verify: the check
  passes and the commit lands.

## 4. Measure, then lower the Windows limit (D1, D6)

- [ ] 4.1 After the PR is marked ready, read each Windows shard job's time, pytest wall clock and `kinds:` sums from the
  ready run (and the merge-queue run when it runs), and post them on #683 next to the 28-leg baseline. Verify: each
  shard's summed time is within 15% of half the leg's, or the imbalance is raised with the owner.
- [ ] 4.2 If no shard job took more than 22 minutes, set `timeout-minutes: 30` for every leg, and update its comment,
  `pyproject.toml`'s stall-limit comment and `STALL_LIMIT_CEILING`'s docstring in
  `scripts/tests/unit/test_check_parallel_unit.py`. Otherwise keep 45 and ask the owner. Verify:
  `test_ci_workflow.py` and `test_check_parallel_unit.py` pass, and the next CI run's legs run with a 30-minute
  limit.

## Workflow follow-up

- Archive the change on the branch once Claude's review of the last push is clean, then request the queue.
- After the merge, comment on #683 with the PR and the archived change, and check that it closed and its card says Done.
