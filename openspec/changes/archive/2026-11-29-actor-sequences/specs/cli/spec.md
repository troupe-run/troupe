## REMOVED Requirements

### Requirement: Perform's exit code follows the run's outcome
**Reason**: A performance can now fail though its last run succeeded, so perform's exit code follows the performance's
outcome, and approve exits the same way when it carries a flow on (owner, 2026-11-29). The requirement moves to the
performances spec, as "Perform's exit code follows the performance's outcome", with every scenario it had.
**Migration**: None for a run that fails, is cancelled or waits. A run that succeeded in a performance that failed,
as when its changes couldn't be captured, now exits 1 instead of 0.

## MODIFIED Requirements

### Requirement: Diff, accept and discard commands
The CLI SHALL offer `troupe diff <run>`, `troupe accept <run>` and `troupe discard <run>`, each calling the core
through the client protocol and naming the run by id or unique prefix. `troupe diff` SHALL write the diff to standard
output exactly as captured, and SHALL take `--json`. `troupe accept` and `troupe discard` SHALL take `--reason` and
`--rehearse`.

#### Scenario: A diff to pipe
- **WHEN** a person runs `troupe diff <run>` for a run with pending changes
- **THEN** standard output is the captured diff byte for byte, and `git apply --check` accepts it at the base commit

#### Scenario: A diff as JSON
- **WHEN** a person runs `troupe diff <run> --json`
- **THEN** standard output is one JSON document that validates against the `diff` result schema

#### Scenario: Accept
- **WHEN** a person runs `troupe accept <run> --reason "looks right"`
- **THEN** the run's changes are in the working tree, and standard output names the run and the files changed

#### Scenario: Rehearsing an accept
- **WHEN** a person runs `troupe accept <run> --rehearse` and the diff applies cleanly
- **THEN** it exits with the "would change" code and names the files it would change, and nothing changes

#### Scenario: A conflicting accept
- **WHEN** a person runs `troupe accept <run>` and the diff doesn't apply cleanly
- **THEN** it exits non-zero with `run.changes-conflict`, and standard error names the files, the diff's reference,
  the worktree's path, and how to look at the diff with `troupe diff`
