# Design: pause-and-resume

## Context

See proposal.md for why. Today every step of a flow is an actor's run (`core/runs/plan.py` plans `_StepPlan`s of
`_What`, an actor as config defines it), and `perform`'s driver (`core/runs/perform.py`, `_drive`) runs them until a
gate waits, a step stops or the last gate lands. A gate is the only pause: the step's run ends, a `Run.CueRaised` is
recorded, `perform` exits 4, and `troupe approve` carries the flow on (`core/runs/carry_on.py`). Every command on a
flow is decided by the flow decider (`core/runs/flow.py`: `fold` gives a `FlowState` with a `Phase`, `decide` a
command, and `decide_step_end` / `decide_advance` the engine's own moves), and the run aggregate
(`core/runs/aggregate.py`) is the last guard. #646 put the typed values in the SDK (`troupe_plugin_sdk.values`).

## Goals / Non-Goals

**Goals:**

- One contract for tools that `wait-until`, `ask`, `wait-for` and plugin tools fill in later without changing it.
- A pause recorded as data a later waker (the house, #63) reads as it is: what it waits for, as an absolute instant.
- Resume decided in the flow decider beside approve, so its refusals and fixes come from the same table.

**Non-Goals:**

- Agents calling tools mid-step (#640 Q2): the runner contract doesn't change here.
- Abandoning a paused performance without resuming it (see Open Questions).
- Resuming outside the performance's home: it follows approve's rule (D9).

## Decisions

### D1. The contract is a schema; built-in tools are JSON declarations in core

`protocol/schemas/tool/declaration.schema.json` defines a declaration: `name` (the actor-name pattern),
`description`, `pauses` (boolean), and `inputs` and `outputs`, each a map from a field name to
`{description, required, value}`, where `value` is `value.schema.json#/$defs/declaration`. `required` is always
written (no default), so a declaration is read whole or refused.

The built-in `wait` is `packages/troupe/src/troupe/core/tools/wait.json`, in exactly that shape, read by a small
registry (`core/tools/__init__.py`) and checked against the schema by a test. A plugin will publish the same JSON
beside its schemas.

- *Alternative:* publish the built-in declarations under `protocol/schemas/`. Rejected: everything there is a JSON
  Schema found by `$id`, and a declaration is data, not a schema. The schema is the published contract; the reference
  docs show `wait`'s declaration.
- *Alternative:* declare tools in Python. Rejected: the issue asks for the shape a plugin will use.

### D2. Four names, one available

The registry holds `NAMES = ("wait", "wait-until", "ask", "wait-for")` and the declarations it has (`wait`). An
unknown name is `"no tool named run; tools are wait, wait-until, ask, wait-for"`; a known one without a declaration is
`"ask isn't available yet: this troupe has wait"`. When `wait-until` lands, it adds its JSON file and nothing else.

### D3. A flow step is `{actor, direction?, approvers?}` or `{tool, with?}`

`config/flow.schema.json`'s step becomes a `oneOf` of two closed shapes. `with` is a map from input name to the value
as written: a string, or a JSON number (a duration is always a string, but `ask`'s numbers won't be). Config's
`flow_problems` checks a step's shape first, in code, so "names exactly one of actor or tool" and "a tool step reaches
no gate" read as rules rather than as a schema's `oneOf` failure, then validates against the schema, then:

- actor steps as today;
- tool steps: the name (D2), then each `with` field against the declaration: unknown fields, missing required ones,
  and `values.parse(declaration, given, field="with.<name>", recording=...)` for each value. A `values.Refused`
  becomes a config problem naming the step, the field, the value and the SDK's `valid`. The recording is now in the
  machine's zone; a duration doesn't depend on it, and `wait-until` will use it.
- a tool step after the flow's last actor step is refused (D5).

The check runs in `flow_problems`, which config set, config's merge and the sweep all use, so "when the flow is set
or swept" holds without a second path.

### D4. A tool's run is a `Run` whose start names a tool

The `Run` aggregate's start takes either an actor (as today) or `tool: {name, inputs}`, where `inputs` maps each
input to its typed value (`to_data()`). For a tool, `actor`, `runner_requested`, `stage`, `effect_check`, `direction`,
`workspace` and `on_context_full` are absent (the parameters default to `None`, and omit-nulls leaves them out).
`events/run-started.schema.json` becomes a `oneOf` of the actor form and the tool form.

- *Alternative:* a separate aggregate for tool runs. Rejected: Q3 says a tool step is a run, `Run.Started` to
  `Run.Ended`, and status, logs, lineage and the flow decider already handle runs; a second stream type would need all
  of them twice.

`RunView.changes()` is `None` for a tool's run, as for a run in the theatre, so the gate code never sees it.
`RunView.summary()` gives the tool form (D10).

### D5. A tool step reaches no gate, and the flow's work lands at its last actor step

A tool step's end is decided by `decide_step_end` with no approvers and no changes, so it records its end alone (and
the performance's end, if it was the last step). `decide_advance` treats "no changes" from a tool step as going on.

The last gate lands the performance's work on the last step's run (`Run.ChangesAccepted`). A tool's run has no
changes to accept, so a flow that has an actor step must end with one; a trailing tool step is refused when the flow
is set. A flow of tool steps alone has no work, no gate, and ends `completed`.

- *Alternative:* land at the last actor step and run trailing tools afterwards. Rejected: the person's files would
  change before the flow ended, and a later `ask` after landing could no longer stop it.
- *Alternative:* let the last actor step go on and land after the trailing tools. Rejected: the person approving the
  last actor step would be letting work go on, not keeping it, and troupe would then keep it without them.

### D6. Pausing is `Run.Paused`; resuming is `Run.Resumed`; then `Run.Ended` with the output

- `Run.Paused {cue}`, lineage `troupe`, where `cue` is `{kind: "time", until: <datetime, typed value>}`, the instant
  the run started plus `for`, with the recording machine's offset (`values.Recording`). Later cue kinds (an answer, an
  outside event) add branches to `cue`.
- `Run.Resumed {early}`, lineage the person who resumed (via cli), with `--reason` in the lineage as approve's reason
  is.
- `Run.Ended {outcome: {outcome}, output}` for a tool: `output` maps each declared output to its typed value.
  `events/run-ended.schema.json` becomes a `oneOf` of the runner's end and the tool's end.

The aggregate allows one pause, after the start and before the end; a resume only after a pause; and refuses a tool's
end while paused. The tool run's end is recorded in the resume's batch, so a resumed run is never left resumed with
no end.

- *Alternative:* end the tool run at the pause, and record the resume on the performance. Rejected: Q2's mid-step
  pause carries on the *same run*, and the house will wake a run from its open pause; keeping the run open is the shape
  both need.

### D7. Running a tool step

`perform`'s driver runs a tool step with `_run_tool_step`, beside `_run_step`: mint the run id, take its lease, record
its start (with the performance's start when it's step 1), send `Started` with the tool, then call the tool's
implementation (`core/tools/wait.py`): given its inputs and a `Recording`, it returns either an output (due at once) or
a cue. For a cue, `Run.Paused` is recorded and the driver stops; otherwise `Run.Ended` is recorded and the flow goes
on. The lease is released when the step returns, so a paused run's state comes from its open pause, not its lease.

### D8. The flow decider: phase `paused` and the command `Resume`

`fold` gives phase `paused` when the latest run has an open pause and no end. `_holding` walks past a paused run (it
holds no work), so `diff <performance>` shows the work so far. `decide` gains `Resume(ref, now, at)`:

- `paused`, due (or `now`): `Allowed` emitting `Run.Resumed` and the tool's `Run.Ended` (its output: `for`, `due`,
  `resumed`, `early`), then `Continue("carry-on")`;
- `paused`, not due and not `now`: `performance.not-due`, naming the instant and `--now`;
- any other phase: `performance.not-paused`, whose fix comes from the same helpers the other refusals use (approve or
  reject at a gate, accept or discard once stopped, follow it while it runs).

While `paused`, approve and reject are refused with `gate.no-cue`, and accept and discard with
`performance.waiting`, each fix naming `troupe resume <performance>`. The clock comes in as data (`at`), so `decide`
stays pure.

### D9. Resume reuses approve's carry-on

`core/runs/resume.py`: resolve the ref, read the state, run the home and driven checks (`checks_for(ref, "resume")`, as
approve), decide, then, holding `claim_performance`, decide again, record the resume batch and drive the remaining
steps with `_drive`, with config at the performance's start (`config_at`). `--rehearse` decides (the due time
included) and shows the remaining steps' rehearsal. A Ctrl-C before the batch is recorded records nothing. This is
`carry_on._carry_on` with the approval swapped for the resume; the shared part is factored out rather than copied.

