# Tasks: remove-gates

Groups 1 to 6 are built on main as it is. Groups 7 and 8 need S3 (#897) on main: before starting them, rebase onto
it (safety copy first) and re-run the suites groups 1 to 6 touched.

## 1. Protocol

- [x] 1.1 Schemas (D1, D3, D4, D5, D9): `config/actor` without `approvers`; `events/run-cue-raised`,
  `run-gate-passed`, `run-changes-approved` and `run-changes-rejected` removed; a new `events/run-landing-conflicted`
  (`files`, at least one, and `role`); `run-changes-accepted` and `run-changes-discarded` gain `role` and `holder`,
  present together or not at all; `performance-started` and `run-started` without approvers; the client approve and
  reject requests and results removed; `client/run` and `status-result` change states (`went-on`, `conflicted`; no
  `waiting`, `approved`, `rejected`) and no approvers; `error/gate` removed and `error/cli` (`cli.removed`) added;
  `run.changes-settled`'s `settled` enum; packaged copies and generated models regenerated; the feat commit's
  `BREAKING CHANGE:` footer. Verify: the strict protocol tests and the packaged-copy and model drift checks pass, and
  schema tests refuse an actor's `approvers`, a conflict with no files, and `role` without `holder`.

## 2. Config

- [x] 2.1 An actor's approvers are refused (D1): `kind_checks` refuses `actors.<name>.approvers` with the fix,
  before the schema; on stored config at any change and at perform; `gates.resolve`, `approvers_problems`,
  `config/approver_checks.py`, the role rename's approvers entries and `DEFAULT_APPROVERS` go. Verify: unit tests for
  each `actors` scenario of the refusal, an integration test that config seeded with approvers is refused on the next
  `config set` and on `troupe perform writer` with `.troupe/` unchanged, and the `config-renames` scenario that a
  role's rename emits no approvers entry.

## 3. The landing check

- [x] 3.1 `flow_turns.decide_landing` (D2, D3): clean records troupe's `Run.ChangesAccepted` and the performance's
  end `completed`, with the apply as the effect before it; a conflict records `Run.LandingConflicted {files, role:
  director}`; no work ends `completed` with nothing settled. `decide_troupes_turn`, `decide_troupes_pass`,
  `keep_at_end`, `land_at_end` and `atEnd` go. The aggregate allows one conflict after the end and before a settle.
  Verify: decider unit tests for every `landing-check` scenario on clean, conflict and no work; aggregate tests that a
  second conflict, a conflict before the end and a conflict after a settle are `run.out-of-sequence`; a hypothesis
  property over flows of 1 to 4 steps, with and without a conflicting file, that a flow reaching its landing either
  ends `completed` with the whole diff applied or stays open with exactly one conflict and no file changed.
- [x] 3.2 Settling a conflict (D5): accept applies again (clean: `Run.ChangesAccepted` with `role: director` and
  `holder`; still conflicting: `run.changes-conflict` with files, nothing recorded); discard records
  `Run.ChangesDiscarded` with `role` and `holder`, removes the worktrees, and ends the performance `rejected`; both
  only in the performance's home; rehearsal of each. Verify: integration tests through the client protocol and git for
  each `landing-check` settle scenario, including sam (not a holder) settling with `holder` false and no `--override`.
- [x] 3.3 The approvals (D6): until S3 lands, the landing's acceptance carries troupe's entry alone (`role` troupe,
  no holder, `landing: {outcome}`); `lineage`'s rule "approvals come only from exits and the landing check" enforced
  where events are recorded. Verify: unit tests that a config change, a plain accept of failed work and a discard
  carry no approvals, and that the landing's acceptance carries troupe's `clean` or `conflict (files)` entry.

## 4. Gates out of the drive, the decider and the queries

- [x] 4.1 No gate at a step's end (D2, D7): `decide_step_end` records the end and exit only; the next step starts on
  the work so far; `WENT_ON`, `whole` settling and the stranded checks read `Run.Exited` and `came_from` instead of
  `Run.ChangesApproved`; `runs/gate.py` and `core/gates.py` go, keeping `troupe_actor`, `source_actor` and
  `troupe_command` where their callers move them. Verify: the flow decider suites, carry-on, resume and settle suites
  pass on flows of several steps with no wait between steps; an integration test for each `flows` scenario on a stop
  part-way (failed step, Ctrl-C between steps) settled whole by accept and by discard.
- [x] 4.2 Changes states and status (D9, D3): `went-on` and `conflicted` in projections and status; status lists a
  landing conflict first among what waits, with its fix; logs show it after the run's events; perform's exit 4 and its
  line at a conflict; no approvers or gate lines anywhere. Verify: unit tests of the projections and the rendered
  lines for each `status-and-logs`, `cli` and `landing-check` wording scenario; the client protocol's status result
  validates against its schema.
- [x] 4.3 Removed commands (D4): approve and reject go from core, the client dispatch and the CLI's commands; the CLI's
  `cli/removed.py` refuses `troupe approve` and `troupe reject` with `cli.removed`, exit 2, sending nothing to the
  core; the gate error codes go. Verify: CLI tests that each is refused with the message, fix and exit 2, and that
  `--rehearse` and `--override` given with them get the same refusal; a test that `cli/removed.py` lists exactly
  approve and reject; the error-codes reference regenerates without the gate codes.

## 5. Old records

- [x] 5.1 The 0.8.0 rule for gates (D10): `old_records.py`'s test for "old" adds approvers in the start and any gate
  event; an ended one reads as history in status and logs with its gate events; an open one is refused with
  `performance.recorded-before` by every command but status, logs and discard; discard works. Verify: integration
  tests on a store seeded with an ended and an open performance written in today's (S2) shape with gate events, and a
  test that no module but `old_records.py` decodes the gate events' topics.

## 6. Docs and specs that don't need S3

- [x] 6.1 The glossary (*gate* removed, pointing to *approval* and *landing check*; *approver*, *cue*, *waiting*
  updated), `the-company/approvals-and-decisions.md` replacing `gates-and-decisions.md` with every link moved, flows,
  roles, lineage, the CLI page, events and error codes, the walk-through of every cue without gates, and the question
  format's gate test case as a plain choice (with its test). Verify: the docs checks in `scripts/check.py` pass (links,
  reference pages, glossary), and `grep -rn "troupe approve\|troupe reject\|approvers" docs` finds only the
  `cli.removed` and old-record mentions.

