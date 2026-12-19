# Design: gates-to-roles

## Context

Base: #842 (roles-config, PR #850) at `55fa1232`, which declares roles in config and gives the rest of troupe
`troupe.core.roles.declared(config)` and `names(config)`.

Today an approvers list is checked in two places, both through `troupe.core.gates.approvers_problems(approvers,
workspace=)`: an actor's, from `kinds.actor_problems` (`kinds._approvers_problems`), and a flow step's, from
`kind_checks.flow_problems`. The schema refuses any name other than `troupe` and `director` first (an enum), so the
rule naming an unknown role is reached only by a list built in code. Neither check sees the rest of config, so
neither can know the declared roles.

At runtime, `troupe.core.runs.gate` treats a role as "a person's" when it's in `gates.PERSON_ROLES` (`director`):
`first_is_a_person` decides whether troupe tries the diff or a cue is raised with the run's end, and troupe's pass
on a conflict goes to the approver after `troupe`. The cue, pass, approval and rejection record the role as text in
events whose schema is `client/run.schema.json#/$defs/role`, an enum of `troupe` and `director`, shared with the
client messages (`GateRole`). Lineage's `approvals[].role` is already any text.

`kinds.py` is 48,147 bytes, about 1 KiB under the size gate's block (49,152).

#845 (questions to roles) is built at the same time and touches the config and actors specs and
`changes.rename`'s role branch. Question roles use `question.schema.json#/$defs/role`, a different definition, so the
schemas don't overlap.

## Goals / Non-Goals

**Goals:**

- `approvers` (actor and flow step) names `troupe` and any declared role, with the rules phrased as "a role other than
  troupe", and at most one such role.
- A cue for whichever role the gate reaches, recorded, shown and answered in that role.
- A role's rename carries the approvers that name it.

**Non-Goals:**

- Who may answer (holders, `--override`): #847. Every person answers any cue, as for `director` today.
- Passing a gate on from a cued role, or timeouts on approvals: #839.
- Showing a role's holders in status: #843 and #848.
- A merge where one branch renames a role and another names its old name (see Risks).

## Decisions

### D1. `approvers_problems` takes the declared roles

`gates.approvers_problems(approvers, *, workspace, roles)` gains `roles`, the declared roles' names
(`troupe.core.roles.names(config)`). Its rules, in order, each said once:

1. **Undeclared**: each name that's neither `troupe` nor in `roles`. "qa isn't a declared role: the roles are
   director and ops, and troupe, troupe's own automatic approver". Fix: declare it with
   `troupe config set roles.qa.description="..."`, or name a declared role. The `Rule` carries the names it found, so
   the caller can put `roles.<name>` in the problem's `related`: a merge where one line removes `qa` and the other
   names it is then a conflict between the two (merge `_invalid`), as a flow naming an actor is.
2. **Repeated**: unchanged.
3. **troupe only first**: unchanged, worded "after another role" rather than "after a person".
4. **Ends in a role other than troupe**: an empty list, or one whose last name is `troupe`. "the last approver must
   be a role other than troupe, such as director, so work troupe can't keep is always cued to a role".
5. **One role other than troupe**: when the list names two or more distinct roles other than `troupe`. With `troupe`
   in the list: "only one role after troupe can be reached until approvals can time out: use [troupe, qa]", where
   `qa` is the first role other than `troupe`. Without it: "only one role can be reached until approvals can time
   out: use [qa]". Fix: set it to that list, or unset approvers for the default.

The issue's wording ends "(#839)". The scoping rule is that user-facing messages say what can't be done yet without
naming an issue or a future slice, so the message drops the number; "until approvals can time out" says what's
missing.

Rule 1 names the refused name. That's allowed (spec: config-commands, "A refused config value is repeated nowhere"):
the schema has already checked it has a role's shape, and the rule is about that name, as an unknown runner's is.

`PERSON_ROLES` and `gates.ROLES` go. Nothing in the rules asks whether a role is held, or by what.

Alternatives: a schema enum built from config (schemas are static and shipped); refusing a role nobody holds
(rejected by the owner: roles are advisory).

