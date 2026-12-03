## ADDED Requirements

### Requirement: `check` names a leg that never got a runner
When any leg didn't pass, `check` SHALL name each leg GitHub couldn't get a runner for as "no runner (GitHub
capacity), not a test failure", with what happens next, before it decides, using the script delivered from
troupe-run/infrastructure. Naming SHALL NOT change whether `check` passes. A leg that ran and failed SHALL NOT be named.

#### Scenario: A leg never gets a runner on a pull request
- **WHEN** a pull request's macOS leg is cancelled because GitHub couldn't get it a runner, and every other leg passes
- **THEN** `check` fails with an error naming that leg as runner capacity, not a test failure, and saying the run is
  re-run automatically, and the delivered re-run workflow re-runs the run

#### Scenario: A leg never gets a runner in the merge queue
- **WHEN** a merge group's leg never gets a runner
- **THEN** `check` fails with an error naming that leg as runner capacity and giving the command to re-queue the pull
  request

#### Scenario: A leg fails its tests
- **WHEN** a leg runs and fails
- **THEN** `check` fails, and names no leg as runner capacity

#### Scenario: Every leg passes
- **WHEN** every leg passes, or every leg is skipped
- **THEN** `check` doesn't look for never-started legs
