# Design: claude-code-resume

## Context

See proposal.md for why. The contract is #653's (`openspec/changes/archive/2026-12-09-runner-resume/design.md`, D4 to
D9), and this change doesn't alter it. On main:

- **The runner** (`plugins/runner-claude-code`) starts `claude -p --output-format stream-json --verbose
  --no-session-persistence --setting-sources "" --strict-mcp-config …` in the workspace. It writes its private files
  (`settings.json` with permission rules, `mcp.json`, `character.md`) to a private directory outside the workspace,
  which it removes when it exits. It writes the direction to stdin. It answers `initialize` with `step-tools` when
  offered, and never `resume`.
- **Its MCP server** (`effects_server.py`, run by Claude Code from `mcp.json`) offers `Delete`, `Move`, `Steps` and
  `Output`, carried out by the SDK's `Tools`. Claude Code names them `mcp__troupe__<tool>`, and the runner reports
  them under those names. Claude Code finds them through ToolSearch (the `delete-through-troupe` fixture shows it).
- **The mapper** (`mapping.py`) turns each stream-json line into a transcript record and events, `init` first. A
  `result` record maps to `ok` or `error`.
- **`interim.RUNNERS["claude-code"]`** has `resumes=False`, so planning refuses an actor offered pausing tools with
  `actor.cannot-pause`.

### Spike (2026-12-10)

Real Claude Code ran against a local stand-in for the Anthropic API (no credential, nothing sent to Anthropic), with
the runner's own flags and a small MCP server offering `wait`.

| Approach | Result |
|---|---|
| Stop Claude Code at the call (SIGTERM) | Claude Code records the call's result itself, as the error `Connection closed` |
| Kill it (SIGKILL) | The MCP server is orphaned. On resume, Claude Code repairs the call as `[Tool call interrupted…]` and drops a `tool_result` sent on stdin |
| Write the result into the session file | Works, but needs Claude Code's internal record format, adds a filler `No response requested.` turn, and needs a prompt |
| **PreToolUse hook returns `permissionDecision: "defer"`** | **Clean**: exit 0, `stop_reason: "tool_deferred"`, `deferred_tool_use` naming the call. `claude -p --resume <session>` with empty stdin runs the hook again, then the tool, and the model gets a true `tool_result` followed by Claude Code's `Continue from where you left off.` |

With defer, every case carried on: the same version (2.1.296; 2.1.336), 2.1.296 to 2.1.336, 2.1.336 to 2.1.340,
2.1.340 back to 2.1.296, a session moved to another workspace path and config directory, `--resume` given the
session file's absolute path from an empty config directory, two pauses in one run, a `wait` beside a `Read` in one
turn, and the hook in exec form (`command` + `args`, with a space in its path) on 2.1.296 and 2.1.336. Defer is
documented (code.claude.com/docs/en/hooks.md, "Defer a tool call for later"), so it isn't an internal behaviour that
could vanish unannounced.

Also learned:

- `--resume` needs a session that already exists. A new, empty file is refused ("No conversation found"), so the
  first part's session is written where Claude Code keeps sessions, the person's config directory.
- Resumed by path, Claude Code appends to `<dir>/<session-id>.jsonl` beside the path and writes nothing under the
  config directory's `projects/`.
- On resume, `total_cost_usd` is cumulative: it includes what the earlier parts cost. `usage`, `num_turns` and
  `duration_ms` are this part's alone. Claude Code's budget counts the restored cost: resumed with a budget below what
  part 1 spent, the part makes its request and then ends `error_max_budget_usd`.
- `--max-budget-usd 0` is refused by Claude Code ("must be a number greater than 0").
- The resumed stream starts with records before `system/init`: a `command_lifecycle`, a hook `attachment`, and a
  `user` record holding the deferred call's `tool_result`.

## Goals / Non-Goals

**Goals:**

- Claude Code pauses and carries on through exactly #653's contract: the `resume` capability, `pausing`, the `paused`
  result and `resume`. troupe's core treats it like any runner that resumes.
- troupe never edits Claude Code's session file. It only stores it and puts it back, so Claude Code's own
  compatibility across versions is what carries a session on.
- A run that offers no pausing tool behaves exactly as on main (the invariants below).
- The person's Claude Code settings stay out by default, and the person's config directory is left as it was found.

**Non-Goals:**

