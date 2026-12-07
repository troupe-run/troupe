# Design: question-timeouts

## Context

#651 (`questions`, archived `2026-12-07-questions`) built `ask` as a flow's tool step. Its run pauses on an `answer`
cue that holds the recorded question (`core/questions/record.py`). The flow decider's `asking` phase
(`core/runs/flow_asking.py`) refuses `troupe resume` with `performance.asking`. `troupe answer` records `Run.Answered`
and the ask run's end, then carries the performance on through `resume.carry_on_paused`. The theatre layer
(`theatre.questions.to`) is read from config as it was at the performance's start and given to the tool through
`ToolContext.theatre_to`, from `_ToolStepPlan.theatre_to`.

This change adds a time limit. The rules are the owner's: #126 Q9, and the two decisions on #652 of 2026-12-07
(settings beside `tool:`, spelled `onTimeout`, the actor layer left to #654, `--now` refused; and the built-in
`onTimeout` of `fail`, `timeout: never`, each setting resolved on its own, and the cross-check both ways).

## Goals / Non-Goals

**Goals:**
- Config sets a question's limit: on the step and the theatre, each setting through its own layers.
- The limit is recorded with the question when it's asked, so resume decides from the record alone.
- After the deadline, resume takes the recommendation as troupe, or fails the step. A late answer still wins.
- Status, `troupe question` and logs show the limit.

