# Design

## Context

See proposal.md, "Why". load-bound-flakes (archived 2026-12-22) set the rule: a test waits on the event it's about,
and a bound that stays is generous and says why. This change applies the rule to the rest of the class: troupe#888's
22 rows, today's openai row and the 21 a second sweep found. It also adds one thing that change didn't need: a shared
allowance for the bounds that can't become events. The rows are numbered as in #888's table (R1–R22); the second
sweep's are N1–N21, as in the PR body.

## Goals / Non-Goals

**Goals:**

- No test's outcome turns on a fixed wall-clock bound over a step it doesn't control. Every such bound either becomes
  an event the test waits on, or comes from `TROUPE_TEST_ALLOWANCE`.
- A bound that is a test's subject (a spec'd latency, a grace troupe promises) stays as it is, and is checked so that
  load can only make it fail late, never wrongly.
- Each test still fails for the bug it exists to catch, shown by planting that bug. Each fix is shown to matter by
  planting the stall load causes, which fails the old test and passes the new one. A test whose plant never fails
  comes off the list with a note in tasks.md and the PR body.

**Non-Goals:**

- No change to troupe's settings or defaults. The two product limits load can exceed are filed (troupe#936, #937).
- `runtesting.py`'s `LIMITS` and `test_flows_exits_integration.py` (troupe#935, after #910 and #931).

## Decisions

### D1. One allowance, read the same way everywhere

`TROUPE_TEST_ALLOWANCE` holds the allowance in seconds, default 30 (today's `WITHIN`). It's a positive, finite number.
Anything else, including an empty value, fails as soon as the module that reads it is imported, so at collection,
naming the variable, the value and what it must be. Only an absent variable falls back to 30 (coordinator decision,
2026-12-24, Q1 option A).

The plugin harnesses are self-contained (they import no troupe code, so a plugin can leave the repository), so there
is no one module every suite can import. Each suite that needs it has its own copy of one small reader,
`read_allowance()`: core's `core_allowance` (standard library only, so an adapter's tests can take it without taking
`storetesting`'s store and git adapters into their scope, which `guard_commits`' tag check refuses; `storetesting`
re-exports its `WITHIN`), each runner plugin's harness, and `scripts/tests/allowance_shared.py` for the scripts' own
tests. `scripts/tests/workspace/unit/test_test_allowance.py` keeps the copies honest. It lists every
copy, checks that each one's source is the same as the others, and runs each against the same inputs (absent, `45`,
`0.5`, `0`, `-1`, `nan`, `inf`, `abc`, empty), and checks that each module calls its copy at import. It doesn't search
the repository for other readers: a unit test that reads every suite's files would have to be tagged with every
suite's scope (`guard_commits`' tag check), so a new copy is added to the list by whoever writes it.

`WITHIN`, the harnesses' `TIMEOUT` and the ollama differential test's `ANSWERED_WITHIN` keep their names, as the
allowance under the name each suite already uses. A bound that is a multiple of the work, such as "twice the
allowance", says why. `scripts/check.py` doesn't raise the allowance by itself under load. Keeping it explicit means a
check's result never depends on how loaded the machine was when it started. contributing/testing.md says when to raise
it, next to the machine-load rule (coordinator, 2026-12-24).

### D2. #928: uv's own count of its retries

