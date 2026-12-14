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
the store (#775)". Both plants were reverted.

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

## Risks / Trade-offs

- [`ended_process()` holds a handle for the block's length] → Bounded by the test. Nothing else depends on that
  process.
- [The release file leaves the holder running until it sees the file] → It polls every 50 ms and ends within one
  poll. On Windows the job close has already ended it.
- [The namespace token's stability over time (D4)] → A product question for the owner, raised separately with the
  evidence. Not fixed in this change.
- [#775 may remain the OS's limit] → If so, the test's verdict on a silent OS is the owner's decision (D5), asked with
  the hunt's counts.
