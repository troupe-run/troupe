# Proposal

## Why

Since person steps (troupe-run/troupe#901, PR troupe-run/troupe#938), a step's `performer` may name a role that no
agent holds: a role only people hold, or one nobody holds while no people are configured, makes the step a person's.
Several descriptions still say only the agent case, so a reader of the config schema, the generated reference or the
roles spec would think a person's step isn't allowed (troupe-run/troupe#955, from
[#938's review](https://github.com/troupe-run/troupe/pull/938#discussion_r5060076584)):

- the step's `performer` (`protocol/schemas/config/flow.schema.json`): "a role that exactly one agent holds and no
  person does, which runs that agent";
- an actor's `roles` (`protocol/schemas/config/actor.schema.json`): "a role a step names must be held by exactly one
  agent and no person";
- the run-exited event's `role` (`protocol/schemas/events/run-exited.schema.json`): "one agent holds, or a person's
  step", which doesn't say which role makes which;
- the roles spec's requirement "A step names a role only when exactly one agent holds it";
- the pages that list which roles a step may name, `docs/stagecraft/configure-roles.md`,
  `docs/the-company/roles-and-actors.md`, `docs/the-company/flows.md`, the `performer` row of
  `docs/stagecraft/build-a-flow.md` and the glossary's `performer`, which give the agent case and the people-only case
  but not a role nobody holds while no people are configured.

The schemas' copies (the packaged schemas, the generated models, `docs/prompt-book/config-schema.md` and
`events.md`) repeat them.

## What Changes

- Every description of who performs a step that names a role, or who may hold such a role, covers all three cases:
  a role one agent holds and no person does runs that agent; a role no agent holds makes it a person's step, done by
  whoever holds the role, or by anyone when no people are configured; and config refuses a role two agents hold, one
  an agent and a person both hold, and one nobody holds while people are configured. Nothing troupe does changes.
- For `performer: editor`, the step's `performer` description now reads:
  - held by `sam` and `ada` only: a person's step that `sam` or `ada` does (before, the text read as refused);
  - held by `claude-editor` only: runs `claude-editor` (as before);
  - held by `claude-editor` and `gpt-editor`: refused, said outright (before, only implied).
- The roles requirement is renamed "A step names a role that one agent holds, or that no agent holds (a person's
  step)", and the code and tests that cite it by name follow.
- The packaged schemas, generated models and generated reference pages are regenerated from the schemas.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `roles`: the requirement on which roles a step may name is renamed to fit the person's step; its text is unchanged.

## Impact

- `protocol/schemas/config/flow.schema.json`, `protocol/schemas/config/actor.schema.json`,
  `protocol/schemas/events/run-exited.schema.json`: descriptions only, so the commit is a `fix` (the guard's
  schema-commit-type rule). Their packaged copies, `packages/troupe/src/troupe/core/config/generated/{actor,flow}.py`
  and `docs/prompt-book/{config-schema,events}.md` are regenerated.
- `docs/stagecraft/configure-roles.md`, `docs/the-company/roles-and-actors.md`, `docs/the-company/flows.md`,
  `docs/stagecraft/build-a-flow.md`, `docs/prompt-book/glossary.md`: the no-people case. Pages that name a role only
  people hold as one kind of person's step, without listing the kinds (`do-a-step-yourself.md`'s opening, and
  configure-roles.md's "Do a step for a role"), stay as they are.
- `packages/troupe/src/troupe/core/config/agent_roles.py` and `packages/troupe/tests/unit/test_config_agent_roles.py`:
  the requirement's new name where they cite it.
- No behaviour, wire format or refusal changes.
