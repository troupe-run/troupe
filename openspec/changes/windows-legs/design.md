# Design: split each Windows check leg into two shards

## Context

See proposal.md for why. What shapes the approach:

- `scripts/check.py` runs the gates in order. Its tests gate is `pytest -n auto --dist worksteal --durations=25`,
  plus `-m <scopes>` for a scoped check, plus coverage on the Linux 3.15 leg. On Windows CI that's 4 workers on 4 vCPUs,
  95–96% busy (28 legs, 2026-12-06). #605 measured 6 and 8 workers as slower.
- Plugins load from `pyproject.toml`'s `addopts` (`-p protocol_guard`, `-p guard_pytest`, `-p kinds_pytest`, ...).
  `scripts/` is on pytest's `pythonpath`.
- `protocol_guard._is_full_run` decides whether a run must have raised every catalogued code. It treats `-k`, `-m`,
  `--lf` and `--deselect` as partial.
- `.github/workflows/ci.yml`'s `check-legs` matrix is `os × python`, plus `include` for the coverage leg. The Windows
  check step is PowerShell and splits `CHECK_ARGS` itself. The install-check step runs when
  `needs.changes.outputs['check-args'] == ''`. `scripts/tests/unit/test_ci_workflow.py` pins all of these.
- The required `check` judges `needs.check-legs.result`, so any number of matrix jobs aggregate with no change.

## Goals / Non-Goals

**Goals:**
- Each Windows Python's tests split over two jobs, each under 20 minutes on the slowest runner seen.
- A shard can be reproduced locally with the same `--shard K/N`.
- No test can be dropped by the split: a missing shard in the matrix, or a selection that isn't a partition, fails a
  test.

**Non-Goals:**
- Sharding Linux or macOS (their legs are 11 and 22 minutes).
- Balancing shards by measured durations.
- Skipping the fast gates (lint, mypy, contracts, complexity, size, bundle pins) on shard 2. They cost about 40 s, and
  every leg keeps running every gate.
