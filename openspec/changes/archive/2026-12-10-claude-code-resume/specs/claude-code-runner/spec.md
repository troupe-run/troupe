## MODIFIED Requirements

### Requirement: The runner identifies itself as claude-code
The runner SHALL answer `initialize` with the runner name `claude-code` and its package version, and SHALL support
protocol version 0, refusing a handshake that offers none of its versions as the contract says.

#### Scenario: Handshake
- **WHEN** troupe offers protocol version 0
- **THEN** the runner answers version 0, name `claude-code`, its version and no capabilities

#### Scenario: Offered resume
- **WHEN** troupe offers `transcript-kinds`, `step-tools` and `resume`
- **THEN** the runner's answer names `step-tools` and `resume`, and not `transcript-kinds`

### Requirement: The runner starts Claude Code in print mode with stream-json output
On `run/start` the runner SHALL start `claude` found on the `PATH` it was given, in print mode with stream-json
output, verbose, with the workspace as its working directory. A run start that carries no `pausing` and no `resume`
SHALL run without session persistence. No option SHALL name the program to run.

#### Scenario: The command line
- **WHEN** a run starts with no options
- **THEN** `claude` runs in the workspace with `-p`, `--output-format stream-json`, `--verbose` and
  `--no-session-persistence`

#### Scenario: Claude Code isn't installed
- **WHEN** no `claude` is on the runner's `PATH`
- **THEN** `run/start` is refused with `claude-code.not-found`, naming the `PATH` searched and the fix (install Claude
  Code), and no run starts

#### Scenario: A run offered pausing tools
- **WHEN** a run starts with `pausing` offering `wait`
- **THEN** `claude` runs without `--no-session-persistence`, with `--session-id` and a session id the runner chose,
  and the direction on its standard input

#### Scenario: A run carried on
- **WHEN** a run starts with `resume`
- **THEN** `claude` runs with `--resume` naming a session file in the runner's private directory, and its standard
  input is empty

### Requirement: The runner publishes its schemas
The runner SHALL publish `options.schema.json` and `errors.schema.json` in its package's `schemas/` directory,
installed with it, closed as the contract requires. The error codes SHALL be `claude-code.not-found`,
`claude-code.unknown-option`, `claude-code.invalid-options`, `claude-code.start-failed` and
`claude-code.cannot-pause`, each with its `details`.

#### Scenario: Messages validate against the bound schemas
- **WHEN** a test binds the runner's schemas into the contract and validates every message either side sends
- **THEN** every message validates, and each option the tests refuse is refused by the options schema too

### Requirement: Fixtures pair real Claude Code output with protocol events
The plugin SHALL include fixtures captured from real Claude Code runs. Each SHALL pair the native lines, unchanged
except for scrubbing, with the events they map to, and record its provenance. They SHALL cover the `success` subtype
with `is_error`, retries for authentication, network, server and rate limits, a run with no `result`, a success
with tools, a context limit both refused by the API and reached before a request, a run that pauses on `wait`, and
the part that carries it on.

#### Scenario: The mapping reproduces each fixture
- **WHEN** each fixture's native lines are mapped by the runner, a pausing fixture's with the pausing its fixture
  states
- **THEN** the transcript records and events are exactly the fixture's, in order

#### Scenario: Fixtures replay through the contract
- **WHEN** each fixture that doesn't pause is replayed by the scripted runner through the run host
- **THEN** every message validates against the contract and the host derives the outcome the fixture states

#### Scenario: The pause fixtures replay through the runner
- **WHEN** a stand-in Claude Code writes `pause-on-wait`'s lines to the runner, running the runner's hook for the
  deferred call, and then `resume-after-wait`'s, resumed from the conversation the first part wrote
- **THEN** every message validates against the contract, and the runner sends exactly each fixture's transcript
  records and events

#### Scenario: Provenance is recorded
- **WHEN** a fixture is read
- **THEN** it names the Claude Code version, the date, the command used and the scrubbing applied

#### Scenario: A context-limit fixture is captured with compaction off
- **WHEN** the capture tool captures `context-limit-refused` or `context-limit-blocked`
- **THEN** Claude Code is launched as the runner launches it, the stand-in API receives no compaction request, and
  the tool refuses to write the fixture if it does

