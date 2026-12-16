# claude-code-runner Specification

## Purpose

Capability: `cap:actor-runners`

Runs an actor through Claude Code. The runner speaks troupe's runner contract: how it starts Claude Code and what
it passes it, its options and budget, how a run stops, and its schemas, fixtures and tests, so `troupe perform` can
use the engine troupe was designed around.

## Requirements

### Requirement: The Claude Code runner is a self-contained plugin
The Claude Code runner SHALL be an out-of-process plugin with its own package definition, tests and fixtures. It
SHALL use only the standard library, speak only the runner contract, and SHALL NOT import troupe. A check that fails
the build SHALL enforce the import rule.

#### Scenario: The plugin imports troupe
- **WHEN** code in the Claude Code runner's package imports `troupe`
- **THEN** the import contract check fails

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

### Requirement: The direction reaches Claude Code on standard input
The runner SHALL write the direction to Claude Code's standard input as UTF-8 and then close it. The direction
SHALL NOT appear on Claude Code's command line.

#### Scenario: A direction with newlines and quotes
- **WHEN** the direction is `say "hi"` followed by a newline and `then stop`
- **THEN** Claude Code reads exactly those bytes on its standard input, and no argument of its command line contains
  them

### Requirement: The character is appended to the system prompt
When `run/start` carries a character, the runner SHALL give it to Claude Code as an appended system prompt, through a
file outside the workspace that the runner removes when the run ends. With no character, no system prompt flag SHALL
be passed.

#### Scenario: A character
- **WHEN** `run/start` carries a character
- **THEN** Claude Code is given `--append-system-prompt-file` naming a file outside the workspace that holds the
  character's UTF-8, and the file no longer exists after the runner exits

#### Scenario: No character
- **WHEN** `run/start` has no character
- **THEN** Claude Code is given no system prompt flag

### Requirement: The person's Claude Code settings are left out by default
By default the runner SHALL start Claude Code with no setting sources and with only the MCP servers it is given (none),
so the actor runs no settings, hooks or MCP servers from the person or the workspace. The `settingSources` option SHALL
name the sources to load instead.

#### Scenario: Default isolation
- **WHEN** a run starts without `settingSources`
- **THEN** Claude Code is given `--setting-sources ""` and `--strict-mcp-config`

#### Scenario: Opting in to project settings
- **WHEN** a run starts with `settingSources` `["project"]`
- **THEN** Claude Code is given `--setting-sources project`

### Requirement: The runner's options are closed
`run/start` options SHALL be an object with only `model`, `maxBudgetUsd`, `permissionMode`, `allowedTools`,
`disallowedTools` and `settingSources`, each optional. An option the runner doesn't define, or a value of the wrong
shape, SHALL be refused with an error naming it, and no run starts.

#### Scenario: An unknown option
- **WHEN** the options hold `troupeConformanceUnknownOption`
- **THEN** `run/start` is refused with `claude-code.unknown-option`, whose `details.where` names the option

#### Scenario: A malformed value
- **WHEN** `maxBudgetUsd` is `-1` or `permissionMode` is `yolo`
- **THEN** `run/start` is refused with `claude-code.invalid-options`, whose `details.where` names the option and whose
  fix names what is valid

### Requirement: Every run has a budget
The runner SHALL always pass Claude Code a budget: `maxBudgetUsd` when the options set it, and otherwise a default of
USD 5, a named setting in one place in the runner. The runner SHALL always pass a permission mode that denies every
tool call no rule allows: `plan` when the options set it, and otherwise `dontAsk`, so the runner never grants more
than config asks for.

#### Scenario: No budget in the options
- **WHEN** a run starts without `maxBudgetUsd`
- **THEN** Claude Code is given `--max-budget-usd 5`

#### Scenario: A budget in the options
- **WHEN** a run starts with `maxBudgetUsd` 0.1
- **THEN** Claude Code is given `--max-budget-usd 0.1`

#### Scenario: No permission mode in the options
- **WHEN** a run starts without `permissionMode`
- **THEN** Claude Code is given `--permission-mode dontAsk`

