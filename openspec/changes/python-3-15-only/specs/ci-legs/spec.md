# Spec Delta

## MODIFIED Requirements

### Requirement: CI runs each Windows Python's tests as two shards
CI SHALL run each Windows leg as two jobs per supported Python, one for each shard of 2, named for the OS, the Python
and the shard. Each shard job SHALL run every gate the leg ran before, on the same base. Linux and macOS legs SHALL
stay one job per Python. With one supported Python, that's four check jobs. The required `check` SHALL judge the
shard jobs as legs.

#### Scenario: A full check on a pull request
- **WHEN** a pull request that's ready for review needs the full check
- **THEN** CI runs `check (windows-latest, Python 3.15, shard 1/2)` and `… shard 2/2`, beside one Linux and one
  macOS leg for 3.15

#### Scenario: One shard fails
- **WHEN** every leg passes but one Windows shard fails a test
- **THEN** `check` fails

#### Scenario: A scoped run
- **WHEN** a pull request changes only the docs, so the legs run `--scope docs`
- **THEN** each Windows shard job runs its shard of the `docs` tests