#### Scenario: The pause fixtures are captured without a credential
- **WHEN** the capture tool captures `pause-on-wait` and then `resume-after-wait`
- **THEN** Claude Code talks only to a local stand-in API, through the runner's own command, and the second fixture
  carries on the session the first one paused

## ADDED Requirements

### Requirement: The Claude Code runner can carry a run on
The runner SHALL accept the `resume` capability when troupe offers it, so a Claude Code actor can be offered the
pausing tools, and `perform` and `perform --rehearse` don't refuse one with `actor.cannot-pause`.

#### Scenario: Rehearsing a Claude Code actor offered wait
- **WHEN** `reviewer` runs on `claude-code`, lists `tools: [wait]`, and a person runs `troupe perform reviewer
  --rehearse`
- **THEN** it isn't refused with `actor.cannot-pause`

### Requirement: Pausing tools are offered through troupe's MCP server
When `run/start` carries `pausing`, the runner's MCP server SHALL list each pausing tool, with the input schema the
plugin SDK makes from its mid-step inputs, and allow it by rule. Without `pausing`, the server SHALL list what it
lists today.

#### Scenario: wait offered
- **WHEN** a run starts with `pausing` offering `wait`
- **THEN** the server lists `wait` with a `for` input, and the settings file's `permissions.allow` holds
  `mcp__troupe__wait`

#### Scenario: No pausing
- **WHEN** a run starts without `pausing`
- **THEN** the server's tools and the settings file are exactly those of a run on a runner without pausing support

### Requirement: A pausing call is deferred by the runner's own hook
For a run offered pausing tools, the runner SHALL give Claude Code a PreToolUse hook, in its own settings file and
run with no shell, that defers a valid call to an offered pausing tool, so Claude Code ends the part with the call
pending.

#### Scenario: A valid wait call
- **WHEN** Claude Code calls `mcp__troupe__wait` with `for` `5m`
- **THEN** the hook defers it, the tool isn't run, and Claude Code ends with the call pending

#### Scenario: A malformed call
- **WHEN** Claude Code calls `mcp__troupe__wait` with `for` `soon`
- **THEN** the call isn't deferred, its result is an error naming `for` and the form a duration is written in, and
  the run goes on

#### Scenario: A second pausing call in the same turn
- **WHEN** one answer calls `wait` twice
- **THEN** the first is deferred, and the second's result is an error saying only one pausing call is taken per turn

#### Scenario: The hook can't be parsed by a shell
- **WHEN** the runner's private directory's path holds a space
- **THEN** the hook is given as a program and its arguments, not as a command line

### Requirement: A deferred call maps to a paused result
A `result` record with `stop_reason` `tool_deferred` whose deferred call is the one the runner's hook deferred SHALL
map to a `paused` result naming the call's id, the tool by troupe's name, and its inputs as written. Any other
deferred result SHALL map to an `error` result, never to a pause.

#### Scenario: Paused on wait
- **WHEN** the `pause-on-wait` fixture plays
- **THEN** the run's events end with a `tool_call` for `wait` and a `paused` result whose `pause` names that call,
  `wait`, and `for` as written

#### Scenario: A call the runner didn't defer
- **WHEN** a result record says `tool_deferred` for a call the runner's hook didn't defer
- **THEN** the result is `error` with reason `other`, and a `log` error names the call

### Requirement: A pausing tool's call is reported by troupe's name
The runner SHALL report a pausing tool's `tool_call` and `tool_result` events, and its name in `init`'s tools, by the
pausing tool's name, not Claude Code's `mcp__troupe__` name. Other troupe tools SHALL keep the names they are
reported by today.

#### Scenario: wait beside Delete
- **WHEN** a run offered `wait`, with `delete` declared, calls both
- **THEN** the events name `wait` and `mcp__troupe__Delete`

### Requirement: The session is kept only in troupe's store
At a pause, the runner SHALL write Claude Code's session into run start's conversation file, unchanged, and remove the
session file Claude Code wrote from the person's Claude Code config directory. A run that ends without pausing, or is
cancelled, SHALL leave no session file there.

#### Scenario: A pause
- **WHEN** a run pauses on `wait`
- **THEN** the conversation file holds the session's lines as Claude Code wrote them, and Claude Code's config
  directory holds no session file for the run