### Requirement: Options reach Claude Code without free text on its command line
`model`, `maxBudgetUsd` and the permission mode SHALL be passed as Claude Code's flags of those names. `allowedTools`
and `disallowedTools`, and the rules translated from the effects, SHALL be passed as permission rules in a settings
file outside the workspace, so no value from config is parsed by a shell on any platform.

#### Scenario: Tool rules with spaces and parentheses
- **WHEN** `allowedTools` is `["Bash(git status)", "Read"]`
- **THEN** Claude Code is given `--settings` naming a file whose `permissions.allow` holds those two rules, and no
  argument of its command line contains them

### Requirement: Every native line is a transcript record
The runner SHALL send each line Claude Code writes to standard output as one `run/transcript` record, unchanged and
in order, before any event that line maps to. A line that isn't valid UTF-8 SHALL be sent with `base64` encoding.

#### Scenario: Fixture lines are kept byte for byte
- **WHEN** a fixture's native lines are played through the runner
- **THEN** the run's transcript is those lines, each followed by `\n`, byte for byte

### Requirement: Cancel stops Claude Code before the runner exits
On `run/cancel`, the runner SHALL answer, stop Claude Code and exit, sending no further events. It SHALL ask Claude
Code to stop (SIGTERM on POSIX, termination on Windows), kill it if it hasn't exited within its stop grace, and SHALL
NOT exit while it is running.

#### Scenario: Cancel during a run
- **WHEN** troupe cancels a run while Claude Code is working
- **THEN** the runner answers `{}`, Claude Code's process has ended before the runner exits, and the outcome is
  `cancelled`, on Linux, macOS and Windows

### Requirement: End of input stops Claude Code
When the runner's standard input closes, it SHALL stop Claude Code as cancel does and exit.

#### Scenario: troupe goes away
- **WHEN** the runner's standard input closes during a run
- **THEN** Claude Code's process ends, and then the runner exits

### Requirement: The runner's exit reports how Claude Code ended
After a `result`, the runner SHALL answer `shutdown` once Claude Code has exited, and exit 0 only if Claude Code
exited 0. Otherwise it SHALL exit non-zero. It SHALL write Claude Code's exit code, and Claude Code's own standard
error, to its standard error.

#### Scenario: Claude Code fails after an ok result
- **WHEN** Claude Code sends an `ok` result and then exits 1
- **THEN** the runner exits non-zero, and the outcome is `failed` with `run.unclean-exit`

### Requirement: The runner publishes its schemas
The runner SHALL publish `options.schema.json` and `errors.schema.json` in its package's `schemas/` directory,
installed with it, closed as the contract requires. The error codes SHALL be `claude-code.not-found`,
`claude-code.unknown-option`, `claude-code.invalid-options`, `claude-code.start-failed` and
`claude-code.cannot-pause`, each with its `details`.

#### Scenario: Messages validate against the bound schemas
- **WHEN** a test binds the runner's schemas into the contract and validates every message either side sends
- **THEN** every message validates, and each option the tests refuse is refused by the options schema too

### Requirement: The runner conforms to the contract
The Claude Code runner SHALL pass troupe's runner conformance suite, run against a stand-in `claude` that replays a
fixture.

#### Scenario: Conformance
- **WHEN** the conformance suite runs against the Claude Code runner with the stand-in on its `PATH`
- **THEN** every check passes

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

### Requirement: Fixtures hold no secrets
No committed fixture SHALL contain a credential, a token, a host user name, account usage or a host path outside the
run's workspace. A test SHALL check every fixture for the known patterns.

#### Scenario: A secret pattern in a fixture
- **WHEN** a fixture contains a string matching a credential pattern or the capturing host's home path
- **THEN** the fixture check fails and names the fixture and line

### Requirement: Fixtures are captured without a credential where possible
The capture tool SHALL capture every failure fixture against a local stand-in for the API, or an unreachable
address, with a deliberately invalid key, so nothing reaches Anthropic. Only the success fixture SHALL need a real
credential, and the owner captures it.

#### Scenario: A server error fixture
- **WHEN** the capture tool captures `server-retries`
- **THEN** Claude Code talks only to a local server that answers 529, and the provenance says no credential was used

### Requirement: A live test runs real Claude Code only when asked
An opt-in test SHALL run the runner against real Claude Code. It SHALL run only when `TROUPE_LIVE_CLAUDE_CODE` is `1`,
never in CI, with a pinned model and a budget cap. It SHALL use `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY` or the
person's existing login, and say which.

