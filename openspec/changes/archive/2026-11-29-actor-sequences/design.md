# Design

## Context

See proposal.md for why. After `performances` (#545), these parts of the code shape this change:

- **Config kinds.** Config has two kinds, `actors` and `runtimes` (`troupe.core.config.kinds`). Each has a JSON
  Schema in `protocol/schemas/config/`, pydantic models generated from it (`scripts/generate_models.py`), cross-kind
  rules checked whole (an actor naming a runtime that exists), a projection to `.troupe/<kind>/<name>.yaml`, and
  renames (`config mv`). A runtime's rename carries the actors that name it.
- **perform is one run.** `troupe.core.runs.perform.perform()` refuses what it can, syncs config, then records one
  performance and one run.
  - The run happens in a worktree made at HEAD (`workspaces.plan_worktree`, `make_worktree`).
  - It's captured against the commit (`workspaces.capture`, `vcs.capture(path, baseline, …)` with the base commit as
    the baseline).
  - The gate comes last: a cue with the end, or troupe's turn (`gate.troupes_step`).
- **Settling.** `troupe.core.runs.changes` handles `keep`, accept, discard and `record_settling`, and
  `troupe.core.runs.gate` handles approve and reject. Every one acts on one run. `queries.resolve` maps a reference to
  one run id.
- **Status** returns a list of run summaries. Since #545 each summary names its performance and step.
- **Config at a version.** Config has no read at a past version. A run's start records the config heads it used.

## Goals / Non-Goals

**Goals:**

- A flow runs start to finish unattended with the default approvers, and lands its work in one all-or-nothing apply.
- One driver runs every performance: an actor's is a flow of one step. There's no second path for single runs.
- What each step saw and was told is recoverable from the record: its direction by reference, and its base and
  baseline in its run's start.

**Non-Goals:**

