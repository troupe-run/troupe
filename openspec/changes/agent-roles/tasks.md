# Tasks: agent-roles

## 1. Protocol

- [x] 1.1 Schemas (D1, D2, D5, D10):
  - `config/actor`: `roles`, an array of role names, with a description naming the one-agent rule and the built-in
    refusal; `config/flow`: `performer` names an actor or a role one agent holds.
  - `events/performance-started`: a step's `role` and `actor`, `dependentRequired` on each other.
  - `events/run-exited`: `role` and `holder`, `dependentRequired` on each other.
  - `lineage`: `exitApproval`'s description says a role's step is its holder's, `holder: true`.
  - `client/exit-taken`: `by` and `role`, together; `client/perform-update`: `started`'s `role` and `actor`; the
    rehearsal result's step: `role`.
  - Regenerate the packaged copies and the generated models.

  Verify: the strict protocol tests and the drift checks pass; schema tests accept each new field, refuse `role`
  without `actor` (start), `role` without `holder` (exit) and `by` without `role` (exit-taken).

## 2. Config

- [x] 2.1 An actor's `roles` (D3, D6): `troupe.core.config.agent_roles.actor_roles_problems`, sharing the person's
  list check (`listed_role_problems`), refusing a role in `roles.BUILT_IN`; wired from `actor_problems` with no net
  growth of `kinds.py`; projection and write-back field order.
  Verify: unit tests for every scenario of the `actors` delta, the built-in case named through `BUILT_IN`; the
  projection test writes `roles: [editor]` in order; `uv run scripts/check.py` size gate passes for `kinds.py`.
- [x] 2.2 The one-agent rule (D4): `holder_problems`, `agents_holding`, `agent_for`, called at the end of
  `kinds.problems`; `_performer_problems` accepts a declared role and names "an actor or a role"; the role's agent's
  workspace check.
  Verify: unit tests for every scenario of the `roles` delta and of the `flows` delta's "A flow's steps must be
  performable"; the merge conflict scenario as an integration test through two branches; a hypothesis property: for
  any assignment of a step-named role to agents and people, config is accepted exactly when one agent and no person
  holds it, and every problem's `related` covers the performer and every holder.
- [x] 2.3 Renames (D9): a role's rename carries actors' `roles` and steps' `performer`.
  Verify: unit test for the `config-renames` scenario; the existing rename suites pass.
- [x] 2.4 Docs: `docs/stagecraft/configure-roles.md` (an agent holding a role, the one-agent rule, moving a role in
  one change), `docs/the-company/roles-and-actors.md`, `docs/stagecraft/build-a-flow.md` (a role as performer), and the
  generated config reference.
  Verify: the docs checks pass, and the config reference shows `roles` on actors.

## 3. Running a role's step

- [x] 3.1 The plan (D1, D7): a role performer resolves to its agent at the start; `_StepPlan.role`; `recorded()` adds
  `role` and `actor`; carrying on runs the agent of the start's config version.
  Verify: unit test for the `performances` scenario; integration tests for "An agent's role in a flow" (the run is the
  agent's, offered Finish with the step's exits) and "The role passes to another agent mid-performance".
- [x] 3.2 The role on the exit (D2, D8): `Routes.role`; every end passing `choosable` passes `role`; the aggregate
  records `role` and `holder: true`; `RunView` reads them; `landing_approvals` carries them.
  Verify: integration tests for every scenario of "A role's step records the role on its exit" (agent's Finish,
  troupe's `failed`, an agent's question or wait-for past its deadline, an actor step) and the `lineage` scenario; a
  carry-on (an answered ask step after `write`) reaching a role step runs the start's agent; a hypothesis property on
  the run aggregate: for any end, a role step's `Run.Exited` records its role with `holder: true`, and an actor step's
  none. (The flow model, `flowmodel`, replays fixed draw lists, so the property lives on the aggregate.)
- [x] 3.3 Shown (D5): the rehearsal's `performer: … (held by agent …)`, stderr's `(agent, as role)`, `exit-taken`'s
  `by` and `role` and the exit line.
  Verify: CLI tests for "Rehearsing a role's step", "Progress through a role's step", and both `status-and-logs`
  scenarios; JSON status carries `by` and `role`.
- [x] 3.4 Docs: `docs/the-company/flows.md` and `docs/prompt-book/events.md` (the new fields), the CLI page's lines,
  `docs/the-company/lineage.md` (a role step's exit approval).
  Verify: the docs checks pass.

## 4. Integration

- [ ] 4.1 An end-to-end flow with an actor step and a role step, scripted runner: perform, rehearse, status, logs.
  Verify: the e2e test passes on the three OSes in CI; `uv run scripts/check.py` passes locally.

## Workflow follow-up

- Rebased onto S5 (#898, PR #908): `path_approvals` and lineage's descriptions are consistent with it.
- Archive into the last implementation commit once the review is clean; mark the PR ready.
- If spec Purposes change (none expected), update infrastructure's `oob/troupe-spec-purposes.json`.