#### Scenario: Not asked
- **WHEN** the test suite runs without `TROUPE_LIVE_CLAUDE_CODE`
- **THEN** the live test is skipped, saying how to run it

#### Scenario: A live run
- **WHEN** the owner runs it with `TROUPE_LIVE_CLAUDE_CODE=1` and a credential
- **THEN** a run that writes and reads back a file, with only `Write` and `Read` allowed, ends `succeeded` within its
  budget, and the file holds what was asked

### Requirement: The runner's tests stop it as troupe would
A test that starts the Claude Code runner SHALL end it the way troupe ends a runner: the runner starts in a process
group (or the platform's equivalent) of its own, and the test's teardown kills that whole group, so the stand-in
`claude` the runner started ends with it, on Linux, macOS and Windows.

#### Scenario: A test ends while the stand-in hangs
- **WHEN** a test starts a run whose stand-in `claude` hangs, sends a second `run/start`, and ends without
  cancelling the run
- **THEN** after the test's teardown neither the runner nor the stand-in is running

### Requirement: A runner test that leaves its stand-in running fails
When a test of the runner process ends, its teardown SHALL kill the runner and then check that the stand-in `claude`
it started, as named by the pid the stand-in recorded, has ended within a named limit. A stand-in still running SHALL
fail the test, naming the stand-in's pid and the run's workspace. A record that names no pid SHALL fail the test,
naming the record, rather than read as no stand-in.

#### Scenario: A runner killed without its stand-in
- **WHEN** a test's teardown kills its runner in a way that leaves the stand-in running
- **THEN** the test fails at teardown, naming the stand-in's pid and the run's workspace

#### Scenario: A stand-in that ended with its runner
- **WHEN** a test's stand-in `claude` has ended by the time its runner has been killed
- **THEN** the test's teardown passes

#### Scenario: A record that names no pid
- **WHEN** a stand-in's record exists but holds no readable pid
- **THEN** the check fails, naming the record and what it holds

### Requirement: Claude Code compacts only when the run says compact
The runner SHALL set `autoCompactEnabled` in the settings file it gives Claude Code with `--settings`: `true` when the
run's `onContextFull` is `compact`, and `false` otherwise, whatever its options. When it's `compact`, the runner SHALL
leave `DISABLE_AUTO_COMPACT` out of Claude Code's environment, and when it was set, send a `log` event at level
`warning` naming it.

#### Scenario: A run told fail
- **WHEN** a run starts with `onContextFull` `fail` and no options
- **THEN** the settings file Claude Code is given with `--settings` holds `autoCompactEnabled` `false`

#### Scenario: A run told fail that loads project settings
- **WHEN** a run starts with `onContextFull` `fail` and `settingSources` `["project"]`
- **THEN** the settings file Claude Code is given with `--settings` still holds `autoCompactEnabled` `false`

#### Scenario: A run told compact
- **WHEN** a run starts with `onContextFull` `compact`
- **THEN** the settings file holds `autoCompactEnabled` `true`

#### Scenario: A person's variable that would turn it off
- **WHEN** a run told `compact` starts in an environment with `DISABLE_AUTO_COMPACT` `1`
- **THEN** Claude Code's environment has no `DISABLE_AUTO_COMPACT`
- **AND** the run sends a `log` event at level `warning`, after `init`, naming `DISABLE_AUTO_COMPACT` and saying the
  run's `onContextFull` overrides it

#### Scenario: A run told compact with no such variable
- **WHEN** a run told `compact` starts in an environment without `DISABLE_AUTO_COMPACT`
- **THEN** no `log` event names `DISABLE_AUTO_COMPACT`

### Requirement: The capture tool records compaction fixtures only when Claude Code compacted
The capture tool SHALL capture compaction fixtures through the runner's own command with `onContextFull` `compact`,
against a stand-in API that answers Claude Code's compaction request with a summary. It SHALL refuse to write one
unless it saw a `compact_boundary` record.

#### Scenario: No compaction seen
- **WHEN** a compaction capture ends without a `compact_boundary` record
- **THEN** the tool writes no fixture, and says compaction wasn't seen
