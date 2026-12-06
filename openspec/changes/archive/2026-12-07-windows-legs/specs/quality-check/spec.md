# Spec Delta: quality-check

## ADDED Requirements

### Requirement: The check can run one shard of the tests
`scripts/check.py` and pytest SHALL accept `--shard K/N`. With it, every gate SHALL run as without it, and the tests
gate SHALL run only the collected tests in shard K of N. A test's shard SHALL depend only on its node id, so it's the
same on every OS, Python, process and run, and shards 1 to N SHALL together run every collected test exactly once.
`--shard` SHALL combine with `--scope`. Without `--shard`, the check SHALL run as before.

#### Scenario: Two shards of the full suite
- **WHEN** CI runs `uv run scripts/check.py --shard 1/2` and `uv run scripts/check.py --shard 2/2` on the same commit
- **THEN** every collected test runs in exactly one of the two runs, and each run's other gates run as in the full
  check

#### Scenario: The same test on another machine
- **WHEN** a developer runs pytest with `--shard 2/2` on macOS, and CI ran the same commit with `--shard 2/2` on
  Windows
- **THEN** both runs select the same tests

#### Scenario: A shard of a scope
- **WHEN** a developer runs `uv run scripts/check.py --scope docs --shard 1/2`
- **THEN** only the tests tagged `docs` that fall in shard 1 of 2 run

#### Scenario: A shard of a scope with no tests in it
- **WHEN** `scripts/check.py --scope docs --shard 2/2` runs, every other gate passes, and none of the tests tagged
  `docs` falls in shard 2 of 2
- **THEN** the check passes and says no test tagged `docs` falls in shard 2/2

#### Scenario: A shard of the full suite with no tests in it
- **WHEN** `scripts/check.py --shard 2/2` runs without `--scope` and the shard selects no tests
- **THEN** the tests gate fails, as the full check does when it collects no tests

### Requirement: A malformed shard is refused before any gate runs
`scripts/check.py` and pytest SHALL refuse a `--shard` value that isn't two whole numbers `K/N` with 1 ≤ K ≤ N,
before running any gate or test. The refusal SHALL name the value and the form. `scripts/check.py --delivery` SHALL
refuse `--shard`, since a delivery's checks aren't split.

#### Scenario: A shard past the count
- **WHEN** a developer runs `uv run scripts/check.py --shard 3/2`
- **THEN** the check fails without running any gate, naming `3/2` and the form `K/N` with 1 ≤ K ≤ N

#### Scenario: A shard that isn't a fraction
- **WHEN** a developer runs pytest with `--shard 2`
- **THEN** pytest fails before running any test, naming `2` and the form `K/N`

#### Scenario: A delivery check with a shard
- **WHEN** a developer runs `uv run scripts/check.py --delivery --shard 1/2`
- **THEN** the check fails without running any gate, saying a delivery's checks aren't split

### Requirement: CI runs each Windows Python's tests as two shards
CI SHALL run each Windows leg as two jobs per supported Python, one for each shard of 2, named for the OS, the Python
and the shard. Each shard job SHALL run every gate the leg ran before, on the same base. Linux and macOS legs SHALL
stay one job per Python. The required `check` SHALL judge the shard jobs as legs.

#### Scenario: A full check on a pull request
- **WHEN** a pull request that's ready for review needs the full check
- **THEN** CI runs `check (windows-latest, Python 3.14, shard 1/2)`, `… shard 2/2`, and the same two for 3.15,
  beside one Linux and one macOS leg per Python

#### Scenario: One shard fails
- **WHEN** every leg passes but one Windows shard fails a test
- **THEN** `check` fails

#### Scenario: A scoped run
- **WHEN** a pull request changes only the docs, so the legs run `--scope docs`
- **THEN** each Windows shard job runs its shard of the `docs` tests

## MODIFIED Requirements

### Requirement: A full run checks every catalogued code was raised, however it is split
A full pytest run (every test path, with no `-k`, `-m`, `--lf`, `--deselect` or `--shard`) SHALL fail when a
catalogued error or notice code was never constructed by troupe's own source, and SHALL name each such code. The check
SHALL consider every code raised in any worker process, and SHALL run once per run, never in each worker.

#### Scenario: Codes raised in different workers
- **WHEN** a full parallel run passes, and each catalogued code is raised by troupe's source in some worker, but no
  single worker raises them all
- **THEN** the run passes

#### Scenario: A code no worker raised
- **WHEN** a full parallel run passes its tests, and no worker's tests make troupe's source raise one catalogued code
- **THEN** the run fails once, naming that code as unexercised

#### Scenario: A partial run
- **WHEN** a run selects tests with `-k`, `-m`, `--lf`, `--deselect` or `--shard`, in one process or in parallel
- **THEN** the run does not check which codes were raised