- Mid-step `ask` (#654) and `wait-for` (#657). Once their tools have a mid-step form, they reach Claude Code through
  this same path, with no change here.
- Moving a paused performance to another machine (#707). The spike suggests it would work, but resume is home-only
  (#653).
- Turning ToolSearch off. Pausing tools are found the way `Delete` is.

## What must stay the same

Each item is a claim that something could falsify. Each gets a test that **passes on main before any code changes**:
it's written and run first (task group 1), then kept green.

- **S1. A run offered no pausing tools launches Claude Code exactly as main does:** the same argv (with
  `--no-session-persistence` and no `--session-id` or `--resume`), the same `settings.json` bytes (no `hooks`), the
  same `mcp.json` bytes, the same stdin and the same environment. *Test:* a differential property test. Main's
  `command.build` output is recorded for a seeded set of generated run starts (options, effects, character,
  `onContextFull`, scratch, step tools) as a golden file, and the branch's output must equal it byte for byte.
- **S2. A run offered no pausing tools leaves nothing in the person's Claude Code config directory's `projects/`.**
  *Test:* the stand-in `claude` records whether it was asked to persist a session. For every no-pausing run start in
  the runner's tests, it wasn't.
- **S3. The handshake doesn't change when `resume` isn't offered:** the same answer for every subset of
  `{transcript-kinds, step-tools}`. *Test:* parametrised over the subsets, on main and the branch.
- **S4. Every committed fixture maps exactly as before:** transcript records and events, byte for byte. *Test:* the
  existing fixture replay test, unchanged, plus a check that no fixture's `expected.json` changed in this branch.
- **S5. `Delete`, `Move`, `Steps` and `Output` don't change:** their names in `tool_call` events
  (`mcp__troupe__Delete`), the server's `tools/list` for a run without pausing, and each call's result. *Test:* the
  existing server tests, plus a golden `tools/list` taken on main.
- **S6. The options stay closed and the same:** no new option, and the same refusals. *Test:* the existing options
  property test, unchanged.
- **S7. Exit, cancel and end-of-input behave as before**, including for a run offered pausing tools that doesn't
  pause. *Test:* the existing tests, unchanged, plus their pausing-offered twins.
- **S8. The error codes stay, and `claude-code.cannot-pause` is the only one added.** *Test:* the schema test lists
  the codes.

## Decisions

### D1. Pause with Claude Code's documented `defer`, from the runner's own hook

When `run/start` carries `pausing`, the runner's `settings.json` gains a PreToolUse hook whose matcher is exactly the
offered pausing tools (`^mcp__troupe__(wait|wait-until)$`). A tool's name matches the protocol's name pattern
(lower-case letters, digits and `-`), none of them special in a regular expression outside a character class, so no
name needs escaping. It runs in exec form, so no shell
parses it on any platform:

```json
{"type": "command", "command": "<python>", "args": ["-m", "troupe_runner_claude_code.pause_hook", "<private>/pause.json"]}
```

`<python>` is the runner's own interpreter (`sys.executable`), as for the MCP server. `pause.json` is written to the
private directory before Claude Code starts. It holds the pausing tools, the resumed call's id (on a resume), and the
path the hook records a pause to. Each pausing tool also gets an allow rule (`mcp__troupe__wait`), as `Delete` does,
so a call the hook doesn't defer runs without a prompt. The settings also set `disableAllHooks: false`. `--settings` ranks above every
source an actor can load, so a loaded user setting can't switch the runner's hook off. Managed policy can, and D4
covers that.

- *Alternative:* stop or kill Claude Code at the call. Rejected: see the spike's table. Either a false error result
  is recorded, or the session needs editing in Claude Code's internal format.
- *Alternative:* a shell-form hook command. Rejected: Git Bash or PowerShell parses it on Windows, against the
  runner's rule that nothing reaches a shell (claude-code-runner design D3, D4).

### D2. What the hook decides

The hook reads the PreToolUse input (`tool_name`, `tool_input`, `tool_use_id`, `transcript_path`) and checks the call
with the SDK's `Tools.call`, the same check troupe's other runners make:

1. **The resumed call** (`tool_use_id` is `resume.call.callId`): no decision, so Claude Code's allow rule lets it
   run, and the MCP server answers it (D3).
2. **A malformed call** (the SDK refuses it): no decision. The call reaches the MCP server, which returns the SDK's
   error result naming the input and its form, and the run goes on (runner-tools, as for every runner).
3. **A second pausing call while this part holds one**: `deny`, with `ONE_PAUSE_PER_TURN` as the reason, which
   Claude Code gives the model as the call's error. That's the turn rule the SDK's `PendingPause` keeps.
4. **Otherwise**: it records `{callId, tool, input, transcriptPath}` to the pause file (created exclusively, written
   whole), and answers `defer`. `input` is each input as written, as `PauseCall` wants.

The hook never blocks and never starts anything. If it fails (bad config, crash), it exits non-zero with the reason on
stderr. Claude Code then runs the call, and the MCP server answers that it couldn't pause (D4).

### D3. The MCP server offers the pausing tools and answers the resumed call

`write_config` gains `pausing` (the run start's), on a resume `resumed: {tool, input, result}`, and `notesFile`, a
path in the private directory. `input` is the paused call's, as the conversation kept it (D5): `resume.call` names
only its id and tool. The
server builds `Tools(…, pausing=…)`, so `tools/list` also lists each pausing tool, with the SDK's input schema. A
`tools/call` for a pausing tool:

- **matches the resumed call** (the same tool and input, while unanswered): it returns `resume.result` as the call's
  content, with `isError` as given, exactly once. MCP's `tools/call` carries no call id, but the hook has already
  matched the id (D2.1), and Claude Code runs the deferred call before any model request, so the first such call is
  that one.
- **is malformed**: the SDK's error result, as `Tools.call` gives it.
- **is valid but reached the server**: the hook didn't defer it, so the run can't pause. The server returns an error
  result saying so ("This call couldn't pause the run: Claude Code ran it instead of handing it to troupe…"), and
  appends a note to `notesFile`, which the runner reports as a `log` warning before the run's result. It never blocks waiting for a pause.

`Delete`, `Move`, `Steps` and `Output` are untouched (S5), and a run without `pausing` gets the same config and
`tools/list` as on main.

### D4. Mapping the deferred result to `paused`

A `result` record with `stop_reason: "tool_deferred"` and a `deferred_tool_use` maps to a `paused` result when the
hook's pause file names the same call id. `pause` is `{callId, tool: <troupe's name>, input: <the hook's>}`, the
message is `paused on <tool>`, and `turns`, `durationMs`, `usage` and cost are this part's (D7). Anything else is
mapped as an error, never as a pause:

- a deferred result with no pause file, or one naming another call (a person's own hook, loaded through
  `settingSources`, deferred something): an `error` result, reason `other`, whose message names the call. A `log`
  error says why.
- a pause file but no deferred result (Claude Code ignored the defer): the run goes on as the server answered it (D3).
  If it ends `ok`, it's an `ok` run, with a `log` warning that the pause didn't happen.

**Tool names.** Claude Code names a pausing tool `mcp__troupe__wait`, but the host requires a `paused` result's
`pause.tool` to be the offered name, with a `tool_call` of that name before it (#653 D4). So the mapper reports a
pausing tool's `tool_call` under its troupe name (`wait`), and does the same in `init`'s tools. `Delete` and the others
keep their `mcp__troupe__` names (S5).

### D5. Keeping the session: in the conversation file, out of the person's config directory

Only a run start that carries `pausing` keeps a session. Every other run keeps `--no-session-persistence` (S1).

- **First part:** the runner chooses a session id (a UUID 4), passes `--session-id <id>` instead of
  `--no-session-persistence`, and writes the direction to stdin as today. Claude Code writes the session under the
  person's config directory. The hook's input gives its exact path (`transcript_path`), so the runner never works out
  Claude Code's project-directory naming.
- **At a pause:** the runner reads the session file (the path the hook recorded, which must end
  `<session-id>.jsonl`), writes the conversation with the SDK's `conversation.write(pausing.conversation,
  "claude-code", data)`, and then removes the session file from the person's config directory. `data` is
  `{"sessionId", "claudeCodeVersion" (init's), "costUsd" (the cumulative cost at this pause), "pause": {callId, tool,
  input} (the hook's record), "session": [<each line of the file, as text>]}`. The lines are kept as text, byte for byte, never parsed and rewritten. The runner holds the `paused` result until Claude Code
  has exited, so the session file is complete when it's read, and sends it once the conversation is written. If the
  session can't be kept (the file is missing, isn't the run's session, or can't be written), the result is sent as
  an `error` with reason `other` instead: a pause troupe can't carry on isn't a pause.
- **When a run ends without pausing,** or is cancelled, the runner removes the session file it made from the person's
  config directory, before it exits. The run's own transcript already holds everything the session file does.
- **Finding the session to remove:** a part that didn't pause has no hook record of where Claude Code put its
  session. The runner removes `projects/*/<session-id>.jsonl` (and a `<session-id>` directory beside it, if Claude
  Code made one) under `CLAUDE_CONFIG_DIR`, or `~/.claude`. The session id is a UUID the runner chose for this run,
  so nothing else has that name, and the runner still never works out Claude Code's project-directory naming.
- **A resumed part:** the runner reads the conversation with `conversation.read(resume.conversation,
  "claude-code")`, which refuses another runner's file or another format with `runner.invalid-params`. It writes the
  lines to `<private>/session/<session-id>.jsonl` and starts `claude -p --resume <that path>` with **empty stdin**,
  and the other flags as for the first part. Claude Code appends to that file, never the person's directory, and a
  further pause reads it from there.

`conversation.write` writes the file atomically. The host stores it as an artifact, masked as a transcript is (#653
D7).

- *Alternative:* point `CLAUDE_CONFIG_DIR` at the private directory so nothing touches the person's. Rejected: it
  moves the person's login too (credentials and settings live under it), so Claude Code wouldn't be signed in.
- *Alternative:* start the first part with `--resume` on a new, empty file in the private directory. Rejected:
  Claude Code refuses it (spike).

### D6. The resumed part's events

The runner numbers events with the SDK's `ResumedNumbering(resume)`. It holds every record before Claude Code's
`system/init` as it does today, and sends `init` (at `resume.seq`). Next comes the SDK's `tool_result` for the resumed
call, then the rest. Claude Code's own `user` record replaying the deferred call's `tool_result` stays in the
transcript, but maps to no event: the SDK's event already stands for it. Its call id is known to the mapper, so it
raises no "unknown call" warning. The new record types (`command_lifecycle`, `attachment`) take the existing
unmapped-record path: a `debug` log the first time each appears.

### D7. Cost and budget across parts

Claude Code restores its cost state on resume: its budget already spans the parts, and its `total_cost_usd` is
cumulative (spike). So:

- The resumed part is given the **same** `--max-budget-usd` as the first. Reducing it would count the earlier parts
  twice, and 0 is refused anyway.
- Each part's `result` reports `costUsd` as Claude Code's `total_cost_usd` minus the cost carried in the conversation
  (`data.costUsd`, 0 for the first part), so troupe's sum over parts (#653 D9) equals Claude Code's total. A
  difference below 0 is reported as 0, with a `log` warning naming both numbers.
- `usage`, `turns` and `durationMs` are already this part's, and are reported as they are.

A resumed run whose budget is already spent still makes one request before Claude Code stops it: that's Claude Code's
budget check, which runs after each request, as within one process.

### D8. A minimum Claude Code version for pausing

`defaults.py` gains `MIN_PAUSING_VERSION = (2, 1, 296)`, the oldest version the spike and the fixtures cover. When
`run/start` carries `pausing` or `resume`, the runner runs `claude --version` (with a timeout,
`CLAUDE_VERSION_TIMEOUT_SECONDS`, 10 seconds: a cold start on a loaded machine takes a few, and it stays well inside
the 30 seconds troupe gives a runner to answer `run/start`, so the refusal reaches troupe first) before
answering. If the version is below the minimum, or isn't `<major>.<minor>.<patch>`, it refuses `run/start` with the
new `claude-code.cannot-pause`, naming the version found, the minimum and the fix (update Claude Code). The run then
can't start (or, on a resume, fails), and the performance can be discarded.

- *Alternative:* read the version from `system/init` after starting. Rejected: by then the run has started and may
  already have called the tool.

### D9. The capability

The runner answers `resume` whenever troupe offers it. `interim.RUNNERS["claude-code"].resumes` becomes true, and the
existing round-trip test holds the two together. A run start with `pausing` but an empty or missing conversation path
is already refused by the SDK's types.

### D10. The person's settings

Nothing changes by default: `--setting-sources ""` and `--strict-mcp-config`. Pausing adds one hook, the runner's
own, in the runner's own settings file. With `settingSources` opted in, a loaded source's hooks run too. A loaded
PreToolUse hook that denies or allows a pausing call takes precedence over the runner's `defer` (Claude Code's
precedence is deny > defer > ask > allow). The runner's existing `settingSources` warning gains a sentence saying so.

### D11. Two pauses in a row: accepted as Claude Code rebuilds them

When a resumed part pauses again, and that is carried on, Claude Code rebuilds the chain of deferred calls as one
assistant turn holding both calls, with both results in the next user message, and its "Continue from where you left
off." twice (spike: two pauses, resumed by path). The model still gets every call's result, each against its own
call id. troupe doesn't correct it: correcting it would mean editing Claude Code's session file, which this design
rules out (Goals), and the run's own events are unaffected. Each part's events, the `paused` results and the
`tool_result`s come from the runner, in the order they happened. How it's handled:

- The `resume-after-wait` fixtures cover one pause. A unit test built from the spike's two-pause stream pins what
  the runner reports for the second resume, so a change in Claude Code's rebuilding shows up as a failing test rather
  than silently.
- The runner's README says so under pausing, so a person reading a transcript isn't surprised.

### D12. Tests

- **Invariants:** S1 to S8, first (task group 1).
- **Unit:** the hook's four decisions, from the real PreToolUse input shape (copied from the spike's recorded input);
  the server's pausing tools, the resumed call answered once, a live call refused, malformed calls; the mapper's
  deferred result, tool names, the resumed start's order, and per-part cost; the command line with and without
  pausing; the version check.
- **Fixtures:** `pause-on-wait` and `resume-after-wait`, captured from real Claude Code against the capture tool's
  stand-in API (no credential), through the runner's command line, hook and MCP server, in one capture since the
  second carries on the first's session. Their provenance names the version. They sit in
  `fixtures/claude-code-pausing/`, apart from `fixtures/claude-code/`: each replays only with its run's pausing (the
  tools, the paused call, the carried cost and troupe's result), which its `expected.json` adds, and a pause needs the
  runner's conversation, which the scripted runner's replay through the host doesn't write. So the mapping replays
  them with their pausing, and the stand-in replays them through the runner itself, running the runner's hook for
  the deferred call. Keeping them apart also leaves S4's committed fixtures and the loops over them as they are.
- **The stand-in `claude`** gains a defer mode. It calls the PreToolUse hook from the settings it's given (exec form),
  and on `defer` writes a deferred result and a session file at the `transcript_path` it gives the hook. With
  `--resume <path>` it reads that file, runs the hook again, calls the MCP server, and writes the resumed lines. That
  lets the conformance suite's resume checks run against the runner, as every other runner's do.
- **Core end to end** (stand-in `claude`): `perform` pauses a Claude Code actor mid-step (exit 4), `troupe resume`
  carries it on to its gate, and `--rehearse` no longer refuses it.
- **Live** (opt-in, the owner's): the existing live test gains a run that calls `wait 1s`, pauses and is resumed.

## Risks / Trade-offs

- **[Claude Code changes how defer or resume behaves]** → it's documented, and the fixtures and the live test pin
  it. The version floor refuses releases older than any we tested. A run whose defer is ignored gets an error result
  from the server rather than hanging (D3), and the mapper never turns anything but a matching deferred result into a
  pause (D4).
- **[The docs say defer is ignored when a turn has several calls]** → 2.1.296 and 2.1.336 defer anyway (spike). If a
  release follows the docs, the call reaches the server live, which answers that it couldn't pause (D3), and the agent
  can call it alone.
- **[Two pauses in a row are flattened]** → Claude Code's own reconstruction, accepted and pinned by a test (D11).
- **[Claude Code older than the version floor]** → refused at `run/start` with `claude-code.cannot-pause` (D8). The
  floor is the oldest version tested (2.1.296), so it's raised only when a test proves an older one fails or a newer
  one is needed. It's one named setting.
- **[The first part's session sits in the person's config directory while it runs]** → it's removed at every part's
  end, cancel included. A crash of the runner itself can leave it, and Claude Code's own cleanup (`cleanupPeriodDays`,
  30 days by default) removes it later. Print-mode sessions aren't listed by `claude --continue` or the resume picker.
- **[The session holds the system prompt and every file the agent read]** → it's an artifact, local, masked like a
  transcript, and kept as the run's transcript is, which holds the same content: discarding the performance doesn't
  remove a conversation artifact, for this runner or #653's others. It's never left in Claude Code's config
  directory (D5).
- **[A large session]** → it's an artifact, not an event (#653 D7).

## Migration Plan

None. Pre-1.0, nothing recorded changes meaning, and runs without pausing tools are unchanged (S1 to S8).
