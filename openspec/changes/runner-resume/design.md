# Design: runner-resume

## Context

See proposal.md for why. On main:

- **Tool steps pause and resume** (#647, #648, #651). A tool's run records `Run.Paused {cue}` and has no end. The flow
  decider's `paused` phase (`core/runs/flow_paused.py`) decides `Resume`, which emits `Run.Resumed` and the tool's
  `Run.Ended` (`end_tool`). `carry_on_paused` (`core/runs/resume.py`), shared with `troupe answer`, records that batch
  under the performance's claim and drives the remaining steps with perform's `_drive`, using config as it was at the
  performance's start (`config_at`).
- **The run aggregate refuses an actor's run pausing** (`aggregate.py` `pause()`: "a pause came for an actor's run,
  twice or late"). `end()` (the runner's end) doesn't look at `paused`. `report()` requires each run event's `seq` to
  follow the last.
- **The runner host** (`core/runners/host.py`) offers `transcript-kinds`, sends `run/start`, reads events until the
  `result`, then sends `shutdown`. Its watchdog measures `run_timeout` from the process's start. The transcript and
  standard error are artifacts written per process.
- **Before the runner starts, `_run_step` (perform.py) takes three things it uses after the runner ends**: the audit's
  starting state (`audit_for`: for a worktree, the git tree `worktree.own_baseline or worktree.baseline`; in the
  theatre, a snapshot taken in memory), the shared-state snapshot (`snapshot`: refs, config, hooks), and the
  `Worktree` object whose baselines `_changes` diffs against. **None of the trees is recorded.** `planned.record()`
  stores `path`, `base`, `dirty`, `prefix` and `builtOn`.
- **Runners hold their own conversations.** There's no shared loop in the SDK. Ollama keeps `_messages: list[bytes]`,
  OpenAI and Anthropic a local list in `Loop.run`, and mistral.rs `_messages` with `_counts`. Each also keeps indices
  for compaction. `Tools` (SDK `tools.py`) has a fixed table of seven file tools.
- **A runner's ability is static in `core/interim.py`'s `RUNNERS`** (command, package, runtime fit). Config and
  rehearsal read it without starting a runner.
- **Status's cue** (`queries._open_state`, `client/status-result.schema.json`) is `{step, tool, kind, until}` or the
  answer form, and the CLI renders `step k/n <tool>: …`.

## Goals / Non-Goals

**Goals:**

- One contract shape for mid-step pausing that `ask` (#654), `wait-for` (#657) and Claude Code's session (#655) fill
  in without changing it: a capability, a conversation file the runner owns, a `paused` result naming the call, and a
  `resume` field carrying the call's result.
- The paused run is the same run: one stream, numbering carried on, one end, one gate.
- Nothing about the pause depends on the process that recorded it. What the resumed process needs is recorded or
  stored, and resume refuses, rather than guesses, when something is gone.

**Non-Goals:**

- Resuming on another machine. The owner decided on 2026-12-07 that the conversation is an artifact and resume stays
  home-only. Moving a performance's home is #707.
- Mid-step `ask` and `wait-for`. Their declarations have no `midStep` yet, so listing them is refused.
- Claude Code (#655): its runner doesn't accept `resume`.

## Decisions

### D1. `resume` is a capability, and `interim.RUNNERS` says which runners have it

`initialize.schema.json`'s `capability` enum becomes `["transcript-kinds", "resume"]`, and troupe offers both. A
runner that accepts `resume` promises to pause on a pausing call and to carry on from its own conversation.

`interim.Runner` gains `resumes: bool` (default false): true for ollama, openai, anthropic, mistralrs and scripted.
Planning, which `perform` and `perform --rehearse` share, decides from it, since a rehearsal starts no runner. A test
holds each entry to the runner's real answer, as `RuntimeFit` is held. At run time the host still checks the
handshake. If a run offered
pausing tools gets an answer without `resume`, the run ends `could-not-start` with `runner.cannot-resume` and nothing
else is sent. On a resume, the run ends `failed` with the same code. Either way the table was wrong for this install,
and the error names the runner.

- *Alternative:* learn the capability only at the handshake. Rejected: #653 requires `perform --rehearse` to refuse
  the pairing, and rehearsal starts no runner.

### D2. The tool declaration gains `midStep`; `datetime` gains `offset: required`

`tool/declaration.schema.json` gains an optional `midStep: {inputs}`, in the shape of `inputs`. Its presence is what
"callable mid-step" means, so the rule lives with the tool, as #647 D1 wants. The schema allows it only with
`pauses: true`. The outputs are the same as the step's.

- `wait.json`: `midStep.inputs.for` is the same as `inputs.for`.
- `wait-until.json`: `midStep.inputs.until` is `{"type": "datetime", "offset": "required"}`, with no `zone`. That's
  #640 Q5 rule 5: the agent gives a full timestamp with an offset.
- `ask.json`: no `midStep` (#654 adds it).

`value.schema.json`'s `declarationDatetime` gains `offset: {const: "required"}`. In the SDK, `DateTime(offset=...)`
refuses a given datetime without an offset before reading a zone, with `_OFFSET_FIX` as the form. This is additive: no
existing declaration has it.

- *Alternative:* a hand-written JSON Schema pattern for the mid-step input. Rejected: the agent's error would be a
  schema mismatch rather than the SDK's named form. The SDK already parses with the declaration, so the agent's call
  and a flow step's `with` are checked by the same code.

### D3. The tools list is config: `tools` on an actor, and on a flow's actor step

`config/actor.schema.json` and `config/flow.schema.json`'s `actorStep` gain `tools: {type: array, items: tool name,
uniqueItems}`. `actor_problems` and the flow's step-shape check call one helper, `core/tools.mid_step_problems(names)`,
and give each rule it returns the path and a fix. It refuses an entry that isn't a tool's name, an unknown name, naming
the tools that can be listed, and a known one without `midStep` ("ask can't be called mid-step yet; wait, wait-until
can"). A duplicate is named once ("wait is listed twice"). A list is checked by the helper rather than the schema,
whose `uniqueItems` would only say that an item fails, so `tools` is left out of the schema's check when it's a list.
A tool step with `tools` is refused by the step-shape check ("a tool step takes no tools").

`_What` gains `tools: tuple[str, ...]`. In `plan_steps`, a step's own `tools` replaces the actor's when present
(#640 Q4's "on an actor, or on a flow's step"). `[]` on a step offers nothing, as the spec's scenario shows.

The runner check happens at planning, which `perform` and `--rehearse` share. If a step's `tools` is non-empty and
`interim.RUNNERS[runner].resumes` is false, the step is refused with `actor.cannot-pause` (D12), naming the actor,
the runner and the tools. Nothing is recorded. It's checked at perform,
not at config set: the issue scopes it to perform, and refusing it at set would block a theatre that lists `wait` on
a Claude Code actor ahead of #655.

### D4. The contract: `pausing`, the `paused` result and `resume`

`run-start.schema.json` gains two optional params:

- `pausing: {tools: [{name, description, inputs}], conversation: <absolute path>}`. `inputs` is `midStep.inputs` from
  the declaration, as a map of typed fields, `{description, required, value}` (a shaped field can't be given
  mid-step). `conversation` is a file in a directory troupe makes
  for the run (D7). It's outside the workspace and the scratch directory, so the SDK's tools can't reach it.
- `resume: {conversation: <absolute path>, call: {callId, tool}, result: {content, isError}, seq}`. `content` is the
  tool's output as compact JSON text (`running.output_data`). `isError` is false for a carried-on wait. It's in the
  contract for the cues to come: a question answered by `fail` on a timeout (#652) is an error.

`run-event.schema.json`'s `result` gains status `paused` and `pause: {callId, tool, input}`, where `input` is the
call's inputs by name, each as written (a string or a number), the same shape as a flow step's `with`: the runner
pauses only on a call it has checked, so a nested or other-typed value can't reach the host. The schema ties them
together: `pause` is required exactly with `paused`, and `reason` and `notRetried` are absent with it. A paused result keeps `message` (for example "paused on wait"),
`turns`, `durationMs`, `usage` and cost for its part of the run.

The host's checks (protocol violations, D6 of host-robustness):

- `paused` from a run that wasn't offered `pausing`, or naming a tool that isn't in it;
- a `pause.callId` with no earlier `tool_call` in this process, or one whose `tool_call` named another tool;
- a missing or empty conversation file once the process has ended.

On a resumed start, the host's `next_seq` starts at `resume.seq`. It requires `init` first, as for any start, and
accepts a `tool_result` for `resume.call.callId` as if its `tool_call` were in this process.

Protocol version 0 changes in place (release-please writes the protocol CHANGELOG from the commits). It's additive for a runner that accepts
nothing new.

### D5. The SDK: pausing tools in `Tools`, a `Pause` step, and the conversation file

- **`runner.py`**: `ResumeCapability`, `PausingTool`, `Pausing`, `Resume`, `PauseCall`, and the result's `paused`
  status, with the checks in D4. They're tested against the schemas, as every SDK type is.
- **`tools.py`**: `Tools.for_run_start(params, limits)` takes `pausing` as well as the declaration. `offered()`
  appends each pausing tool, whose input schema the SDK makes from its declared inputs (a closed object, each
  property described with the form its value is written in, from `value_lists.given_schema`, and `required` as
  declared). `run()` stays the file tools' path, returning a `ToolStep` as before, so the runners and tests that call
  it don't change; a pausing tool's name there is the runner's mistake (`ValueError`). `call()` takes any offered tool:
  a file tool's call goes to `run()`, and a pausing tool's is parsed input by input with `value_lists.parse_one_of`
  (a `Recording` in UTC: with `offset: required` and durations, no zone is read). A refusal becomes an error result
  naming the input and its form, the same path a malformed file-tool call takes. A valid call returns
  `PauseStep(call, pause)`: the `tool_call` event and a `PauseCall` holding the inputs as written, with no result.
  `Tools.names()` stays the file tools; `init`'s `tools` lists what's offered, so runners pass
  `tools.offered_names()`.
- **The turn rule** (runner-tools): the SDK gives runners `PendingPause`, made per answer, whose `call()` runs each
  call through `Tools.call` in order and holds the first pause. A second pausing call in the same answer gets the
  error result `ONE_PAUSE_PER_TURN` ("Only one pausing call is taken per turn; this one wasn't run…"). Runners pause
  once the answer's calls are done. The conversation then holds the assistant message and every other call's result,
  and the paused call's result is added on resume.
- **`conversation.py`** (new): `write(path, runner, data)` writes `{"runner": name, "format": 1, "data": data}` as
  JSON, atomically (a temporary file and a replace), and `read(path, runner)` refuses another runner's file or another
  format, naming it. Each runner chooses `data`. A `ResumedNumbering` (built on `EventNumbering`) starts at
  `resume.seq` and makes the resumed call's `tool_result` event, summarising `content` as `Tools` summarises any
  output.

### D6. Each runner: what its conversation holds

Each runner writes, as `data`, exactly what its next request needs, and the counters that span the run:

- **ollama**: `messages` (each as the JSON it encoded, decoded back), `requests`, the compaction bookkeeping
  (`results`: index, name, size, turn), `turn`. On resume, `_messages` is rebuilt by encoding each message, so the
  bytes match what it would have sent (`encode` is canonical).
- **openai**: `conversation` (the `input` items), `requests`, `tokens` (input plus output, as `maxTotalTokens`
  counts them), `turn`, and its compaction bookkeeping (`outputs`: index, tool, size, turn, stubbed).
- **anthropic**: `messages`, `requests`, `tokens`, `turn`, its compaction bookkeeping (`results`: message, block,
  tool, size, turn, stubbed) and `pendingIndex`. On resume, the blocks after `pendingIndex` in the last message move
  along by one in `results`, so compaction stubs the block it means.
- **mistralrs**: `messages`, `counts`, `requests`, and its compaction bookkeeping.

The paused call's result goes into the conversation in each runner's own form: Ollama a `tool` message, OpenAI a
`function_call_output`, Anthropic a `tool_result` block in the user message that holds the turn's other results,
and mistral.rs a `tool` message with `tool_call_id`. For Anthropic, the paused call's block is left out of that user
message at the pause and inserted at its position on resume, since Anthropic requires every `tool_use` of a turn to
be answered in the next user message. The runner records its place in `data` (`pendingIndex`).

`maxTurns` counts requests across the run, so a pause can't reset it. For the same reason, a runner with a token
budget (`maxTotalTokens`: openai and anthropic) carries the tokens spent so far in `data` and counts the budget across
every part; otherwise each pause would hand the run a fresh budget. This was added while building 8.3. Usage is
still per process: each `paused` or final result reports its own part, and troupe adds them up (D9).

The scripted runner's `data` is `{"next": <index of the step after the tool step>}`. On resume, it reads its script
from options as before (config at the performance's start gives the same options) and plays from `next`. A pausing
`tool` step may carry `resumed: {<output field>: <value>}`, checked against the result's content.

### D7. Where the conversation lives while a run waits

A run offered pausing tools gets a state directory, made beside its scratch directory (`make_scratch`'s root, with
the prefix `troupe-state-`), that the SDK's tools can't reach. `pausing.conversation` is `<state>/conversation.json`.
When the runner ends with `paused`, the host reads the file and puts it in the artifact store, masked with the run's
`Masker` as the transcript is, and the directory is removed. The conversation's `sha256:` reference is recorded in
`Run.Paused`. On resume, troupe writes the artifact into a fresh state directory and names it in `resume.conversation`.

Owner decision 2026-12-07 (option C on #653): an artifact, not the event store. It's local, as transcripts and diffs
are, and resume is home-only (#647).

The scratch directory isn't removed at a pause (D8). `run_actor` gains a `keep_scratch` flag for that, and resume
passes the recorded path as `RunRequest.scratch`.

### D8. Recording a mid-step pause: `Run.Paused` for an actor's run

`run-paused.schema.json` gains the actor's fields, which go together (`dependentRequired`), so one object still lists
every field for the generated events page. The tool form is unchanged (`{cue}`, lineage troupe). The actor form is
`{cue, call, conversation, part, scratch, workspace?}`, its cue a time, with the agent's lineage (the agent acting via
the runner for the person, as its run events are):

- `call: {callId, tool, input}`, where `input` is the parsed typed inputs (`to_data`), as a tool step's start records
  its inputs;
- `conversation`: the artifact reference;
- `scratch`: the scratch directory's absolute path, kept while the run waits, which carrying it on runs in again and
  discarding it removes (local, as resume is home-only);
- `part`: what this process used, in the same fields as `Run.Ended`'s runner outcome (`result`, `exitCode`,
  `ending`, `transcript`, `transcriptFormat`, `stderr`, `limits`, `audit`), plus `activeMs` (wall time from the
  process's start to its end) and `shared` (the shared-state changes this part made, as `changes.shared` is written:
  since the part's start or the pause before it, so each part's window is its own);
- `workspace: {baseline, ownBaseline?}` for a worktree run: the VCS's tree ids the diff and the audit are taken from.
  They're recorded so a later process can rebuild the `Worktree` (D10). The worktree's git index still references
  them (`write-tree` leaves its cache tree pointing at them, and troupe doesn't touch that index while the run waits),
  so git's gc keeps them. If one is gone anyway, resume refuses (D11);
- `expected` for a run whose effect check expects files: the sha256 of each expected file that existed at the run's
  start, by configured path (one left out didn't exist). The check is taken once, at the first part, and each pause records it, so a file
  written before a pause still counts as made or changed when a later part ends (D10).

The cue is computed by core, not the runner: `core/tools/running.start(tool, inputs, context)` with the mid-step
inputs gives the same `Pause`, with its `TimeCue`, that a step gets. For `wait` it's "the instant the call was
recorded plus `for`". The call's instant is the host's receipt of the `paused` result, recorded as the pause's
`timestamp`. If `start` gives `Done` (already due: `wait 0s`, or a past `until`), troupe records the pause (by the
agent) and then its resume (by troupe, `early: false`), and carries on at once (D10). That way the log still shows the call
paused and why it went on.

The aggregate's `pause()` allows an actor's run to pause when it isn't paused and hasn't ended (any number of times,
one at a time). `end()` refuses an actor's run whose last pause has no resume. `made_worktree` stays as it is, since a
resumed part records no new worktree. `RunView.pause` is the latest pause, and `RunView.pauses` all of them, for logs
and for totals.

The paused part's events reach the store as any run's do, through the recorder. The pause is recorded by the
recorder's `pause(...)`, which drains the event queue first, so the pause comes after the `tool_call` it names.

### D9. The run's totals span its parts

- **Usage and cost**: `RunView` sums the `usage` and cost of each part's `paused` result with the final `result`.
  Today it reads the `result` run event, and a paused result is a `result` event too.
- **Turns and duration**: summed in the same way. A summary's `durationMs` is active time, never the time paused.
- **Transcript and stderr**: each part has its own artifacts. The final `Run.Ended` keeps its single `transcript` and
  `stderr` (the last part's), and `Run.Paused.part` holds the earlier ones. A paused run's summary
  (`client/run.schema.json`) gains `parts`: each part's `transcript`, `transcriptFormat` and `stderr`, in order, the
  last being the run's own once it has ended. `troupe status <run>` and the closing lines of `troupe logs` list them
  under `part 1 of 2` … `part N of N`. There is no `--transcript` flag, and no follow-up issue for one (owner decision
  2026-12-09, option A).
- **Timeout**: the resumed process gets `RunLimits` with `run_timeout` reduced by the earlier parts' `activeMs`. If
  nothing is left, the resumed part is stopped at once as `timed-out`, the same outcome the watchdog gives.

### D10. Carrying an actor's run on: the flow decider and `resume`

`flow_paused._resume` branches on the paused run's kind:

- A tool's run: as today.
- An actor's run: the decider checks the cue as today (`performance.not-due`, `--now`), and emits only
  `Run.Resumed {early}`. `Continue("re-enter", {run, output})` carries the tool's output, worked out by
  `running.resume(tool, inputs, cue, at, early)`, as a step's is.

`carry_on_paused` handles `re-enter` by running the paused step's remainder before `_drive(rest)`. Perform's
`_run_step` is split so that its middle part, from "start the runner" to "the gate", is one function,
`_run_part(prepared, ready, recorder, worktree, request)`, used by both `_run_step` and `_reenter_step`:

1. **Plan the step again** from `config_at` (as `remaining` does), giving `_Ready` for the paused step: its runner,
   argv, runtime, context-full value and tools.
2. **Check what it needs** (D11): the conversation artifact, the worktree path, and the recorded trees.
3. **Rebuild the `Worktree`** from the run's start (`workspace.path`, `base`, `prefix`) and the pause's
   `workspace.baseline` and `ownBaseline`. Take a fresh shared-state snapshot: what changed while it waited isn't the
   run's.
4. **Audit and effect check**: a worktree run's audit is against the recorded tree, so it covers the whole run. A
   theatre run's audit starts from a fresh snapshot at resume. The earlier parts' recorded `audit` findings are merged
   into the end's, an error in any part standing for the whole run, and an ok run whose merged audit finds changes
   outside its effects, or an error, fails as a run in one part would. The effect check is given the `expected` snapshot
   the pause recorded (D8), so it's judged against the run's start, not the part's.
5. **Run the runner** with `RunRequest(resume=…, scratch=<recorded>, keep_scratch=…)` and the reduced limits. If the
   scratch directory is gone, it's made again and a `run.scratch-lost` notice is recorded. A recorded path is used,
   and discarding removes it, only when it's one troupe makes (absolute, directly in the scratch root, named with the
   scratch prefix): any other is left alone, and the run gets a new scratch directory with the same notice.
6. **What it's built on**: the re-entered step is built on the work before it, as when it started. The steps after it
   are built on the work so far, which is the run before it when the step itself changed nothing.
7. **At the result**: `paused` records another pause and ends the command with exit 4. `ok` or `error` records
   `Run.Ended` with `changes` taken against the rebuilt worktree (the whole run's diff), `shared` as every part's
   composed in order (each name added, removed or changed by whether it was there before the first part that changed
   it and after the last, and left out when neither; a name changed and put back is still named, as changed), then `_troupes_turn` and the gate as any step's end. Then `_drive(rest)` continues, or the
   performance waits at the gate.

`perform` uses the same loop: `_run_step` runs parts while the result is `paused` with a due cue (D8's
already-due case), and stops with exit 4 at the first pause that isn't due.

The recorded resume and the re-entered part happen under the performance's claim, as approve's carry-on does. A Ctrl-C
before `Run.Resumed` is recorded leaves it paused. A Ctrl-C during the part cancels the run as it cancels any run
(`cancelled`).

### D11. What resume refuses: `run.cannot-carry-on`

Before recording anything, resume checks that the conversation artifact exists, the worktree directory exists, and
`vcs.has_tree(id)` (a new VCS port method; git runs `cat-file -t <id>` and wants `tree`, since `<id>^{tree}` would
peel a commit to its tree; troupe-vcs-files makes no worktrees, so it refuses as its other worktree methods do) for
each recorded tree. A missing one refuses with `run.cannot-carry-on`, naming what's missing, and the fix
`troupe discard <performance>`. The performance still waits. This follows "refuse rather than guess": a run carried
on without its conversation, or with the wrong baseline, would mis-attribute changes.

### D12. Codes, protocol shapes, status and logs

- **Error codes**:
  - `runner.cannot-resume` (error/runner);
  - `actor.cannot-pause`, in a new family file, error/actor (each family file holds only its own family's codes, so it
    can't join error/config; `runner.not-installed` lives in error/runner);
  - `run.cannot-carry-on` (error/run);
  - the notice `run.scratch-lost`.
- **`client/run.schema.json`**: an actor run's summary gains `pause` (as a tool run's has: `cue`, `pausedAt`,
  `resumed`), plus `call: {callId, tool}`, and state `waiting`.
- **`client/status-result.schema.json`**: the performance's time cue gains an optional `actor`, for a mid-step pause.
  The CLI renders `step 1/2 tester called wait: waiting until 14:47`.
- **`client/perform-update.schema.json`**: `Paused` gains an optional `actor`, and the CLI's stderr line uses it.
- **`events/run-resumed.schema.json`**: unchanged. A resume by troupe (already due) has troupe's lineage.
- **Logs**: `logs` renders each pause and resume in event order among the run's events. The pause sits after the
  `tool_call` it names, and the resume before the resumed part's `init`. They reach the client as log entries of
  their own, so following sees them as they're recorded: `client/run.schema.json` gains `loggedPause` (kind
  `run-paused`: `at`, `cue`, `call`) and `loggedResume` (kind `run-resumed`: `by`, `at`, `early`, `reason`), and
  `logs-result` and `logs-update` take both. A tool's run has no events, so its pause stays in its summary, as
  before. A later step's `log.md` holds them too.
- **Discard while an actor run waits**: `discard_paused` emits the runner end `cancelled` (not `end_tool`) for an
  actor's run, with no outcome fields beyond the outcome. The worktree goes through `_discard`'s sweep as the holder's,
  and the scratch directory is removed by the sweep effect, from the path its pause recorded (D8).

### D13. Tests

- **Contract**: SDK types against the schemas (paused result, `pausing`, `resume`). A capability round-trip test holds
  each `interim.RUNNERS[*].resumes` to the runner's answer to `initialize`.
- **Conformance**: `check_runner` gains, for a runner that accepts `resume`, a run with `wait` offered and an
  `onContextFull`-free script driven by the conformance options. It covers the paused result, the conversation file
  existing, a resumed start numbering from `seq` with `init` then the `tool_result`, and a refused foreign
  conversation.
- **Runners**: each runner's fixture tests gain a pause (a recorded answer calling `wait`) and a resume (its next
  request holds the conversation and the result). They also gain the turn rule (a `Read` beside a `wait`, two waits),
  `maxTurns` across a pause, and Anthropic's pending block position.
- **Core, scripted end to end**: perform pauses mid-step (exit 4, the stderr line, status, logs); resume when due,
  `--now`, refused before due; an already-due pause; two pauses in one run; a flow that goes on after the resumed
  step's gate; the whole run's diff and shared state; the timeout reduced (a part that runs out at once); discard
  while waiting; scratch kept and remade with its notice; `run.cannot-carry-on` for a lost conversation and a lost
  tree; `actor.cannot-pause` from `perform` and `--rehearse`; config refusals for `tools`.
- **Property**: the SDK's pausing-tool parse against the value types, comparing an agent's call with the same value
  given in a flow step's `with`. They must agree, apart from `offset: required`
  (learned--differential-test-rewrites).

### D14. An actor's outputs count only from its run's end

Owner decision, 2026-12-08 (through #653's orchestrator; option A of three, the others being to record outputs set
before a pause, or to refuse them): an actor's outputs are what its run's end carries, from a run that succeeded, as
before this change.

- A paused result may carry outputs (the runner reports what the agent set so far), but troupe doesn't record them:
  `Run.Paused`'s `part.result` leaves `outputs` out. The run's events keep the paused result as the runner sent it,
  as they keep every event, but nothing reads outputs from a run event: only the end's result counts.
- A resumed part starts with no outputs set. The SDK doesn't carry the outputs an agent set across a pause, so the
  run's outputs are what its last part set.
- A later step that reads the outputs waits with the flow: while the run is paused, the step hasn't started.

So a run whose agent set an output, paused, and finished after the resume without setting it again ends with no
outputs. The agent sets them again if they still hold. This needs no new event and keeps one rule for where outputs
come from.

## Risks / Trade-offs

- **[git gc drops a recorded tree during a long wait]** → the worktree's index keeps the trees reachable, and resume
  checks for them and refuses with `run.cannot-carry-on` rather than mis-diffing.
- **[A conversation is large]** → it's an artifact, out of the event store, and the event holds only its reference.
  A runner's message limit doesn't apply, because it's a file, not a message.
- **[Masking the conversation alters it]** → only where the run's credential appears, which a model shouldn't have
  seen. Carrying on with the mask is the safe direction.
- **[Four runners each serialise their own state]** → the SDK owns the envelope, atomic write and format check. Each
  runner's fixture tests prove the request after a resume is byte-for-byte what it would have sent without pausing.
- **[The table in `interim` drifts from a runner's answer]** → a test holds them together, and the host's check at the
  handshake fails the run with `runner.cannot-resume` rather than pausing a runner that can't.
- **[Breaking protocol change]** → protocol version 0 changes in place, and it's additive for existing runners.
  `feat!` only where a recorded shape changes meaning, and none does: `Run.Paused`'s tool form is unchanged.

## Migration Plan

None. It's pre-1.0, nothing recorded changes meaning, and actors and flows without `tools` behave as before.
