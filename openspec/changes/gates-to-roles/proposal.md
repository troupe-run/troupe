# Proposal: gates go to any declared role, with one role after troupe

Issue: troupe-run/troupe#846, slice 5 of 0.7.0 ("Roles", under #148). The owner decided the rules on 2026-12-18:
[#148 question 8](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263) (gates address roles, with
one role after `troupe` until approvals can time out),
[#61 questions 1 to 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) (roles are declared,
kind-agnostic and advisory; `director` stays the default with no new special case; `troupe` is reserved), and
[#44](https://github.com/troupe-run/troupe/issues/44)'s closing decision and amendment (roles are claims for routing
and attribution, not access control). It builds on #842 (roles-config), which declares roles in config.

## Why

A theatre can now declare its roles (`roles.qa.description="Checks behaviour before release"`), but a gate still
reaches only `director`: an actor's `approvers` takes `troupe` and `director` and nothing else. So a theatre can't
say that a conflict in `tester`'s work goes to `qa`. This slice lets `approvers` name any declared role, addresses
the gate's cue to it, and carries approvers through a role's rename.

## What Changes

- **`approvers` may name any declared role**, held or not, on an actor and on a flow's step:
  `approvers: [troupe, qa]` keeps clean work automatically and raises a cue for `qa` on a conflict. A role that
  isn't declared is refused when config is set or swept, naming it and the roles there are. Nothing is refused
  because nobody holds a role: roles are advisory.
- **The list's rules say "a role other than troupe", never "a role a person holds".** `troupe` still comes only
  first, the list still ends in a role other than `troupe`, and each role is named once. The messages stop saying a
  person must hold the last role.
- **Only one role other than `troupe` may be listed**, since nothing yet passes a gate on from a role that's been
  cued. `approvers: [troupe, qa, director]` is refused: "only one role after troupe can be reached until approvals
  can time out: use [troupe, qa]". The issue's wording names #839; user-facing messages don't name issue numbers
  (scoping rule), so the message drops it. A list without `troupe` (`[qa, director]`) is refused the same way, with
  `use [qa]`.
- **The cue is addressed to the approver's role.** troupe's pass names it as the next approver, the cue is recorded
  and shown with it (`waiting` for `qa`, `troupe status`'s open cues), and an approval or rejection of that cue
  records it as the role acted in, so lineage's approval names `qa`.
- **Any person may answer a cue for any role**, as anyone answers for `director` today; an agent identity is still
  refused. Who may answer, and `--override`, are #847.
- **Renaming a role carries the approvers that name it**: `troupe config mv roles.qa roles.quality` rewrites every
  actor's and flow step's `approvers` naming `qa`, in the same change, as an actor's rename carries flows.
- **`director` stays the default** (`[troupe, director]` for an actor that sets none), with no new special case.
- **Protocol:** the schemas' gate role becomes any role name (troupe's own or a declared one) instead of the enum
  `troupe | director`: the actor and flow config schemas' `approvers`, the run schema's `role` (used by the gate
  events and client messages), and the gate and run error details. Additive, a minor protocol bump.
- **Docs:** gates and decisions, the actor config reference, configure roles, read the lineage ("Approvals from other
  roles"), roles and actors, and every page that says approvers take only `troupe` and `director`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `actors`: an actor's approvers name `troupe` and declared roles, end in a role other than `troupe`, and list at most
  one role other than `troupe`.
- `gates`: a gate's cue goes to the approver's role, whatever it is; any person answers it, in that role.
- `config-renames`: a role's rename carries the approvers that name it.

## Impact

- `packages/troupe`: `troupe.core.gates` (the rules, taking the declared roles), the approver checks for actors and
  flow steps (moved out of `kinds.py`, which is at its size limit), `troupe.core.runs.gate` (a cue for any role
  other than `troupe`), `troupe.core.config.changes.rename` (carrying approvers), client messages' `GateRole`.
- `protocol/schemas`: `config/actor.schema.json`, `config/flow.schema.json`, `client/run.schema.json`,
  `error/gate.schema.json`, `error/run.schema.json`, and their packaged copies; generated models.
- Shares the config and actors specs, and `changes.rename`, with #845 (questions to roles), built at the same time:
  whichever merges second rebases.
- Out of scope: who may approve or reject, and `--override` (#847); timeouts on approvals and routes to the next
  approver (#839); gates becoming questions (#660, out of 0.7.0); holders shown in status (#843, #848).
