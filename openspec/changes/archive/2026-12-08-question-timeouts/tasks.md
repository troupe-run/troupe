# Tasks

## 1. Settings, schemas and the resolution

- [x] 1.1 `core/questions/limits.py`: `Settings`, `Limit` and `resolve` (design D2). The step's `never` means no
  limit, the built-in `onTimeout` is `fail`, and each setting records its source.
  - Tests: every row of the layer table (step, theatre or neither, for each setting, plus `never`).
  - A hypothesis property test: `resolve` gives a limit exactly when the step's timeout isn't `never` and the step
    or the theatre sets one, and its `onTimeout` is the first one set.
- [x] 1.2 `config/flow.schema.json`'s `askStep` gains `timeout` and `onTimeout`. `config/theatre.schema.json`'s
  `questions` gains `timeout` and `onTimeout`. Both carry descriptions the config schema reference is built from (D1).
  - Verify: the protocol strictness tests pass.
- [x] 1.3 The step's checks in `core/config/tool_steps.py`, and the theatre's in `kind_checks.theatre_problems`:
  - the duration form, longer than zero;
  - `never` on a step only;
  - the `onTimeout` enum;
  - `with.timeout` / `with.onTimeout` refused with the hint naming the step's own settings (D1).

  Tests: each questions scenario in "A question's time limit is set only in config" and config's "The theatre sets a
  question's default time limit", each asserting that the refused value appears in no message.
- [x] 1.4 The cross-check in `flow_problems` (D3), with `related` naming the theatre paths that took part.
  - Tests: each scenario of "A limit that takes a recommendation needs one": the step's own settings; a theatre set
    refused under a flow; a theatre unset that would leave such a step (theatre `timeout` unset while the step sets
    `onTimeout: recommendation` doesn't trigger it, since there's no limit); a flow set under the theatre's settings;
    no limit, no need.
  - A merge of one branch setting the theatre and the other setting the flow becomes a conflict.
  - A hand edit swept is refused as a set is.

## 2. Recording the limit when a question is asked

- [x] 2.1 `question.schema.json`'s `recorded` gains `limit` (D5), and `record.Question` gains `limit`, built by
  `asked` and read by `read`. A limit that takes a recommendation the question doesn't have raises.
  - Tests: a round trip through `to_data` and `read`, with and without a limit, validated against the schema; the
    raise.
- [x] 2.2 `_ToolStepPlan` keeps `theatre_to` and gains `limits`, the step's two settings and the theatre's two, and
  `ToolContext` carries it (D4). `ask.start` resolves the limit and computes `until` from `now` and the machine's
  zone, which it already reads for every question's recommendation (#651).
  - Tests: "A limit recorded" (2d from 09:00 Sydney gives `2026-12-07T09:00:00+11:00`), the theatre's limit edited
    while a flow runs (config at the performance's start), and a question with no limit recording none.

## 3. Resume on a question, by its limit

- [x] 3.1 `flow_asking`'s `Resume` (D6):
  - refused before the deadline, or with no limit, naming the deadline when there is one, and refused with `--now`;
  - overdue with `recommendation`: troupe's answer, then the person's end;
  - overdue with `fail`: troupe's `question.timed-out` notice, then the failed end and the failed performance.

  Shared output and end helpers with `_answer`. The notice code and its fix go in the catalogue.
  Tests: decider-level tests of each branch at `until - 1s`, `until` and later, with the emits' lineage roles.
  After the review of #709 (owner, 2026-12-08): a recommendation that no longer fits after the deadline fails the
  step instead, and `Resume` asks for the zone only for that check. Tests: the stale date, one that still fits, and
  no zone asked for a fail or a refusal; in process, through resume.
- [x] 3.2 The aggregate's guard (D8): a `failed` end of an unanswered answer-paused run is allowed only after a
  `question.timed-out` notice, and `answer` after that notice is refused.
  - Tests: the pauses and questions out-of-sequence scenarios, "Failing a wait" and "Failing a question that timed
    out" included.
- [x] 3.3 `resume._record` and the rehearsal record with `{command, troupe}`, troupe's command carrying the reason
  (`gate.troupe_command` gains `reason`). `carry_on_paused` returns a failed resume without driving, and exits 1 (D7).
  - Tests, through the handler with the scripted runner:
    - "Taking the recommendation": the lineage of the answer is troupe with the reason, and the run's end is the
      person's;
    - "The next step is told troupe answered";
    - "Failing the step": writer's changes unsettled, exit 1, and `troupe accept` and `troupe discard` both still
      allowed after it;
    - the rehearsal of each.
- [x] 3.4 Late answers: `troupe answer` after the deadline and before resume is recorded as the person's. After
  troupe answered, it's refused `performance.not-asking`. After it timed out and failed, it's refused too.
  - Tests: both questions scenarios, and the failed case.

## 4. Showing the limit

- [x] 4.1 Client protocol: `OpenQuestion` gains `until`, `onTimeout` and `overdue`, present exactly with a limit,
  with `overdue` computed with the status request's clock. Update the status-result schema (D9).
  - Tests: client-protocol's "Status's open question carries its limit" scenarios, validated against the schema.
- [x] 4.2 The CLI's status line suffix, `troupe question`'s time-limit line, and logs naming troupe's answer and the
  notice (D9).
  - Tests: each questions scenario in "Troupe question shows the limit", "Status shows an open question's limit" and
    "Logs show a question that timed out", rendered at fixed clocks.
- [x] 4.3 End to end through the CLI with the scripted runner: a flow `writer, ask (timeout 1h, onTimeout
  recommendation), reviewer`. Status before and after the deadline, resume refused before, then
  resume after, so reviewer runs and is told troupe answered. The same flow with `fail` exits 1, and the failed
  performance is listed.
  - The CLI reads the machine's clock and has no seam for a fixed one. So "before" uses `1h`, and "after" uses a
    one-second limit, waited out by polling status until it says overdue (bounded at 60s). The fixed-clock checks of
    the same scenarios run in process (`test_flows_question_timeouts.py`).
  - This test found that resume printed no `question.timed-out` notice before "the notice above says why", and that
    a failing rehearsal said "nothing more runs". Both are fixed (design D7).
  - Verify: the test passes on all three OSes in CI.

## 5. Docs, and closing out

- [x] 5.1 `docs/the-company/escalation.md`, `docs/stagecraft/build-a-flow.md` and `docs/the-company/flows.md`: a
  question's time limit, its layers, `never`, the built-in `fail`, what resume does, and that a late answer wins.
  - Verify: the docs check passes.
- [x] 5.2 Regenerate the CLI reference (`resume`, `question`, `status`) and the config schema reference. `resume`'s help
  now names a question's limit. The config reference lists the theatre's `questions` as one object, so it gains no
  lines; build-a-flow documents the settings.
  - Verify: the generated-reference check passes.
- [x] 5.3 Each breaking commit carries a `BREAKING CHANGE:` footer naming what readers must accept: the recorded
  question's `limit`, the ask step's settings, the theatre's settings, status's question limit, and an answer pause's
  failed end.
  - Verify: `git log origin/main..HEAD` shows a footer on each breaking commit.
- [x] 5.4 Run `uv run scripts/check.py` with the full-check slot, and fix anything it finds.

## Workflow follow-up

- No spec is added or removed and no Purpose changes, so `oob/troupe-spec-purposes.json` needs no infrastructure pull
  request.
- Archive on the branch before merging. After the merge, comment on #652 with the PR and the archived change, and
  check #654 and #657 still read correctly.
