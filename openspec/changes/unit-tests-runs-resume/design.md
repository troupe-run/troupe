# Design

## Context

- `resume` builds a `Paused` and hands it to `carry_on_paused`, which `answer` shares (questions D11). It resolves the
  run, reads the state, runs the home checks, decides, prepares perform's driver, plans the remaining steps with config
  as at the performance's start, then either rehearses or, holding the performance's claim, decides again, records
  the batch and drives the rest (pause-and-resume D8, D9).
- Its only tests are integration tests on a git theatre, with actor steps that start a scripted runner. The mutation
  run uses only unit tests, so all 524 mutants count as not reached.
- A spike on main (e9a09edc) showed `perform` and `resume` run in process on a theatre whose version control is the
  files adapter (`defaults.VCS = "files"`, as the config commands' unit tests do), for a flow of `wait` steps: refused
  before due, then resumed twice to the end. Tool steps run in process; only actor steps start a runner.

## Goals / Non-Goals

**Goals:**
- `troupe.core.runs.resume` at or over 60% in a local mutation run of the unit tests, aiming well above it.
- Each test checks real behaviour (what's recorded, returned or sent), and is named for what its body checks.

**Non-Goals:**
- Changing what resume or answer does. A defect found on the way is raised as its own issue.
- Moving or removing the integration tests: they still cover git, worktrees and real runners.

## Decisions

### D1. A files theatre where tool flows are performed in process

`tests/resumetesting.py` holds a `Theatre`: a directory with `.troupe`, the files version control by name, an
in-memory artifact store, a session whose clock the test sets (and zone, for a question's deadline), and the updates
sent. It defines flows by recording config as config set does (`record_change` and `flush`), performs one with the real
`perform`, and calls `resume` or `answer` as the client protocol does. It reads back a stream's events and the
performance's runs.

Alternative: build states at the store layer only (as `flowstates.py` does). Rejected for the main paths: resume
reads config as at the performance's start, and the steps it drives next are perform's, so a real perform gives the
state resume actually meets.

### D2. The main paths go through `resume` and `answer`

Flows of `wait` and `ask` steps reach: the home checks and the decision's refusals, the rehearsal (steps after,
none after, a failed question), the claim and the second decision, the Ctrl-C before the batch (the session's cancel
set before the call: nothing earlier reads it), the batch recorded as the person with their reason and troupe's
own lineage for a limit taken after the deadline, the remaining steps driven, the last step landing, and the result's
run, performance and landing summaries.

### D3. Helpers are tested directly where a flow can't show them

- `_claim`: the claim taken; `performance.running` re-raised when the refreshed decision allows; the refreshed
  refusal raised instead when it refuses; any other error passed through.
- `_identity`: an identity returned; anything else is a `TypeError` naming it.
- `_base_of`: the holder's base and prefix (prefix defaults to empty); with no holder, or a holder without a base,
  perform's own `_base`.
- `_built_on_by`: None with no holder; otherwise the holder's run and the work it holds, from a recorded worktree run.
- `_commands`, `_reentering`, `_nothing_after`: where D2's flows leave a value unchecked.

These take real recorded runs where they read them (`RunView` from the store), and small fakes only for what they
pass through.

### D4. Re-entry is recorded from a real record, and its driver replaced

An actor's run paused mid-step can't be made in process: the actor's runner is a process. So the flow
`[wait, writer, wait]` is performed in process up to the wait, the wait is carried on with `_drive` replaced so
writer never starts, and writer's run is then recorded at step 2 from `tests/fixtures/mid-step-paused.json`, through
the `Run` aggregate (so each event is also checked against its topic's schema by `protocol_guard`).

The fixture isn't written by hand. It's what a real perform records for the scripted runner's writer calling wait
mid-step at step 2 after a flow's wait, with what changes from run to run as placeholders (the run's id, base,
baseline tree, conversation, config, direction, cue, scratch directory, active time and clones).
`tests/integration/test_resume_mid_step_fixture.py` performs that flow for real and fails when the normalised record
differs from the fixture, writing what it records now for the fixture to be replaced. So a change to what perform
records can't leave the unit tests passing against a shape troupe no longer records. (A first, hand-written state
had already drifted: it named the wait's run as `builtOn`, which perform never records after a tool step.)

The stand-in version control answers `has_tree` for the trees the test says exist, so all three things re-entry
needs (conversation, worktree, baseline tree) can each be missing. Then:

- resume refused when the run can't carry on (`cannot_carry_on`), naming what's missing;
- a rehearsal re-plans the step at the run's own base and rehearses it with the steps after it, recording nothing;
- a resume records only `Run.Resumed` and hands `_drive` the step and the rest, `earlier` up to the step before, the
  run before as `built_on`, and a `reenter` that re-enters the paused run with the tool's output. `_drive` and
  `reenter_step` are replaced in `resume`'s namespace by recorders, since the real driver would start the runner.

Alternative: leave re-entry to the integration tests. Rejected: it's new code (#724) and about a sixth of the module.

### D5. Checking the score

With the orchestrator's slot, a local mutation run of `troupe.core.runs.resume` with the unit tests only, following
the recipe in a throwaway clone. These tests start no process. Survivors left are answered with a test, or named here
with why they can't be caught.

Result (2026-12-10, on e9a09edc): 0% before; 86.5% (526 of 608) with the first tests; **89.1% (542 of 608)** after
tests aimed at 16 survivors. The 66 left, by mutant number:

- **Read by nothing for resume** (equivalent): the `Resume` command's `ref` and `recording` (`resume` 1, 10;
  `carry_on_paused` 52, 180 to 188, 208, 240), since the paused-flow decider reads neither; who's passed to a resume's
  command (209), which ignores it; the check's name (`resume` 22, 31, 32; `carry_on_paused` 35), since `checks_for`
  only treats approve, reject, discard and diff differently; `held=None` for `False` (29); `runs=` passed to
  `read_state` (20, 25), which only saves a second read.
- **The same result either way** (equivalent): `_commands`' person actor (3, 6), the store's own identity anyway, and
  troupe's reason when troupe records nothing (28); `recordable`'s reason (120); `Performed`'s kind for a flow (166,
  170, 171), which `rehearsed` only compares with "actor"; re-entry's `rest` (101, 103) and the rehearsal's `runs`
  (127), equal to `left.steps` or unread when the holder has a base; re-entry's `then` (277), always there; resolving
  who gives a resume (41).
- **`_record`'s effects wiring** (11, 15 to 29, 38, 40): no resume or answer decision has an effect, so `Effects` and
  its notice are never called.
- **Need an actor's ended work, which only a runner makes**: the settle hint when the drive fails (190), the work the
  next step is built on (287, 309, 365), landing it at the end and its summary (341, 390, 393 to 395, 410, 413), and
  the checks decided again under the claim (222, 229, 230), which only refuse for states between two processes. The
  integration tests (`test_flows_resume.py`, `test_flows_mid_step_resume.py`) cover these.

## Risks / Trade-offs

- [The files theatre isn't what users run] → it's what the config unit tests already use; git-only behaviour stays in
  the integration tests.
- [Replacing `_drive` in one test] → only where the real one would start a process; the test asserts the call's
  arguments, which is what resume decides.
