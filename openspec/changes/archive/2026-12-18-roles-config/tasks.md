# Tasks: roles-config

## 1. The schema and the reading API

- [x] 1.1 Write `protocol/schemas/config/role.schema.json` (D2), package it (`scripts/package_schemas.py`), add
  `Role` to `scripts/generate_models.py` and regenerate the models. Verify: the strict protocol test, the models'
  drift check and the type/schema agreement tests pass.
- [x] 1.2 `troupe.core.roles` (D1, D4): `DIRECTOR`, `TROUPE`, `BUILT_IN`, `Role`, `declared`, `names`; `gates` takes
  its constants from it. Verify: unit tests for no roles, a declared role, director overridden, and malformed trees
  left out without raising.

## 2. The kind's wiring

- [x] 2.1 Move `source_problems` to `kind_checks.py` unchanged (D3). Verify: the sources tests pass unchanged.
- [x] 2.2 `ROLES` in `kinds.py` (key, schema id and URL, `CONFIG_DIRECTORIES`, file kind, `role_file`), and
  `role_checks.role_problems` (D3), called from `problems`. Verify: unit tests for every `roles` spec scenario of
  declaring, a missing or blank description, a field who-holds-it, `troupe` typed and from inside a value, and a bad
  name; the kinds test names six kinds.
- [x] 2.3 Projection, reading's schema pattern, write-back's field order, `cli/values.py`'s kinds, and merge's grouping
  by `KINDS` (D5, D7). Verify: projection tests (a role's file holds only its schema lines and description, no
  directory without roles, director has no file unless overridden, a removed role's file is removed, the file
  validates), a stray file refused, a hand-written role file swept as a change, a blank-description file refused,
  and a merge declaring a role on each branch.
- [x] 2.4 Renames (D6): `roles` in `MOVABLE`, `director` refused with `config.move-built-in` (details `role`, and the
  error schema's details allow it), hand moves, and the move messages naming roles. Verify: `config mv` tests for a
  role, its description set on another branch following it, renaming to and from `director`, and to `troupe`; hand
  move tests for a role and for director's file.
- [x] 2.5 Update the test comments and docstrings that name the renamed requirement ("Only a whole actor, runtime,
  flow or role can be renamed") and the six kinds. Verify: `grep` finds no reference to the old requirement name
  outside the archive.

## 3. Docs

- [x] 3.1 Regenerate `docs/prompt-book/config-schema.md`; `contributing/config.md`'s kinds and roles section; the
  theatre's layout in `docs/the-company/theatres.md`; `docs/stagecraft/configure-roles.md` (declaring a role, its
  description, `director`, `troupe`, renames, what's still to come) and `docs/the-company/roles-and-actors.md`'s
  roles section. Verify: the user docs page tests and link checks pass.

## 4. Finish

- [x] 4.1 Full `scripts/check.py` (ask the orchestrator for the slot first). Verify: it passes.
- [x] 4.2 Draft pull request closing #842 (#850), naming D1's API for #845 and #846; act on the review. Verify: the review
  of the last push leaves no must-fix or decision open.

## Workflow follow-up

- Archive by amending the last implementation commit once the review is clean, then mark the pull request ready.
- After the merge: the infrastructure pull request adding the `roles` Purpose to `oob/troupe-spec-purposes.json`.
