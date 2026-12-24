# Proposal: agents hold roles and do their steps

Issue: troupe-run/troupe#902, slice 8 of 0.8.0 ("Flow graph", under #883). It builds on S1 (#895, shared names) and
S3 (#897, archived change `step-exits`: the finishing tool `Finish`, limited to the step's exits). The owner set the
rules on 2026-12-22 ([#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824),
question 1's `performer` and question 3's lineage, and the
[old-records rule](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933811275)). Through the orchestrator
on 2026-12-23, the owner decided this change's Q1 to Q5, all A (design D1 to D5).

## Why

Since S2 a step's `performer` names an actor, and since 0.7.0 people hold roles, but an agent can't: a flow has to name
`claude-editor`, not the `editor` role it plays, so a theatre that swaps its editor agent edits every flow. 0.8.0 lets
`performer` name a role (#881, question 1). This slice is the agent side: an actor declares the roles it holds, and a
step whose performer is an agent's role runs that agent. Roles-config D2 kept roles kind-agnostic so that this is a
field on actors, not a reshape of roles.

## What Changes

- **Declaring roles:** an actor gains `roles`, a list of declared roles, each named once, checked as a person's roles
  are (`troupe config set --json actors.claude-editor.roles='["editor"]'`). While `director` is built in, an actor
  can't list it. The refusal hangs on the role being built in, not on its name, so S6 (#900), which drops the
  built-in, lifts it.
- **One agent per agent role.** A step can't name a role that more than one agent holds, or one held by both an agent
  and a person: it names the agent instead. Config refuses it whichever change makes it: the step's `performer`,
  a second agent's `roles`, or a person's `roles`. Each refusal names the step and every holder. A merge that leaves
  either is a conflict. A role no step names may be held by any number of agents and people.
- **Only an agent's role is a performer in this slice.** A step's `performer` names an actor, or a role held by
  exactly one agent and no person. A role held only by people, or by nobody, is refused with a fix (give an actor the
  role, or name an actor) until S7 (#901) lets people take steps. Whichever of S7 and S8 merges second keeps one
  performer check. The holder must work in a worktree, as an actor performer must.
- **Doing the step:** a step whose performer is an agent's role runs that agent, exactly as if the step named it: its
  runner, options, effects, outputs and limits, and the step's exits on its `Finish` tool.
- **What's recorded:**
  - `Performance.Started`'s step keeps `performer` as written, and adds `role` and `actor` (the agent it resolved
    to) when the performer is a role. An actor step is unchanged. The rest of the performance runs on that agent,
    whatever config says later.
  - `Run.Exited` gains `role` and `holder` when its step's performer is a role. When the agent chose the exit, its
    lineage actor is the agent. When troupe took `failed` or `timeout`, the lineage actor is troupe, and the event
    still records the role with `holder: true`.
  - The landing's exit approvals carry that role and `holder: true`, as S3's lineage schema already allows.
- **Shown:**
  - Rehearsal: `performer: editor (held by agent claude-editor)` under the step.
  - stderr: `troupe: step review: run <id> starting (claude-editor, as editor)`.
  - Logs and status: `exit: approve ("…") by claude-editor, as editor, to land`.
- **Renames** carry the new references: a role's rename sets each actor's `roles` and each step's `performer` that
  name it.
- **Unchanged:** answering questions and approvals for an agent's role (#903). Who `troupe status` and
  `troupe question` say holds a role, and `holds`, stay people-only until then. `troupe perform editor`, naming a
  role, stays refused as naming no actor or flow.
- **Records from before this change** need nothing new: an earlier performance's steps all name actors, a subset of
  this shape. The 0.8.0 old-records rule applies as S2 set it.
- **Docs:** roles (`docs/stagecraft/configure-roles.md`, `docs/the-company/roles-and-actors.md`), flows, events and
  the config reference (generated from the schemas' descriptions).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `actors`: an actor declares the roles it holds; a built-in role is refused while it is built in.
- `roles`: a role a step names is held by exactly one agent and no person (a person's `roles` included).
- `flows`: a step's performer may be a role held by exactly one agent, which runs as that agent; rehearsal and
  perform name both; `Run.Exited` records the role and `holder`.
- `performances`: the start records a role step's role and its agent.
- `lineage`: a role step's exit approval is the agent's, in the role, with `holder: true`.
- `config-renames`: a role's rename carries actors' `roles` and steps' `performer`.
- `status-and-logs`: a role's step's exit, chosen by its agent, names the agent and the role.

## Impact

- `packages/troupe`:
  - config: a new `troupe.core.config.agent_roles` (an actor's `roles`, and the one-agent rule over actors, people
    and flows, called from `kinds.problems`), `kind_checks._performer_problems`, `changes.rename`, the projection's
    actor field order and write-back;
  - the plan (`runs/plan.py`): a role performer resolves to its agent; `recorded()` adds `role` and `actor`;
  - exits: the step's role travels with its routes (`runs/routes.py`) into `Run.Exited` (`aggregate`,
    `recording`, `perform`, `flow_turns`, `flow_asking`), and into `path_approvals`;
  - client messages and the CLI's rehearsal, start and exit lines.
- `protocol/schemas`: `config/actor` (`roles`), `config/flow` (performer's description), `events/performance-started`
  (`role`, `actor`), `events/run-exited` (`role`, `holder`), `client/exit-taken` (`by`, `role`), `client/` rehearsal
  and perform update; their packaged copies; generated models. A minor protocol bump: every new field is optional.
- Order: S5 (#898, PR #908) merges first and this rebases onto it (it changes lineage's approval shape). S7 (#901)
  starts after S5, so this likely merges before S7.
