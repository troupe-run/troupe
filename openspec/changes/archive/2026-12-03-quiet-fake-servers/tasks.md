# Tasks

## 1. Tests first

- [x] 1.1 `scripts/tests/integration/test_quiet_servers_pytest_runs.py` runs pytest in a subprocess (pytester) on
      a project loading only `quiet_servers_pytest`, with one test per scenario: a real reset by the client (zero
      linger) passes with no "Exception occurred during processing of request" and no traceback in the output;
      handlers raising `ConnectionAbortedError` and `BrokenPipeError` pass quietly; a handler raising `ValueError`
      fails the passing test at teardown, naming the server class, the client address, `ValueError` and the
      traceback; an error raised after the last test fails the run (in one process and under `-n 2`); a server class
      with its own `handle_error` keeps it. Verify: the reset and `ValueError` tests fail without the plugin loaded
      (the first shows socketserver's traceback, the second passes).
- [x] 1.2 Unit tests in `scripts/tests/unit/test_quiet_servers_pytest.py` for the classification: exactly the three
      client errors are quiet, and `ConnectionRefusedError`, `TimeoutError`, `OSError` and `ValueError` are not.
      Verify: `uv run pytest scripts/tests/unit/test_quiet_servers_pytest.py` passes.

## 2. The plugin

- [x] 2.1 `scripts/quiet_servers_pytest.py` (standard library and pytest only) installs `handle_error` on
      `socketserver.BaseServer` at configure and restores it at unconfigure, records other errors with the running
      test's node id, fails the test at its teardown report, and fails the session for leftovers, through
      `workeroutput` under xdist (design D2–D4). Verify: the tests from 1.1 and 1.2 pass.
- [x] 2.2 `pyproject.toml` loads it for every run (`-p quiet_servers_pytest`). Verify: the runner-anthropic,
      runner-openai, runner-ollama and scripts suites pass, and their output has no "Exception occurred during
      processing of request".

## 3. Declarations and docs

- [x] 3.1 `scripts/check-paths.toml`'s comment names the plugin among files in no scope, and
      `contributing/quality-gates.md` describes it beside `kinds_pytest`. Verify: `uv run scripts/check.py` passes
      (full check: a file in no scope changed).

## Workflow follow-up

- Draft PR closing #632; after the review is clean, mark ready, and confirm the Windows leg's log has no
  "Exception occurred during processing of request".
- Archive on the branch before merging.
