# Tasks: role-holders

## 1. Holding a role

- [x] 1.1 `troupe.core.people.holds(config, identity_id, role)` (D1) and `holders_said(role, holders, you=)` (D4),
  exported; shared with #848, so check `origin/main` and #848's branch for an existing `holds` first and use it if it
  merged. Verify: unit tests for each `people` scenario (a holder, a person who doesn't hold it, an identity nobody
  lists, no people configured, nobody holding director), an OS login never holding a role with people configured, the
  same answer whatever the identity's kind, and a hypothesis property that `holds` is true exactly when the identity's
  person is among `holders` once people are declared.
  #848 merged first with both, so this change uses its `holds`, `holders_said` and people requirement, and dropped
  its own copies when it rebased.

## 2. The record

- [x] 2.1 Schemas (D5): required `holder` on `events/run-answered`, `events/run-changes-rejected` and `lineage`'s
  `approval`; `client/run.schema.json`'s logged answer, pause answer and gate steps (D6); optional `override` on the
  answer, approve and reject requests (D7); `question.not-held` in `error/question` and `gate.not-held` in
  `error/gate`, with details `role` and `holders` (D4). `holder` is absent, and only there, on troupe's own answer
  after a question's deadline (lineage's `systemActor`; D5). Package the copies and regenerate the models. Verify:
  the strict protocol tests, the packaged copies' drift check and the models' drift check pass, and the schemas and
  client messages accept troupe's answer without `holder` and refuse it with one, and a person's without one.
- [x] 2.2 The aggregate's `answer(..., holder=)` and `reject_changes(role, holder=)`, `Approval.holder` with
  `lineage_problem` refusing an approval without a boolean `holder`, troupe's own approvals recording `holder: true`,
  and `handling.record` taking a person's approval's holder from its results (D5). Verify: the lineage type/schema
  agreement tests cover an approval with and without `holder`; the `lineage` scenario "An approval without holder";
  the `gates` scenario "troupe's approval".

## 3. Checking who answers

- [x] 3.1 Questions (D3, D4): `flow.Answer` with `override` and `config`; `troupe.core.runs.answer` reads config
  when it identifies who answers (D2); `flow_asking._answer` refuses an agent, then a non-holder without `override`
  (`question.not-held`), then parses the value, and records `holder`. Verify: decider unit tests for the order of the
  three refusals and for `--override` with a holder and without; integration tests for each `questions` scenario
  (answering for a role you don't hold, answering anyway, a role nobody holds, a holder, no people, an identity nobody
  lists, an agent, an agent overriding, rehearsing for a role you don't hold, the answer's record and an override's
  record).
- [x] 3.2 Cues (D3, D4, D5): `gate.answerer(store, role, override=)`, used by `handling.answer` and
  `carry_on._carry_on`, and the holder passed into the record of the approval (`Run.ChangesAccepted` and
  `Run.ChangesApproved`) and the rejection. Verify: integration tests for each `gates` scenario (approving for a role
  you don't hold, approving anyway, rejecting for a role nobody holds, a holder, no people, a step before a flow's
  last, rehearsing, an agent, an agent with `--override`, a person's approval, a declared role's cue, rejecting, a
  declared role's rejection as an override) and the `lineage` scenarios for approvals at a gate and between steps.

## 4. The CLI and what it shows

- [x] 4.1 `--override` on `troupe answer`, `troupe approve` and `troupe reject`, sent as the request's `override`
  (D7). Verify: CLI unit tests that the flag reaches each request, and absent sends none; `troupe <command> --help`
  shows it; the CLI docs check passes.
- [x] 4.2 `render.py`'s one role phrase (`as qa`, or `for qa, as an override`) for the logged answer, the summary's
  answer and the gate step (D6). Verify: render unit tests for a holder's and an override's answer, approval and
  rejection; integration tests for the `questions` "Logs of an override" and `gates` "A run approved as an override"
  scenarios.

## 5. Docs

- [x] 5.1 Docs: `stagecraft/configure-roles.md` (roles are advisory claims for routing and attribution, not access
  control; anyone who can edit the repo can edit the people list; enforcement comes later with policies and verified
  identity; `--override`; drop the "doesn't yet check who answers" note), `the-company/roles-and-actors.md`,
  `the-company/gates-and-decisions.md`, `the-company/lineage.md` (`holder`), `prompt-book/cli.md` (`--override`) and
  `prompt-book/events.md` (`holder`). Verify: the docs checks pass, and `grep -rn "doesn't yet check who answers"
  docs` finds nothing.

## 6. Integration

- [x] 6.1 The full check passes with the slot (`uv run scripts/check.py`), with no `[size.allow]` ceiling raised.

## Workflow follow-up

- Open the draft pull request (`Closes #847`), act on Claude's review until clean, archive by amending the last
  commit, mark it ready, and answer every mutation survivor.
- After the merge: check #847 closed and its card says Done, and whether #148's other sub-issues leave it open.
