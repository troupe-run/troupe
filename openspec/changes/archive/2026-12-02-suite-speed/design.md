# Design

## Context

Profile of main at 56869840 (2026-12-02; the numbers are in #587's comments):

- **CI, merge-queue run 46803023987:** Ubuntu 3.14 ran its tests in 653 s on 4 workers (≈2,600 worker-s), macOS 3.15 in
  1,320 s on 3 workers, Windows 3.15 in 2,376 s on 4 workers (≈9,500 worker-s, a 41-minute job).
- **Local, the owner's Mac:** 764 s at the owner's 6 workers and 569 s at 10, for 4,071 worker-s. CPU was only 2,540 s,
  so the workers spend about half their time waiting.
- **What the tests start:** 64,722 git processes in the test processes, plus those of 1,251 CLI child processes; 66,306
  fsyncs; 561 performs; 1,786 `git worktree` calls; 1,390 theatres (1,249 template copies, 141 fresh).
- **Per CLI command:** status 2, diff 2, config set 11, approve 13, perform 44 for one step and 79 for a 2-step flow.
- **The flows matrix** (`test_flows_matrix.py`, 13% of local worker-s, the slowest Windows cases at 35–77 s): 48 tests,
  48 performs, 3,250 `read_state` calls and 5,681 `read_runs` calls.
- **One flows file profiled alone** (`test_flows_settle.py`, 46 tests, 175 s): the performs take 107 s, defining actors
  and flows through config takes 32 s, and template copies 3.6 s. Most wall time is spent waiting on git's output
  and in slow file opens.

## Goals / Non-Goals

**Goals:** the full check under 450 s on the owner's Mac at normal load (with the owner's own worker count), Windows
legs comfortably under 30 minutes, and then lower timeouts with headroom.

**Non-Goals:** any change to troupe's code or behaviour, including caches (owner, 2026-12-02); fewer Hypothesis
examples or dropped parameters, unless the owner agrees for that test; changing the owner's
`PYTEST_XDIST_AUTO_NUM_WORKERS`.

## Decisions

**D1. The flows matrix asks each distinct question once per state.** For each state, the test judges every command
for every ref, then follows every command a refusal or message suggests: it judges the suggestion, rehearses it, and
judges it again. Many messages suggest the same follow-up, so the same command with the same ref is judged and
rehearsed many times on a state nothing has changed. The test already asserts that nothing changed: its fingerprint
must match after judging and rehearsing. The follow-ups are grouped by what decides their outcome, the command, the
ref and whether the first refusal said to wait. Each group runs once, and a failure lists every message that suggested
it. The claim stays the same: every suggestion any message makes would succeed. Alternative: memoising `judge` inside
the test. Rejected: it hides which calls repeat, and with a `hold` the state does change between phases.

**D2. Configured theatres come from templates (withdrawn).** The owner redirected this on 2026-12-02 to a test-layer
audit, whose moves are their own change, `test-layers`, under #587. The design as it was: `actor()`, `three_steps()` and
`flow()` define actors and flows by recording config changes, flushing, and committing in each test. The result is the
same for every test that asks for the same definitions. They are built through `gitrepo.from_template`, keyed by the
definitions (a canonical JSON of the actors and the flow), so each test process builds each shape once and copies it, as
`committed()` already does (theatre-template-and-guard-xdist design D1–D3). A test whose claim is about defining config,
or about its lineage, keeps building its own. Alternative: shared session fixtures holding a theatre. Rejected: tests
change their theatre, and a copy is what keeps them apart.

**D3. The Windows legs' worker count is measured, not guessed.** `scripts/check.py` already passes `-n auto`, which
pytest-xdist reads from `PYTEST_XDIST_AUTO_NUM_WORKERS`. The spec now says so. The Windows legs were measured on this
change's CI runs at 6 and 8 workers against 4, with a step logging Defender's real-time and exclusion settings.
Outcome: Defender's real-time scanning is off, with C:\ and D:\ excluded, so it isn't a factor. More workers than
the 4 CPUs didn't help: 2,321 s at 6, 2,184 s and 2,264 s at 8, against 1,417 s at 4 in the same run. The time
varies more between runners than between counts. So the legs keep one worker per CPU, and the experiment and the
Defender step are removed.

**D4. The timeouts come down last, from measured times (moved to `test-layers`, owner, 2026-12-02).** Once D1–D3 have
landed, the slowest leg's tests time on the last two runs sets ci.yml's check-legs `timeout-minutes`. It's that time,
plus the 5-minute stall limit (`faulthandler_timeout = 300`), plus about 25% headroom, rounded up to 5 minutes. That
keeps the quality-check requirement that the stall limit sits below the job's timeout by more than the suite takes. The
guard's `CHECK_TIMEOUT_SECONDS` (900 s stopgap, troupe-run/infrastructure#445) is listed for infrastructure, sized the
same way from the local full check. Each value carries a comment citing #587.

**D5. Repeats inside one command are a separate issue.** The merge-in-progress check (`rev-parse --git-path MERGE_HEAD`
and `HEAD^@`) runs once per config directory, which is 6 times in a perform. `resolve_command_ref` and `read_state` each
read the runs. Fixing either changes troupe's code, so it's troupe-run/troupe#604: compute once per command and pass it
down, not cache.

## Risks / Trade-offs

- [A deduplicated follow-up hides a message-specific failure] → The groups are keyed by everything the follow-up's
  outcome depends on. A failure names every message in its group.
- [A template copy differs from a fresh build in a way a test depends on] → Templates are used only through
  `from_template`, which refreshes the index and file times. Any test whose claim reads config's own history keeps
  its own build.
- [More workers on 4 vCPU raise contention flakes on Windows] → The count is chosen from CI runs, flakes count against
  it, and the default stays per CPU everywhere else.
- [Cuts fall short of 450 s locally] → The remaining levers are listed with their measured cost in #587. The rest is
  the owner's call: D5's production fixes, or fewer examples in a named test.

## Migration Plan

One branch, several pushes: D1 and D2 first, measured locally and on CI; then D3's count; then D4's timeouts. Rollback
is reverting the commit, since none changes behaviour.
