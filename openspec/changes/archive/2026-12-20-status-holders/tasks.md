# Tasks: status-holders

## 1. The rule

- [x] 1.1 `troupe.core.people.holds` (D1). Verify: unit tests for each `people` scenario (a holder's identity in another
  case, an identity nobody lists, no people configured, an agent's identity), and a property test that with people
  configured `holds` is exactly "the identity's person is among the role's holders".
- [x] 1.2 `troupe.core.runs.holding`: `reader(store)`, `Reader.holding(role)` and `you` (D2). Verify: unit tests for a
  listed reader, an unlisted one, no people, an unreadable config and an identity chain that resolves nobody.

## 2. Status

- [x] 2.1 Schemas and messages: `holders` and `yours` on open questions and cues, `you` on the status result, `mine` on
  the request and its refusals (D3); packaged copies (the client protocol has no generated models). Verify: the
  strict protocol tests, the messages' schema agreement tests, and the packaged-copy drift check.
- [x] 2.2 The status query fills them, orders yours first and filters `--mine` (D4). Verify: integration tests for the
  `questions` and `status-and-logs` scenarios on JSON (holders and yours, no people, nobody identified, yours before a
  newer question, your cue before another's question, `--mine`, `--mine` with a run).
- [x] 2.3 CLI: `--mine`, `render.holding_said`, the mark, and status's order (D4, D5). Verify: unit tests for each
  rendering rule, and integration tests for the issue's example, a role nobody holds, an open cue's holders, no
  people configured and `Nothing waits for you.`
- [x] 2.4 Docs: the `troupe status` CLI reference (holders, the mark, `--mine`, the JSON fields). Verify: the docs
  checks pass.

## 3. Question and perform

- [x] 3.1 The question result's `holders`, `yours` and `you`, and `troupe question`'s `For:` line (D3, D5). Verify:
  integration tests for both `troupe question` scenarios and its JSON.
- [x] 3.2 `PerformResult.waits` and `you` through `with_waits` on perform, resume, answer and approve (D6), and the
  stop messages at a question and at a gate. Verify: integration tests for each "Perform names the holders" scenario,
  including an answer that carries a flow on to its next question.
- [x] 3.3 Docs: the `troupe question` and `troupe perform` CLI reference, and configure-roles drops "doesn't yet show
  who holds a role". Verify: the docs checks pass, and `grep` finds no "doesn't yet show who holds" outside the
  archive.

## 4. Integration

- [x] 4.1 Timing: what resolving the reader adds to `troupe status` on a theatre with people configured (D2's risk).
  Verify: the numbers are in the pull request's body (2026-12-20, macOS: `reader()` 16 ms, best of 5×5; `troupe
  status` 0.43 to 0.49 s end to end).
- [x] 4.2 Full check passes (`uv run scripts/check.py`), with the slot.

## Workflow follow-up

- Archive into the last implementation commit once the review is clean; mark ready; answer every mutation survivor.