- Trimming the slowest tests (option B in #683; not chosen).

## Decisions

**D1. A test's shard is the SHA-256 of its node id, modulo N.** `int.from_bytes(sha256(nodeid.encode()).digest()[:8])
% N`, plus one, is the test's shard. pytest node ids use `/` on every OS, so Windows and macOS agree, and a test's shard
doesn't move when other tests are added or removed. Each parametrized case has its own node id, so the 10 slow
`test_config_matrix` cases spread over both shards.
- *Alternative: pytest-split with a committed durations file.* It balances better, but the file goes stale as tests
  change, and it adds a dependency. Rejected (owner decision, 2026-12-06).
- *Alternative: by package or by kind.* Integration is 5,950 s against 945 s of unit tests, and core's suite is most
  of the integration time, so neither split is near half. Rejected.
- *Alternative: by index in collection order.* It balances counts exactly, but a test's shard changes whenever an
  earlier test is added, so a shard failure on CI doesn't reproduce on a later commit. Rejected.
- *Alternative: Python's `hash()`.* It's salted per process (`PYTHONHASHSEED`), so xdist workers would disagree.
  Rejected.

A hash split is only balanced on average. With about 10,400 tests and a tail of 20–110 s tests, the expected
difference between the two shards' summed time is a few hundred worker-seconds, about a minute of wall clock. Task 4
measures it on CI. If one shard is more than 15% over half, raise it with the owner rather than tuning in code.

**D2. One pytest plugin, `scripts/shard_pytest.py`, owns the option and the selection.** Loaded with `-p
shard_pytest` in `addopts`, so plain `uv run pytest --shard 1/2` works and check.py only passes the option through.
- `pytest_addoption` adds `--shard` (dest `shard`, default `None`).
- `pytest_configure` parses it and raises `pytest.UsageError` for anything but `K/N` with whole numbers 1 ≤ K ≤ N,
  naming the value and the form. A parse function, `parse_shard(text) -> Shard`, is the one place the form lives.
  check.py calls it too.
- `pytest_collection_modifyitems` (`trylast`) keeps the items in this shard and reports the rest through
  `config.hook.pytest_deselected`, so the summary says how many were deselected. It runs identically in every xdist
  worker, so their collections agree.
- *Alternative: an environment variable.* It would be a second input form, and the rule is one named place.
  Rejected.

**D3. check.py validates `--shard` before any gate, and passes it to pytest.** `--shard` is parsed with
`parse_shard` in `main`, and a bad value exits before the first gate (ruff), naming the value and the form. The tests
gate gets `--shard K/N` appended. `--delivery` refuses `--shard`, the same way it refuses `--scope` and `--base`. When a
scoped shard selects nothing (exit 5), the check passes and says no test tagged with the scopes falls in that shard.
An unscoped shard that selects nothing fails, as the full check does.

**D4. A shard is a partial run for the protocol guard.** `_is_full_run` adds `shard` to the options it treats as
selecting. The Linux and macOS legs still run the whole suite and check every code. Windows no longer checks that
every code was raised in one run. The codes are raised by platform-independent core code, and the check is about
whether the tests exercise each code's schema, not about the platform.

**D5. The matrix gets a `shard` dimension, and excludes leave Windows with two shards and the rest with none.**

```yaml
matrix:
  os: [ubuntu-latest, macos-latest, windows-latest]
  python: ["3.14", "3.15"]
  shard: ["", "1/2", "2/2"]
  exclude:
    - {os: windows-latest, shard: ""}
    - {os: ubuntu-latest, shard: "1/2"}
    - {os: ubuntu-latest, shard: "2/2"}
    - {os: macos-latest, shard: "1/2"}
    - {os: macos-latest, shard: "2/2"}
  include:
    - {os: ubuntu-latest, python: "3.15", gates: true}
```

The name is `check (${{ matrix.os }}, Python ${{ matrix.python }}${{ matrix.shard && format(', shard {0}',
matrix.shard) || '' }})`, so the Linux and macOS legs keep their names. The Windows step appends `--shard` and
`matrix.shard` to its arguments when the shard is set. The install step's condition gains
`&& (matrix.shard == '' || startsWith(matrix.shard, '1/'))`, so it runs on the unsharded legs and on
  shard 1.

A test in `test_ci_workflow.py` reads the matrix and checks that, for each OS and Python, the shards are either `""`
alone or exactly `1/N` to `N/N` for one N. A shard missing from the matrix would otherwise drop its tests silently.
- *Alternative: list every leg in `include` and drop the cross product.* It's explicit but 8 entries long, and adding
  a Python means editing 4 of them. Rejected.

**D6. The Windows limit comes back to 30 minutes once CI confirms it.** `timeout-minutes` becomes a plain 30 for every
leg, with the comment updated to cite #683's measurements and the shard times measured here. The stall-limit comment in
`pyproject.toml` (which cites the 45-minute timeout and a 29-minute leg) and `STALL_LIMIT_CEILING`'s docstring follow.
If any shard job on this PR's ready run or its merge-queue run takes more than 22 minutes, keep 45 and raise it with
the owner instead.

## Risks / Trade-offs

- [The hash puts more slow tests in one shard] → Measured on CI (task 4). The hash is fixed, so it doesn't drift from
  run to run. It shifts only as tests are added, and the `--durations` output on each shard shows it.
- [8 legs instead of 6 against the Free plan's 20 concurrent jobs] → A merge-queue run and two PR runs now use 30 jobs,
  so the third waits for a runner. That's queueing, not failure. `runner_capacity.py` already names a leg that never
  got a runner and re-runs it.
- [A shard job can pass while the other is cancelled] → `check` already fails when any leg fails or is cancelled.
- [Windows no longer checks every catalogued code in one run] → The 4 unsharded legs still do, on every full run.
- [A matrix edit drops a shard] → D5's test fails.

## Migration Plan

One PR. The plugin and check.py come first, tested locally. Then ci.yml with 45 minutes kept, and the PR's ready run
and merge-queue run measure the shard times. Then the 30-minute limit, if D6's bound holds. Rollback is reverting the
PR.