### D2. The approver checks move out of `kinds.py`

`kinds._approvers_problems` moves to a new `troupe.core.config.approver_checks`, with the flow step's call, so both
callers build their problems the same way (path, rule, fix, `related` for the workspace and for each undeclared role).
`kinds.actor_problems` and `kind_checks.flow_problems` gain a `roles` keyword (default: the roles an empty config
declares, `director`), and `kinds.problems` passes `roles.names(config)` once. `kinds.py` gets smaller, not larger.

### D3. Schemas: a role's shape, not an enum

- `config/actor.schema.json` `approvers.items`: a string with the entity-name pattern
  (`^[a-z][a-z0-9-]{0,63}$`), described as `troupe` or a declared role. The flow schema refers to it already. Its
  description says the list ends in a role other than troupe, troupe can come only first, each role is named once,
  and for now only one role other than troupe can be listed.
- `client/run.schema.json#/$defs/role`: the same pattern, described as `troupe`, troupe's own automatic approver, or a
  role the theatre declares. The gate events (`Run.CueRaised`, `Run.GatePassed`, `Run.ChangesApproved`,
  `Run.ChangesRejected`) and the client's cue, gate step and approvers refer to it, so they all widen together.
- `error/gate.schema.json` and `error/run.schema.json`: the role in `gate.not-a-holder` and `run.waiting-at-gate`
  details takes the same definition.
- The packaged copies under `packages/troupe/src/troupe/protocol/` and the generated models follow
  (`scripts/generate_models.py`). `GateRole` in `client/messages.py` becomes a string with the pattern.

Widening an enum to a pattern accepts everything it accepted before: a minor protocol bump. An older troupe reading
a cue for `qa` refuses the event as it would any newer protocol's.

### D4. A cue for any role other than troupe

`gate.first_is_a_person` becomes `first_is_cued`: the first approver isn't `troupe`. troupe's pass already goes to
the approver after it; its fallback to `director` stays for a list the rules never accept. The cue, pass, approval and
rejection already carry the role they're given, so nothing else in the run's code changes. The status, logs and
summary renderers print the role they're given; tests pin `qa` in each.

### D5. Answering any role's cue

`gate._holder` keeps refusing an agent identity, for any role. `gates.not_a_holder`'s problem stops saying a person
holds the role: "An agent can't answer qa's cue: for now, only a person answers a cue." Roles are kind-agnostic, so
the message says what an agent can't do yet, not what kind holds a role. Who holds a role, and `--override`, are
#847's.

### D6. A role's rename carries approvers

`changes.rename` gets a branch for `roles`: for each actor (name order) whose `approvers` list names the old role, an
entry setting `approvers` with the name replaced in place; for each flow (name order) with a step whose `approvers`
name it, one entry setting `steps` with those steps' lists replaced. `director` is never renamed (roles-config D6),
so the default list never needs it. #845 adds `questions.to` and ask steps in the same branch; whichever merges
second rebases.

### D7. Messages that said what wasn't possible yet

- The approver rule (D1) and the run schema's role description (D3).
- `docs/stagecraft/read-the-lineage.md`, "Approvals from other roles": a gate's approval is now in the role its cue
  was for; what's still missing is whether the person who approved holds the role.
- Every doc that says approvers take only `troupe` and `director`, swept in one go (tasks).

## Risks / Trade-offs

- [A merge where one branch renames `qa` and another names `qa` in approvers leaves merged config naming an undeclared
  role, without a conflict] → merge's rename entries aren't writes, so `_invalid` sees only the line that named `qa`.
  Actor renames have the same gap for flows naming the old actor. Out of scope here; checked during the build, and
  filed as its own issue if it holds.
- [#845 changes the same specs and `changes.rename`] → told to the orchestrator; whichever merges second rebases.
- [Events with a role other than `troupe` or `director` can't be read by an older troupe] → a minor protocol bump, as
  any widened event schema is.

## Migration Plan

None: every approvers list accepted before is still accepted, and recorded events are unchanged.
