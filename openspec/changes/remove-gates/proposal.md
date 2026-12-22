# Proposal: remove gates; a step's exits are its outcomes, and troupe's keep is the landing check

Issue: troupe-run/troupe#898, slice 5 of 0.8.0 ("Flow graph", under #660 and #881). The owner decided its shape on
2026-12-22 ([#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824), Q1 and Q2, and
the [records rule](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933811275)). Through the orchestrator
the same day, the owner also chose the audition's approval step and a built-in end `land` (added by S3, #897), and
settled the questions this change raised (design D3 to D7).

## Why

A gate is a second way of deciding where a step's work goes, beside the flow. An actor's `approvers` put a hidden wait
after every run of it, `troupe approve` and `troupe reject` answer it, and troupe's automatic keep is one approver
among others. With named exits (S3), a step's outcome already says where the work goes. So an approval is just a step
whose exits are its outcomes, and the only keep left for troupe is at the landing: applying the whole diff, all or
nothing, and recording whether it was clean. This slice removes gates, so there's one mechanism.

## What Changes

- **BREAKING (config):** an actor's `approvers` are refused with `config.invalid` at `actors.<name>.approvers`. The
  fix says to write a flow whose step approves (the audition's `approve` step is the example): `troupe config unset
  actors.<name>.approvers`. Config recorded with them is refused the same way on any config change and on a
  `troupe perform` that would use the actor, before anything is recorded. There's no migration (pre-1.0).
- **BREAKING (CLI):** `troupe approve` and `troupe reject` go. Until 1.0 each is refused with `cli.removed`, exit 2:
  "troupe approve went in 0.8.0: an approval is a flow's step now. Answer its question with troupe answer, or settle
  held work with troupe accept or troupe discard." The client protocol's approve and reject requests go.
- **BREAKING (events):** `Run.GatePassed`, `Run.CueRaised`, `Run.ChangesApproved` and `Run.ChangesRejected` go, and so
  do a run's and a step's recorded approvers. Nothing new replaces the step-to-step approval: a step's work went on
  when its `Run.Exited` routed to a step and that step's `Run.Started` names it in `came_from`.
- **troupe's landing check is built in.** When a flow ends by landing (a step with no `next`, or an exit routed to
  `land`), troupe applies the whole diff to the working tree, unstaged, all or nothing:
  - **clean:** the landing run's `Run.ChangesAccepted` is recorded by troupe, and the performance ends `completed`;
  - **conflict:** nothing changes, and the landing run records **`Run.LandingConflicted {files, role: director}`**. That
    event is the open cue. `troupe status` names the files, and `troupe accept <performance>` (once they apply) or
    `troupe discard <performance>` settles it. Anyone may settle it, with no `--override`: it's recorded with role
    `director` and whether they hold it (`holder`). S6 (#900) drops `director`.
- **Approvals come only from exits.** The landing's `Run.ChangesAccepted` lists every exit chosen on its path (S3's
  list), and troupe's landing outcome as troupe's own, with no holder: `troupe: clean`, or `troupe: conflict
  (NOTES.md)` when a person accepted after a conflict.
- **`troupe perform writer`** is a one-step flow: it lands by the landing check, with no wait.
- **Held work, unchanged for the person:** a flow that stops part-way (a failed step, `stop`, Ctrl-C) holds its work
  so far, settled whole with `troupe accept` or `troupe discard`. `troupe status` shows a step whose work went on as
  `went on`, where today it reads `approved`.
- **The audition** (owner: option B): both actors lose `approvers`. The `review` flow is `lead → reviewer → approve`,
  where `approve` is an `ask` step for `director` with the choices `keep` and `throw-away`, routed to `land` and
  `discard`. `troupe perform review` runs both actors without stopping between them, then waits once, for the answer.
  `troupe perform lead` alone lands at once, by the landing check.
- **Records from before this change** follow the 0.8.0 rule: an ended performance reads as history, gate events
  included; an open one recorded with gates (approvers in its start, or a gate event) is refused with
  `performance.recorded-before`, fix `troupe discard <id>`.
- **Error codes:** `gate.no-cue`, `gate.not-held`, `gate.not-a-holder` and `run.waiting-at-gate` go. `cli.removed` is
  new. `run.changes-settled` no longer names an approval or a rejection.
- **Docs:** the glossary's *gate* (removed, pointing to *approval* and *landing check*), *approver*, *cue* and
  *waiting*; `the-company/gates-and-decisions.md` rewritten as `the-company/approvals-and-decisions.md`, with every
  link moved (website#251 reads its wording); the first run (`opening-night/first-performance.md`), which keeps "you
  see it before it's yours" with one wait; walking a flow through every cue; flows, building a flow, roles, lineage,
  the CLI page, events and error codes. The question format's gate test case becomes a plain choice.

## Capabilities

### New Capabilities

- `landing-check`: troupe's built-in check at a flow's landing: applying the whole diff all or nothing, the clean and
  conflict outcomes, the conflict's cue and how it's settled, and how the outcome reads in status, logs and lineage.

### Modified Capabilities

- `gates`: removed. Every requirement goes; what survives is in `landing-check` and `flows`.
- `actors`: an actor's `approvers` are refused; the approvers-list rules go.
- `flows`: no gate between steps or at the landing; a step's work goes on by its exit; the landing is the landing
  check; held work after a stop is settled whole as today; rehearsal shows no approvers.
- `performances`: answering a gate no longer ends a performance; settling a landing conflict does; perform's exit code
  4 at a landing conflict; old records with gates are refused while open.
- `run-workspaces`: a run's change states lose `waiting`, `approved` and `rejected` and gain `went-on` and
  `conflicted`; accept and discard settle a landing conflict instead of being refused at a cue.
- `lineage`: approvals come only from exits and the landing check.
- `questions`: the gate test case is a plain choice; status's open list holds questions and landing conflicts.
- `auditions`, `init`, `client-protocol`: the audition's flow ends in an `approve` ask step; no actor has approvers.
- `cli`: `troupe approve` and `troupe reject` are refused with `cli.removed`; perform's exit 4 at a landing conflict.
- `config-renames`: a role's rename has no approvers to carry.
- `roles`: `director` is what a landing conflict is recorded for, until S6.
- `status-and-logs`, `pauses`, `tools`: the wording of what waits, and no gate lines.
- `user-docs`: the first run's requirements follow the new walk-through; the every-cue page loses its gates.

## Impact

- `packages/troupe`: `core/gates.py` and `core/runs/gate.py` go, with `config/approver_checks.py`; the actor schema,
  `config/kinds`, `changes`, `projection`, `tool_steps`; the plan and start (`runs/plan.py`, `starting`,
  `recording`), the decider and its turns (`flow`, `flow_turns`, `handling`, `carry_on`, `perform`), the run aggregate
  and projections, queries, status and logs, client messages, the CLI (`commands`, `render`, `init`), `audition`,
  `roles`, `runs/old_records.py`.
- `packages/troupe-plugin-sdk` and `troupe-store-text`: their event lists lose the gate events.
- `protocol/schemas`: `config/actor` (no `approvers`), `events/run-cue-raised`, `run-gate-passed`,
  `run-changes-approved` and `run-changes-rejected` removed, `events/run-landing-conflicted` added,
  `performance-started` and `run-started` (no approvers), `client/` approve and reject requests and results removed,
  `run`, `status-result`, `perform-result`, `init-result`, `error/gate` removed, `error/cli` added. A minor protocol
  bump, written by the feat commit's `BREAKING CHANGE:` footer.
- Order: S3 (#897) merges first, and this change rebases onto it. The audition's `approve` step needs S3's ask-step
  exits and its `land` end, and the landing's approvals build on S3's list.
- troupe-run/infrastructure: `oob/troupe-spec-purposes.json` loses `gates` and gains `landing-check`, in a pull
  request after this one merges.
