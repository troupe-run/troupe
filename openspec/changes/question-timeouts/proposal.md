# Proposal: question-timeouts: take the recommendation, or fail, when nobody answers in time

Issue: troupe-run/troupe#652, slice 7 of 0.6.0 ("Cues", under #126). It builds on #651's questions (`questions`,
archived as `2026-12-07-questions`). The rules were decided by the owner on
[#126 Q9](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432084497) (2026-12-05), and refined through
the orchestrator on 2026-12-07:
[where the settings live](https://github.com/troupe-run/troupe/issues/652#issuecomment-7482626577) and
[how the layers combine](https://github.com/troupe-run/troupe/issues/652#issuecomment-7482648450).

## Why

A question waits forever. That's the right default, but an unattended flow needs a way to carry on, or to stop
cleanly, when nobody answers in time. Config, never the asking agent, has to be able to set that limit, so an agent
can't give itself an answer. `wait-for` (#657) reuses the same settings for an event that never comes.

## What Changes

- **A question can have a time limit, set only in config.** By default a question still waits forever.
  - A flow's `ask` step can set `timeout` (a duration in the value types' form, such as `2d`, or `never`) and
    `onTimeout` (`recommendation` or `fail`). These sit beside `tool:`, not inside `with`, because `with` is the
    question as an agent's call would give it.
  - The theatre can set both as `theatre.questions.timeout` (a duration) and `theatre.questions.onTimeout`.
  - Each setting resolves on its own: step > theatre > built-in. The built-in `timeout` is no limit, and the
    built-in `onTimeout` is `fail`. A step's `timeout: never` wins over the theatre's limit.
  - The actor layer arrives with an agent asking mid-step (#654), as it does for `to`.
- **Refused when set:** an `ask` step whose resolved limit would take a recommendation it doesn't have. This is
  checked both ways: setting the flow, and setting the theatre's `questions.timeout` or `questions.onTimeout`.
  The refusal names the step and the settings that made the limit.
- **Recorded when asked:** the recorded question holds its limit:
  - the timeout;
  - the deadline, as an absolute instant (when it was asked plus the timeout);
  - what happens then;
  - where each setting came from.

  Config edited later doesn't change a question that's already waiting.
- **`troupe resume` on a question:**
  - **With no limit, or before the deadline,** it's still refused with `performance.asking`. The refusal names the
    deadline when there is one, and `troupe question` and `troupe answer`. `--now` doesn't cut a question short.
  - **After the deadline, with `recommendation`,** troupe records the recommendation as the answer.
    - Its lineage names troupe (`system`) with the reason, such as "no answer by 2026-12-07 09:00+11:00; took the
      recommendation". It's marked as the recommendation.
    - The person resuming is named on the run's end.
    - The performance carries on as an answer would, and the next step is told troupe answered.
  - **After the deadline, with `fail`,** troupe records a notice (`question.timed-out`) naming the deadline, then
    the ask run ends `failed` and the performance ends `failed`. The work before it waits for `troupe accept` or
    `troupe discard`, as after any failed step. Resume exits 1.
- **A late answer wins:** `troupe answer` still works after the deadline, until someone resumes.
- **Showing it:**
  - `troupe question` shows the deadline and what happens after it, and its `--json` carries the recorded limit.
  - `troupe status` marks a question with a limit: `(until 09:00, then fails)` before the deadline, and
    `(overdue since 09:00: resume takes the recommendation)` after it. Its JSON carries the deadline, `onTimeout`
    and whether it's overdue.
  - `troupe logs` shows troupe's answer or the timed-out notice.
- **BREAKING** (protocol, under the pre-1.0 rule in `contributing/releasing.md`):
  - `question.schema.json`'s recorded form gains `limit`;
  - the flow file's `ask` step gains `timeout` and `onTimeout`;
  - `config/theatre.schema.json` gains `questions.timeout` and `questions.onTimeout`;
  - status's open question gains its deadline;
  - a run paused on an answer can now end `failed` with no answer;
  - new codes: notice `question.timed-out`, and config's refusal of a recommendation that isn't there.
- **Docs:** the CLI reference (`resume`, `question`, `status`) and the config schema reference. Also
  `docs/the-company/escalation.md` and build-a-flow, on a question's time limit.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `questions`:
  - a question's time limit: its settings, its layers and its record;
  - the refusal when the resolved limit takes a recommendation that isn't there;
  - resume before and after the deadline;
  - the late answer;
  - status, `troupe question` and logs for a question with a limit.
- `pauses`: a run paused on an answer may end `failed`, with no answer, once its question timed out; resume on a
  question is decided by its limit.
- `config`: the theatre's settings gain `questions.timeout` and `questions.onTimeout`.
- `client-protocol`: status's open question carries its deadline, what happens then, and whether it's overdue.

## Impact

- `protocol/`:
  - `schemas/question.schema.json` (the recorded `limit`);
  - `config/flow.schema.json` (`askStep.timeout`, `askStep.onTimeout`);
  - `config/theatre.schema.json`;
  - `client/status-result` (an open question's limit);
  - error and notice codes.

  The protocol's next release is a minor bump.
- `packages/troupe`:
  - `core/questions`: a limit, resolved through the layers and recorded;
  - `core/config`: the flow and theatre checks, and the cross-check;
  - `core/runs/plan.py` and `tool_runs.py`: carrying the step's and the theatre's settings to `ask`;
  - `core/runs/flow_asking.py`: resume on a question, by its limit;
  - `core/runs/resume.py`: recording with troupe's lineage, and a resume that ends the performance failed;
  - the run aggregate's guard: a failed end with no answer;
  - status, `troupe question` and logs.
- `troupe-run/troupe#654` (mid-step ask) adds `actors.<name>.questions.timeout` and `onTimeout` (noted on the issue).
  `#657` (wait-for) reuses `timeout` and `onTimeout: fail`.
- Out of scope:
  - passing a question to the next role when it times out (#148);
  - anything waking a performance by itself at the deadline (the house, #63);
  - the actor layer (#654).
