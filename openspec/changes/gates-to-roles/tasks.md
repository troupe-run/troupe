# Tasks: gates-to-roles

## 1. Schemas

- [x] 1.1 Widen the gate role to a role's shape (D3): `config/actor.schema.json` `approvers.items` and its
  description, `client/run.schema.json#/$defs/role`, the role in `error/gate.schema.json` and `error/run.schema.json`;
  package them (`scripts/package_schemas.py`) and regenerate the models; `GateRole` in `client/messages.py` becomes a
  pattern-checked string. Verify: the strict protocol tests, the models' drift check and the type/schema agreement
  tests pass, and a `Run.CueRaised` for `qa` validates.

## 2. The approvers rules

- [x] 2.1 `gates.approvers_problems` takes `roles` (D1): undeclared names, repeated, troupe only first, ends in a role
  other than troupe, one role other than troupe; `PERSON_ROLES` and `gates.ROLES` go. Verify: `test_approvers_rules.py`
  pins every rule's wording (the one-role message exactly as the actors spec quotes it, with and without `troupe`),
  that no rule names an issue, and a property test over lists drawn from `troupe`, `director`, `qa` and an undeclared
  name: a list is accepted exactly when it's non-empty, has no repeat, holds `troupe` only first, ends in a declared
  role other than `troupe`, and names one such role.
- [x] 2.2 Move the actor's approver check out of `kinds.py` into `config/approver_checks.py`, shared with the flow
  step's (D2); `actor_problems` and `flow_problems` take `roles`, and `problems` passes `roles.names(config)`. Each
  undeclared role is in the problem's `related`. Verify: unit tests for every scenario of the actors spec's approvers
  requirements (a declared role, one nobody holds, an undeclared one naming the declared roles, unsetting a role an
  actor names, a name without a role's shape not repeated, two roles after troupe, two without troupe, a flow step's);
  a sweep test for a hand-edited file; a merge test where one line removes `qa` and the other names it, as a conflict;
  `kinds.py` is smaller.

## 3. Gates for any role

- [x] 3.1 `gate.first_is_cued` replaces `first_is_a_person` (D4). Verify: run tests for the gates spec's new
  scenarios with `qa`: a conflict passed from `troupe` to `qa` with its cue, `qa` first cued with the run's end, clean
  work kept with `[troupe, qa]`; `status <run>`, `troupe status`'s open cues, logs and the run's summary show `qa`.
- [x] 3.2 Approving and rejecting a declared role's cue records the role (D5), and `gates.not_a_holder` says only a
  person answers a cue for now, not who holds a role. Verify: tests that an approval and a rejection of `qa`'s cue
  record role `qa` in lineage, that `status <run>` shows the approval as `qa`, and that an agent's answer is refused
  with `gate.not-a-holder` naming `qa`.

## 4. Renames

- [x] 4.1 `changes.rename` carries approvers for a role's rename (D6). Verify: `config mv` tests for an actor's
  approvers, a flow step's approvers with the other steps unchanged, and an actor naming another role left alone.
- [x] 4.2 Check whether a merge of a role's rename on one line with approvers naming its old name on another leaves
  invalid config without a conflict, and whether an actor's rename has the same gap for flows (design, Risks).
  Verify: a test reproducing it, and the issue filed on the roadmap board if it holds (told to the orchestrator).

## 5. Docs

- [x] 5.1 Sweep every doc that says approvers take only `troupe` and `director`, or that a gate needs a person's role
  (D7), in one go: `docs/the-company/gates-and-decisions.md`, `docs/stagecraft/configure-roles.md`,
  `docs/stagecraft/read-the-lineage.md` ("Approvals from other roles"), `docs/the-company/roles-and-actors.md`,
  `docs/stagecraft/route-decisions.md`, `docs/stagecraft/build-a-flow.md`, `docs/the-company/flows.md`,
  `docs/prompt-book/glossary.md`, `docs/prompt-book/cli.md`, `contributing/config.md`, `contributing/runs.md`; regenerate
  `docs/prompt-book/config-schema.md` and `docs/prompt-book/events.md`. Verify: `grep -rn "approver"` over docs and
  contributing finds nothing still limited to `troupe` and `director` or naming #846 as to come; the user docs page
  tests and link checks pass.

## 6. Finish

- [ ] 6.1 Once #850 has merged: `git rebase --onto origin/main 55fa1232`, lease-push, check the diff holds only this
  change's commits; then the full `scripts/check.py` with the orchestrator's slot. Verify: it passes.
- [ ] 6.2 Draft pull request closing #846; act on the review. Verify: the review of the last push leaves no must-fix
  or decision open.

## Workflow follow-up

- Archive by amending the last implementation commit once the review is clean, then mark the pull request ready.
