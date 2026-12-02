## MODIFIED Requirements

### Requirement: The check runs the tests in parallel
`scripts/check.py` SHALL run the tests across several worker processes on Linux, macOS and Windows: one for each CPU
it may use, unless `PYTEST_XDIST_AUTO_NUM_WORKERS` names a count, which it then uses. A CI leg MAY set that count
above the runner's CPUs, where its tests mostly wait on processes and files. A scoped check SHALL run its tests the
same way. The tests gate SHALL pass or fail on the same results as a run in one process, with the same summary of
failures.

#### Scenario: The full check on a machine with several CPUs
- **WHEN** a developer runs `uv run scripts/check.py` on a machine that lets it use 4 CPUs, with
  `PYTEST_XDIST_AUTO_NUM_WORKERS` unset
- **THEN** the tests run in 4 worker processes, and the check passes only if every test passes

#### Scenario: A worker count the environment names
- **WHEN** the check runs with `PYTEST_XDIST_AUTO_NUM_WORKERS=8` on a runner with 4 CPUs
- **THEN** the tests run in 8 worker processes, and the check passes only if every test passes

#### Scenario: A scoped check
- **WHEN** a developer runs `uv run scripts/check.py --scope docs`
- **THEN** only the tests tagged `docs` run, across the worker processes

#### Scenario: A failing test in a parallel run
- **WHEN** one test fails while the check runs the tests in parallel
- **THEN** the tests gate fails, the check stops naming that gate, and pytest's summary names the failing test

#### Scenario: A scope with no tagged tests in a parallel run
- **WHEN** a scoped check runs in parallel, every other gate passes, and no test carries the scope's tag
- **THEN** the check passes and says no test is tagged with that scope
