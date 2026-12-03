# Proposal

## Why

A passing run's log can carry a traceback. In merge-queue run 47106651203, the Windows job passed 9186 tests and
failed none, yet its log showed three of socketserver's "Exception occurred during processing of request ...
ConnectionResetError" tracebacks. The owner read the job as flaky (#632). These come from `BaseServer.handle_error`'s
default, which prints whenever a handler raises. A test's stand-in HTTP server hits it when the client it serves
resets the connection, which is expected and harmless, especially on Windows.

The same default has the opposite fault too. A handler that fails for a real reason only prints. The test then
passes as if the stand-in had answered, unless that fake happens to check for itself (only the fake Ollama does,
since #301).

## What Changes

- A pytest plugin, `scripts/quiet_servers_pytest.py`, is loaded on every test run through `addopts`, like
  `kinds_pytest`. For the whole run it gives every socketserver server (the `http.server` stand-ins included)
  this `handle_error`:
  - A client resetting, aborting or breaking the connection (`ConnectionResetError`, `ConnectionAbortedError`,
    `BrokenPipeError`) is ignored, and nothing is printed.
  - Any other exception a handler raises is kept, and fails the test that was running when it was raised, at its
    teardown. The failure names the server class, the client's address, the exception and its traceback. One raised
    after the last test fails the session.
- A server class that defines its own `handle_error` keeps it. That covers the fake Ollama's, which already ignores
  resets and raises other errors when the fake stops.
- No fake changes. The four stand-ins built on `http.server` (the Anthropic, OpenAI and Ollama runners' fakes, and
  the scripts suite's local package index) are covered without importing anything. So is any new one, which is
  what keeps this from coming back.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: a new requirement, that a test's stand-in server stays quiet about a client's reset and fails the
  test on any other error. The scripts-scope requirement lists the new plugin among the files in no scope, beside
  `kinds_pytest.py`, since every run loads it.

## Impact

- New `scripts/quiet_servers_pytest.py`, and its tests under `scripts/tests/`.
- `pyproject.toml`'s pytest `addopts` gains `-p quiet_servers_pytest`.
- `contributing/quality-gates.md` describes the plugin beside `kinds_pytest`.
- No production code and no plugin package changes. Plugins' tests import nothing new, so the import contracts and
  plugins' independence are untouched.
