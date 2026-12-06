# Proposal: a run forked by a merge reads forked, not as whichever end was folded last

Issue: troupe-run/troupe#572.

## Why

A run's own event stream forks when it's settled differently on two branches that are then merged: approved on one
and rejected on the other, say. Since #553 its performance reads `split`, with every end and a `performance.split`
notice, and every settling command naming it is refused with `performance.split`. The run itself still picks a
winner. The runs projection folds both branches' events in merge order, so the last settle wins: reproduced on
`main` (9f4f1e84), status and logs show the run's changes as `rejected`, while the person's files hold the approved
work. `troupe diff <run>` says `rejected` too. That breaks contributing/event-store.md's "troupe never picks a
winner", and nothing says the run forked.

## What Changes

- **A forked run reads forked.** A worktree run whose own stream has more than one head shows its changes in the
  state `forked`, with every end it holds: each end's state as that branch alone reads it, when it was recorded, on
  which branch, and the event file holding it. It shows no single settle time or kept files. Status, logs and diff
  all read it this way, from the same projection.
- **Status gives a notice for it.** `run.forked` names the run, its performance and every end, says troupe picks none
  of them, and gives the same fix as its performance's `performance.split` notice.
- **Commands stay refused, and say so honestly.** Any fork of a run's stream also forks its performance's chain, so
  approve, reject, accept and discard naming the run or its performance are already refused with
  `performance.split`; this change pins that with tests and drops the refusal's "until it reads forked runs
  (troupe#572)" wording. diff stays allowed: the run's captured work is one diff, whichever end each branch took.
- **The store's fix never reaches a person.** Loading a forked run stream to record on it (a command's plan, its
  record, or a perform's end) refuses with `events.stream-forked` in troupe's words, as a forked performance stream
  already does, not with the store's "record a settling event", which is no command a person has.
- **Protocol:** the client protocol's `changes` gains the state `forked` and an `ends` array (`runEnd`), and the
  notice catalogue gains `run.forked`. Additive; no record format changes.
- **Docs:** contributing/event-store.md (runs don't merge their forks: how they read) and contributing/runs.md (the
  new notice), and the user docs that list a run's changes states.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `performances`: a new requirement, "A run whose own history forked reads forked", with scenarios for status and
  logs (every end, the notice, no single outcome), diff, and the refused commands and refusal wording.

## Impact

- `packages/troupe/src/troupe/core/runs/projections.py` (the run's ends and its `forked` changes),
  `core/runs/forks.py` (reading ends from the store, the notice, and the loads that refuse in troupe's words),
  `core/runs/queries.py` (status, logs and diff read the ends), `core/runs/handling.py` and
  `core/runs/recording.py` (they load through `forks`),
  `core/runs/flow.py` (refusal wording), `core/notices.py`, `core/client/messages.py`, `cli/render.py`.
- Protocol schemas: `client/run.schema.json`, `notice.schema.json`.
- Tests: an integration test that forks a gated run with a real git merge (written first, failing on `main`), and
  unit tests for the projection, the notice, the loads and the rendering.
- No Purpose changes, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` is untouched.