`--now` needs `--reason` (a usage error otherwise): cutting a wait short is a decision, like approve and reject, and
its reason is recorded. Without `--now`, `--reason` is optional and recorded when given.

### D10. Protocol shapes

- `client/run.schema.json`: the summary's state gains `waiting`; `actor` or `tool` (`{name, inputs}`), with
  `runner`, `stage`, `effectCheck` and `workspace` required only with `actor`; `pause` (`cue`, `pausedAt`, and
  `resumed: {by, at, early, reason?}`); `output` for an ended tool run.
- `client/status-result.schema.json`: a performance in state `waiting` on a pause carries
  `cue: {step, tool, kind, until}`; a gate's waiting performance carries none.
- `client/perform-update.schema.json`: `Started` names `actor` or `tool`; a new update `Paused {runId, step, steps,
  tool, cue}` so the CLI can print the waiting line.
- Rehearsal: a tool step rehearses as `{tool, inputs}` in the flow's `steps`; the flow's top level is its first step's
  rehearsal, of either kind.
- `client/resume-request.schema.json` (`run`, `now`, `reason`, `rehearse`) and `resume-result.schema.json` (`run`,
  `rehearsed`, `carriedOn`).
- Error codes: `performance.not-due`, `performance.not-paused`, `performance.waiting`; config problems reuse
  `config.invalid`'s path.