- Fork and join, loops and swarms (#145 to #147), retrying a step, and resuming from a step.
- Notes and structured outputs between steps beyond the brief.
- Supervision beyond the terminal (#63).

## Decisions

### D1. The `flows` kind follows the runtime's pattern

- **Schema:** `protocol/schemas/config/flow.schema.json` describes `{steps: [{actor, direction?, approvers?}]}`, with
  `steps` at least one item and `approvers` referring to the actor schema's definition. Models are generated as for
  the other kinds.
- **The kind:** `kinds.py` gains `FLOWS`, and its cross-kind rules join the actor-runtime ones:
  - a step naming a missing actor;
  - a step naming an actor that works in the theatre;
  - a flow named like an actor.

  Each is a `Problem` whose `related` paths include the actor, so a merge that breaks one is a conflict on both
  sides.
- **Projection:** a flow is written to `.troupe/flows/<name>.yaml` like a runtime file, and hand edits and hand moves
  are swept the same way.
- **Renames:** `config mv` accepts `flows.<name>`. An actor's rename carries the flow steps that name it, as a
  runtime's rename carries actors.

Alternatives:

- **Steps on an actor.** Rejected by decision 1.
- **One `flows.yaml` holding every flow.** Rejected: every other kind is one file per entity, so diffs and hand edits
  read the same way.

### D2. One driver runs every performance

`perform()` resolves its name to a **plan**: for an actor, one step; for a flow, its steps. Each step holds its
`_What` (the actor as config defines it), the step's direction and its resolved approvers with their source (`step`,
`actor` or `default`). Every check that can refuse runs over every step before anything is recorded:

- policy and stage;
- the runner installed;
- the runtime and its credential;
- the theatre's HEAD.

The driver then runs steps from a given index. A step is today's single-run body, moved into `_run_step`:

1. the run's lease;
2. its start (in the performance's start batch for step 1);
3. its worktree;
4. the runner;
5. its end;
6. its gate.

After each step, the driver goes on, or stops at a waiting gate or a failure.

`approve` calls the same driver from the next step (D7). Each run keeps its own lease, so a performance's state is
its current run's.

### D3. A step's worktree is the base commit plus the work so far

Every step works from the **performance's base**: the HEAD commit when the performance started, which step 1's run
start records. Step k's worktree is built in three moves:

1. It's made at that base, as today.
2. The performance's diff so far (D4) is applied inside it, all or nothing: new VCS port method
   `apply_in_worktree(path, diff) -> baseline`. The git adapter runs `git apply` in the worktree and returns the
   index's `write-tree`.
3. The worktree's `baseline` is set to that tree.

`capture` already diffs against the worktree's baseline, so the step's diff and its audit cover only the step's own
changes. The run start's workspace records the base and, for step 2 onward, `builtOn`: the run of the step before.

An apply that fails ends the step `could-not-start`, with the error, and the performance `failed`. That shouldn't
happen, since the diff was captured from the same base.

Alternative: **commit each step in the worktree, and start the next from that commit.** Rejected: it writes commits
into the person's repository, which are shared with every worktree, and #153 keeps "committed" for later.

### D4. Each step's end records the performance's diff so far

A worktree run that's a step of a flow captures twice:

- its own diff, against its baseline, as `changes.diff`;
- the performance's diff so far, against the performance's base, as a new `changes.sofar` artifact reference.

`sofar` is left out of a one-step performance's run, since it would equal `diff`.

The last step's gate, `troupe diff <performance>`, and accepting a stopped performance all apply or show the latest
`sofar`. Nothing has to replay diffs in order.

### D5. Gates between steps

- **Approvers:** a step's are resolved by D2 and recorded with their source.
- **A step before the last, with changes:**
  - With troupe first, troupe records `Run.ChangesApproved` straight away. The step's work applies to the work so
    far by construction, so there's nothing to check.
  - With a person first, the cue is raised with the end, as today.
  - `Run.ChangesApproved` settles the run's changes as `approved`. The step's worktree is removed once the next
    step's worktree is made, since its work lives on in the next.
- **The last step:** it reaches its gate when the performance has changes: the step's diff, or `sofar` when the
  performance has more than one step. Keeping applies `sofar`, or `diff` for one step, through `changes.keep`.
- **Lineage:** `Run.ChangesApproved` carries the approval. Lineage's approval rule and the record-time check widen to
  "the event that lets the work through" (`Run.ChangesAccepted` at a gate, or `Run.ChangesApproved`).

### D6. The brief, and the history files

- **The brief:** the step's direction is assembled by one function, from:
  1. the performance's direction;
  2. the step's own direction;
  3. the previous step's brief;
  4. one line per earlier step.

  The previous step's brief comes from its run view: its actor, its outcome, the files its diff names (parsed from
  the diff's `diff --git` headers) and the final message of its result event. It's stored as an artifact by
  reference, as every direction is, so the run start records exactly what the step was told.
- **History files:** before the runner starts, the driver writes `.troupe/performance/<n>-<actor>/` into the step's
  worktree for every earlier step:
  - `brief.md`;
  - `changes.diff`, the step's own diff from the artifact store;
  - `log.md`, a plain rendering of the run's events and notices, produced in core. The CLI's renderer can't be
    imported from core, and the masking is already applied to what was recorded.

  `.troupe/` is never part of a diff, and every runner already refuses to change anything under it.

### D7. Approve carries the flow on

`approve` on a cue at a step before the last records `Run.ChangesApproved` with the person's approval, then calls
the driver from the next step:

- Config is as at the performance's start: `config_at(store, heads)` merges the config history up to the recorded
  heads, the same merge config uses, cut at those heads.
- The command streams perform's updates.
- Its result is a perform result.
- The CLI renders it as `perform` does, with the same exit codes.

At the last step, approve keeps the work as today. `--rehearse` runs every check over the remaining steps and stops.

### D8. A stopped performance is settled whole

`reject` ends the performance `rejected` and removes every worktree it still has: the waiting step's, since earlier
ones were removed as D5 says.

For a performance of more than one step, a failure, a cancel or a perform that stopped leaves the last run's worktree
and its `sofar`:

- `accept <performance>` applies `sofar` (or the failed step's `diff`, when it's step 1).
- `discard <performance>` removes the worktree.
- Both are recorded on the last run, and end the performance if it's open (as #545 built).
- Naming any run of such a performance in `accept` or `discard` is refused with `performance.settled-whole`, naming
  the performance.
- The run that holds the work so far is found by walking back from the latest past runs that never took that work on
  or changed nothing: ended `could-not-start`, stopped with no end recorded, or succeeded with no diff of its own. A
  step that undid the work so far has a diff of its own, so it's never walked past. When the walk ends at a step that
  let its work go on, its `Run.ChangesApproved` isn't final: the whole settle accepts or discards it, and discards
  every run walked past in the same batch and change (#553 deep review F4, F5, pass 2 P2-1). A last step that changed
  nothing itself still holds the work so far (its `sofar`), so it's never walked past; and a run walked past that is
  settled or waiting refuses the settle before anything changes (pass 3 P3-1).
- A performance lease, held by a perform or an approve carrying a flow on across every step and the gaps between, makes
  status read the flow as running and refuses accept, discard and diff with `performance.running` while it's driven
  (#553 deep review F2). accept, discard and approve's carry-on claim it by holding its OS lock and nothing else, so
  no settle races a drive and no second approve waits on the first (pass 2 P2-3, P2-4). A claim waits up to five
  seconds, to ride over a reader's probe and over Windows releasing a lock a little after its holder ends, and every
  holder clears its pid before it lets go, so a pid left in the lease always names a holder that died (pass 3 P3-2).
- Owner decision (2026-11-29), "Stop riding; refuse clearly": run-test-timing D4 governs how a held lease **reads**
  (status, logs, interrupted), never **taking** one. A claim that finds the lock still held by a holder proven ended
  is refused with `performance.lock-held`, naming its pid and saying the OS hasn't released the lock yet; it never
  goes ahead without the lock. This is safe because lock handles are never inherited (PEP 446, and no spawn passes
  them on; `test_platform_locks.py` pins it), so the OS always releases the lock when its holder ends, and the
  refusal is a delay, never a block (pass 5 P5-1, P5-2, replacing pass 4's riding).
- A performance whose latest step let its work go on, where this clone didn't let it go on, is being driven in another
  clone: it reads as `unfinished-elsewhere` and isn't settled here (pass 4 P4-5, pass 5 P5-3). Whether this clone did
  is read from evidence tied to the record (pass 6 P6-1): an approval recorded with the step's end (troupe's, or none
  for a step that changed nothing) came from the clone holding the step's run lease with its `perform.pid`; a person's
  approval came from this clone iff the lease's `went-on`, written before the approval is recorded, names that run and
  the change the approval's lineage carries. It's read again under the claim and the settle lock (P6-2), and a
  `went-on` that can't be read counts as absent (P6-3).

### D9. A reference resolves to a run or a performance

`resolve` returns what a reference names, a run or a performance, and each command chooses:

- `approve` and `reject`: the performance's waiting step, else `gate.no-cue`;
- `accept`, `discard` and `diff`: the performance as a whole;
- `status` and `logs`: the performance with every step.

`performance.several-runs` has no use left, and is removed from the catalogue.

### D10. Status and logs read performances

- **Status:** `StatusResult` lists **performance summaries**. Each holds:
  - its id;
  - what was performed;
  - the number of steps;
  - its state: `running`, `waiting`, `ended`, `interrupted` or `unfinished-elsewhere`, worked out from its end and
    its current run;
  - its outcome and the step it's at;
  - its runs, by id: the run summaries themselves stay in the result's `runs`, so each is given once, and a client
    groups them by performance.

  A one-step performance's line is unchanged. A flow's line reads like `01JD6…  review  waiting at step 1/2`, with
  its runs indented under it. Open cues stay listed above.
- **Logs:** `troupe logs <performance>` returns every step's log in order, each entry naming its run, with every
  step's run summary. `--follow` follows step after step until the performance ends, waits at a gate, or no next step
  starts, sending each step's `started` update before its entries.
- **Exit codes (owner, 2026-11-29):** perform's result carries its performance's summary, and `perform` and `approve`
  exit 1 whenever the performance ended `failed`, even when its last run `succeeded`, saying why. The requirement
  moves from the cli spec to the performances spec, as "Perform's exit code follows the performance's outcome": it's
  about the performance now, and the cli spec is at its size limit.

### D11. Protocol

Every change below lands in the commits whose code needs it, marked breaking:

- `config/flow.schema.json`;
- `events/run-changes-approved.schema.json`;
- `performance-started`'s `performed.kind` gains `flow`, and its steps drop `maxItems`;
- the approvers' `source` gains `step`, in the event, client and config schemas;
- `run-ended`'s changes gain `sofar`, and a run start's workspace gains `builtOn`;
- the client's status result, performance summary, logs result and approve result and updates;
- the error catalogue: `performance.settled-whole`, `performance.running`, `performance.lock-held`,
  `performance.elsewhere` and `config.version-unknown` added, `performance.several-runs` removed (in
  `protocol/schemas/error/`, split by #564).

### D12. Commands are decided by a pure decider (troupe#562)

Deep review passes 3 to 11 each found a state the performance's checks disagreed on (25 wrong state × command cells by
pass 11). The owner's decisions, 2026-11-29, recorded on #124 and #562:

1. "A: formalise now, in #553", then 2. "CQRS decider": every command is decided by a pure decider over its consistency
   boundary's recorded events; checks only this clone can make sit in the handler and only refuse.
3. "Generic primitive in #553": `troupe.core.events.decider` (Refusal, Emit, Effect with phases and results, Continue,
   Allowed, Handler). 4. "troupe's flow engine": `troupe.core.runs.flow` decides a person's commands and troupe's own
   turns (a step's end, keep or pass at the last gate, the next move) over a flow's places and their phases; later
   flow kinds add rows. 5. "performance.running (Recommended)" for approve and reject while a flow is driven.
6. The convention is written down: the `commands` spec and `contributing/commands.md`; converting the rest is #563.
7. "Strict now, merge idea to #12": only a performance's home (where step 1 ran, proven by the pid perform wrote into
   its lease) answers or settles it. 8. "New performance.elsewhere now", after the error schema split (#564). 9. "Keep
   unfinished-elsewhere (Recommended)" in status. 10 to 12 (`discard --abandon` outside the home; a plain discard in
   the home; the home's end winning a fork of two ends, settled by the home's next command) were built, then
   **withdrawn** (owner decision, 2026-11-30, "Drop it, document the gap":
   https://github.com/troupe-run/troupe/issues/124#issuecomment-7263144452): "a dropped worktree that no longer exists
   should just behave like it never existed." Nothing outside a performance's home ends it. A gone home's performance
   stays `unfinished elsewhere` in status, which says nothing needs doing; clearing it is troupe#571. Its home can
   still carry it on along branches that are then merged (reviews r3 and r4). "One idea: 'split'" (owner decision,
   2026-11-30: https://github.com/troupe-run/troupe/issues/124#issuecomment-7267372668, replacing "Ended, showing
   both ends", #issuecomment-7266655395): a performance is split when its history isn't one line (more than one
   distinct end, a step with more than one run, or an end while a run is still open). Status says what each branch
   left, with `performance.split`, and lists none of its cues; approve, reject and accept are refused with
   `performance.split`; diff shows a run, or the performance when one run holds work; discard settles every open
   run, ending it `rejected` when nothing had ("Yes, end it rejected"). The sweep never removes the worktree of a run
   it didn't settle. Review r5 made "one line" the definition and split everything else, so a shape nobody
   listed reads split: at most one end, steps 1 to k with one run each, and only the open runs its outcome can leave
   (`flow.ONE_LINE_OPEN`, tied by a test to every place an end is emitted). Review r6 made it positional (every open run
   below the latest step changed nothing, as the advance walks past one unsettled; the latest is in its outcome's row),
   checked by construction: a Hypothesis model drives the real deciders through a real store. Review r7 showed the
   inferred rule couldn't be complete, so "B: exact chain" (owner decision, 2026-11-30:
   https://github.com/troupe-run/troupe/issues/124#issuecomment-7277744650): every event naming a performance carries
   its chain parents (`after`), set by the store under its write lock and in the event's id; a performance is split
   exactly when its chain has forked. The inferred rule is gone from production; the property test keeps its shape as
   an assertion, and its merged property is exact. Record format 2; format 1 is refused, with no migration.
   13. "Fix design issues, then build", the follow-the-suggestion matrix judging every cell.

What only this clone can see: the home (step 1's pid), the steps it started (each step's pid), the latest approval it
made (went-on, written under the settle lock just before the record, so a beaten approve never writes it), whether it
drives the performance (its lease, leaving out the caller's own claim), and which worktrees are here. A flow holding
progress recorded elsewhere, in its home, is a fault: only discard is let through. A one-step performance keeps its
codes and texts, but for the home check. How a home applies an answer recorded elsewhere is #12's.

## Risks / Trade-offs

- **The change is large** (config, VCS, the driver, settling, reading back, docs). → Six task groups, each its own
  reviewable push on one pull request, in dependency order. The orchestrator is told before any split.
- **Moving perform's body into a step function can change single-run behaviour.** → Every existing perform test
  stays as it is and must pass unchanged after group 3. A one-step performance is the regression oracle (see the
  differential-test rule).
- **A history file could leak a credential.** → `log.md` is rendered from recorded events, which perform masks before
  recording. A test runs a runtime with a credential through two steps and checks it's in no history file.
- **`apply_in_worktree` on Windows** (CRLF, file modes). → It uses the same `git apply` options as `apply`, with tests
  on all three platforms.

## Migration Plan

None for data: older runs are already refused (#545). The protocol release is breaking. After the merge,
troupe-run/infrastructure records the `flows` and `commands` specs' Purposes, and updates `cap:config`'s description to
name flows.
