# Proposal: loops through a step's exits, with a visit limit

Issue: troupe-run/troupe#899, slice 4 of 0.8.0 ("Flow graph", under #146 and #881). It builds on S1 (#895, shared
names), S2 (#896, archived change `flow-steps-map`) and S3 (#897, archived change `step-exits`), and is rebased onto S5
(#898, `remove-gates`), which merges first. The owner decided loops and the visit limit on 2026-12-22
([#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824), "Loops", and the
[old-records rule](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933811275)). Through the orchestrator,
on 2026-12-23, the owner decided this change's Q1 to Q5 (design D1 to D5).

## Why

After S3 a step can name several exits, but a cycle is refused, so an editor can't send the work back to its writer:
`review: {next: {approve: land, amend: write}}` is refused today. Looping until approved is the commonest flow there
is. Two agents that disagree could loop for ever, so every step has a visit limit, and the visit past it doesn't run.

## What Changes

- **BREAKING (config):** a cycle through a flow's exits is allowed. `amend: write` may lead back to an earlier step. A
  step nothing reaches from `start` is still refused, and so is a loop that no exit but `failed` and `timeout` leaves.
- **Visits:** each run of a step is a visit, numbered from 1. From a step's second run its visit is named:
  - standard error reads `troupe: step write (visit 2): run <id> starting`;
  - status and logs name the step `step write, visit 2`;
  - each visit gets its own history folder, `.troupe/performance/<seq>-<step>/`, as each run does today;
  - `step.json` gains `visit`;
  - the landing's approvals give each exit its step's visit: `review#1 amend`, `review#2 approve`.
- **The looped-back step is told the previous step's brief**, as any step is, and reads every earlier visit's history.
- **The visit limit:**
  - A new setting, `step_visits`, from `TROUPE_SETTING_STEP_VISITS`: a whole number from 1, default 10. A malformed
    value is `settings.invalid-value`.
  - A step may set `visits: N`, a whole number from 1. The lower of the step's and the setting's wins.
  - The visit past the limit doesn't run. The step whose exit routed there takes its `failed` exit instead, with
    reason `visit-limit`, naming the step and its limit. Unrouted, the flow ends `failed` with its work held.
  - `Performance.Started` records each step's limit and its source (`step`, `env` or `default`). The rehearsal shows
    them: `visits: at most 3 runs in one performance (set by the step's visits)`.
- **References:** a reference to a step that ran more than once reads its latest visit.
- **Docs:** the flows page, the glossary's *visit*, the config and settings reference, and a stagecraft page on looping
  until approved.

Out of scope (#894, 0.12.0): loops that end on a check troupe decides itself, and a loop's cost limit.

## Capabilities

### New Capabilities

- `step-visits`: an exit leading back to an earlier step; each run a numbered visit, in its own folder and read back;
  the visit limit, recorded and rehearsed, and what happens past it. Split from `flows`, which with agent-roles
  outgrew the size gate (#931).

### Modified Capabilities

- `flows`: cycles allowed when a loop has a way out; perform's start line names a step's visit.
- `settings`: the setting `step_visits`.
- `lineage`: the landing's approvals number each step's visits.
- `step-references`: a reference to a step visited more than once reads its latest visit.
- `user-docs`: a stagecraft page on looping until approved.

## Impact

- `core/config/flow_graph.py` (cycles, the loop-with-no-way-out check), the flow schema (`visits`),
  `core/settings.py` and `core/defaults.py` (`step_visits`).
- `core/runs/plan.py`, `routes.py`, `visits.py` (visit numbering), `perform.py`, `carry_on.py`, `resume.py`,
  `flow_turns.py` and the decider (a step planned and run again; the limit checked when an exit routes).
- `core/runs/briefs.py` (`step.json`'s `visit`), `path_approvals.py` (visit), `rehearsals.py`, `queries.py`, the CLI's
  progress lines.
- Protocol: `config/flow`, `events/performance-started` (each step's `visits {limit, source}`), `events/run-exited`
  (the `visit-limit` details), `performance/step` (`visit`), client rehearsal and status results. A minor protocol
  bump, with the feat commit's `BREAKING CHANGE:` footer.
- Docs: `docs/the-company/flows.md`, the glossary, a new `docs/stagecraft/loop-until-approved.md`, generated reference.
