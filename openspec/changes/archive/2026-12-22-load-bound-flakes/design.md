# Design

## Context

See proposal.md, "Why". Each test's subject is something troupe does: the client answering as before the move to
httpx2, following noticing a dead perform, the store delivering a polled event. Each also bounds a step it doesn't
control: a fake server being scheduled, a follower starting, another process writing. A loaded machine can stretch
that step past the bound, and the test then fails on the machine's speed, not troupe's behaviour. The local re-run
record (`uv run scripts/timing_reruns.py`) holds seven of #830's cases, and #805, #806 and #808 came from #775's hunt
at `--load 2`, with the machine's own load near 80.

## Goals / Non-Goals

**Goals:**

- Each test waits on the event it's about. A bound that stays is the repository's generous wait (`WITHIN`, 30 s) or
  says why it's shorter.
- Each test still fails for the bug it exists to catch. Shown by planting that bug, or a stall, in a scratch patch
  (tasks).

**Non-Goals:**

- No change to troupe's code, settings or defaults. In particular the Ollama client keeps one idle timeout for
  connect, write and read (option C, left out by coordinator decision, 2026-12-22; D2).
- No new shared test framework. Each fix lives in the test or the helper it belongs to.

## Decisions

### D1. #830: the idle timeout is per case, and the silence cases wait for their request

`Case` gains an `idle` field. It defaults to `ANSWERED_WITHIN` (30 s): long enough that no loaded machine turns a
status, redirect, closed connection or streamed answer into silence. The three silence cases set it to `IDLE`
(0.3 s), the timeout they're about. `_call` passes the case's own idle to `version` and `show` as well.

After the call, the test waits, up to `ANSWERED_WITHIN`, for the fake to have recorded as many requests as the case
expects, then compares them. A client that sent its request and timed out is still read by the fake, just later:
the request sits in the socket's buffer. That's the `assert [] == [Sent(...)]` failure in the record.

A silence case's 0.3 s also bounds the connect, and a connect that times out sends nothing, so the fake can never
record it. The test spots that attempt by its cause, an `httpx2.ConnectTimeout` in the raised error's chain. It
makes a fresh fake and client and tries again, until an attempt connects or `ANSWERED_WITHIN` has passed, and then
it fails saying no attempt connected. An attempt that connected and still got the wrong answer fails at once. The
test's docstring names the retry and why (coordinator, 2026-12-22).

Alternatives: a mid-sized silence timeout (3 s) only makes the race rarer (option B). A separate connect timeout in
the client is a product change (option C, D2).

The marker: after the fix, a case's result can't turn on load. The silence cases retry only what load can cause, and
the rest have a hang guard many times their work. So the test loses `timing_sensitive`
(contributing/testing.md: "It doesn't [earn the marker] when the test only has a generous hang guard").

### D2. The runner's own timeout makes a slow connect unreachable, not silence

The coordinator asked (2026-12-22) whether a real slow connect would be reported as silence. The runner builds
`Client(endpoint)`, whose idle timeout is `STREAM_IDLE_TIMEOUT_SECONDS`, 300 s, for connect as well as read. An OS
gives up a TCP connect well before that: about 75 s on macOS, about 127 s on Linux (`tcp_syn_retries` 6), about 21 s
on Windows. So it raises a connect error, which the client reports as "couldn't reach Ollama", never as "sent nothing
for 300s". The preflight's timeout is what's left of `PREFLIGHT_TIMEOUT_SECONDS` (10 s), and there any failure is
unreachable. So no bug is filed; the PR body says so.

### D3. #805: wait on following's lease checks, and leave the store nothing to wake it with

The test wraps `queries.run_state`, following's lease check, as this module already wraps `queries._log` and
`_Wakeup.set`. It records each call's start, by `time.monotonic()`, and its result, and sets an event once a call has
returned `running`. The kill waits for that event (up to `WITHIN`) instead of sleeping 1 s. Before, a kill landing
before following started tested #808's path instead.

The store's poll and check are set to `WATCH_ONLY` (930 s), past the test's length. The kill writes nothing, so only
following's own lease check can end it. The test joins following within `WITHIN`, then asserts:

