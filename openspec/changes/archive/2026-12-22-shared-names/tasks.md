# Tasks

## 1. Reserved names (D1)

- [x] 1.1 Add `troupe/core/config/names.py` with `RESERVED_NAMES` (`troupe`, `discard`, `stop`, each with what it's
  reserved for, `troupe` by `roles.TROUPE`) and `reserved_problem(kind, base, typed)`, in the typed and in-value
  forms. The role check uses it in place of its own `troupe` problem, and the actor and flow checks call it before
  their name-shape check. Verify: unit tests for config's "Some names are reserved", every scenario (role `troupe`
  typed and from a file, actor `discard`, flow `stop`, actor `troupe`), with each refusal naming its path and its
  reason, and one problem only for each reserved path; the roles tests under "troupe is reserved" move to the new
  requirement's name and still pass.
  Done: `tests/unit/test_config_names.py` (reserved tests, parametrized over every name and kind) and
  `test_config_roles_wording.py` pass; the roles unit and integration tests for "troupe is reserved" moved to
  `test_config_names.py` and `test_config_names_integration.py`.

## 2. Shared names (D2)

- [x] 2.1 Add `names.shared_problems(config)`, called once from `kinds.problems`. It reports each name two or more
  of actors, roles (the declared ones, `director` included) and flows hold, on each holder after the first (actors,
  roles, flows), with `related` the earlier holders, and on the actor or flow for `director`. Remove the flow check's
  own actor clash. Verify: unit tests for config's "Actors, roles and flows share one set of names": role like an
  actor, actor like a role, flow like a role, flow like an actor (the flows test moves to this requirement), actor
  `director` with no roles, all three sharing a name, each with its path, `related`, rule and fix; a reserved or
  malformed name gives no shared problem.
  Done: the shared-name tests in `test_config_names.py` pass, with a property test over any actors, roles and
  flows drawn from four names (one problem per holder but the first, or but the built-in role).
- [x] 2.2 Merge: verify, by an integration test through the config service, that one branch setting the actor `qa`
  and another declaring the role `qa` merge to a conflict naming the shared-names rule. (An actor or flow named
  `director` is refused on its own branch, so it never reaches a merge.)
  Done: `test_an_actor_and_a_role_taking_one_name_on_two_branches_conflict` passes.
- [x] 2.3 Renames: verify, by tests through `troupe config mv`, the config-renames scenarios "Renaming an actor to a
  role's name", "Renaming a flow to a reserved name" and "Renaming an actor to director", each refused with nothing
  recorded, and that renaming the clashing role away (`roles.qa` to `roles.quality`) goes through when config
  already holds the clash.
  Done: the three `test_renaming_*` tests and
  `test_config_already_sharing_a_name_refuses_any_change_and_the_rename_fixes_it` pass.

## 3. Existing config (D3)

- [x] 3.1 Config recorded before the rules: verify, by integration tests that record the clashing state directly as
  events, that any other `troupe config set` is refused with `config.invalid` naming the clash and its rename, for an
  actor and role `qa`, and for the actor `troupe`.
  Done: `test_config_already_holding_the_actor_troupe_refuses_any_change_naming_its_rename` and
  `test_config_already_sharing_a_name_refuses_any_change_and_the_rename_fixes_it` pass, seeding config with the
  rules switched off.
- [x] 3.2 Perform: add `names.check_performed(config, name)` to `plan.plan_steps`, before the flow or actor is
  picked, and add the actor's reserved and shared problems to `check_actor`. Verify: tests that `troupe perform
  review` with an actor and a flow both `review`, and `troupe perform stop` with an actor `stop`, are refused with
  `config.invalid` and record no performance or run; and that a flow whose step names an actor shared with a role is
  refused the same way.
  Done: the three perform tests in `test_config_names_integration.py` pass, each with `.troupe/` unchanged.

## 4. Docs (D4)

- [x] 4.1 Say the shared and reserved names in the actor, role and flow schemas' descriptions, and regenerate the
  config reference with `uv run scripts/docs_reference.py`. Verify: the generated section of
  `docs/prompt-book/config-schema.md` changes only in those three descriptions, and its docs check passes.
  Done: the regenerated section changes only the three descriptions; the generated types' docstrings and the
  package's schema copy (`uv run scripts/package_schemas.py`) follow; `test_schemas.py` passes.
- [x] 4.2 Update `docs/stagecraft/configure-roles.md` ("`troupe` is reserved") and `docs/stagecraft/build-a-flow.md`
  ("A flow's name isn't an actor's") to the shared and reserved names, and the other pages that state the old rule
  (`docs/stagecraft/hand-edit-config.md`, `docs/the-company/roles-and-actors.md`), found with
  `grep -rn -i "share one\|namespace\|is reserved\|actor's name\|can't be declared" docs`. Verify: no page states
  the old rule.
  Done: the grep finds only the new wording.

## 5. Check

- [x] 5.1 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit
  lands.
  Done: 58a1be73 landed; the check passed in 606s (14418 passed, 22 skipped).

## Workflow follow-up

- Tell the orchestrator the constant's name (`troupe.core.config.names.RESERVED_NAMES`, and `reserved_problem`) once
  it's committed, for S2 (#896).
- Archive into the last implementation commit once the review is clean.
