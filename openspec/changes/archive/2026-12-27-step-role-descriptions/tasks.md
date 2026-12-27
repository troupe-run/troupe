# Tasks

## 1. The schema descriptions

- [x] 1.1 Reword the step's `performer` (`flow.schema.json`), an actor's `roles` (`actor.schema.json`) and the
  run-exited event's `role` (`run-exited.schema.json`) to cover a role one agent holds, a role no agent holds (a
  person's step, anyone's when no people are configured), and the roles config refuses. Regenerate the packaged
  schemas, the generated models and `docs/prompt-book/`. Verify: the schema, generated-model and reference-doc gates
  of `uv run scripts/check.py` pass, and `git grep -n "exactly one agent holds and no person\|one agent holds, or a
  person's step"` finds nothing outside `openspec/changes/archive/`.

## 2. The pages and the spec's name

- [x] 2.1 Add the no-people case to `docs/stagecraft/configure-roles.md`, `docs/the-company/roles-and-actors.md`,
  `docs/the-company/flows.md`, the `performer` row of `docs/stagecraft/build-a-flow.md` and the glossary's
  `performer`.
  Verify: the user-docs tests pass.
- [x] 2.2 Cite the renamed requirement in `agent_roles.py` and `test_config_agent_roles.py`. Verify: `git grep -n
  "only when exactly one agent holds it"` finds nothing outside `openspec/changes/` but the roles main spec, whose
  heading the archive renames, and `openspec validate step-role-descriptions --strict` passes.

## 3. The whole class

- [x] 3.1 Sweep every schema description, generated page, user page and spec heading that says who performs a step
  or holds a role a step names, on the main #938 landed on, and fix any that leaves out a case. Verify: the sweep's
  `git grep` patterns and their hits are listed in the PR body, each one either fixed or covering every case, and
  the full `uv run scripts/check.py` passes.
