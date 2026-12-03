## ADDED Requirements

### Requirement: A stand-in server stays quiet about a client's reset and fails the test on any other error
Every pytest run SHALL give each socketserver-based stand-in server a handler for its request errors, unless the
server's class defines its own. A client resetting, aborting or breaking its connection SHALL print nothing. Any
other error a request handler raises SHALL fail the test running when it was raised, at its teardown, naming the
server, the client, the error and its traceback.

#### Scenario: A client resets its connection
- **WHEN** a test's stand-in HTTP server is reading a request and the client closes the connection with a reset
- **THEN** the test passes, and the run's output has no "Exception occurred during processing of request" and no
  traceback

#### Scenario: A client aborts the connection or the server writes to a closed one
- **WHEN** a stand-in's handler raises `ConnectionAbortedError` or `BrokenPipeError`
- **THEN** the test passes and nothing is printed

#### Scenario: A handler fails for another reason
- **WHEN** a stand-in's handler raises `ValueError` while a test runs, and the test itself passes
- **THEN** the test fails at teardown, naming the server's class, the client's address, `ValueError` and its
  traceback

#### Scenario: An error after the last test
- **WHEN** a stand-in's handler raises an error that isn't a client's reset after the last test has finished
- **THEN** the run fails, naming the error

#### Scenario: A server with its own handler
- **WHEN** a stand-in's server class defines `handle_error` itself
- **THEN** its own handler runs, and the run adds nothing to it

## MODIFIED Requirements

### Requirement: The scripts have a scope that leaves out the check and the guard
troupe SHALL declare a scope `scripts` covering `scripts/tests/**` and each other file under `scripts/` by its exact
path, except `scripts/check.py`, `scripts/guard.py`, `scripts/guard_pytest.py`, `scripts/kinds_pytest.py`,
`scripts/quiet_servers_pytest.py` and `scripts/check-paths.toml`, which SHALL be in no scope. A file added under
`scripts/` SHALL be in no scope until it is declared.

#### Scenario: A commit that changes a script and its tests
- **WHEN** a commit stages only `scripts/flake_hunt.py` and `scripts/tests/integration/test_flake_hunt.py`
- **THEN** the commit guard runs `scripts/check.py --scope scripts`
- **AND** every gate runs, and the only tests that run are those in the scripts suite

#### Scenario: A commit that changes the check or the guard
- **WHEN** a commit stages `scripts/check.py`, `scripts/guard.py`, `scripts/guard_pytest.py`,
  `scripts/kinds_pytest.py` or `scripts/quiet_servers_pytest.py`
- **THEN** the commit guard runs the full check

#### Scenario: A new script
- **WHEN** a commit adds `scripts/new_tool.py` and the declaration doesn't name it
- **THEN** the commit guard runs the full check
