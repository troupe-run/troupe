# Design: remove-gates

## Context

See proposal.md for why. Today a worktree run's end goes through a gate (`core/runs/gate.py`, `core/gates.py`,
`flow_turns.decide_step_end`): its approvers come from its actor (`gates.resolve`, recorded in `Run.Started` and in
`Performance.Started`'s steps), `troupe` first keeps clean work (`decide_troupes_turn`) or passes on a conflict
(`decide_troupes_pass`: `Run.GatePassed` and `Run.CueRaised`), and a role's cue is answered with `troupe approve` or
`troupe reject` (`handling.answer`, `gate.answerer`: holders and `--override`). Between a flow's steps, troupe's
approval is `Run.ChangesApproved` in the end's batch; the work so far moves on in the `approved` state (`WENT_ON`),
which is what lets a stopped flow be settled whole (`whole`). A landing step with tool steps after it is approved
`atEnd` and checked twice (`keep_at_end`, `perform.land_at_end`).

S3 (#897, `step-exits`) merges first. It adds named exits, the ends `discard`, `stop` and `land` (owner, 2026-12-22),
the `ask` step whose choices are its exits, the finishing tool, and the landing event's `approvals` listing every exit
chosen on the path, built in one function (orchestrator, 2026-12-22). This change is rebased onto it.

## Goals / Non-Goals

**Goals:**
- No gate: no approvers anywhere, no approve or reject, no gate events; a step's work goes on by its exit.
- The landing check, built in, with its outcome recorded as troupe's own and a conflict's cue for `director`.
- The audition's flow ends in an `approve` ask step, and the first run waits once.
- Old config and records refused with a clear error and fix; ended performances still read as history.

**Non-Goals:**
- Dropping `director`, and opening the conflict cue to anyone by name (S6, #900). This change already lets anyone
  settle it (D5), so S6 only changes whom it's addressed to.
- A person doing a step and picking its exit (S7, #901); check steps a flow writes itself (#894).
- Changing exits, ends or the finishing tool: S3's. Anything this change needs there goes through the orchestrator.

## Decisions

D1 and D2 carry the owner's decisions on #881 (Q1, Q2). D3 to D7 are the owner's answers to this change's questions
(2026-12-22, through the orchestrator: option (a) on each). D8 on are this design's.

### D1. An actor's approvers are refused (owner, Q1 b1)

`approvers` leaves `actor.schema.json`. Before the schema runs, `config/kind_checks` refuses the key at its own path
with `config.invalid`:

```
actors.writer.approvers: an actor has no approvers: an approval is a flow's step.
fix: troupe config unset actors.writer.approvers, and write a flow whose step approves, as the audition's review
     flow does (troupe init --audition).
```

The same check runs on the config as stored, so config recorded with approvers is refused on any change and on a
`troupe perform` that would use the actor, before anything is recorded, as S1 did for clashing names. `gates.resolve`,
`approvers_problems`, `config/approver_checks.py` and a role rename's approvers entries go. A step's `approvers` stay
refused by S2's rule.

### D2. The landing check is built in (owner, Q2)

The landing is the moment a flow ends by landing: a step with no `next` (exit `done`), or an exit routed to S3's
`land`. Mid-flow there's nothing to check: each step is built on the work so far. At the landing, one decider row,
`flow_turns.decide_landing(view, state)` (replacing `decide_troupes_turn` and `decide_troupes_pass`), takes the work
so far, held by the path's latest worktree run (`landing(changes, built=...)`, as today), and:

| apply | records | performance |
|---|---|---|
| clean | `Run.ChangesAccepted {diff, files}` by troupe | ends `completed` |
| conflict | `Run.LandingConflicted {files, role: director}` by troupe | stays open, waiting |
| no work (no worktree run changed anything) | nothing | ends `completed` |

It runs in perform's command, under the run's settle lock, after the batch that recorded the landing step's end and
exit: the apply is the effect `before` the clean record, and a conflict records no effect. A tool step after the
last actor step (an `ask` such as the audition's `approve`) lands the work its exit leads to; there's no `atEnd`
approval and no second check, so `keep_at_end`, `land_at_end` and the `atEnd` field go. A flow that ends otherwise
(`discard`, `stop`, an unrouted `failed` or `timeout`) never reaches the landing check.

### D3. A landing conflict is one event, the open cue (owner, Q3 a)

`Run.LandingConflicted` is new, on the landing run's stream, recorded by troupe (its system actor):

```json
{"files": ["NOTES.md"], "role": "director"}
```

`files` are the theatre paths whose part of the diff doesn't apply (at least one). While it's the run's latest
settle event, the run's changes are `conflicted` (D9) and the performance waits: `troupe perform` exits 4 and says
`performance p2: the landing conflicts in NOTES.md: troupe accept p2 once it applies, or troupe discard p2`; `troupe
status` lists it among what's waiting, first, as `review  waiting for director: the landing conflicts in NOTES.md`,
with the same fix; `troupe logs` shows the line after the run's events. The aggregate allows it once, after the end,
before any settle. `Run.GatePassed` and `Run.CueRaised` go (D4). In the client protocol, the status result's `cues`
lists the open landing conflicts (today it lists open gate cues), beside the questions; perform's, resume's and answer's results name
the cue they stop at with kind `landing`; a run's summary shows `conflicted`, the files, the role and when, and once
settled who settled it and `holder`.

### D4. Gate events, commands and errors go (owner, Q2; Q5 a)

- Events removed: `Run.GatePassed`, `Run.CueRaised`, `Run.ChangesApproved`, `Run.ChangesRejected`, with their
  schemas, aggregate methods, topics (kept registered only for the old reader, D10), projections and event lists in
  the SDK and the text store. `Run.Started` and `Performance.Started` record no approvers.
- Commands removed: approve and reject, in core and the client protocol (requests and results). The CLI keeps a
  refusal for each until 1.0, `cli.removed`, exit 2 (usage), with no client call:
  `troupe approve went in 0.8.0: an approval is a flow's step now.` fix: `Answer its question with troupe answer, or
  settle held work with troupe accept or troupe discard.` Its details: `{"command": "approve"}`. It's defined in one
  place, `cli/removed.py`, with a test that it lists exactly approve and reject.
- Errors removed: `gate.no-cue`, `gate.not-held`, `gate.not-a-holder`, `run.waiting-at-gate`, with `error/gate`.
  `run.changes-settled`'s `settled` loses `approved` and `rejected`.

### D5. Anyone may settle a landing conflict (owner, Q4 a)

`troupe accept <performance or run>` and `troupe discard <performance or run>` settle a conflicted landing, with no
`--override` and no holder check. Each records who settled it, in role `director` and whether they hold it by config
when they settled (`holder`), as two fields on the settle event, `role` and `holder`, present exactly when the event
settles a landing conflict:

- accept applies the whole diff again; clean, it records `Run.ChangesAccepted {diff, files, role: director, holder}`,
  whoever ran it as its actor, and the performance ends `completed`. Still conflicting, it's refused with
  `run.changes-conflict`, naming the files, and nothing is recorded: the cue stays open.
- discard records `Run.ChangesDiscarded {role: director, holder}`, removes the worktrees, and the performance ends
  `rejected`, as a whole discard does today.

An agent identity may settle it too, as it may accept or discard anything else: nothing refuses an agent's accept or
discard (owner, 2026-12-24, on #908's review; it's recorded with `holder` false unless the agent holds `director`).
S6 changes only the role the cue names.

### D6. The approvals on the landing: exits, then troupe's outcome (owner, Q3 of #881; this change's Q3 a)

The landing's `Run.ChangesAccepted` carries S3's approvals list (every exit chosen on the path) with troupe's landing
outcome appended as troupe's own entry: its system actor, role `troupe`, no `holder`, and `landing: {outcome: clean}`,
or `{outcome: conflict, files}` when a person accepted after a conflict. Example, the audition answered `keep`:

```
approve#1 keep (ada, director, holder)   troupe: clean
```

The lineage rule becomes "approvals come only from exits and the landing check": every other event's approvals are
empty. This change adds the troupe entry to S3's one function; it doesn't build the list again.

### D7. Held work after a stop is unchanged for the person (owner, Q7 a)

A step's work went on when its run's `Run.Exited` routed to a step and that step's `Run.Started.came_from` names the
run. That pair replaces `Run.ChangesApproved` in every reader: `changes.py`'s "done with" rule, the decider's
`WENT_ON`, `whole` settling, and the stranded-work checks. A flow that stops part-way holds its work so far as today,
settled whole by `troupe accept` or `troupe discard`. A step that exited to a step whose run never started (Ctrl-C
between steps) holds its own work, `pending`, and the performance's whole accept or discard settles it, as an
approved step's is today.

### D8. The audition (owner: option B)

`troupe init --audition` writes both actors with no approvers, and the flow:

```yaml
start: lead
steps:
  lead: {performer: lead, next: reviewer}
  reviewer: {performer: reviewer, direction: <today's>, next: approve}
  approve:
    tool: ask
    with:
      to: director
      headline: Keep the flow's work?
      synopsis: lead and reviewer changed your files in their worktrees.
      detail: [{ref: diff}]
      answer:
        type: choice
        options:
          - {label: keep, consequence: applied to your files, unstaged}
          - {label: throw-away, consequence: worktrees removed, your files unchanged}
    next: {keep: land, throw-away: discard}
```

(The exact `ask` keys follow S3's ask exits as merged.) It routes no `timeout`: an ask's deadline always takes its
`timeout` exit (S3, owner), and the audition sets none, so with no theatre-wide question limit it waits until
answered; under one, an unrouted `timeout` ends the flow `timed-out` with its work held, settled by accept or
discard. `troupe perform review` runs lead, then reviewer, and stops at
`approve`, exit 4; `troupe answer <p> keep` lands the work through the landing check; `throw-away` discards it.
`troupe perform lead` is one step and lands at once. The scripted runner's audition answers nothing itself: its first
run waits for the person as every runner's does.

### D9. A run's changes states

`pending`, `none`, `uncaptured`, `accepted` and `discarded` stay. `waiting` (at a cue), `approved` and `rejected` go.
`went-on` is new: the run's work went on to a step (D7); status shows `went on`. `conflicted` is new: the landing
conflicted (D3); status shows `conflicted: NOTES.md`. The status and run schemas' enums follow.

### D10. Old records (the 0.8.0 rule)

`runs/old_records.py` gains this change's test for "old": a performance whose `Performance.Started` records any step
with `approvers`, or whose runs hold a gate event. An ended one reads as history: status and logs show its runs,
outcome and gate events as recorded (`waiting at gate`, `approved by …`), marked `recorded by an older troupe`. An open
one is refused by every command but status, logs and discard with `performance.recorded-before`, fix `troupe discard
<id>`, and discard needs only its runs and worktrees. The gate events' topics stay registered for that reader alone
until 1.0; no other code path decodes them, and nothing writes them.

### D11. The specs

`gates` is removed (every requirement, with reason and migration), and `landing-check` is new
(`Capability: cap:gates, cap:cues`, the labels that exist; renaming a label is infrastructure's). The record in
troupe-run/infrastructure's `oob/troupe-spec-purposes.json` follows in a pull request after this one merges.

## Risks / Trade-offs

- [S3 not merged when the rest is ready] → Everything but the audition's flow, the landing approvals and the
  first-run page is built on main as it is; those tasks wait for S3, and the branch rebases onto it before they start.
- [The change touches the drive's end-of-step code S3 also changes] → Rebase onto S3 first; gate removal is
  mostly deletion around S3's routing.
- [Reading old gate events stays possible] → One reader, D10, with a test that nothing else decodes them.
- [A first-run user who runs `troupe perform lead` gets files changed without a look] → The page says it lands at once
  and how to undo it (`git restore`, `git clean` for new files, or `git stash`), before it runs.

## Migration Plan

None: pre-1.0. Config with approvers is refused with a fix (D1); `troupe approve` and `troupe reject` say what
replaces them (D4); records follow D10.
