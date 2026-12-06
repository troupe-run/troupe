# Design

## Context

See proposal.md, "Why", for the race. These are the relevant facts:

- `socketserver.ThreadingMixIn.process_request_thread` runs `finish_request` (which builds the handler, so runs
  `handle()`), and on an exception calls `handle_error`, then `shutdown_request`, all on the handler's thread.
- `BaseServer.handle_error` prints a dashed line and "Exception occurred during processing of request from …",
  then calls `traceback.print_exc()`, which formats the whole traceback (reading each frame's source through
  `linecache`) before it writes it.
- `serving()` sets `daemon_threads = True`. `ThreadingMixIn` keeps, and `server_close()` joins, only non-daemon
  threads, so leaving `serving()` doesn't wait for a handler that is still in `handle_error`.
- The reset example's test returns once its `reset` event is set, which happens in `handle()`, before `handle_error`
  is called. The child pytest then ends, and the interpreter's exit stops the daemon handler thread wherever it is.
- The other examples call `get()`, which reads until the server closes the connection. socketserver closes it in
  `shutdown_request`, after `handle_error`, so they already wait. The reset example can't: its client has gone.

## Goals / Non-Goals

**Goals:**
- The reset example's test ends only after its handler thread has finished, so `handle_error`'s output, or the
  plugin's silence, is complete when the child run exits, however slowly the traceback is formatted, within a bound.
- A case that fails with the old example the way #680's run did, on any OS.

**Non-Goals:**
- Changing the plugin, `serving()`, or the examples that use `get()`.
- Changing what the tests assert about the output.

## Decisions

**D1. Join the handler's thread in the reset example, bounded by `READ_WITHIN`.** The handler appends
`threading.current_thread()` in `handle()`. After `reset.wait(...)`, the test joins that thread for up to
`READ_WITHIN` (10 s) and asserts it's no longer alive, naming what didn't happen. This waits for exactly the event
the assertion depends on: the end of the thread `handle_error` runs on. It is bounded (the project never waits
silently or indefinitely), and it holds for both the with-plugin and the without-plugin test, since both use the
example.

*Alternatives:* (a) Make `serving()` use non-daemon threads, so `server_close()` joins them. That changes every
example, and the join has no bound. (b) A server subclass whose `handle_error` calls `super()` and then sets an
event. With the plugin loaded, a class that defines its own `handle_error` is no longer the shape the plugin's spec
covers ("every server whose class doesn't define its own `handle_error`"), so the with-plugin test would prove less.
(c) Sleep, or retry the assertion. Neither removes the race, and the issue rules them out.

**D2. Check the race with a slowed traceback, not by waiting for a slow runner.** A child `conftest.py` wraps
`traceback.print_exc` so it sleeps `SLOW_BY` (1 s) first: socketserver has printed its header, and the traceback
comes late, the order seen on CI. The without-plugin test is parametrized over the plain and the slowed case. The child
exits right after its test reports, so 1 s leaves the old example no chance: on macOS its slowed case failed with
the header and no traceback. With D1 the test waits for it. It costs about 1 s.

## Risks / Trade-offs

- [The fix can't be run on Windows locally] → The cause is shown on macOS by D2's case, which reproduces the CI
  output exactly (header, then nothing). The fix doesn't depend on the OS: it waits for the thread, whatever makes
  the traceback slow. CI's Windows legs run the change before it merges.