**Non-Goals:**
- The actor layer (#654), passing a question on when it times out (#148), anything waking a performance at the
  deadline (#63), and `wait-for`'s limit (#657, which reuses this change's settings and resolution).

## Decisions

### D1. The settings and their forms

- **Flow schema:** `askStep` gains `timeout` and `onTimeout`, beside `id` and `tool`. `with` stays the question
  schema's `asked` form, which is closed, so `with.timeout` is refused as a field the question doesn't take. The
  ask step's check adds a hint to that refusal: "a time limit is set on the step itself (timeout, onTimeout)".
- **Theatre schema:** `questions` gains `timeout` and `onTimeout`.
- **Forms:**
  - `timeout` is a string in the value types' duration form (`values.parse` of a `duration` declaration), so `90m`
    and `1h30m` mean the same.
  - It must be longer than zero. `0s` would make every question overdue as it's asked, which is a mistake rather
    than a setting.
  - On a step only, `never` means no limit, whatever the theatre says. At the theatre, `never` is refused: no
    limit is unsetting the setting, and allowing both would be two ways to say the same thing.
  - `onTimeout` is the enum `recommendation | fail`.
- **Checking:** the step's settings are checked beside the question in `core/config/tool_steps.py`, and the
  theatre's in `kind_checks.theatre_problems`, beside `questions.to`. Each refusal names the path and what's valid,
  and never repeats the value. The schema has `type: string` and the enum, and the duration's form is checked in
  code. That's the same split as `with.to`: the code's message names the form, rather than reading as a pattern
  failure.

### D2. One resolution, in `core/questions/limits.py`

A new module holds the layers. Config's check, the ask tool and status all use it.

```python
OnTimeout = Literal["recommendation", "fail"]
Source = Literal["step", "theatre", "default"]

@dataclass(frozen=True)
class Settings:          # what the layers resolve to; no clock
    timeout: int         # seconds
    timeout_source: Literal["step", "theatre"]
    on_timeout: OnTimeout
    on_timeout_source: Source

def resolve(step_timeout, step_on_timeout, theatre_timeout, theatre_on_timeout) -> Settings | None
```

- `timeout`: the step's (`never` gives None), else the theatre's, else None (no limit).
- `onTimeout`: the step's, else the theatre's, else `fail` (`default`).

A question with no limit records no `limit`. Its `onTimeout` is irrelevant and isn't recorded.

`Limit` is `Settings` plus `until`, the deadline as an aware instant (when it was asked plus `timeout`), with the
asking machine's offset as a time cue's `until` has it. The deadline uses the asking machine's zone, which `ask` already
asks for on every question to read its recommendation (#651), so a limit adds no new ask for it.

### D3. The cross-check: a limit that takes a recommendation needs one

`flow_problems` is given the theatre's settings, read from the same config being checked, and calls
`limits.resolve` for each `ask` step. With a limit, `onTimeout: recommendation` and no `with.recommendation`, it adds
a `Problem` on the step:
- The message names the flow, the step and which settings made the limit, with their paths: for example, "step 2's
  timeout (1h, from theatre.questions.timeout) takes the recommendation (from the step's onTimeout), but the
  question has none".
- `related` names whichever theatre paths took part (`theatre.questions.timeout` and/or `onTimeout`). That way, a
  merge where one side changed the flow and the other changed the theatre is a conflict, as a flow naming an actor
  is.

Config checks the whole config on every set, unset, merge and sweep (`kinds.problems`). So setting the theatre's
`onTimeout` under a flow that breaks the rule is refused by the same problem, and so is setting the flow. A test
covers each direction and the merge.

### D4. Getting the settings to `ask`

`_ToolStepPlan` keeps `theatre_to` and gains `limits`, a `Layers` record: the step's own `timeout` and `onTimeout`,
and the theatre's `questions.timeout` and `questions.onTimeout`, read from config at the performance's start.
`ToolContext` carries `limits` beside `theatre_to`. Keeping `to` where it was leaves #651's role resolution
untouched, and `wait-for` (#657) can read the step's settings from `limits` later.

`ask.start` resolves the limit (D2). If there is one, it computes `until` from `context.now` and the machine's
zone. `record.asked` takes the limit and records it.

### D5. The recorded question's `limit`

`question.schema.json`'s `recorded` gains an optional `limit` (pre-1.0: present exactly when the question has a
limit):

```json
"limit": {
  "timeout": 172800,                       // seconds, as a duration value stores it
  "timeoutSource": "step",                  // step | theatre
  "until": "2026-12-07T09:00:00+11:00",     // the deadline
  "onTimeout": "fail",                      // recommendation | fail
  "onTimeoutSource": "default"              // step | theatre | default
}
```

It's closed and required whole. `record.Question` gains `limit: Limit | None`, and `record.read` reads it.
`record.asked` refuses to record a limit that takes a recommendation the question doesn't have. Config already
refuses that (D3), so reaching it is a bug. It raises, rather than recording a question resume can't act on.

### D6. Resume on a question, in `flow_asking`

`Resume(_, at, now, recording)` on an asking performance:

1. **No limit, or `at` before `until`:** refused with `performance.asking`. With a limit, the problem says it
   "waits for an answer until <until>". The fix names `troupe question` and `troupe answer`. `--now` changes
   nothing: the refusal's problem adds "a question isn't cut short with --now". Details gain `until` when there's a
   limit.
2. **Overdue, `recommendation`:**
   - `Emit(run, "answer", {answer: <recommendation>, role, recommended: True}, lineage="troupe")`;
   - then `end_tool` succeeded with the output that `_answer` builds, where `by` is troupe's actor
     (`system:core@<host>`) and `reason` is `no answer by <until>; took the recommendation`;
   - then `ends_with(state, asked)`, and `Continue("carry-on")`.

   `ends_with` and the output are factored so `_answer` and this share them.

   First, the recommendation is checked against the answer type with `values.check`, as `troupe answer
   --recommended` does, with the resuming machine's clock and zone. One that no longer fits, such as a date a
   `today` bound has passed since it was asked, isn't taken: the step fails as in 3, the notice saying the
   recommendation no longer fits (owner, 2026-12-08, on
   [#709](https://github.com/troupe-run/troupe/pull/709#discussion_r4827393320); options were fail, refuse and leave
   it open, or record it anyway). `Resume` carries `recording`, a callable the handler builds as `answer` builds its
   recording, called only for this check, so a resume that doesn't take a recommendation (a wait's included) never
   asks for the zone, and can't be refused `environment.zone-unknown`.
3. **Overdue, `fail`:**
   - `Emit(run, "notice", question.timed-out, lineage="troupe")`;
   - `Emit(run, "end_tool", {outcome: failed}, output=None)`;
   - `Emit(performance, "end", {outcome: "failed"})`.

   There's no `then`, and the result carries `failed: True`.

`<until>` in the reason and notice is written as the recorded instant with its offset, `2026-12-07 09:00+11:00`.
It's a record, so it doesn't change with the reader's zone. The CLI shows times in the reader's zone (D9).

The decider stays pure: `at` is the resume's instant, as for a wait. The notice's code `question.timed-out` joins the
notice catalogue. Its fix names `troupe accept <performance>` and `troupe discard <performance>`, for the work so far,
as after any failed step.

**Why `end_tool` is the person's and the answer is troupe's:** the answer is troupe acting by itself, under config
the theatre set, and its lineage must say so, with the reason. The resume is a person's act, so the run's end and the
performance's end carry their lineage, and their `--reason` when they gave one. A question's pause never records a
`Run.Resumed` (pauses spec), so the run's end is where the person shows. Lineage roles per emit already exist
(`Emit.lineage`, used by gates).

### D7. Recording with two lineages, and a resume that fails

`resume._record` passes `{"command": person, "troupe": gate.troupe_command(store, person)}` to `checked_record`,
with troupe's command given the reason. `troupe_command` gains a `reason` parameter, keeping its default of None for
gates. The rehearsal's `recordable` gets the same map.

`carry_on_paused` reads the decision's result:
- If it has `failed`, nothing is driven after recording. The result is the failed ask run's summary and the
  performance's, so the CLI prints the notice and the failure and exits 1, as `perform` does after a failed step.
- Both send the `question.timed-out` notice as an update when it's decided, as a tool's failure notice is sent, so
  the CLI prints it before the failure line that points to it. The notice is worded in the present tense ("fails the
  step, and the performance with it"), so it reads right in a rehearsal too.
- A rehearsal of it says the step would fail (the notice, unrecorded) and records nothing. The CLI tells a failing
  rehearsal from a last step's by that notice, and prints `resuming run <id> would fail its step and its
  performance; the notice above says why.`

The work so far stays unsettled. Like `tool_failed.record_failed`, nothing lands, and work approved to be kept at the
end stays approved but unlanded, for accept or discard. That's the existing failed-step behaviour, so no new rule is
needed.

### D8. The aggregate's guard

`Run.end_tool` allows a `failed` end, with no output, of a run paused on an answer cue that wasn't answered, only
after a `question.timed-out` notice recorded after its pause. `Run.notice` sets `self.timed_out` when it records that
code while `waiting_for == "answer"`. Any other failed end of a paused run stays out of sequence, a wait's included.
`answer` after `timed_out` is refused, so a question can't both time out and be answered.

### D9. Showing the limit

- **Status:** `OpenQuestion` gains optional `until`, `onTimeout` and `overdue`, all present exactly when there's a
  limit. `overdue` is worked out with the status request's clock. The status-result schema gains them.
  - `cli/render.py`'s question line appends `(until <when>, then takes the recommendation|fails the step)` or
    `(overdue since <when>: resume takes the recommendation|fails the step)`.
  - `<when>` uses `when_text`, as a wait's `due since` does.
- **`troupe question`:** after the "Asked by" line, `Time limit: <timeout>, until <when>; then resume <action>`, or
  `Overdue since <when>: resume <action>`. `--json` already carries the recorded question, `limit` included.
- **Logs:** the answer line already shows who answered and the reason, from lineage. It names troupe when troupe
  answered. The notice line shows `question.timed-out`, as notices already show. A test covers each.

### D10. Docs

- `docs/prompt-book/cli.md`: `resume` (questions with a limit), `question`, `status`.
- The config schema reference, generated from the schemas' descriptions, so writing the descriptions is the work.
- `docs/the-company/escalation.md` and build-a-flow: a short section on time limits, with an example step.

## Risks / Trade-offs

- [A theatre-wide `onTimeout: recommendation` refuses every flow whose ask lacks a recommendation, once a limit
  applies] → That's the owner's rule (refused both ways). The refusal names the theatre setting, and the step can
  write `timeout: never` or `onTimeout: fail`.
- [Resume, not the deadline, triggers the action, so a late answer can still win long after] → That's the owner's
  rule until the house (#63). Status shows "overdue", so it's visible.
- [Troupe's reason is written in the asking machine's offset, not the reader's] → It's a record, kept stable on
  purpose. The CLI shows the deadline in the reader's zone everywhere else.
- [A `failed` end on an answer pause loosens the aggregate's guard] → Only after the `question.timed-out` notice
  (D8), and a test covers each order it still refuses.

## Migration Plan

None. Pre-1.0, a question without `limit` reads as having none, which is exactly what #651 recorded. No recorded
event changes meaning.

## Open Questions

None. The owner settled the four scoping points on 2026-12-07 (#652).
