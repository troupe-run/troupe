# Tasks

## 1. Reserved names (D1)

- [ ] 1.1 Add `troupe/core/config/names.py` with `RESERVED` (`troupe`, `discard`, `stop`, each with what it's
  reserved for, `troupe` by `roles.TROUPE`) and `reserved_problem(kind, base, typed)`, in the typed and in-value
  forms. The role check uses it in place of its own `troupe` problem, and the actor and flow checks call it before
  their name-shape check. Verify: unit tests for config's "Some names are reserved", every scenario (role `troupe`
  typed and from a file, actor `discard`, flow `stop`, actor `troupe`), with each refusal naming its path and its
  reason, and one problem only for each reserved path; the roles tests under "troupe is reserved" move to the new
  requirement's name and still pass.

## 2. Shared names (D2)

- [ ] 2.1 Add `names.shared_problems(config)`, called once from `kinds.problems`. It reports each name two or more
  of actors, roles (the declared ones, `director` included) and flows hold, on each holder after the first (actors,
  roles, flows), with `related` the earlier holders, and on the actor or flow for `director`. Remove the flow check's
  own actor clash. Verify: unit tests for config's "Actors, roles and flows share one set of names": role like an
  actor, actor like a role, flow like a role, flow like an actor (the flows test moves to this requirement), actor
  `director` with no roles, all three sharing a name, each with its path, `related`, rule and fix; a reserved or
  malformed name gives no shared problem.
- [ ] 2.2 Merge: verify, by an integration test through the config service, that one branch setting the actor `qa`
  and another declaring the role `qa` merge to a conflict naming the shared-names rule; and that one branch setting
  `roles.director.description` and another setting the actor `director` conflict too.
- [ ] 2.3 Renames: verify, by tests through `troupe config mv`, the config-renames scenarios "Renaming an actor to a
  role's name", "Renaming a flow to a reserved name" and "Renaming an actor to director", each refused with nothing
  recorded, and that renaming the clashing role away (`roles.qa` to `roles.quality`) goes through when config
  already holds the clash.

## 3. Existing config (D3)

- [ ] 3.1 Config recorded before the rules: verify, by integration tests that record the clashing state directly as
  events, that any other `troupe config set` is refused with `config.invalid` naming the clash and its rename, for an
  actor and role `qa`, and for the actor `troupe`.
- [ ] 3.2 Perform: add `names.check_performed(config, name)` to `plan.plan_steps`, before the flow or actor is
  picked, and add the actor's reserved and shared problems to `check_actor`. Verify: tests that `troupe perform
  review` with an actor and a flow both `review`, and `troupe perform stop` with an actor `stop`, are refused with
  `config.invalid` and record no performance or run; and that a flow whose step names an actor shared with a role is
  refused the same way.

## 4. Docs (D4)

- [ ] 4.1 Say the shared and reserved names in the actor, role and flow schemas' descriptions, and regenerate the
  config reference with `uv run scripts/docs_reference.py`. Verify: the generated section of
  `docs/prompt-book/config-schema.md` changes only in those three descriptions, and its docs check passes.
- [ ] 4.2 Update `docs/stagecraft/configure-roles.md` ("`troupe` is reserved") and `docs/stagecraft/build-a-flow.md`
  ("A flow's name isn't an actor's") to the shared and reserved names, and check other pages with
  `grep -rn -i "share one\|namespace\|is reserved" docs`. Verify: no page states the old rule.

## 5. Check

- [ ] 5.1 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit
  lands.

## Workflow follow-up

- Tell the orchestrator the constant's name (`troupe.core.config.names.RESERVED`, and `reserved_problem`) once it's
  committed, for S2 (#896).
- Archive into the last implementation commit once the review is clean.
