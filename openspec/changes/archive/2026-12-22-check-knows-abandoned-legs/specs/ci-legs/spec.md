## MODIFIED Requirements

### Requirement: One required check reports for every leg
CI SHALL report one check named `check` on every pull request that's ready for review, every merge group and every
push to `main`. It SHALL pass when every leg passed, or when every leg was skipped because the changed paths needed no
check or the merge queue had passed the commit. It SHALL fail when any leg failed, was cancelled or was abandoned, and
when the legs were skipped for any other reason. A legs result GitHub isn't known to report SHALL fail `check`, naming
it and the known results.

#### Scenario: Every leg passes
- **WHEN** every leg runs and passes
- **THEN** `check` passes

#### Scenario: One leg fails
- **WHEN** every leg runs and one fails
- **THEN** `check` fails

#### Scenario: The legs are skipped because nothing needs checking
- **WHEN** the changed paths are all skipped, and so every leg is skipped
- **THEN** `check` passes

#### Scenario: The legs are skipped without that answer
- **WHEN** every leg is skipped, but the answer wasn't that nothing needs checking
- **THEN** `check` fails, saying the legs were skipped without a reason to skip them

#### Scenario: A merge group's legs pass
- **WHEN** every leg runs the full check on a merge group's commit and passes
- **THEN** `check` passes on that commit

#### Scenario: A push to main the merge queue passed
- **WHEN** every leg is skipped on a push to `main` because the merge queue passed that commit
- **THEN** `check` passes

#### Scenario: A leg never got a runner
- **WHEN** GitHub gives the legs' result as `abandoned` or `cancelled`
- **THEN** `check` fails, saying the legs named above as having no runner aren't test failures, and not that the
  result is unknown

#### Scenario: A legs result GitHub isn't known to report
- **WHEN** the legs' result is `timed_out`, or any value outside success, failure, cancelled, skipped and abandoned
- **THEN** `check` fails, naming the value and the known results

#### Scenario: An empty legs result
- **WHEN** the legs' result is empty
- **THEN** `check` fails, saying it was given none