- the first `run_state` call that started after `Child.kill()` returned (perform's process has ended, so its lease is
  free) returned something other than `running`;
- the run is `interrupted`, with the one notice `run.interrupted`.

A follower that never checks the lease, or checks it on the store's wake, never returns within `WITHIN`. A follower
whose check doesn't see the dead perform makes a first check after the kill that returns `running`. Both fail, with
no wall-clock bound on following. Calls in flight during the kill may return `running`, and are ignored by start
time. The spec scenario says this (specs/runs).

### D4. #806: the writer's report first, then the store's delivery, each within WITHIN

In `polled()`, the test reads the writer's own report that its append returned (`appended_at`) before waiting for the
delivery. A stalled writer then fails as the writer, not the store. `Writer`'s stdout is read on its own thread into a
queue, so `appended_at` takes a timeout (`WITHIN`) and fails naming the writer, rather than blocking on `readline` for
ever. The delivery is then waited for within `WITHIN`, and its delay is measured to `Heard.at`, the moment the store
told the listener, rather than to when the test's thread woke.

The timing claims stay: each event is delivered at the first look after its append (the look index), and the median
delay is under the poll plus `STALL_SECONDS`. These are what the test is about, and `STALL_SECONDS` is their
documented allowance. The same file's other fixed waits on a delivery that a check or poll makes (`heard.wait(10)` and
`heard.wait(5)`, the 5 s start-up look and the 5 s wait for the polling notice) become `WITHIN`. The bounds next to
them, such as `time.time() - appended < 1.0 + STALL_SECONDS`, stay.

### D5. #808: "at once" means following never waited

The test wraps `queries._woken`, following's only wait, both on a wake and on the lease interval, and records each
call. It asserts no call was made, and that the result is `interrupted` with `run.interrupted`. The 6 s bound goes.
It included starting the follower and reading the theatre, which load stretches. A follower that waited one lease
interval before noticing would pass the old test and fails this one, so the new check is stricter than the old.

### D6. The sweep reports first

Other tests with the same shape are found by a read-only sweep and the re-run record, and listed in the PR body. One
is changed only with the coordinator's say (worker prompt). Tests checked and left are listed too, with why.

The sweep found 25 candidates, none in the re-run record. The coordinator took in the three of #830's own kind
(2026-12-22; D7). The other 22 are plausible but unproven. They're listed in the PR body as checked and left, and in
troupe#888 (a Task on the board), each with its file, line, bound and why load could exceed it.

### D7. A silence-then-retry test gives the short timeout to the silent attempt only

`test_a_silent_stream_is_a_network_retry` (runner-ollama), and runner-openai's
`test_a_stream_silent_past_the_timeout_is_abandoned_and_retried_as_network` and
`test_a_connection_held_with_nothing_sent_is_abandoned_after_the_stream_timeout`, set one 0.3 s timeout for the
whole run. So the answer after the retry had 0.3 s too, and a late fake made a second retry, failing an exact count.
As in D1, only what the test is about gets the short timeout. The ollama test's client is a test subclass,
`_ShortFirstChat`, whose first chat runs on a client with 0.3 s and every later one on 30 s. The openai `Run` helper
takes `first_stream_timeout`, a service for the first attempt only. A connect timeout on the first attempt is also a
network retry, so the ollama test needs no retry of its own. The openai service has its own connect timeout. The
exact counts stay, and a planted 1 s delay before the fake's second answer fails the old tests and passes the new.
The ollama test loses `timing_sensitive`: nothing in it can now turn on load.

## Risks / Trade-offs

- [Wrapping private functions (`run_state`, `_woken`) ties the tests to following's structure] → This module already
  wraps `_log` and `_Wakeup.set` for the same reason. A rename fails the test loudly at `monkeypatch.setattr`.
- [#830's retry could hide a client that always times out on connect] → Only a `ConnectTimeout` cause is retried, and
  only within `ANSWERED_WITHIN`. A client that never connects fails, saying so.
- [Generous waits make a real failure slower to report] → Only on failure, up to 30 s, which the repository accepts
  for `WITHIN`.
