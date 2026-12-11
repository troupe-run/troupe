# Design: wait-for

## Context

See proposal.md for why. On main:

- **Tools** (#647, #648, #651): a declaration per tool in `core/tools/<name>.json`; `tools.available()` is the tools
  with a file, so `wait-for` is refused as "not available yet" by its absence. `running.start(name, inputs, context)`
  is synchronous and pure but for `context` (the clock, the machine's zone, the theatre's `questions.to`, the
  limits); it gives `Done`, `Pause(cue)` or `Failed(notice)`. `running.resume` gives the output of a time cue.
- **Cues** (`core/tools/cues.py`): `TimeCue` (due at an instant) and `AnswerCue` (a question). The aggregate's
  `pause()` sets `waiting_for` to the cue's kind; `resume()` requires `time`, `answer()` requires `answer`.
- **The paused phase** (`flow_paused._resume`) is a pure decider: `Resume(ref, at, now, recording, changes)`
  carries everything it needs from outside (the clock, a lazy recording, the changes captured before deciding).
  A tool's run gets `Run.Resumed` and `end_tool`, then `Continue("carry-on")`; an actor's run gets `Run.Resumed`
  and `Continue("re-enter", {run, output})`.
- **Mid-step** (#653, #654, #655): a runner pauses only on a call the SDK has checked; `parts.mid_step_pause` runs
  `running.start` on the call's inputs; an already-due cue is recorded as a pause by the agent and a resume by troupe,
  and the next part starts with `CallResult(content, is_error=False)`. `is_error` exists in the contract for "the
  cues to come". `Failed` ends the agent's run with a notice (mid-step-ask D5).
- **Limits** (#652, #654): `core/questions/limits.py` resolves `timeout` and `onTimeout` through step, actor,
  theatre and default (`fail`), and the cue records the resolved limit with its deadline. Past the deadline,
  `onTimeout: fail` records the notice `question.timed-out`, a failed end and the performance's failed end.
- **Sources** (#656): `core.sources.resolve`, `credential` and `default_remote`, and `sources.host.check(...)`,
  async, which starts the source, sends one `source/check` and returns `CheckResult` (`reached` with an event, or
  `not-yet`, each with the resolved subject and the state) or raises `TroupeError` (`source.refused` carrying the
  source's error code, `source.timeout`, `source.unavailable` inside `refused`, …). Nothing calls it in a
  performance, and it records nothing.
- **System actors**: `gates.troupe_actor()` is `System(id="core@<host>")`; `gate.troupe_command` makes troupe's
  own command inside a person's (same change id and performance).
- **References** (#649): a tool step's `with` value may be `{step, output}`; it's checked for type fit at set and
  resolved when the step starts. An actor declares typed outputs (writer's `pr: number`).

## Goals / Non-Goals

**Goals:**

- `wait-for` as #641 Q11 part 1 decided, every rule held by a test that can fail, with a fake source in tests:
  nothing calls GitHub.
- One place that checks a source for a performance, used by a tool step's start, a mid-step call, and resume; the
  decider stays pure.
- The record says what troupe saw, when, and through which source, by a `system` actor, so status and logs never
  need the source.

**Non-Goals:**

- Polling, waking or webhooks (#63); triggers, CI checks, new issues (a follow-up Feature).
- A step layer for the source's endpoint or credential (signal-sources D7 left room for it; no rule needs it yet).
- Rehearsing a perform calling the source: a rehearsal shows the step's inputs, as it does for every tool.

## What must stay the same

Each item is held by a test that passes on main before the change and on the branch after it (tasks 1.x), so a
regression shows as a failing test (learned--differential-test-rewrites).

1. **`wait`, `wait-until` and `ask` steps**: their start, pause, resume, `--now`, answer, discard, status line, logs,
   brief and `output.json` are unchanged. Held by the existing tests, run unchanged, plus a recorded-event
   comparison: the events a flow `wait 0s → wait 10m (resumed --now) → wait-until → ask (answered)` records on
   main, with the clock pinned and ids, references and times normalised, are captured as a fixture on main and
   compared field by field, lineage included, on the branch.
2. **Mid-step `wait`, `wait-until` and `ask`**: run start's `pausing` JSON for each is byte-for-byte the same; a
   malformed call's error text is the same; an already-due mid-step wait records the same pause and troupe's resume,
   and the next part's `CallResult` is the same `{content, isError: false}`.
3. **Config refusals**: an unknown tool, a duplicate in `tools`, a malformed `with` for the three tools, and the
   question settings refuse with the same problems, in the same order. `tool: wait-for` and `tools: [wait-for]`
   change from refused to accepted, deliberately; the listing of available tools in other refusals gains
   `wait-for` (four names), deliberately. An enumerated corpus of flows and actors over the three existing tools (each step variant and
   every pair, valid and each kind of malformation, with the theatre's question limits) compares the branch's
   problems with main's, captured as a fixture.
4. **The aggregate's existing orders**: every out-of-sequence refusal for time and answer cues still refuses (a
   resume of a question, an answer to a wait, ending a paused run, failing a wait). Held by the existing aggregate
   tests, unchanged.
5. **Status JSON and lines for a time cue and a question** are unchanged (`cue` keeps its fields; the new kind is an
   added branch of the schema's `oneOf`).
6. **The source contract and the GitHub source** (#656): no schema or message changes; `sources.host.check` keeps
   its signature. The source's conformance suite runs unchanged.
7. **A resume of a time cue never calls a source or asks for the session's source checker**, and a resume of a
   question never does either. Held by a test whose checker raises if called.

## Decisions

### D1. `wait-for.json`: the declaration

`wait-for` pauses. Inputs (each also its `midStep` input, with descriptions written for an agent):

- `source`: `{type: text}`, required. A choice needs at least two options and troupe knows one source, so the
  declaration can't list them. `wait_for.problems` (the hook `wait-until` uses for its zone rule) refuses a source
  troupe doesn't know (`interim.SOURCES`) at set, naming the sources it knows. Mid-step the runner can't tell, so
  core does: the check raises `source.unknown`, which is the subject class (D7), and the agent gets an error result.
- `pr`: `{type: number, precision: 0, min: 1}`, a whole number from 1, required. A `{step, output}` reference fills
  it when the earlier output is a number (#649's fit rule).
- `transition`: `{type: choice, options: [opened, ready, blocked, merged, closed]}`, required.
- `repo`: `{type: text}`, optional. Its form is the source's to check (GitLab groups nest), so a bad one is the
  source's `subject-not-found` or `repo-unknown`.

Outputs, all from the observation: `pr` (number), `repo` (text, as the source resolved it), `transition` (choice),
`at` (datetime, always present: for `blocked`, when the source saw it blocked, D6), `by` (text, optional: absent
when the host names nobody), `reasons` (choice of `conflict`, `failing-check`, `missing-review`, several; present
only for `blocked`).

`timeout` and `onTimeout` are not inputs: they're step settings (D9), as for `ask`.

*Alternative:* `source` as a choice of the known sources, so the declaration says what it takes. Not possible
while troupe knows one source: a choice needs two options (`declarationChoiceFields`). When a second source lands,
this can become a choice; a set refusal names the sources either way.

### D2. Checking a source from a performance: a checker the session carries

`troupe.core.sources.observe` (new module) holds:

```python
@dataclass(frozen=True)
class Asked:                 # what wait-for asks, from its inputs and the cue
    source: str
    number: int
    transition: str
    repo: str | None         # None: the theatre's origin remote
    last: dict | None        # the state from the run's latest observation

type Checker = Callable[[Asked], Awaitable[Observation | CheckFailed]]
```

`Observation` is the source's answer as recorded data (outcome, subject with `repo`, state, event, the source's
name, `observedAt`). `CheckFailed` holds the `TroupeError` and its class: `subject` (the PR or repository isn't
there: `source.refused` with `source.subject-not-found` or `source.repo-unknown`, `source.no-remote`) or
`operational` (everything else: unavailable, timeout, credential, not installed, protocol violation, insecure
endpoint).

The default checker resolves the source from config at the performance's start and the session's env, finds its
credential, builds the subject (`repo`, or `remote` from `default_remote(vcs.remote_url)`), and calls
`sources.host.check`. `Session` gains `sources: Callable[[Session], Checker]` (default: that), as it carries `zone`,
so tests pin a fake source as they pin the clock. Tests use a `FakeSource` with a scripted pull request; one
integration test runs the real `troupe-source-github` against #656's GraphQL stand-in, with the endpoint and token
set by environment, to prove the wiring.

The checker is asked for only by a `wait-for` (must-stay 7).

*Alternative:* call `sources.host.check` from inside `running.start`. Rejected: `start` is synchronous and runs
inside the event loop, and the decider must stay pure; checking first and passing the result in keeps both.

### D3. Check first, then start or decide

`running` gains `observes(name) -> bool` (only `wait-for`) and an async `observe(name, inputs, cue, checker)` that
builds `Asked` and awaits the checker. Its result goes into `ToolContext.observed` for `start`, and into
`Resume.observed` for the decider. So:

- **A flow's step** (`tool_runs.run_tool_step`): resolve references, `observe`, then `start`.
- **Mid-step** (`parts.record_pause`): `observe` before `mid_step_pause`, with `asyncio.to_thread` not needed (the
  checker is async).
- **Resume** (`resume.py`): when the paused run's cue is an event cue, `observe` with the cue's subject and the
  run's latest state as `last`, before deciding, as the changes are captured before deciding (mid-step-ask D9).
  `--rehearse` observes too (a read) and records nothing.

`wait_for.start(inputs, context)`:

| Observed | Gives |
|---|---|
| `reached` | `Done(output)` |
| `not-yet` | `Pause(EventCue(...))` |
| `CheckFailed`, operational | `Pause(EventCue(...))`, and a notice `wait-for.not-checked` (D7) |
| `CheckFailed`, subject | `Failed(wait-for.no-such-pr)` (D7) |

### D4. `EventCue`, the new kind

`cues.EventCue(source, subject, transition, limit)`, recorded as
`{kind: "event", source: "github", subject: {kind: "pull-request", number: 12, repo?: "o/n"},
transition: "merged", limit?: {...}}`. The subject is the resolved one (`repo`) once a check has answered, else
as asked; with no `repo`, each check takes the theatre's origin remote again, so a remote's URL (which may carry
credentials) is never recorded. `limit` is a question's limit shape with `onTimeout` only `fail`. It's never due by time: only an observation ends it. `read_cue` reads it; `run-paused.schema.json`'s cue
gains it as a `oneOf` branch.

The aggregate: `pause()` sets `waiting_for = "event"`. A new `observe(observation)` records `Run.Observed` on a run
waiting for an event, any number of times, and on a run that hasn't paused yet (the check made as the step starts,
recorded before its pause or end, D5). `resume()` accepts `waiting_for == "event"` only after an observation whose
outcome is `reached` was recorded since the pause. `end_tool` failed after `wait-for.timed-out`, as for a question
(question-timeouts D8). Every other order is out of sequence.

### D5. `Run.Observed`: what's recorded, by whom (owner question 1: A, 2026-12-10)

`events/run-observed.schema.json`: `{source, subject: {kind, number, repo}, transition, outcome: "reached" |
"not-yet", state: <source state>, event?: <source event>}`, closed; `event` present exactly when `reached`. Its
lineage is a `system` actor `<source>@<host>` (`github@build-01`, the machine as in `core@build-01`; `gates`
gains `source_actor(name)`), via `cli`, inside the person's command (same change id and performance), as
`troupe_command` makes troupe's.

Every answer the source gives is recorded, by the source's command (a batch of its own, as its lineage's actor
differs from troupe's): at the step's start (before the pause, or before `end_tool` when already
reached), mid-step (before the agent's pause), and on each resume. A resume that finds `not-yet` records the
observation and is then refused (`performance.still-waiting`, exit 1). That's the one refusal that records
something, and the owner confirmed it on 2026-12-10 (#657 question 1, option A: record every check): without it,
status would show a stale check.
A failed check records no observation (there's nothing observed), only a notice at the step's start (D7); at resume
the refusal carries the error.

### D6. The output and the brief

`wait_for.output(observation)`: `pr`, `repo`, `transition`, `at`, `by`, `reasons` as typed values. `at` is the
event's `at` as the host reported it, in UTC (`2026-12-05T10:31:00Z`), so the record doesn't depend on the reading
machine's zone and no zone is asked for; for `blocked`, whose event has no `at`, it's the state's `observedAt`
(when troupe saw it blocked), and the brief says "seen blocked".

`ToolBrief.said` gains a `wait-for` branch (by the tool's name, from the output's keys alone):

- `PR #12 merged by ada at 10:31 UTC on 2026-12-05.`
- `PR #12 opened by ada at …`, `PR #12 marked ready by ada at …`, `PR #12 closed by ada at …`
- `PR #12 seen blocked at 10:42 UTC on 2026-12-05: conflict, failing-check.`
- with no `by`: `PR #12 merged at …`

So the issue's own words, "PR #12 merged by ada at 10:31", are in it. `output.json` is the output as recorded.

### D7. Errors: what fails, what waits, what an agent is told

- **Unknown source**: refused at set (D1, `wait_for.problems`). Mid-step, the runner pauses on the call (it checks
  against the declaration, where `source` is text), and troupe's check raises `source.unknown`, handled as the
  subject class below: the agent's call gets an error result naming the sources troupe knows. A recorded cue naming a
  source this troupe doesn't know (config of a newer troupe) makes resume refuse with `source.unknown`, and the
  performance still waits.
- **No such pull request** (`source.subject-not-found`), **a repository the source can't find**
  (`source.repo-unknown`) or **no `origin`** (`source.no-remote`), the subject class:
  - a flow's step, at its start: `Failed` with the notice `wait-for.no-such-pr`, naming the PR, the repository and
    the source's problem (never the credential); the step and the performance fail, as a failed ask does.
  - mid-step: the call's result is an **error** (`is_error: true`) with the same problem and fix as text; troupe
    records the agent's pause (its cue as asked) and troupe's resume at once, with the reason naming the error, and
    the next part starts. `MidStepPause` gains `error: str | None` beside `output`; `resumption` sends
    `CallResult(content=error, is_error=True)`.
  - at resume (a PR deleted while waiting): resume is refused with the source's error, and the performance waits;
    a person discards it if it'll never come.
- **Operational failures** (GitHub unreachable, the credential refused or invalid, the source not installed or
  timing out, a protocol violation):
  - at a flow step's start, or mid-step: the run pauses as for `not-yet`, with no observation, and the notice
    `wait-for.not-checked` (the error's problem and fix inside it), so `perform` prints why and exits 4; status says
    `not checked yet`. An agent isn't told: its run waits, as for `not-yet`. (Failing a long flow for a network blip
    would be worse than waiting for a resume.)
  - at resume: refused with the error itself (`source.*`), recording nothing; the performance waits.

### D8. Resume of an event cue: the paused phase

`Resume` gains `observed: Observation | CheckFailed | None`. Before deciding, `carry_on_paused` asks the source
once (`observing.observe_paused`) and records any answer as `Run.Observed` by the source's actor, so an observation
is kept whatever the decision (D5). `flow_paused._resume` on an event cue then decides from what was seen:

1. `--now` → refused, `performance.not-due`'s sibling `performance.cannot-cut-short`: "a wait-for carries on only
   when troupe sees PR #12 merge; resume checks it, so run troupe resume without --now". The source isn't asked.
2. `CheckFailed` → refused with that error, nothing recorded.
3. `reached` → emits `Run.Resumed {early: false}` (the person), and then as for any paused run: a tool's `end_tool`
   with the output and `Continue("carry-on")`, or an agent's `Continue("re-enter", {run, output})`.
4. `not-yet`, before the deadline (or no limit) → a plain `Refusal`, `performance.still-waiting`: "still waiting for
   PR #12 to merge (open, checked 10:42 UTC)". Nothing more is emitted: the observation was already recorded, so the
   exit code and message are a refusal's while the check is kept.
5. `not-yet`, at or past the deadline → `onTimeout` is always `fail` (D9): the notice `wait-for.timed-out` (troupe),
   then as a timed-out question: a tool's `end_tool` failed and the performance's end failed; an agent's run ended
   `failed` with its changes captured before deciding (mid-step-ask D9's path).

A transition seen at a resume after the deadline carries on (step 3 before 5): it happened, and the record says
when.

### D9. The time limit: settings and layers (owner question 2: A, 2026-12-10)

A wait-for step takes `timeout` and `onTimeout` beside `tool:`, in the forms #652 set (`timeout` a duration longer
than zero or `never`; `onTimeout: fail`). `onTimeout: recommendation` on a wait-for step is refused at set: "a
wait-for has no recommendation to take; onTimeout takes only fail". The limit is resolved when the step starts
(or the agent calls it), recorded in the cue as `limit` (the same shape as a question's), and its deadline is the
start plus `timeout`, written in the machine's offset only when the machine's zone is known, else in UTC (no zone is
required for a wait-for).

The layers, as the owner decided: a `waitFor: {timeout, onTimeout}` group on the theatre and on an actor, mirroring
`questions`, resolved setting by setting step → actor → theatre → none. A flow's wait-for step reads its step and
the theatre's `waitFor`; an agent's mid-step call reads its actor's `waitFor` and the theatre's (the plan's `Asking`
carries both as `waiting`, and the mid-step pause puts them in the tool's context in place of the question layers).
An actor's `timeout` may be `never`, as its `questions.timeout` may; the theatre's may not. `onTimeout` takes only
`fail` at every layer: the theatre's and an actor's `recommendation` is refused at set in the step's words ("it's
recommendation: a wait-for has no recommendation to take; onTimeout takes only fail"), once, before the schema's
check, whose enum would say less. `limits.resolve` is reused with these layers; only the group's name differs.

*Alternative:* reuse `questions.timeout`. Rejected (owner question 2): a theatre's question limit would also limit
PR waits, and its `onTimeout: recommendation` would have to be skipped for wait-for, a silent fall-through.

A question's settings never limit a wait-for. The schema gives a wait-for step its own branch (`waitForStep`,
`onTimeout` enum `fail`); `onTimeout: recommendation` is taken out before the schema's check and refused by the rule
above, so it's refused once, in those words. A layer that resolves to `recommendation` when the step starts is a
fault, as set has refused it.

### D10. Status, logs, perform's line and the CLI

- **Status** (`queries._open_state`): an event cue's summary is `{step, tool, kind: "event", source, subject,
  transition, last?: {status, observedAt}, limit?}`, `last` from the run's latest `Run.Observed`. The CLI renders
  `step 2/3 wait-for: waiting for PR #12 to merge (open, checked 10:42)`, `… (not checked yet)` when nothing has
  answered, and, with a limit, `, until <when>, then fails the step` or `overdue since <when>: resume fails the step
  unless it has happened`. Mid-step: `step 1/2 writer called wait-for: …`. Times use `when_text`, as a wait's do.
- **Transition phrases**: opened "to open", ready "to be ready for review", blocked "to be blocked", merged "to
  merge", closed "to close".
- **Perform's stderr** at the pause: `troupe: step 2/3 wait-for: waiting for PR #12 to merge (open, checked 10:42);
  troupe resume <short> checks it again`. Exit 4.
- **Logs**: a new entry kind `loggedObservation` (`run-observed`: `by`, `at`, `outcome`, `state`, `event`), in
  order among the run's events; a tool's run shows its observations from its summary, as its pause is shown.
  `troupe logs` renders `github@build-01 saw PR #12 open (10:42)` and `github@build-01 saw PR #12 merged by ada at
  10:31`.
- **Resume's refusal**: `performance.still-waiting` in `error/performance.schema.json`, details `{performance, run,
  pr, repo, transition, status, observedAt}`; its fix names `troupe status`, a later `troupe resume`, and `troupe
  discard`.

### D11. `tools: [wait-for]` and the Claude Code runner

`wait-for.json` has `midStep`, so `tools.mid_step()` includes it and `tools: [wait-for]` is accepted on an actor or a
step, refused with `actor.cannot-pause` on a runner that can't resume, as for the others. Its mid-step inputs are
typed fields only, so the SDK's existing check (and Claude Code's hook, #655) needs nothing new. The scripted
runner's `tool` step can call it and name `resumed` fields (and an `error` it expects), for the tests.

### D12. Docs

- `docs/stagecraft/build-a-flow.md`: "Wait for a pull request", with the issue's example (writer's `pr` output, the
  reference, `perform` exiting 4, `troupe resume`), the time limit, and what fails versus what waits.
- `docs/prompt-book/cli.md`: status's wait-for line, resume's refusal while waiting and `--now` refused.
- `docs/prompt-book/events.md`: `Run.Observed` (generated from its schema, plus the hand-written intro).
- `docs/prompt-book/glossary.md`: `system` now records what troupe observed ("github@<host> saw PR #12 merged");
  `wait-for`. `docs/the-company/lineage.md`'s "What comes next" bullet on observing becomes present tense.
- `docs/stagecraft/sources.md`: that `wait-for` is what calls a source.

## Risks / Trade-offs

- **[A refusal that records]** → only an observation, by the source's actor, and the owner confirmed it (question 1, 2026-12-10).
  The alternative leaves status stale, which the issue rules out.
- **[A source process per check]** → one check per start or resume, by a person's command (signal-sources' risk
  note). No loop.
- **[GitHub's clock and the machine's]** → `at` is the host's, `observedAt` the source's; the deadline is the
  machine's. The brief says UTC explicitly.
- **[A PR that's merged, waited on for `closed`]** → never reached (signal-sources D4); the time limit covers it, and
  without one a person discards it. build-a-flow says so.
- **[Tests that reach GitHub by accident]** → the default checker is replaced in every core test's session; a test
  fixture fails any test whose session would start the real GitHub source against `api.github.com`.

## Migration Plan

None. Pre-1.0; a new tool, a new cue kind and a new event, all additive. Flows and actors without `wait-for` behave as
before.

## Open Questions

None that can wait: questions 1 (D5) and 2 (D9) are with the owner, and the design changes where they say.