#### Scenario: A run offered wait that ends without calling it
- **WHEN** a run offered `wait` ends `ok` without calling it
- **THEN** Claude Code's config directory holds no session file for the run, and no conversation file is written

#### Scenario: A cancelled run
- **WHEN** a run offered `wait` is cancelled
- **THEN** Claude Code's config directory holds no session file for the run once the runner has exited

### Requirement: A resumed run carries Claude Code's session on
On `run/start` with `resume`, the runner SHALL restore the session from the conversation file and resume it with no
prompt, so Claude Code runs the paused call and gets `resume.result` as its result. It SHALL refuse a conversation
another runner wrote, or one in another format, with `runner.invalid-params`, before Claude Code starts.

#### Scenario: Carried on after a wait
- **WHEN** the `resume-after-wait` fixture plays, carrying on the `pause-on-wait` fixture's run
- **THEN** the events start with `init` at `resume.seq`, then the `tool_result` for the paused call holding
  `resume.result`, and end with an `ok` result

#### Scenario: Another runner's conversation
- **WHEN** a run starts with `resume` naming a conversation the Ollama runner wrote
- **THEN** `run/start` is refused with `runner.invalid-params`, naming the runner that wrote it, and Claude Code
  doesn't start

#### Scenario: Paused again
- **WHEN** a resumed run calls `wait` again
- **THEN** it pauses again, and its conversation file holds the whole session, both parts included

### Requirement: Each part reports only its own cost
Each part's `result` SHALL carry the cost of that part alone, so troupe's sum over the run's parts is what Claude Code
spent. The resumed part SHALL be given the same `maxBudgetUsd` as the first, which Claude Code counts across the
parts itself.

#### Scenario: Two parts
- **WHEN** a run's first part costs USD 0.025 and pauses, and its resumed part reports a total cost of USD 0.05
- **THEN** the paused result's cost is 0.025, and the final result's is 0.025

#### Scenario: The budget on resume
- **WHEN** a run with `maxBudgetUsd` 2 is carried on
- **THEN** the resumed part's Claude Code is given `--max-budget-usd 2`

### Requirement: Pausing needs a Claude Code new enough to defer
When `run/start` carries `pausing` or `resume`, the runner SHALL check Claude Code's version before starting it, and
refuse a version below the minimum for pausing, a named setting, or one it can't read, with `claude-code.cannot-pause`
naming the version, the minimum and the fix.

#### Scenario: An old Claude Code
- **WHEN** a run offered `wait` starts with a `claude` whose version is 2.1.200
- **THEN** `run/start` is refused with `claude-code.cannot-pause`, naming 2.1.200, the minimum and updating Claude Code
  as the fix, and Claude Code isn't started for the run

#### Scenario: A run without pausing
- **WHEN** a run with no `pausing` starts with a `claude` whose version is 2.1.200
- **THEN** the run starts, as it does today

### Requirement: A pausing call that reaches the server doesn't hang
When a valid call to a pausing tool reaches the runner's MCP server, other than the call being carried on, the server
SHALL answer it at once with an error result saying the run couldn't pause, and the runner SHALL send a `log`
warning. It SHALL NOT wait.

#### Scenario: Hooks switched off by policy
- **WHEN** managed policy turns hooks off and Claude Code calls `wait` with `for` `5m`
- **THEN** the call's result is an error saying the run couldn't pause, a `log` warning says the same, and the run goes
  on

### Requirement: The live test pauses and carries on
The opt-in live test SHALL include a run that calls `wait` with a short duration, pauses, and is carried on to an `ok`
end, with the same model and budget cap as the live test's other run.

#### Scenario: A live pause
- **WHEN** the owner runs the live test with `TROUPE_LIVE_CLAUDE_CODE=1` and a credential
- **THEN** the pausing run's first part ends `paused` on `wait`, and its resumed part ends `ok` within its budget

## REMOVED Requirements

### Requirement: The Claude Code runner doesn't accept resume yet
**Reason**: The runner now keeps and restores Claude Code's session (#655), so it accepts `resume`.
**Migration**: None. A Claude Code actor can now list `tools`. See "The Claude Code runner can carry a run on".
