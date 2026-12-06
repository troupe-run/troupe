# Proposal: split each Windows check leg into two shards

## Why

troupe's Windows `check` legs are CI's slowest: 18.9 to 31.9 minutes over 28 passing full legs on 2026-12-06, so
the Windows limit was raised to 45 minutes to stop slow runners cancelling passing runs (#684). Each leg runs the
whole suite on a 4-vCPU runner whose 4 xdist workers are 95–96% busy, so its wall clock is the summed test time ÷ 4,
and the runner's speed scales all of it. More workers was measured slower (#605). The 24 consistently slowest tests
are only 15% of the summed time, so trimming them can't bring the leg far down. Splitting each Windows leg's tests
over two jobs halves it: about 18 minutes on the slowest runner seen and 14.5 at the median, which lets the Windows
limit come back to 30 minutes like the other OSes (#683; measurements in
[#683's comment](https://github.com/troupe-run/troupe/issues/683#issuecomment-7456998562); owner decision
2026-12-06: two shards per Windows Python, selected by a stable hash of the node id, install check on the first).

## What Changes

- `scripts/check.py --shard K/N` runs every gate as before, and runs only the tests in shard K of N. A test's shard
  comes from a stable hash of its pytest node id, so it's the same on every OS, Python, process and run, and needs no
  stored durations. A malformed `--shard` is refused before any gate runs, naming the value and the form.
- pytest takes the same `--shard K/N` through a plugin loaded for every run, so a shard can be re-run on its own
  locally. Without `--shard`, nothing changes.
- A shard is a partial run: the protocol guard doesn't check that every catalogued code was raised, the way it
  already skips `-k`, `-m`, `--lf` and `--deselect`. The Linux and macOS legs still run the full suite and check it.
- CI's Windows legs become two jobs per Python, `check (windows-latest, Python 3.x, shard 1/2)` and `… 2/2`. Linux
  and macOS legs are unchanged. The required `check` aggregates the shards like any other leg. The install check runs
  on shard 1 only, so each OS and Python still installs once.
- The Windows `timeout-minutes` comes back from 45 to 30, the same as Linux and macOS, once CI's shard times confirm
  the projection. The stall-limit comment in `pyproject.toml` and the job-room bound its test reads are updated to
  match.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: the check gains `--shard`, a shard counts as a partial run for the catalogued-code check, and CI
  runs each Windows Python's tests as two shards under the one required `check`.
- `installation`: where a leg is split into shards, its install check runs on the first shard only, so each
  platform and Python still installs once.

## Impact

- `scripts/check.py` (the `--shard` argument and its validation), a new pytest plugin under `scripts/` registered in
  `pyproject.toml`'s `addopts`, `packages/troupe/tests/protocol_guard.py` (a shard isn't a full run).
- `.github/workflows/ci.yml`: the `check-legs` matrix, job name, the Windows check step, the install-check
  condition and `timeout-minutes`. `scripts/tests/unit/test_ci_workflow.py` follows.
- `pyproject.toml`'s stall-limit comment and `scripts/tests/unit/test_check_parallel_unit.py`'s job-room bound.
- CI: 8 legs per full run instead of 6, against the Free plan's 20 concurrent jobs. Windows minutes aren't billed on
  a public repository. Lint, mypy and the other fast gates run on both shards (about 40 s each).
- No new dependency.
