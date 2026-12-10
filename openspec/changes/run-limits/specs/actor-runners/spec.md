## ADDED Requirements

### Requirement: Users can set the run limits, not only callers
Every limit the host uses except the maximum message and event sizes SHALL be settable by users, through the layers
the run-limits spec defines, so a run `troupe perform` starts is held to the user's values, not only a Python
caller's.

#### Scenario: A user's limit reaches the run
- **WHEN** an actor's config sets `runs.timeout` to `3h` and a person runs `troupe perform` on it
- **THEN** the host cancels that run only once it has gone on for three hours

#### Scenario: The protocol limits stay built-in
- **WHEN** an actor's run starts
- **THEN** its maximum message and event sizes are the defaults, recorded with source `default`

## MODIFIED Requirements

### Requirement: Runs have a time limit
A run SHALL be cancelled when it exceeds its run timeout, and its outcome SHALL be `timed-out` unless it produced a
`result` first. The error SHALL name the limit, its value, where it came from, and how to change it.

#### Scenario: Run exceeds its timeout
- **WHEN** a run is still going when its run timeout passes
- **THEN** the run is cancelled and the outcome is `timed-out` with an error naming the limit and its value
- **AND** the error's fix names `--timeout` and the `runs.timeout` config path, never an internal constant
