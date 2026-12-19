# Tasks: people-config

## 1. The schema and the reading API

- [x] 1.1 Write `protocol/schemas/config/person.schema.json` (D2), package it (`scripts/package_schemas.py`), add
  `Person` to `scripts/generate_models.py` and regenerate the models. Verify: the strict protocol test, the models'
  drift check and the type/schema agreement tests pass.
- [x] 1.2 `troupe.core.people` (D1): `PEOPLE`, `EMAILS`, `ROLES`, `Person`, `declared`, `person_for`, `holders`,
  `is_email`. Verify: unit tests for no people, a person, case-insensitive matching, a bare name never matching, an
  identity equal to a handle not matching, holders in handle order, malformed trees left out without raising, and a
  property test that `person_for` finds every listed email in any case.

## 2. The kind's wiring

- [x] 2.1 `PEOPLE` in `kinds.py` (key, schema id and URL, `CONFIG_DIRECTORIES`, file kind, `person_file`), moving a
  self-contained part out if the size gate needs it (D7), and `person_checks.person_problems` and `people_problems`
  (D3), called from `problems`. Verify: unit tests for every `people` spec scenario of declaring, a bad handle, an
  unknown field, a bare name, a no-reply address, an email twice in one person and across two, undeclared roles,
  `troupe`, `director` undeclared, removing a held role, and roles being advisory; the kinds test names seven kinds.
- [x] 2.2 The `config.person-unmatched` notice (D4) from `config set` and `troupe sync`, with its code listed.
  Verify: tests for a person with only roles, a change to someone else, and a hand-written person file with no
  emails.
- [x] 2.3 Projection, reading's schema pattern, write-back's field order, `cli/values.py`'s kinds (D5). Verify:
  projection tests (a person's file holds only its schema lines, emails and roles, no directory without people, a
  removed person's file is removed, the file validates), a stray file refused, a hand-written person file swept as a
  change, a bare name in a hand-written file refused, `config set` reading a list without `--json`, and a merge giving
  two people one email.
- [x] 2.4 Renames (D6): `people` in `MOVABLE`, a role's rename carrying people's `roles`, the move messages naming
  people, and the renamed requirement in test comments and docstrings. Verify: `config mv` tests for a person, their
  emails set on another branch following them, a role's rename carrying two holders, and a holder added on a branch
  that didn't rename the role (#855's fix, #859, makes it a conflict); a hand move of a person's file; `grep` finds no
  reference to the old requirement name outside the archive.

## 3. Messages

- [x] 3.1 The messages that said config can't yet say who holds a role (D8): `gate.not-a-holder`,
  `question.not-a-holder`, `gate.py`'s docstrings, the question and run schemas' role descriptions and their copies,
  and the renamed gates and questions requirements in test comments. Verify: the tests pinning the refusal text
  (`test_flow_decider_asking_unit.py`, the gate answer tests) pass with the new text, and the protocol copies' drift
  checks pass.

## 4. Docs

- [x] 4.1 `docs/stagecraft/configure-roles.md`'s "Say who holds each role" with the visibility warning (D9); the
  generated schema and notice pages; `contributing/config.md`; `contributing/runs.md`'s two rows;
  `docs/the-company/escalation.md`, `theatres.md`, `roles-and-actors.md`, `gates-and-decisions.md`, `lineage.md`;
  `docs/opening-night/first-theatre.md`; `docs/stagecraft/route-decisions.md` and `hand-edit-config.md`; and every
  other page listing config kinds, files or roles, swept in one go. Verify: `grep` for "can't yet say who holds",
  "until config says who holds", "six kinds" and lists of config directories finds nothing stale; the user docs page
  tests and link checks pass.

## 5. Finish

- [x] 5.1 Once #850 has merged, rebase onto main (`git rebase --onto origin/main 55fa1232`), then the full
  `scripts/check.py` (ask the orchestrator for the slot first). Verify: it passes.
- [x] 5.2 Draft pull request closing #843, naming D1's API for #844, #847 and #848; act on the review. Verify: the
  review of the last push leaves no must-fix or decision open.

## Workflow follow-up

- Archive by amending the last implementation commit once the review is clean, then mark the pull request ready.
- After the merge: the infrastructure pull request adding the `people` Purpose to `oob/troupe-spec-purposes.json`.