uv counts every attempt against `UV_HTTP_RETRIES` (`RetryState`, and reqwest-retry's middleware, in uv 0.14.0). That
includes an attempt whose connection was lost before the fake index read the request. The index counts only the
requests it read. Planting a dropped first connection (`process_request` closes the socket unread) gives #928's
failure exactly: one request read, "Request failed after 1 retry", cause 503. uv's `-v` log names the lost attempt
("Connection reset by peer"). The two tests whose claim is a retry count (`UV_HTTP_RETRIES=1` and `=3`) now read
uv's report through `_uv_retries`. It matches `Request failed after (\d+) retr(y|ies)` exactly once, or fails
naming the pattern, the index's requests and uv's output, so a new uv's wording fails loudly. The index's count must
be between one and `retries + 1`. Tests whose index count can't be undercut this way stay as they are: the 4×503
install needs five read requests to succeed, and a 404 isn't retried (coordinator decision, 2026-12-24, option A).

### D3. A wait the test can observe replaces a sleep or a bound

Where the step a bound covers is an event the test can see, the test waits for that event within the allowance, and
asserts what happened rather than how long it took. These are the hooks the tests use, each already used this way in
the same module or one beside it:

- A wrapper set with `monkeypatch` on the private function where the event happens. Examples: a watch backend's
  `wait` (R1), `_Subscription.join` (R14), `_Subscription._reports_late` (R15), a `RecordingEvent` that records each
  wait's return (R6, R12).
- A handshake with the helper process or thread. A holder keeps the lock until it reads a line, and the test sends
  the line from the announce (R7, R8).
- The cause of an error instead of its time. A close wakes a read with a protocol or read error, not a
  `TimeoutException` (R2, R3).

A rename fails at `monkeypatch.setattr`, loudly, as load-bound-flakes D3 accepted.

### D4. A timeout's clock starts when the child is ready (R11, R20, N13)

The tests of a command killed at its timeout give the command a 3 s or 5 s timeout, the subject. The child Python must
start, start its grandchild and write its pid inside it, and on a loaded machine start-up alone can take that long.
The child can't hold the parent's timer. So `platform_processes_shared.gated_clock` monkeypatches `processes.time` with
a clock whose `monotonic` blocks until the child's marker file exists (up to the allowance), and then reads the real
clock. The timeout then counts from "child ready". The helper asserts it was consulted, so a change to
`from time import monotonic` fails loudly instead of quietly bringing the flake back. troupe-vcs-git's hung-git test
uses the same helper, which its tests already import from core's tests directory (coordinator decision, 2026-12-24,
R11/R20 option A).

### D5. A test whose two claims pull one bound both ways is split (R9)

`test_standard_error_held_open_after_the_runner_exits_is_read_for_its_cancel_grace_only` needs a grace long enough
for a grandchild Python to start and write, and short enough to show the run ends at the grace. It becomes two tests:

- One where the grandchild writes and then exits, with a grace of the allowance: the late line is kept, and the run
  ends when standard error closes.
- One where standard error is held for twice the allowance, with a grace of 3 s, the subject: the run ends long before
  standard error closes.

`host.py`'s comment that names the test is updated (coordinator decision, 2026-12-24, R9 option A).

### D6. A scripted-runner step lets a test hold a cancelled run (R10)

