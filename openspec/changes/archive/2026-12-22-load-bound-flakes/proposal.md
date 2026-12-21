# Proposal

## Why

Four tests fail on a loaded machine, with nothing wrong in troupe, because each holds a step to a fixed wall-clock
bound that only an idle machine meets. That step is another process's write, a connection, or a child's kill landing.
They're from the sweep before 0.8.0 (owner, 2026-12-22), fixed together as one kind: a test waits on the event it's
about, and a bound that has to stay is generous and says why.

- troupe#830 (with #861, closed into it): `test_the_client_does_what_it_did_before_the_move_to_httpx2` gives every
  case a 0.3 s idle timeout. In the client that one timeout is httpx2's connect, write and read timeout at once. On a
  loaded runner a status, redirect or closed-connection case reported silence instead (seven cases in the local
  re-run record and the merge queue). The two silence cases also failed, because the fake hadn't recorded the request
  when the test looked.
- troupe#805: `test_killing_perform_while_its_run_is_followed_stops_following_within_the_lease_check` holds following's
  return to 4 s after the kill, and sleeps a fixed 1 s first, hoping following has started.
- troupe#806: the polled-delivery helper behind
  `test_a_refused_watch_falls_back_to_an_announced_poll_at_its_interval_and_delivers_at_next_look` waits a fixed 10 s
  for an event that another process, which may be stalled, has yet to write.
- troupe#808: `test_following_an_interrupted_run_returns_at_once_saying_why` holds the whole of `logs(follow=True)`
  to 6 s, starting the follower included. What it means by "at once" is that following doesn't wait.

## What Changes

- **#830.** Only the silence cases ("a stream that goes silent", "a request answered with nothing at all", "a silent
  preflight") keep the 0.3 s idle timeout. Every other case gets a generous one, 30 s, so slowness can't turn into a
  different answer. Every case waits, up to the same bound, for the fake to record the requests it expects, instead of
  reading them at once. A silence attempt whose error came from a connect timeout never sent its request, so it
  measured nothing about silence, and it is tried again within the bound (coordinator decision, 2026-12-22, option A).
  Test-only: the client doesn't change.
- **#805.** The test waits for following's first lease check before the kill, rather than sleeping. It sets the
  store's poll and check intervals past the test's length, so only following's own lease check can end it. It then
  asserts that the first lease check started after perform had ended is the one that stopped following. That's
  "within the lease check" without a clock.
- **#806.** The helper waits for the writer's own report that its append returned, then for the store's delivery,
  each within the repository's 30 s wait (`WITHIN`). It times the delay to the delivery itself (`Heard.at`). The same
  helper's other fixed waits, and the same file's 5 s and 10 s waits on a check's delivery, move to `WITHIN` too. The
  bounds that test the store's timing (the look index, the median under the poll plus `STALL_SECONDS`) stay as they
  are.
- **#808.** The test asserts that following returned without ever waiting: no wait on a wake or the lease interval,
  and one lease check. It drops the 6 s bound.
- Each test's `timing_sensitive` marker loses its `issue`. A test keeps the marker only if its result can still turn
  on load (contributing/testing.md, "Timing-sensitive tests").
- A sweep for other tests with the same shape, a fixed short bound that holds only on an idle machine, found three of
  #830's own kind, which are taken in (coordinator decision, 2026-12-22). `test_a_silent_stream_is_a_network_retry`
  (runner-ollama), and two runner-openai exchange tests about a silent stream, gave the answer after their retry the same
  0.3 s timeout as the silence. A late fake then added a retry, and their exact count failed. Only the first, silent
  attempt now gets the short timeout. The sweep's other 22 candidates are listed in the PR body as checked and left,
  and in troupe#888 so the list isn't lost. troupe#559 and #799 were checked and left out: #559
  is bounded by the hunt's own stop limit by design, and #799 is an ordering race, not a bound. The reasons are on each
  issue.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `runs`: the scenario for perform dying while its run is followed says what its test checks: with nothing else to
  wake following, the first lease check after perform has ended stops it. The requirement, noticing within
  `LOGS_LEASE_CHECK_SECONDS`, is unchanged.

## Impact

Tests only, and the one spec scenario:
`plugins/runner-ollama/tests/integration/test_ollama_client_differential.py`,
`plugins/runner-ollama/tests/integration/test_ollama_conversation.py`,
`plugins/runner-openai/tests/integration/test_openai_exchange.py`,
`packages/troupe/tests/integration/test_run_queries.py` and
`packages/troupe-store-text/tests/integration/test_processes.py`. No troupe code, setting or default changes. The
runner's own idle timeout (`STREAM_IDLE_TIMEOUT_SECONDS`, 300 s) is longer than any OS takes to give up a TCP connect,
so a slow connect in real use is reported as unreachable, never as silence (design D2).
