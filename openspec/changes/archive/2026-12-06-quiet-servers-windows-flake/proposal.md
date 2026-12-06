# Proposal

## Why

#680: in the merge queue for #669 (run 47523340852, Windows, Python 3.14),
`test_quiet_servers_pytest_runs.py::test_without_the_plugin_the_same_reset_prints_socketservers_traceback` found
socketserver's header, "Exception occurred during processing of request from ('127.0.0.1', 53847)", in the child
run's stderr, but no traceback after it, so `"ConnectionResetError" in output(result)` failed. The child run itself
passed. The race is in the test's example, not in the plugin.

The example's handler sets its `reset` event inside `handle()` and re-raises. socketserver then calls `handle_error`
on the same handler thread, which prints the header and then builds and prints the traceback. The test returns as
soon as `reset` is set. `serving()` uses daemon handler threads (`daemon_threads = True`), and `server_close()` joins
only non-daemon ones, so nothing waits for `handle_error` to finish. The child pytest then reports, and exits, while
the handler thread is still formatting the traceback, and the interpreter's exit stops the daemon thread there. The
CI log shows exactly that: stderr ends after the header's two lines. Formatting a traceback reads each frame's source
file, which is slow on a loaded Windows runner. On macOS and Linux it usually wins the race.

The test with the plugin uses the same example. The plugin's `handle_error` returns at once for a reset, so that
test can't miss output, but the example never made sure it had run either.

## What Changes

- **The reset example waits for its handler thread to finish** (design D1). The handler records its own thread, and
  the test, once `reset` is set, joins that thread within `READ_WITHIN` and asserts it finished. socketserver calls
  `handle_error` on that thread before it ends, so by then the traceback (or the plugin's silence) is complete. No
  sleep, no retry, and `serving()` and the other examples are unchanged.
- **A regression case with a slow traceback** (design D2): the without-plugin test also runs with a child
  `conftest.py` that makes `traceback.print_exc` wait 1 s before printing, as a slow runner does. Against the old
  example this fails as #680's run did: the header and no traceback. With the fix it passes on every OS, so the race
  is checked on macOS and Linux too, not only when a Windows runner happens to be slow.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: the plugin's behaviour is unchanged and already matches the quality-check spec; `skip_specs: true`)

## Impact

- `scripts/tests/integration/test_quiet_servers_pytest_runs.py` only.
- No product code, plugin, protocol, schema, error-code or spec change.
