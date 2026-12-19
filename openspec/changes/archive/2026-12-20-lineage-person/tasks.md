# Tasks: lineage-person

## 1. The schema and the record

- [x] 1.1 `protocol/schemas/lineage.schema.json`: split the actor's human-or-agent branch, give the human branch an
  optional `person` (`{kind: person, handle}` or `{kind: none}`, D1), with its absence described; package the copy
  and regenerate the models. Verify: the strict protocol test, the packaged copy's drift check and the models' drift
  check pass.
- [x] 1.2 `Identity.person` and `PersonMatch` (D2, D3), `actor_data` writing it, and `lineage_problem` checking it as
  the schema does. Verify: the type/schema agreement tests in `test_lineage_types.py` cover a human with a person,
  with `none` and with none at all, and the hand-written check refuses exactly what the schema refuses for a person on
  an agent, system or unknown actor, a null person, a bad handle, `none` with a handle and an unknown kind.
- [x] 1.3 `EventStore.identify()` attaches the person from config read when it's called (D3, D4). Verify: integration
  tests for each `lineage` scenario (a git email in another case, an override's email, an identity nobody lists, an
  OS login, no people, an approval naming the person, an agent's events, an agent override, an email moved after an
  event, a person added after, adding yourself); a timing comparison of a command before and after the change.

## 2. Shown

- [x] 2.1 `cli/render.py`'s one way to show an actor (D5), used for who started a run, a gate's step, a pause's
  resume and answer, and the logged resume and answer. Verify: unit tests for a person, `none`, no person, a system
  actor and an unknown actor, and integration tests for each `status-and-logs` scenario.

## 3. Docs and follow-ups

- [x] 3.1 Docs: `the-company/lineage.md` (what a human actor records, and that history isn't re-attributed),
  `stagecraft/read-the-lineage.md` and `stagecraft/configure-roles.md` (drop "doesn't yet record the person"), the
  glossary if it defines lineage's actor. Verify: the docs checks pass, and `grep` finds no "doesn't yet record the
  person" outside the archive.
- [x] 3.2 File the follow-up for showing a renamed person's current name (Risks), on the roadmap board: #862. Verify:
  it's on the board (`gh issue view 862 --json projectItems`).
