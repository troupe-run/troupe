# Proposal

## Why

The full check has outgrown its limits (troupe-run/troupe#587). Locally it takes about 760 s at the owner's 6 workers,
against the guard's 900 s stopgap (troupe-run/infrastructure#445) and a 450 s target. On CI, a Windows leg's tests take
about 40 minutes against a 45-minute job timeout, which was raised 20 → 30 → 45 to fit. The owner decided on 2026-12-02
that the timeouts go no higher, and that this change brings them back down once the suite is faster.

Profiling (2026-12-02) found that the suite is bound by git processes and waiting, not by CPU. A full run starts about
65,000 git processes in the test processes and makes about 66,000 fsyncs. Even at 10 workers, the workers are idle
about half the time. Windows costs about 3.6 times Linux per worker, and the git-heavy tests cost 7 times as much there.
Per command, troupe itself is modest: 2 git processes for status, 11 for config set, 13 for approve, 44 for a perform
of one step. Most of the volume comes from what the tests do. For example, the flows matrix's 48 tests read a
performance's state 3,250 times, and some tests build a fresh repository for each example where a template copy
would do.

## What Changes

- **The flows matrix does less of the same work, and keeps every claim.** It judges and rehearses each distinct
  follow-up once per state, not once per message that suggests it, and reports every message that suggested a
  failing one. Moving tests to cheaper layers is the test-layer audit's own change, `test-layers` (owner,
  2026-12-02).
- **A load flake is fixed.** Three worktree tests counted every notice perform sends, so a `workspace.waiting` sent
  on a loaded machine (#402) failed them. They now leave it out.
- **CI's legs can run more workers than CPUs where the tests mostly wait.** `scripts/check.py` already honours
  `PYTEST_XDIST_AUTO_NUM_WORKERS`. The spec now says so. The Windows legs were measured above their CPUs, and with
  Defender's settings logged. Neither helped (design D3), so the legs keep one worker per CPU.
- **The timeouts come down** (moved to the `test-layers` change, whose PR closes #587). Once CI shows the new times,
  ci.yml's check-legs timeout is lowered to fit with headroom, with a comment citing #587, and so is the stall-limit
  comment in pyproject.toml. The guard's `CHECK_TIMEOUT_SECONDS` lives in troupe-run/infrastructure, so this change
  lists its new value for an infrastructure follow-up. - **No production caching** (owner, 2026-12-02). Two repeats
  within one command were found: the merge-in-progress check runs once per config directory, and a settling command
  reads the runs twice. They're noted for a separate issue, where the fix would compute once per command and pass it
  down. They're out of scope here.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: the check runs one worker per CPU unless `PYTEST_XDIST_AUTO_NUM_WORKERS` names a count, which a CI
  leg may set above its CPU count. The stall limit's requirement doesn't change: the lower timeout must still clear it
  by more than the suite takes.

## Impact

- Tests: `packages/troupe/tests/integration/test_flows_matrix.py`, the `test_flows_*.py` files,
  `packages/troupe-vcs-git/tests/integration/test_git_state_cache.py` and
  `packages/troupe/tests/integration/test_config_merge_files.py`, plus shared helpers (`gitrepo.py`, `runtesting.py`,
  `flowtesting.py`).
- CI: `.github/workflows/ci.yml` (the Windows worker count, a Defender report step, and the check-legs timeout), and
  the stall-limit comment in `pyproject.toml`.
- Infrastructure follow-up: the guard's `CHECK_TIMEOUT_SECONDS` (troupe-run/infrastructure), lowered from its 900 s
  stopgap.
- No change to troupe's own code or behaviour.
