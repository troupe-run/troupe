# Design: agent-roles

## Context

See proposal.md for why. After S3 (archived change `step-exits`):

- **Config.** A step's `performer` names an actor (`config/kind_checks._performer_problems`, called from
  `flow_problems` with the actors and the declared role names). A person's `roles` are checked by
  `person_checks._role_problems` (declared, each once). Whole-config rules that span kinds run at the end of
  `kinds.problems`: `question_roles.problems` and `names.shared_problems`. Merge turns a problem into a conflict when
  two changes since the split touched its path or a `related` path (`merge._invalid`). `kinds.py` is 48,958 bytes,
  194 under the size gate's block.
- **Renames.** `changes.rename` carries an actor's rename into each step's `performer`, and a role's into `to`
  and people's `roles` (`_role_references`, `_carried_holders`).
- **The plan.** `plan._from_config(merged, name, step=…)` reads the actor `name` into a `_What`. `_StepPlan.recorded()`
  gives `{performer: <actor>, exits…}` for `Performance.Started`. The run's identity is
  `Identity(kind="agent", id=what.actor, source="troupe")` (`perform.py`, `reentry.py`).
- **Exits.** `Run.Exited` is recorded by the run aggregate's `_exit`, from an end that carries `choosable` (and
  `chosen`). Ends come from `recording.py` and `perform.py` (from the plan's `StepPosition`), and from the decider
  (`flow_turns`'s step end and `flow_asking`, from `FlowState.routes`, a `Routes` read from `Performance.Started`).
  `path_approvals.landing_approvals` builds the landing's exit approvals from each run's `Run.Exited` and its lineage
  actor. The lineage schema's `exitApproval` already has optional `role` and `holder`.

S5 (#898, PR #908, merged before this change) removed gates and actors' `approvers`: approvals come only from exits and
troupe's landing check, and an ask step's exit names the role its answer was given in (`path_approvals._answered_as`).
This change adds a role step's role to the same exit approvals, so a step's exit approval names its role either way.

## Goals / Non-Goals

**Goals:**
- `actors.<a>.roles`, checked as a person's roles are, `director` refused while it's built in.
- The one-agent rule, refused from whichever change makes it, and a conflict when a merge leaves it.
- A role performer resolved to its agent at the performance's start, recorded, and run as that agent.
- `role` and `holder: true` on a role step's `Run.Exited` and its exit approval.
- Rehearsal, stderr and logs name the role and the agent.

**Non-Goals:**
- People taking steps (S7, #901): a role no agent holds stays refused as a performer.
- Agents answering questions and approvals (#903): `people.holds`, status's holders and `troupe question` stay
  people-only.
- Dropping `director` (S6, #900).
- Performing a role by name (`troupe perform editor`).

## Decisions

D1 to D5 are the owner's answers to this change's Q1 to Q5 (2026-12-23, through the orchestrator, all A). D6 onward are
this design's, following precedent.

### D1. The start records the role and its agent beside the performer (Q1: A)

`Performance.Started`'s step keeps `performer` as config wrote it, and adds `role` and `actor` when it's a role:

```json
"review": {"performer": "editor", "role": "editor", "actor": "claude-editor", "exits": {…}}
"write":  {"performer": "writer", "exits": {…}}
```

`role` and `actor` are present together (`dependentRequired`), exactly when the performer is a role. An S3 record is
this shape with no role step, so no old-records rule is needed for it. Carrying a performance on plans from the
config version its start recorded (`carry_on` reads `config_at(performance.config)`), so its role resolves to the
same agent, whatever config says now.

Rejected: `performer: {role, actor}` (B), which breaks every reader of `performer` as a name.

### D2. troupe's `failed` and `timeout` at a role step record the role with `holder: true` (Q2: A)

`Run.Exited` gains optional `role` and `holder` (`dependentRequired`, as the exit approval has them). For a role
step they're recorded on every exit: `holder` is always `true`. The lineage actor is unchanged from S3: the agent for
a success, troupe for `failed` and `timeout`. This follows role-holders, where troupe's own decisions record
`holder: true`. S7 records a person's step the same way.

Rejected: `holder: false` for troupe (B); recording no role when troupe took the exit (C).

### D3. A built-in role can't be an agent's while it's built in (Q3: A)

`agent_roles.actor_roles_problems` refuses a role in `troupe.core.roles.BUILT_IN`, not the name `director`:

```text
actors.claude-editor.roles: director is one of troupe's built-in roles, which only people hold, so an agent can't …
  fix: Give the agent a role of your own instead. Declare it with troupe config set roles.<name>.description="…",
  then list it with troupe config set --json actors.claude-editor.roles='["<name>"]'
```

S6 (#900) empties `BUILT_IN`'s `director`, and the refusal lifts with no change here: a theatre's own `director` is an
ordinary role an agent may hold. The test names the built-in role through `BUILT_IN`, so S6 only deletes the test's
expectation.

### D4. Only a role held by exactly one agent and no person is a performer (Q4: A)

`agent_roles.holder_problems(config)` runs at the end of `kinds.problems`, beside `shared_problems`. For each step
whose `performer` is a declared role, it counts the agents (actors whose `roles` list it) and the people
(`people.holders`):

| Agents | People | Problem |
|---|---|---|
| 1 | 0 | none |
| 2 or more | any | `… held by the agents claude-editor and gpt-editor: a role a step names must be held by exactly one agent and no person, so troupe knows which agent does the step` |
| 1 or more | 1 or more | `editor is held by the agent claude-editor and the person sam: …` |
| 0 | any | `… no agent holds it: a step is done by an actor, or by the one agent that holds the role it names` |

Each problem's path is where the message leads, and its `related` paths make a merge that leaves it a conflict
(`merge._invalid`):

- **Several holders:** one problem on each holder's `roles` after the first (agents, then people, by name), relating
  every step's `performer` that names the role and every other holder.
- **No agent:** one problem on the first step's `performer`, relating the other steps, the role, every actor's `roles`
  (the change that took the role from its agent touched one, though it no longer lists the role) and the people
  holding it.
- **The agent works in the theatre:** on the first step's `performer`, relating the agent's `workspace` and `roles`.

A change is refused whichever path carries the problem: `config set` refuses any problem in the config it would make.
Each fix is a full command: for several holders, take the role from the holder the problem is on (`troupe config set
--json actors.gpt-editor.roles='[]'`, its other roles kept); for no agent, give the role to one agent; or name an agent
as the step's performer (`troupe config set flows.publish.steps.review.performer=<agent>`). The messages are written for
someone who has just installed troupe (owner, 2026-12-24).

`kind_checks._performer_problems` stops refusing a performer that is a declared role; `holder_problems` checks it. A
performer that's neither reads `isn't an actor or a role config has`. The agent's workspace is checked by
`holder_problems` with the actor performer's own message, naming the role.

When S7 lands it widens the `0 agents` row. Whichever of S7 and S8 merges second rebases onto the other and keeps this
one function.

### D5. Rehearsal, stderr and logs name the role and the agent (Q5: A)

- **Rehearsal:** the step's block gains `performer: editor (held by agent claude-editor)` before the agent's own
  lines. The rehearsal's step data gains `role` (absent for an actor step); its `actor` is already the agent.
- **stderr:** `troupe: step review: run <id> starting (claude-editor, as editor); follow it …`. The perform update
  `started` gains `role` and `actor` for a role step.
- **Logs and status:** `exit: approve ("reads well") by claude-editor, as editor, to land`. `exit-taken` gains `by`
  (the agent's name) and `role`, present together, only when the step's role was recorded and the lineage actor is an
  agent. When troupe took the exit, the line reads as today (spec: status-and-logs): saying "by troupe, as editor"
  would read as if troupe held the role.

### D6. `troupe.core.config.agent_roles` holds the rules

A new module, so `kinds.py` gains only a call:

```python
def actor_roles_problems(base, actor, declared) -> list[Problem]  # declared, once, not built in
def holder_problems(config) -> list[Problem]                       # D4
def agents_holding(config, role) -> tuple[str, ...]                # actors whose roles list it, by name
def agent_for(config, role) -> str | None                          # the one agent, when D4 has no problem
```

`actor_roles_problems` reuses `person_checks._role_problems` (made public as `listed_role_problems`), so a person's and
an actor's lists read the same. Both rules run from one call, `agent_roles.problems(config)`, at the end of
`kinds.problems` beside `question_roles.problems`, so `kinds.py` grows by a few bytes. An actor whose `roles` isn't a
list is left to the schema.

`roles` joins the actor schema (an array of role names, `uniqueItems` left to the check so its message names the role,
its items a `heldRole` of the actor schema's own, as the person schema has), the projection's actor field order (after
`workspace`), write-back's field order and the generated models.

### D7. The plan resolves the role once, at the start

`plan_steps`, for a step whose `performer` is a role, takes `agent_roles.agent_for(merged.config, role)` and reads
that actor with `_from_config(..., step=…)`, as for an actor step. `_StepPlan` gains `role: str | None`. `recorded()`
adds `role` and `actor` (D1). Config's checks guarantee the agent exists when the plan runs. If it doesn't (config
recorded before a rule, read by a newer troupe), `agent_for` gives None and the plan refuses with `config.invalid`,
listing `holder_problems`' problem, before anything is recorded (as `names.check_performed` does).

### D8. The role travels with the step's routes into `Run.Exited`

`Routes` gains `role(step) -> str | None`. `Routes.of_recorded` reads it from the start's `role`, and `Routes.of_flow`
from the plan's resolution (the plan passes the roles it resolved). Every end that passes `choosable` passes `role` too:
`recording.py`, `perform.py`, `flow_turns`'s step end, and the deadline ends of an agent's question and wait-for
(`flow_asking`, `flow_paused`, through `flow_paused.role_of`). The aggregate's `end` and `_exit` take `role`, and
`_exited` records `role` and `holder: True` when it's set. `RunView` reads them, and `landing_approvals` puts them on
the `ExitApproval`, in place of the answer's role, which only an ask step (never a role's step) has.

Rejected: a `role` on `Run.Started`. It would put the same fact on two events. The start's step record is already
the one place the performance reads its steps from.

### D9. Renames

`changes.rename` for a role adds:

- an entry setting each actor's `roles` that names it (as `_carried_holders` does for people, generalised over
  `people` and `actors`);
- an entry setting each step's `performer` that names it (as an actor's rename does).

All in path order.

### D10. Protocol

These schemas change, all additively, a minor bump:

- `config/actor` (`roles`), `config/flow` (`performer`'s description);
- `events/performance-started` (step `role`, `actor`), `events/run-exited` (`role`, `holder`);
- `lineage` (`exitApproval`'s description);
- `client/exit-taken` (`by`, `role`), `client/perform-update` (`started`'s `role`, `actor`), the rehearsal result's
  step (`role`).

## Risks / Trade-offs

- **[Moving a role between agents takes one change]** Two single sets would each break D4. `troupe config set` takes
  several `path=value`s as one change. The refusal's fix says so: `troupe config set --json
  actors.claude-editor.roles='[]' actors.gpt-editor.roles='["editor"]'`.
- **[S7 changes the same performer check]** D4 keeps it in one function with one table, and S7 changes one row.
- **[S5's rebase]** Done: `path_approvals` takes a role step's role before an answer's, and lineage's description
  names both.
- **[`kinds.py` at its size limit]** D6 adds no lines to it, or moves `_expect_problems` out unchanged.

## Migration Plan

None. Before this change no actor has `roles` (the schema refused it) and no step names a role, so no config or
record breaks.

## Open Questions

None.