### D11. CLI

`troupe resume <ref> [--now --reason TEXT] [--rehearse]`, printing and exiting as perform (`ExitCode.WAITING` when the
performance waits, at a gate or a pause). Times are shown in the reader's zone: `14:32` when it's today there, else
`2026-12-06 09:00`. Status's performance line shows `step 2/3 wait: waiting until 14:32` or `due since 14:32`; a tool
run's line shows the tool where an actor run shows its actor. Logs render a tool run's pause and resume after its
start, as they render a gate after a run's events.

### D12. A tool step's brief and history

`briefs.Earlier` gains a tool form (the tool, its inputs and output). The brief reads, for example, `Previous step
(2): wait for 10m: due 2026-12-05T14:32:00+11:00, carried on 2026-12-05T14:35:10+11:00.` with `, cut short by <who>:
<reason>` when early. History is `.troupe/performance/2-wait/` with `brief.md`, `output.json` (the recorded output)
and `log.md`.

## Risks / Trade-offs

- [Run summaries and status rendering assume every run has an actor and a workspace] → the summary's tool form is
  closed by the schema (`oneOf`), and the CLI's run rendering is driven from one helper that names a run by its actor
  or tool; tests render a status that holds both.
- [A paused run with no lease reads as `interrupted` to code that reads leases] → the run state is derived from the
  open pause first (`run_state`), and `Local.run_states` uses that, so the decider and status agree.
- [Clock reads in tests] → the clock reaches the decider and the tool as data; tests pass a fixed `Recording`, and the
  CLI tests set the clock through an environment hook the test harness already uses for time (or patch at the seam).
- [Breaking protocol change] → it's pre-1.0, `feat!`; old records still read, since no existing field changes
  meaning.

## Migration Plan

None: pre-1.0, nothing recorded changes meaning, and a flow file without tool steps validates as before.

## Open Questions

- Abandoning a paused performance without resuming it (discard while paused) is refused for now, with a fix naming
  resume. Whether discard should end a paused performance directly is raised with the owner; either answer adds a row
  to the decider without changing anything else here.