## 7. After S3: the audition and the approvals path

- [x] 7.1 Rebase onto main with S3 (safety copy of uncommitted work first). Verify: the suites of groups 1 to 6 pass
  on the rebased branch.
- [x] 7.2 The landing's approvals list: troupe's entry appended to S3's one function (D6), `handling.record`'s
  approvals check widened to S3's exit approvals, and the landing reached by an exit routed to `land`. Verify: integration tests that `review#1 approve (ada, director, holder)` then
  `troupe: clean` is recorded, and that a flow whose exit routes to `land` lands through the check.
- [x] 7.3 The audition (D8): `audition.py` writes the `approve` ask step and no approvers, for every runner; init's
  result and printed next steps. Verify: the `auditions`, `init` and `client-protocol` scenarios as tests, and an
  end-to-end test with the scripted runner: `troupe perform review` exits 4 at `approve`, `troupe answer <p> keep`
  lands `AUDITION.md`, and `throw-away` leaves the files unchanged.
- [x] 7.4 The first run (`opening-night/first-performance.md`): one wait at `approve`, `troupe diff` and `troupe
  answer`, "Let it land without asking", `perform lead` landing at once with how to undo it, and every runner's
  section with one answer line. Verify: the `user-docs` scenarios for the first run, the docs checks, and the scripted
  path run by hand in a throwaway repository, its output pasted into the PR.

## 8. Whole-change checks

- [x] 8.1 `grep -rn "approvers\|GatePassed\|CueRaised\|ChangesApproved\|ChangesRejected\|waiting-at-gate\|gate\.no-cue"
  packages plugins protocol` finds only what refuses or replays the old forms: `old_records.py`; the refusals of an
  actor's or a step's `approvers` (`refused_keys.py`, `kind_checks.py`, `kinds.py`, `tool_steps.py`), the key's
  place in the rendered actor file so the refusal's path shows (`projection.py`) and the note that no actor carries
  them (`changes.py`); the gate events' replay in `runs/aggregate.py`; past releases' CHANGELOG lines; and tests that
  assert refusals, replay or absence. Verify: the grep's output in the PR body.
- [x] 8.2 The full check passes with the slot (`uv run scripts/check.py`), mutation-tested lines of the new decider
  rows included. Verify: its result.

## Workflow follow-up

- troupe-run/infrastructure: `oob/troupe-spec-purposes.json` loses `gates`, gains `landing-check`, and takes `actors`'
  new Purpose (no approvers), in a pull request after this one merges.
- Tell the orchestrator where the approvals-and-decisions wording is, for website#251.
