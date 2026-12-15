# Design

## Context

See proposal.md, Why. Three tests failed once each on 2026-12-13, two of them in the merge queue on Windows. The
repository already knows how a Windows test keeps a process's id trustworthy: `platform_processes_shared._exit_of`
opens a handle "while the child runs", which "pins that process, so a reused pid can't stand in for it". It's used
only by the platform-process tests. Other tests still act on bare pids. Earlier hunts recorded two related lessons:
#405, a launcher's pid standing in for the real process, and #55, where a terminated job's counts lie, so each pid is
held and waited on.

On Windows a process id stays bound to its process only while some handle to the process is open. Once the last
handle closes the id is free, and a busy machine soon hands it to another process. `troupe.platform.processes.
is_running` reads a pid as running when `OpenProcess` succeeds and the handle isn't signalled, or when the open is
refused (`ERROR_ACCESS_DENIED`). Both are true of a stranger that has taken the id.

On CI's Windows legs `sys.executable` is the venv's launcher (`.venv\Scripts\python.exe`, #405). A child started as
`[sys.executable, ...]` is the launcher, which starts the real interpreter as its own child. `Popen.pid` is the
launcher's id, and `os.getpid()` inside the child is the interpreter's.

## Goals / Non-Goals

**Goals:**

- For each failure, name what races with what, with the evidence. Fix by kind: once, in shared test support, for
  every test with the same exposure.
- Each fixed test waits on its real condition. Where a bound remains, say why it can't be a condition.
- Reproduce before the fix where possible, and run the same stress after, with the counts reported (tasks.md).

**Non-Goals:**

- Changing troupe's behaviour. If a cause turns out to be the product's, that cause stops here and goes to the owner
  first (owner's brief, 2026-12-13).
- POSIX pid reuse. Linux and macOS hand out ids in sequence and reuse one only after wrapping the whole id space
  (99,998 on macOS, `pid_max` on Linux, 4,194,304 by default on 64-bit). A test's few milliseconds can't span a wrap.
  Holding a POSIX pid is impossible anyway, because a zombie reads as running (platform spec).

## Decisions

### D1. #779: the ended holder's pid is reused while the claim waits

`test_a_claim_on_a_lease_locked_by_an_ended_holder_is_refused_naming_it` gets its "ended" pid from `_ended_pid()`:
`subprocess.run([sys.executable, "-c", "print(os.getpid())"])`. On CI that prints the interpreter's id, the
launcher's child. `run` returns once the launcher has exited, and the launcher has by then closed its handle to the
interpreter. No handle to that process remains, so its id is free. The test then writes the id into `perform.pid`,
and holds the lease's lock itself, so `claim_performance` first waits out its `CLAIM_WAIT_SECONDS` (5 s) and only
then asks `is_running(id)`. A process started in those 5 s, on a runner busy with xdist workers and their children,
can hold that id. It reads as running, so `_holder_has_ended` says no and the claim is refused as
`performance.running`. The race is between the id's reuse by any other process on the runner and the claim's read of
it, 5 s after the id was freed.

That's the test's mistake, not the product's. `_holder_has_ended` is documented to read "a pid still running" as not
ended, because "a wrong 'running' only lasts until the OS releases the lock" (run-test-timing D4). With a reused id,
a crashed perform reads as running until the OS releases its lock, which is the documented, safe direction.

The other candidate was the namespace token changing between the write and the read. It's checked and set aside in
D4.

Confirmed on Windows by the probe pull request troupe#782 (task 1.2), which repeated the old body with diagnostics:

- Round 1 (150 repeats on each of Python 3.14 and 3.15): 1 failure in 300. The id read as ended just before the
  claim, and the token was the same at write and read, so the failure happened during the claim's wait. The log
  couldn't tell reuse from a failed read of `perform.pid` or a `ProcessStateUnknownError`, both of which also read as
  running.
- Round 2 (600 repeats on each Python), recording the branch the claim's own check took and the image holding the id
  at that moment: 6 failures in 1200, on both Pythons. Every failure took the "still running" branch, with the id then held by `git.exe`,
  started by another test on the runner. Reuse, and nothing else: no failed read, no unknown state.
- An id read straight after its process ended was never reused: 0 of 600. Reuse needs the claim's 5 s.

### D2. #777: the cleanup kills a process that troupe's job close is already ending

The test's assertions passed. The failure is in its `finally`: `if processes.is_running(holder): os.kill(holder,
SIGTERM)`. The holder is the process the fake runner started with `[sys.executable, ...]`, so on CI it's the
launcher, and the id the runner reported is the launcher's. When the run ends, `_finish_process` calls
`run._child().release()`. On Windows that closes the runner's kill-on-close job, which terminates every process in it,
the holder included. Termination is asynchronous. The test's `is_running` can find the holder not yet signalled,
and `os.kill` then calls `TerminateProcess` on a process that is already exiting, which Windows refuses with
`ERROR_ACCESS_DENIED` (`PermissionError`, WinError 5). So the race is between troupe's job close ending the holder and
the test's own kill of it.

The same `finally` has a worse latent fault. If the holder has fully ended and its id has been reused, it
terminates a stranger, possibly another xdist worker.

Confirmed on Windows by troupe#782 (task 1.2), which repeated the old body with the holder's image read at the look:
0 failures in 80 in round 1, 2 in 320 in round 2 (Python 3.15). In each failure, `TerminateProcess` was refused 0.4 to 0.6 ms
after the look, the image at the look was the holder itself (the venv's launcher, `.venv\Scripts\python.exe`), and
it still read as running just after the refusal. So it's the job close's kill already under way, not a reused id.

This is the same kind as D1: the test acts on an id it doesn't hold.

### D3. One fix for the kind: tests hold the processes whose ids they use

`packages/troupe/tests/held_processes.py` (new, shared test support) takes `_exit_of`'s pattern out of the platform
tests:

- **`ended_process()`**, a context manager yielding the id of a process that has ended, which the test holds so the
  id can't be reused while the block runs. The child prints `os.getpid()`, then blocks reading its standard input.
  The helper reads the id and, on Windows, opens a `SYNCHRONIZE` handle to it while the child is certainly alive. It
  then closes the child's input, waits on that handle (the real condition: the process object is signalled), and
  waits for `Popen`. The handle is closed when the block ends. On POSIX it waits for the child and yields its id, for
  the reason in Non-Goals. Waiting on the handle is bounded by `WITHIN`, and a miss fails as a precondition not
  reached, never as a wrong answer about troupe.
- **Processes a test only learns by id after troupe may have ended them** aren't killed by id. #777's holder is told
  to end through something the test owns. Its fake-runner mode gets a release file: the holder ends when the file
  appears, or after `FAKE_HELD_FOR`, whichever is first. The test's cleanup creates the file. There's no kill, no
  id, and so no race with the job close on any platform.
- **Processes a test learns while they're alive** (perform's child in `run_queries_shared.Child`, which prints its
  id with `STARTED`) are held from that moment (`HeldProcess`), and `kill()` waits on the held handle rather than
  polling `is_running` on a bare id.

Every test with the exposure moves to these. The sweep so far (`grep` for `os.kill(`, `getpid())`, `ended_pid`, and
Windows-reachable `is_running(` on an id from another process):

| Test | Exposure | Fix |
|---|---|---|
| `test_performance_lease.py` `_ended_pid` (#779) | ended id, unheld | `ended_process()` |
| `test_flows_races.py`, the lock-held settle test | same pattern as #779 | `ended_process()` |
| `test_run_queries.py` `ended_pid()` | `Popen.pid` (the launcher's on CI), unheld | `ended_process()` |
| `test_run_host.py`, the held-stderr test (#777) | kills by id, racing the job close | release file |
| `run_queries_shared.Child.kill` | kills and polls a bare id | `HeldProcess` |

POSIX-only kills (`test_platform_locks.py`, `test_claude_code_runner.py`'s SIGTERM test) are outside this kind (see
Non-Goals), and stay as they are.

Alternatives considered:

- Suppress `PermissionError` in #777's cleanup. Rejected: it hides the race and keeps the stranger-kill hazard.
- Retry the claim, or loop `_ended_pid()` until the id reads as ended. Rejected: the id can be reused after the
  check as easily as before it.
- Product-side handling in `is_running`, for example comparing a process's creation time. Rejected here, because the
  product's reading is documented and safe (D1). Whether `perform.pid` should also record a creation time is a product
  question for the owner, not a flake fix.

### D4. The Windows and macOS namespace token: checked, not this flake's cause

On macOS and Windows the token is the host name and the boot time to the second. The kernel moves its stored boot
time when the wall clock is stepped, so the token could change between a write and a read. For #779 that would need
a step that crosses a second boundary within the claim's 5 s wait, and Windows' time service slews rather than steps
in normal running. The probe saw the same token at write and read in every failure. So it's not this flake's
cause. Whether the token is stable over a lease's
life is a product question. It is recorded under Risks and goes to the owner with the evidence from the probes
(tasks 1.x), never fixed here.

Measured on macOS: `kern.boottime` read every 0.5 s for 10 minutes on the owner's machine didn't change. On Windows, the
probe PR read the kernel's boot time every 50 ms for 90 s on each of Python 3.14 and 3.15 (task 1.3): one value
throughout, on both. The token didn't move.

### D5. #775: the test timed the OS, not the store

`test_another_processs_events_each_reach_a_listener_the_fastest_under_the_bound` sets the store's poll and check to
`WATCH_ONLY_SECONDS`, so only an FSEvents report can deliver. It waited `HEARD_WITHIN` (30 s) from the write for each
delivery, and heard nothing within 30 s, in a full check at a 1-minute load of about 34. load-flakes recorded this as a
known limit, with the owner's decision of 2026-11-18 that the waits stay at `WITHIN` and that these tests need one
heavy run at a time: "more than 30 s of OS silence under heavy load". This failure came from one guard commit check,
which is such a run.

What races: the write's FSEvents report, which passes through `fseventsd`, against the test's 30 s from the write.
The store's part starts only when the OS reports. Its watch is set up synchronously in `_Subscription.start`, and a
callback of any kind, dropped-events flags included, sets `_changed`, so no lost wake-up was found in the code.

Hunted (task 1.1): `test_processes.py`, 5 workers × 15 rounds at `--load 2` (load average 4 to 10), three times, the
third with a raw FSEvents watch beside the store's recording when the OS reported: 225 rounds, 0 failures of this
test. Under the hunt's limits on a shared machine it doesn't reproduce; only `fseventsd` saturation does, and the rules
forbid making that load by hand. (The third hunt's two failures were the `BOUND` check under the probe's own extra
streams, recorded under D6.)

Decided (owner, 2026-12-13, option R): measure from the OS's own report. The test opens a raw watch
(`troupe.platform.watching.watch`) of the events directory before each write, independent of the store's, and records
when the OS reports. Then:

- the store must deliver within `HEARD_WITHIN` (30 s) of the OS's report: the store's bound, unchanged;
- if the OS reports nothing within `OS_REPORT_WITHIN` (120 s) of the write, the test fails naming the OS's silence
  (FSEvents' `fseventsd` on macOS), not the store's.

The OS's wait is a timeout, not a condition, because the report is the condition and there is nothing earlier to wait
on; 120 s is four times the 30 s silence load-flakes recorded. `WATCH_ONLY_SECONDS` grows to keep the poll out of every
measurement: five measurements of up to 150 s each, or the slow stretch plus one, whichever is longer, plus 30 s (780
s). The event-store spec's scenario says so.

Checked: with the store's `_notify` planted to return at once (a store that never delivers), the test fails with "the
store delivered nothing within 30.0 s of the OS's own report of the change … (0.013 s after the write)". With the raw
watch's callback planted to drop every report and the OS's wait shortened to 5 s for the run, it fails with "the OS
reported nothing on its own watch … within 5.0 s of the write (FSEvents' fseventsd on macOS): the OS was silent, not
the store (#775)". Both plants were reverted. (D8 moved these messages into `storetesting.within_os_report`,
which names whoever is waiting and adds #783 and #798 to the OS's.)

### D6. #781: a quiet test counts the subscription's start-up read as unprompted

Found by #775's hunt. `test_a_listened_store_reads_a_segment_only_when_its_watch_reports_a_change` counts every
`_sizes` call as a read. It waits for the first read (`wait_until(bool(looks))`), then for 1.5 s with none
(`settle`), then fails on any read not preceded by a watch report. Listening reads twice as it starts.
`_Subscription.start()` reads first, on the test's thread inside `listen()`, then runs `ensure_ordered()` and starts
the FSEvents stream before it starts the subscription thread. The thread then reads for "anything recorded between the
start's read and the watch". The wait is satisfied by the first read, so when the stream's start takes more than
`SETTLE` under `fseventsd` load, `settle` returns at once, and the thread's start-up read lands in the quiet window.
The race is between `FSEventStreamStart` (and the order rebuild) and the test's settle.

Evidence: 13 of 75 rounds failed while a diagnostic probe in the same file left extra FSEvents streams open in each
round's process. Every failure showed two reads, 1.9 to 4.5 s apart, and no report. With the probe removed, the same
hunt passed 75 of 75.

Fix: the wait is for the subscription thread's own start-up read, a read made on the thread named
`troupe-subscription`. `settle` follows it. `test_run_queries.py`'s quiet-follow test has the same `settle(looks)`
shape and gets the same wait.

Checked by mutation: with the subscription thread's start delayed 2 s (a scratch patch), both old tests fail and both
new ones pass. Proved by the same hunt with the same exposing probe on the fixed test: 75 rounds, 0 failures of this
test, against 13 of 75 before.

That hunt also failed #775's test twice, on its delivery bound and not its 30 s wait: the fastest delivery in a
minute was 0.2502 s against `BOUND` 0.25 s. The two rounds ran at once and logged the same delays to the millisecond
(0.888 s, 2.489 s), so `fseventsd` was delivering on its own shared schedule, with the probe's leaked streams loading
it. That's the recorded slow-stretch limit (listener-bound-on-windows D1) under load the probe made. The baseline
without the probe had 0 failures in 75.

### D7. #780: two answers at once refused as lock.already-held; not reproduced

`test_two_answers_at_once_record_one_and_refuse_the_other_not_asking` (Windows, Python 3.14, merge-queue run
49112640374) expected the second answer refused as `performance.not-asking`, and got `lock.already-held`. That's
`directory_lock`'s translation of `LockAlreadyHeldError`: `locks.hold` refuses at once a lock this process already
holds, whichever thread holds it. The two answers run as two threads of one process.

What it can't be: the performance's claim. `claim_performance` takes the lease through `_take_within`, which waits out
a holder in the same process as it does another process's, and a claim it can't take says `performance.running`,
never `lock.already-held`. What it can be: a lock that both answers' paths take with a plain `directory_lock`, which
doesn't wait out the same process, such as a run's settle lock (`gate.py`, `carry_on.py`) or the lease of a run taken
again (`reentry.py`). The CI log doesn't name the lock's path.

Hunted: on macOS, 500 runs of the test's body under `flake_hunt.py --load 2` (5 workers × 10 rounds × 10), 0 failures;
on Windows, troupe#782 repeated it 120 times (round 1) and 480 times (round 2), failing on any other refusal with the
lock's path and the stack that took it: 0 failures in 600. So the cause isn't found, and nothing is fixed here: #780
stays open (coordinator decision, 2026-12-14, option 1).

What the test gains instead is a diagnostic, test-only: while it runs, every `locks.hold` is recorded with its lock's
path, its thread and the stack that took it. If the losing answer is refused `lock.already-held` again, the failure
names the lock, every stack that took it, and the refusal's own stack, so the next CI failure says which lock two
answers in one process both take. Checked with a planted fault: both answers taking one plain `directory_lock` at once
failed the test with the lock's path, the other thread's taking stack and the refused one's. If the lock it names is one
that two commands running at once in one process can both take, that's troupe's behaviour, and goes to the owner before
any fix.

### D8. #783 and the other watch-only tests: the same OS bound, by kind

`test_a_change_made_while_nobody_waits_is_reported_by_the_next_wait_at_once` failed a guard check on this change's probe
branch with "a change made while nobody waited was lost": a raw `troupe.platform.watching` watch heard nothing for
30 s (`WITHIN`) after another process appended. It's D5's kind: the OS's `fseventsd` silent for more than 30 s under
load, timed as if it were troupe's. The same exposure is in every test that waits on the OS alone: the raw-watch tests
in `test_platform_watching_integration.py` (append, create, remove, the change between waits, and the 10,000-file
watcher child, which waited only 10 s), the unit test of a removed watched directory, and the store's two other
watch-only tests, `test_another_processs_write_wakes_this_processs_subscription` and
`test_the_first_event_reaches_a_listener_that_subscribed_before_events_existed`.

Coordinator decision (2026-12-14, option 1): D5's bound, by kind. `OS_REPORT_WITHIN` (120 s) moves to `storetesting.py`
with `os_silent()`, the failure that names `fseventsd`. A raw watch is the OS's report, so a raw-watch test waits up to
`OS_REPORT_WITHIN` and fails naming the OS, never "lost": a change still unreported at 120 s can't be told apart from
one the OS is still holding, and the test's claim (kept, not fast) doesn't need it told. The fastest-delivery bound
(`BOUND`) is unchanged. The store's two tests hold the store to `WITHIN` from the OS's own report, through D5's
`delivered()`. Both subscribe before the events directory exists, so the OS's watch is on its nearest existing
ancestor, as the store's is (`nearest_existing`, mirroring `TextStore._watch_nearest`), and the store's clock starts at
the first report after the write began (a time taken before it), since a report can come before the append returns.
The subscription test's go file moves outside the theatre, so touching it isn't a report. Bounds in troupe's code are
unchanged.

troupe#798 is the same kind, in following's test
(`test_following_shows_another_processs_events_each_before_the_next_the_fastest_under_the_bound`): "following didn't
show seq 1 within 30.0 s" twice in local full checks at a 1-minute load of 41 to 46. With the store's poll and check
at 60 s (following's lease check only checks the run, and doesn't read), only the store's watch can wake following,
so 30 s with no report was `fseventsd` silent, timed as following. The test now waits for each event after the first
against the OS's own report of its write on the events directory, made from when the child was told the event
before it was shown. Following gets `WITHIN` from that report. Seq 0 is read as following starts, not on a watch,
and keeps `WITHIN`. The store's poll and check move past anything the test can last (`watch_only_seconds`, 930 s,
since each measurement here also waits up to `WITHIN` for the child's note of its append), so the 120 s the OS may
take can't let a timer deliver instead. `FOLLOW_BOUND` and the handshake's order are unchanged. To share them, the
OS-report helpers (`OsReports`, `nearest_existing`, `within_os_report`, `watch_only_seconds`) move from
troupe-store-text's `processes_shared.py` to `storetesting.py`.

Checked with planted faults, each reverted: an OS that reports nothing (the changer changes nothing, the OS's watch
hears nothing, the store delivers nothing, the bound cut to 3 s) fails #783's test and both store tests naming the OS;
a store that never delivers while the OS reports fails both store tests as the store's, 0.5 s and 1.9 s after the
write.
After #798's change moved the helpers, the same plants were run again on #798's test, both store tests and #775's: an
OS that reports nothing while the store tells no listener fails all four naming the OS, and a store that never tells
its listeners while the OS reports fails #798's as following's ("following (seq 1) delivered nothing within 30.0 s of
the OS's own report") and the three store tests as the store's.

D9 later turned the OS's silence from a failure into a skip, judged by an independent witness watch.

### D9. An OS silent past its bound skips the test, judged by an independent witness

The guard's full check for D8's commit failed `test_another_processs_events_each_reach_a_listener_the_fastest_under_the_bound`
with D8's message: neither the store's watch nor the test's own `OsReports` watch heard the append for 120 s. So
`fseventsd` can go silent for longer than `OS_REPORT_WITHIN` under a full check's load, and a failure that names the OS
still drops a merge-queue run for something troupe didn't do. A longer bound would only move the line.

Owner decision (2026-12-14, option 1): when the OS is silent past the 120 s bound, the test skips (`pytest.skip`, the
reason naming `fseventsd`), but only when an independent witness watch heard nothing either. A change that only
troupe's watch missed still fails. `within_os_report` already held the store and following to `OsReports`, a second
watch of the same directory; its silence branch now skips with `os_silent(directory, who)` instead of failing. The
raw-watch tests had no witness: each now opens `os_reports()` on its directory before its `settled()` watch (so the
witness's own first wakes are over before the change), takes the time before the change, and waits through `heard()`,
which is `within_os_report` with troupe's watch as the side under test: troupe's watch gets `WITHIN` from the witness's
first report, and fails naming itself if it misses. The 10,000-file test's watch is in a child process, so the parent
holds the witness, and the child waits `OS_REPORT_WITHIN + 2 * WITHIN`. A QUIET child fails as a broken watch when the
witness heard the change within `OS_REPORT_WITHIN`, which leaves the child at least `WITHIN` after the report, and
skips naming the OS otherwise.

A skip isn't a pass: pytest reports it with the reason, so a run that skips often shows it. The witness is a second
stream from the same `fseventsd`, so it's independent of troupe's watch and its reading, not of the OS: that is the
point, since what it tells apart is the OS's silence from troupe's miss. One residual: a late report of an earlier
change reaching the witness after the next change began starts that change's clock early. That can fail a test as
troupe's only if the OS then holds the new change past `WITHIN`, and the failure still names what happened.

Checked with planted faults, each reverted, with `OS_REPORT_WITHIN` cut to 3 s: an OS that reports nothing (the changer
changes nothing, the witness hears nothing, the store tells no listener) skips the append, create, remove and
change-between-waits tests, #775's three store tests and #798's test, each naming the OS. With the witness hearing,
`WITHIN` cut to 5 s, troupe's watch planted to hear nothing, the child planted to print QUIET and the store planted to
tell no listener: the five in-process raw-watch tests fail as "troupe's watch of … delivered nothing within 5.0 s of
the OS's own report" (0.3 s to 3.5 s after the write), the 10,000-file test as "the child's watch reported nothing,
though a second watch … heard the change 2.559 s after it: the watch broke", the store tests as the store's, and #798's
as "following (seq 1) delivered nothing". Unplanted, the changed files gave 22 passed and 2 skipped at a load of about
12: one skip is Windows-only, and the other was the create test, whose two watches both heard nothing for 120 s. Run
alone straight after, it passed three times, the first only after 70 s.

### D10. #800 and #801: the fastest delivery is timed from the OS's report

Three local commit checks in a row each failed one "fastest under the bound" test: the raw watch's append test
(troupe#800, the fastest 0.35 s at a load of about 15), the port subscriber's (troupe#801, at a load of about 5), and
the store listener's (#775's, at 14 to 19). Each samples deliveries until one is under `BOUND` or the 60 s slow
stretch passes (`watched_delays`), with every delay measured from when the writer's call returned. So each failure
was a whole minute in which no delivery came within 0.25 s of the write. That's D5's kind again: `fseventsd`'s lag
under load counted as troupe's. Following's test (`FOLLOW_BOUND`) has the same exposure and hasn't failed yet.

Owner decision (2026-12-15): time each fastest delivery from the witness watch's first report of the change, not from
the writer's return, and say so in the four scenarios ("within the bound of the OS reporting the write").
`from_report()` in `storetesting.py` does it, waiting on `OsReports.first()`. Each test takes its `since` before the
change begins, so a report that comes before the writer's call returns still counts. If the witness's own thread
records its report after troupe's delivery, troupe added nothing measurable and the delay is 0. A witness silent past
`OS_REPORT_WITHIN` skips the test naming the OS (D9). `BOUND`, `FOLLOW_BOUND`, `STALL_SECONDS` and the slow stretch
are unchanged: only where each delay starts moves. The median of the first five is timed the same way.

The port test also guards against a store that only polls, by counting a delivery only when its event came soon after
the subscriber's last notification (load-flakes D4). Timed from the report, that guard has to count from the report
too: a poller delivers no sooner than `SUBSCRIBE_POLL_SECONDS` after its last notification, so a delivery counts only
if the OS reported its event less than `SUBSCRIBE_POLL_SECONDS - BOUND` after the last notification before the write
began. A notification at or after that start can't be the last one, since the delivery's own may come before a late
witness records its report. So a poller's delay from the report is never under `BOUND`, whatever the OS's lag. The
port test needs to know where the installed store writes for its witness, so it asserts the store is the text store
and watches its `events_dir`.

That leaves a residual: when the OS takes longer than about 0.65 s to report every write for a whole slow stretch, no
delivery can count, because no delay can then tell a watch from a poller. #775's hunt (below) hit it twice in 75
rounds: every delay was 0 to 0.03 s from the report, and the guard counted none. Coordinator decision (2026-12-15):
keep the timing guard, and when no sample could count because of the OS's lag, skip naming it, by the owner's rule
for silence in D9. The skip message lists each sample's lead. Asking the store whether it said it polls was weighed
and turned down: it trusts the code under test to report its own polling, so a store that polls without saying so
would pass, and the independent timing check is the guard's point. Planted, with `fseventsd` pinned near 100% CPU
and reporting each write 2 to 14 s late, a store that only polls skips, as it should. With the report taken as the
writer's record returning, a prompt OS, it fails: counted delays of about 0.89 s, leads of about 0.13 s. A delivery
1 s late fails. A witness planted to record every report 1 s late skips, with leads of about 0.995 s.

The witness runs troupe's own watching code, so a slower stream setup would slow both watches alike and pass every
one of these tests. A unit test now pins what makes the macOS stream report at once: latency 0, `NoDefer`,
`FileEvents` and `SinceNow`, recorded from the `FSEventStreamCreate` call. Linux's inotify and Windows'
`ReadDirectoryChangesW` have no latency setting to pin.

The first planted run, at a load of 46, also showed D3's kind once more: following's test timed out in
`Child.finish()`, which runs after the test's own cleanup, and perform and its runner outlived the test. `finish()`
now kills perform before it raises its timeout, so that can't happen to any of the three tests that call it.

The guard's full check for this commit then failed following's test once more, and it was the test's fault. The
child's handshake gave up waiting for the test to say an event was shown after `WITHIN` (30 s), printed `UNSHOWN` and
wrote its remaining events at once. Since D8, showing an event may lawfully take up to `MEASURE_WITHIN` (the OS's
120 s, then following's 30 s). So under load the child wrote seq k before the test had told it k − 1 was shown,
k's report came before the test began timing it, and `from_report` waited out the OS's bound and skipped. The
handshake now waits `SHOWN_WITHIN` (`MEASURE_WITHIN + WITHIN`), and the child's run limits grow by
`watch_only_seconds(SHOWN_WITHIN)`, the longest the test can run. An event shown before the child was told its
predecessor was now fails naming that, instead of waiting out the OS's bound. Planted with the handshake giving up
after 0.5 s and the test 1 s slow to answer, it fails: "following showed seq 2 before the child was told seq 1 was
shown".

That skip then failed in the test's cleanup, in troupe's own code: `CancelSignal.bind()` keeps each call's loop and
never lets it go, so `request()` after the call has ended and its loop has closed raises "Event loop is closed". That's
a product bug, filed as troupe#802 (coordinator decision 2026-12-15) and left alone here. Following's test now asks
for the cancel only while following still runs, citing #802. With the planted handshake, it then fails with the
handshake's message alone.

The full check for the review's fix then failed #783's own test, `test_a_change_made_while_nobody_waits_is_reported_by_
the_next_wait_at_once`, with "no zero-timeout wait reported its change in 2 tries". That's this decision's kind again.
Each try slept a fixed half second and then asked a zero-timeout wait, which can't report a change the OS hasn't
reported yet. When `fseventsd` took longer, each try waited out the OS, and the 60 s budget ended after two. Now each
try waits for the witness's report of the change, and only then keeps the quiet half second before the zero-timeout
wait. The slow stretch's budget counts from each report on, and a witness silent for `OS_REPORT_WITHIN` skips (D9).
Planted, a watch that only notices changes while someone waits fails: "no zero-timeout wait reported its change in
85 tries". A silent witness skips. Unplanted at a load of 3 the witness reported 0.23 s after the change and the test
took 5 s; at 11 to 15 it took 38 s twice and skipped twice, the witness silent for 120 s.

The same pattern was then looked for across every test that waits on a watch (coordinator, 2026-12-15): a fixed
sleep, or a fixed timeout, followed by an expectation that the OS has already reported. Every other fixed wait on a
delivery runs against a fake, silent or polling watch, and the quiet tests sleep only to show that nothing happens.
One more was found, in the port test: a 0.5 s sleep after each subscription "for a fresh subscription's own wake",
then the first wake taken as the delivery. A wake the OS reports late lands after the write and is timed as the
delivery before the store has the event. Now `delivered()` waits past any wake that doesn't carry the event, and takes
the delivery's time from the first wake after which the store has it. Planted, a spurious wake just after each write
passes. A delivery 1 s late and a store that only polls still fail.

Checked with planted faults, each reverted. A delivery 1 s late fails each of the four on its bound, with delays
of about 1.005 s. For the raw watch, troupe's side of `heard()` waited 1 s. For the store and port tests, the store's
`_notify` slept 1 s. For following, the test's receipt of each event slept 1 s and counted it 1 s later. Slowing
following's output instead trips the test's stop check first. Shifting only the time, without the wait, trips its order
check, or uses up the child's turns: those are sized on the fact that a delay from the report can't be longer than the
measurement takes. Run under the slot, each of these failed the same way again. One combined run is worth recording:
with the FSEvents latency also planted at 1 s, following's 1 s late delivery passed. The latency delays the witness's
report too, which is the hiding the pinning test exists for. A store whose watch is refused, so
that it only polls, still fails the port test whenever the OS is prompt (above). An FSEvents latency of 1 s fails the pinning test
(`assert 1.0 == 0.0`). Unplanted, the changed files and the three tests that call `Child.finish()` gave 97 passed and
1 skipped (Windows-only) at a load of about 4, and 34 passed and 2 skipped at 13 to 25, where the store listener's two
watches both heard nothing for 120 s.

#775's hunt then ran on the working tree, with a diagnostic in following's failure message: when the child's append
returned, when the witness reported, when the store's own watch reported, when the store woke following, and when
following read the run. A planted drop of following's wakes shows it naming the gap ("the store's watch at [0.035],
the store woke following at [0.036], and following read the run at []"). `scripts/flake_hunt.py --workers 5 --rounds
15 --load 2` over `test_processes.py`, `test_platform_watching_integration.py`, `test_run_queries.py` and
`test_event_subscription.py` gave 75 rounds, 67 passed and 8 failed, with the machine's own load peaking at about 80
(`fseventsd` at about 93% CPU). Following's test passed in all 75. The port test failed twice: its guard could count no sample while the OS lagged (above).
Three failures belong to other tests, with other kinds, and are filed on their own (coordinator decision,
2026-12-15): troupe#805, following a killed perform stops just past a fixed 4 s bound (5 rounds); troupe#806, a
refused watch's poll test waits a fixed 10 s for the writer (1 round); troupe#807, a perform child ends
`could-not-start` (1 round).

The last failure was this decision's kind once more: `test_the_first_event_reaches_a_listener_that_subscribed_before_
events_existed` held the store to a report 1.6 s after the write began and failed 30 s later. Its witness watches the
nearest existing ancestor, the theatre itself, because `events/` doesn't exist yet. The writer takes its lock in
`.troupe/local/`, writes `.troupe/`'s dotfiles and makes `events/` before it appends, and the witness reports each of
those. So the clock can start on a change that isn't the event's, and a writer stalled between them (the poll test
failed in the same round, with no OS watch at all) leaves the store held to the wrong report. The cross-process
subscription test watched the ancestor the same way. Both now use the timed writer, which prints when its append
begins as well as when it returns, and start the clock from the first report at or after the append began: every
change before it is the writer's preparation. Planted, a store whose watch never reports still fails: "the store
delivered nothing within 30.0 s of the OS's own report of the change (5.187 s after the write)". The same run's
StopIteration warning, from the cross-process test's reader thread after a skip, is gone: the reader ends with the
subscription.

Starting the clock at the append left the witness deaf to it on Linux and Windows (#803's review). A watch there sees
only its own directory's entries: inotify, and `ReadDirectoryChangesW` without its subtree. The append is in
`events/`, below the ancestor, so the witness's only reports were of the preparation, all before the clock. A store
that never delivered would then skip as the OS's silence instead of failing. macOS's FSEvents stream sees the
subtree, which is why the plant failed here. The witness now moves its watch toward `events/` as the store does
(`OsReports(..., toward=)`, after `TextStore._rearm`): on each report it watches the nearest directory that exists,
and looks again after each move, since a directory made before the new watch was armed is one that watch can't
report. The move itself counts as a report: an append made before the new watch was armed can't be reported by it,
and the store, moving on the same report, reads then and finds it. Planted, a store that never delivers fails both
tests on macOS, the witness now on `.troupe/events`. A test of the witness itself, judged by a second witness on
`events/`, fails on Linux and Windows if the moving witness doesn't hear a write there. The move's report is made
before the witness names its new directory, so that test, taking its start once the witness names `events/`, counts
only a report of the write, not of the move (#803's second review). It requires the move on any report made once
`events/` exists, after a second change in the ancestor that comes after the mkdir, so a spurious early report on a
fresh watch can't start its clock. Planted, a witness that never moves fails ("still watches …, 30.0 s after a
report made once … existed"), and so does one that moves and then hears nothing ("delivered nothing within 30.0 s").

The removed-directory unit test had moved to `heard()`, which polls short waits, and #803's CI on macOS (Python
3.15) failed it once: the removal fell between two waits before the OS had reported it, and the next wait rightly
raised that the directory was missing, as a wait that starts after the removal does. Its scenario is a wait under way
while the directory goes. So one wait spans the removal again, and is held to the witness afterwards: it must have
returned within 30 s of the witness's report, and if it times out it skips only when the witness heard nothing too.
The removal waits until the wait is under way (its lock held, and still held after a pause), and a spurious wake
before the removal is waited past. Planted, a watch that sleeps through the removal while the witness hears it fails
("the wait slept through the removal, which the witness heard").

## Proof after the fix (task 5.1)

Windows, from the probe pull request troupe#782, which ran the fixed tests from their own files beside the old
bodies, on Python 3.14 and 3.15, in both of its rounds:

| Test | Before (old body) | After (fixed test) |
|---|---|---|
| #779, `test_performance_lease.py`'s ended-holder claim | 7 failures in 1500 | 0 failures in 600 |
| #777, `test_run_host.py`'s held standard error | 2 failures in 400 | 0 failures in 160 |

macOS, the local hunt: `scripts/flake_hunt.py --workers 5 --rounds 15 --load 2` over `test_processes.py`,
`test_platform_watching_integration.py`, `test_run_queries.py` and `test_event_subscription.py` (#775's file, with
#783's, #798's and #801's added), on 0da9ab5e with this commit's two test nits, with `fseventsd` quiet (owner
decision, 2026-12-15: the proof runs once `fseventsd` has settled). Sampled each minute, `fseventsd` stayed under 8%
CPU for most of the run, and reached 44% and 53% only in its last two minutes. The machine's load ranged from 5 to 28.
75 rounds, 75 passed: 0 failures and 0 skips, so the witness heard every write within its 120 s.

An earlier run of the same hunt on 0da9ab5e, with `fseventsd` pinned near 100% CPU, can't stand as the proof, but it
shows the skips doing their job: 73 of 75 rounds passed, with 0 failures in the tests of #775, #781, #783, #798, #800
and #801, and 16 skips each naming the OS (14 with the witness silent for 120 s, 2 in the raw-watch tests). Its two
failures were fixed wall-clock bounds on following under load, in tests this change doesn't touch, now troupe#805
(following a killed perform) and troupe#808 (following an interrupted run, 6.2 s against
`SUBSCRIBE_POLL_SECONDS + 5`).

The guard's full check of 0da9ab5e passed: 12933 passed, 23 skipped, one of them the port test's witness silent for
120 s.

## Risks / Trade-offs

- [`ended_process()` holds a handle for the block's length] → Bounded by the test. Nothing else depends on that
  process.
- [The release file leaves the holder running until it sees the file] → It polls every 50 ms and ends within one
  poll. On Windows the job close has already ended it.
- [The namespace token's stability over time (D4)] → A product question for the owner, raised separately with the
  evidence. Not fixed in this change.
- [#775 may remain the OS's limit] → It did, in a full check: the OS was silent past 120 s. The owner's decision (D9)
  skips the test then, but only when an independent witness watch heard nothing either.
