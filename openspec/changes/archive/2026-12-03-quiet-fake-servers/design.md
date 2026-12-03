# Design

## Context

Four test stand-ins serve HTTP from a thread of the test's own process, each on `http.server.ThreadingHTTPServer`:

- `plugins/runner-anthropic/tests/fake_messages.py` and `plugins/runner-openai/tests/fake_endpoint.py`
  (`FakeEndpoint`), which build the stdlib class directly.
- `plugins/runner-ollama/tests/fake_ollama.py` (`FakeOllama`), whose `_Server` subclass already overrides
  `handle_error`: it ignores any `ConnectionError`, keeps every other error, and raises the first from `stop()`
  (#301). `integration/test_ollama_fake.py` pins both halves.
- `scripts/tests/local_index.py` (`serving`), the install check's package index, which builds the stdlib class
  directly.

`plugins/runner-claude-code/tools/capture_claude.py` also runs `http.server` servers. It's a tool a developer runs by
hand against the real `claude`, not a test, and its output isn't a test log, so it's left alone.

`socketserver.BaseServer.handle_error` prints "Exception occurred during processing of request from ..." and the
traceback to stderr whenever a handler raises. Nothing else happens, so the test's outcome doesn't change. A reset
from the client is common on Windows, where closing a socket with unread data resets it (WinError 10054), and the
runners' clients often close a stream early on purpose.

## Goals / Non-Goals

**Goals:**

- A passing run's log carries no traceback from a client resetting, aborting or breaking a stand-in's connection.
- Any other error in a stand-in's handler fails a test, not just prints.
- A stand-in added later gets the same behaviour without anyone remembering to.

**Non-Goals:**

- Changing what any fake answers, or how a runner handles a reset.
- Stand-ins in child processes (none is built on socketserver today), and `capture_claude.py`.

## Decisions

### D1. One run-wide pytest plugin, not a helper the fakes import

The options were:

1. **A shared helper the fakes import**, such as a test module in `troupe-plugin-sdk`. There's no test-helper module
   there today, and adding one would put test-only code in the SDK's public package, which plugins depend on at run
   time. Each plugin's tests also stay self-contained so the plugin can move to its own repository (plugins/README.md).
2. **The same small override in each fake**, plus a test that scans the repository for socketserver servers and
   fails on one without it. The override gets copied four times, and the scan has to reach every package's tests from
   the scripts suite. That widens that suite's reach in `check-paths.toml`, and a static scan can be fooled by an
   alias or a factory.
3. **A pytest plugin loaded on every run**, as `kinds_pytest` and `protocol_guard` are. It sets
   `socketserver.BaseServer.handle_error` for the run. Every server that doesn't define its own gets it, the fakes
   import nothing, and a new fake is covered whatever it's called.

We chose 3. It's one place, and it can't be forgotten. It also turns a handler's real failure into a failed test,
which options 1 and 2 could only do with each fake's cooperation (as `FakeOllama.stop()` does).

The cost is that a plugin moved to its own repository loses it, as it loses `kinds_pytest`. The plugin is
standard library plus pytest, so that repository can load it too.

### D2. Installed on `BaseServer`, so a class's own `handle_error` wins

`pytest_configure` replaces `socketserver.BaseServer.handle_error`, and `pytest_unconfigure` puts the original back.
Ordinary method lookup does the rest. A subclass that defines `handle_error` (the fake Ollama's `_Server`) keeps its
own, and a test that patches one server instance's method still works. The fake Ollama's override stays: its tests
pin it, and it already behaves the same way.

### D3. A client's errors are exactly three

`ConnectionResetError`, `ConnectionAbortedError` and `BrokenPipeError`: the peer reset, the local stack aborted the
connection (Windows' WinError 10053), or a write found it closed. These are the three the issue names. The rest of
`ConnectionError` (`ConnectionRefusedError`) can't come from a client of a server's handler, and `TimeoutError` or
any other `OSError` may be a real fault, so they surface. The error is read from `sys.exc_info()`, as the default
does: `handle_error` is called from inside the `except` block.

### D4. An error fails the test that was running when it was raised

`handle_error` runs on the handler's thread. It records the error with the formatted traceback, the server's class,
the client's address, and the node id of the test running then (`pytest_runtest_protocol` sets it). Recording is
under a lock. At each test's teardown report, `pytest_runtest_makereport` takes every error recorded so far and fails
that test, in the same way `kinds_pytest` fails a test at teardown. The message is prefixed `quiet_servers:`, and
says which test was running when each error was raised, so one that arrived after its own test ended still names
that test.

An error recorded after the last test's teardown has no test to fail. On a single process, `pytest_sessionfinish`
reports it and sets the exit status to failed. Under xdist, a worker hands its leftovers to the controller through
`workeroutput`, as `protocol_guard` does. The controller reports them and fails the session.

### D5. Scope and the guard

`scripts/quiet_servers_pytest.py` runs in every test run, so, like `kinds_pytest.py`, it goes in no scope in
`check-paths.toml`: changing it runs the full check. The quality-check requirement for the scripts scope names it.
Mutation runs keep it, since it reads no repository path: `mutation_run.py`'s `UNHONOURED_PLUGINS` lists only the
plugins that find their declarations from the checkout's root.

## Risks / Trade-offs

- [A test somewhere relied on a handler's error being only printed] → the full check finds it. Each one is fixed at
  its fake, or its error is one a client causes, and D3 decides which.
- [An error raised by an earlier test's handler fails a later test] → the message names the test that was running
  when it was raised, and the traceback names the handler.
- [Patching a stdlib method for the whole run] → it's restored at unconfigure, and pytester runs in subprocesses get
  their own plugin instance.