`test_ctrl_c_twice_shows_the_notice_twice_and_still_records_the_end` needs the run to still be cancelling when the
second Ctrl-C lands. The 3 s grace (#587, owner, 2026-12-02) only makes that likely. The scripted runner gains a
`{"waitForFile": "<path>"}` step. It waits, answering troupe's messages as a `wait` does, until the file exists. With
`onCancel: "ignore"`, the runner acknowledges the cancel and stays in the step. The test touches the file after "already
cancelling" and the script then exits. The grace becomes the allowance, a hang guard. The step's path is absolute,
because the file belongs to the test, not the run's workspace, and the step only reads whether it exists. The runner's
docs and its spec say the step is for tests (coordinator decision, 2026-12-24, R10 option B).

A second step, `{"writeTime": "<path>"}`, writes the runner's wall clock (`time.time_ns()`) to a file under the
workspace, with `writeFile`'s path rules. N11's two "isn't the runner's silence" tests stamp it beside each event and
read the runner's real silence from the stamps and the time the host's start of it returned. A `run.silent` notice
passes only if the runner itself was that silent, so a host that counted troupe's own delays still fails. The
clock goes in the file's contents, not its mtime, whose resolution and update timing vary by platform (review of
#941, coordinator decision, 2026-12-24, option A).

### D7. Stopping announces before it fails (R13, a product fix)

`_Subscription.join` checked the deadline before the announcement. A first look at or past the deadline, which a
stalled stopping thread makes, raised `events.subscription-not-stopped` with nothing announced, against the
event-store spec. It now announces on the failing pass if it hasn't yet, as `locks._acquire` does ("Announced before
any timeout"). A planted stall on the first look shows the fix, in a `fix(store)` commit with its own test
(coordinator decision, 2026-12-24, R13 option A). The PR body says it changes product behaviour to meet the spec.

### D8. A single delivery's delay is shown by its looks, not by a clock (R16)

load-bound-flakes D4 kept `time.time() - appended < 1.0 + STALL_SECONDS` in
`test_a_watch_that_never_reports_is_caught_by_the_check_then_the_store_polls`, as a test of the store's timing. On one
delivery, which has no median to absorb a stall, load alone can fail it. The claim it stands for is "the check, not a
later poll, delivered it". The test records each of the silent watch's waits (its timeout and when it ended) and
asserts that the first look after the append delivered the event, after a wait whose timeout was no longer than
`check_seconds`. That's the same claim with no wall-clock bound, so it overrides D4 for this one assertion
(coordinator decision, 2026-12-24, R16 option A).

### D9. A fake clock where the bound is the product's own (R4, R13's test)

`PROBE_RETRY_SECONDS` (R4) is the product's bound, and the test is about what a reader does within it. The test
monkeypatches `queries.time` with a clock that moves only when the reader sleeps, and hands the prober's release to the
reader's first look again. So the race is played in one order, every time. The product's 0.25 s is troupe#936.

### D10. A count or a pattern that load can change is read, not matched (R18, R19, N2, N12, N17)

Where a test matches a duration's digits or an exact count of something load adds to (a second `run.silent`, an extra
retry, fewer asks of a backend), it either parses the value and asserts its floor, or gives the step load can stretch
the allowance, so the count is what the code decides. Each is listed in tasks.md.

### D11. The harnesses' per-line wait names what it was waiting for (openai row)

When a harness's per-line wait runs out, it fails as an assertion naming: the last message received, how long ago it
came, whether the runner is still running, and its standard error. Before, it raised a bare `queue.Empty`, so
today's failure couldn't say which step was slow. The wait itself is the allowance. The same change goes into each
runner harness with that wait.

### D12. Two bounds stay fixed, because scaling them would lose what they detect (R6, N9)

A bound that is the test's subject, and small enough that the allowance would swallow it, stays as it is. There are
two (coordinator decisions, 2026-12-24):

- **R6's `_SLACK`** in `test_every_wait_runs_to_the_next_deadline_and_none_is_a_fixed_tick`. Load only adds to it,
  so it can't be undercut; the test's `< 10` clock went instead.
- **N9's 5 ms median** in `test_a_command_returns_as_soon_after_it_ends_as_one_started_directly` and
  `..._tells_a_20_ms_tick_put_back` (test_platform_processes). It's already built to ride out load: interleaved runs,
  medians and three batches (#398, #406, #463). Scaled with the allowance, `TROUPE_TEST_ALLOWANCE=120` would make it
  20 ms, which can't tell a 20 ms tick put back. A stall that fails all three batches looks exactly like the tick the
  test exists to catch. R6's event form (no bounded wait ran out) covers "returns once woken" without a clock.

Whoever sees one of these fail under load should read this first: it's a known trade-off, not a missed row.

## Risks / Trade-offs

- [Copies of one reader can drift] → D1's test fails on any difference in source or behaviour between the listed
  copies. A copy left off the list isn't checked; review catches it.
- [Wrapping private functions ties tests to structure] → as load-bound-flakes D3: a rename fails at `setattr`.
- [The gated clock could hide a timeout that never fires] → it reads the real clock once the child is ready, and the
  test still asserts the kill happened at the timeout and that the gate was consulted.
- [A raised allowance makes a real hang slower to report] → only when someone raises it, and only on failure.
