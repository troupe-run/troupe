# troupe-runner-claude-code

An actor runner for troupe that runs [Claude Code](https://code.claude.com). It speaks the
[runner contract](../../contributing/runners.md) over standard input and output, depends only on the
[plugin SDK](../../packages/troupe-plugin-sdk/README.md), and imports nothing else from troupe.

```console
python -m troupe_runner_claude_code
```

[Your first performance](https://github.com/troupe-run/troupe/blob/main/docs/opening-night/first-performance.md) runs
an actor on it in a new theatre: it comes with troupe-run's base install, and needs `claude` on your `PATH`, logged in.
The end of [Options](#options) adds one to a theatre you have.

## Options

Every option is optional. Any other option is refused, with an error naming it, and so is a value of the wrong
shape. No option names a program to run.

| Option | What it is |
|---|---|
| `model` | The model Claude Code uses, passed as `--model`. Absent: Claude Code's own default. It can't start with `-` |
| `maxBudgetUsd` | The most a run may spend, in US dollars, above 0, passed as `--max-budget-usd`. Absent: USD 5 |
| `permissionMode` | `dontAsk` or `plan`, passed as `--permission-mode`. Absent: `dontAsk`. The modes that approve edits without a rule (`acceptEdits`, `auto`, `bypassPermissions`, `manual`) are refused: what Claude Code may change comes from the actor's effects |
| `allowedTools` | Permission rules that allow a tool, such as `Read` or `Bash(git status)`. A rule for an editing tool (`Edit`, `Write`, `NotebookEdit`, `MultiEdit`) or for `mcp__troupe` is refused |
| `disallowedTools` | Permission rules that deny a tool |
| `settingSources` | The Claude Code setting sources to load: any of `user`, `project` and `local`. Absent: none |

A run always has a budget, so a runaway loop stops. The runner never grants more than config asks for: what Claude
Code may change comes from the actor's [effects](#effects), and with none declared it can read but not write. The
runner reports each denied tool as a `log` warning before the result. This adds an actor that edits its source and
runs its tests to a theatre you have; then commit `.troupe` and perform it:

```sh
troupe config set actors.writer.runner=claude-code 'actors.writer.options.allowedTools=["Bash(uv run pytest *)"]' 'actors.writer.effects.write=["src/**","tests/**"]' 'actors.writer.expect=[]'
```

## Effects

The runner applies the actor's declared effects by translating them into Claude Code's own permission rules, and its
`init` event says so (`effects: translated`). It writes them into the settings file it already passes:

- **Claude Code runs in `dontAsk`** (or `plan`, when the options ask), which denies every tool call no rule allows.
- **Each `write` pattern becomes an allow rule,** `Edit(//<workspace>/<pattern>)`, which covers every built-in tool
  that edits a file. The rules are absolute, with a Windows drive written `//c/...`, as Claude Code reads them.
- **The workspace's `.git` and `.troupe`** are denied, whatever the effects allow.
- **The run's scratch directory** is allowed for editing, added as a working directory, and is Claude Code's
  `TMPDIR`, `TMP` and `TEMP`.
- **`delete` and `move` are troupe's own tools.** Claude Code has none for either, only its shell, and a shell rule
  matches a command's text, not the paths it touches. So when an actor declares either, the runner starts Claude Code
  with an MCP server of its own (`python -m troupe_runner_claude_code.effects_server`), whose `Delete` and `Move` are
  carried out by the plugin SDK, checked against the declaration on each call, and allowed as
  `mcp__troupe__Delete` and `mcp__troupe__Move`.
- **troupe's step tools come through the same server.** When troupe offers the `step-tools` capability, the runner
  takes it and the server also has `Steps`, which reads every earlier step of the performance, and, for an actor that
  declares outputs, `Output`, which sets them. Each is allowed as `mcp__troupe__Steps` or `mcp__troupe__Output`. The
  server writes each output set to the run's private directory, and the run's `result` carries them. With no
  `delete` or `move` declared and no step tools, there's no MCP server.
- **A `write` pattern holding `[`, `]`, `(`, `)`, a backslash or a leading `!`,** or a workspace or scratch path
  holding one of those or `*` or `?`, is refused with `claude-code.untranslatable-pattern`: Claude Code's rule syntax
  reads them differently, so no rule would mean what's declared.

What the rules can't cover is said, not hidden. **An allowed shell rule** (`Bash(...)`, `PowerShell(...)`) can change
any file, and **a loaded setting source**'s rules merge with the runner's, so the run sends a `log` warning naming
each. troupe's audit checks the run's changes after it ends, whatever made them. The settings file also turns off
Claude Code's automatic allowing of sandboxed shell commands. None of this is enforcement: the runner, and Claude
Code, are processes on your machine.

## What it runs

The runner finds `claude` on the `PATH` it was given, searching only absolute entries (an empty or relative entry
would resolve against the workspace), and trying each `PATHEXT` extension on Windows. No option or config names the
program. It runs Claude Code in the workspace:

```console
claude -p --output-format stream-json --verbose --no-session-persistence \
       --setting-sources "" --strict-mcp-config --max-budget-usd 5 \
       [--model M] --permission-mode dontAsk|plan --add-dir <scratch> \
       [--append-system-prompt-file <private>/character.md] --settings <private>/settings.json \
       [--mcp-config <private>/mcp.json]
```

A run offered pausing tools keeps its session instead: `--session-id <id>` in place of `--no-session-persistence`
for its first part, and `--resume <private>/session/<id>.jsonl`, with nothing on standard input, for a part carried
on ([Pausing](#pausing)).

- **The direction goes on standard input,** never on the command line, so it can't show in a process listing,
  meet Windows' command-line limit, or be re-read by `cmd.exe` when `claude` is an npm `claude.cmd`.
- **The character is appended to Claude Code's system prompt** from a file, so its own tool instructions stay.
- **`allowedTools` and `disallowedTools` go in a settings file** as `permissions.allow` and `permissions.deny`,
  with the rules translated from the actor's [effects](#effects).
- **Claude Code's automatic compaction is off,** with `autoCompactEnabled: false` in the same settings file, so a
  run never carries on from a summary of its earlier turns
  ([#279](https://github.com/troupe-run/troupe/issues/279)). It's a setting rather than `DISABLE_AUTO_COMPACT`,
  because a setting source the actor loads can replace that variable through its `env`, while the file passed with
  `--settings` ranks above every source the actor can load. A run whose context fills ends with an error
  ([How a run ends](#how-a-run-ends)).
- **unless the run says `compact`.** When `run/start`'s `onContextFull` is `compact` (the actor opted in with
  `troupe config set actors.<name>.onContextFull=compact`, or the `compaction` policy is `all`,
  [#310](https://github.com/troupe-run/troupe/issues/310)), the settings file holds `autoCompactEnabled: true`, and
  Claude Code compacts when its context fills. A runner setting the actor sends with each run beats the environment,
  which beats the default. `troupe perform` never passes `DISABLE_AUTO_COMPACT` to the runner, so setting it in your
  shell changes nothing: the actor's setting decides. A runner started some other way, with it set, leaves it out of
  Claude Code's environment when told `compact`, and says so with a `log` warning. An `env` block in a setting source
  the actor loads can still turn compaction off, and the run then fails with `context-length`, the safe way round.
- **The private files** live in a directory of the runner's own, outside the workspace (0700 on POSIX), removed when
  the runner exits. If the temporary directory is inside the workspace, the run is refused.
- **Claude Code's environment is the runner's,** with its temporary directory pointed at the run's scratch
  directory, plus `DISABLE_AUTOUPDATER=1` and
  `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`. troupe gives the runner only the variables it names for it: the path,
  the home and temporary directories, the locale, proxies, `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_OAUTH_TOKEN` and
  `ANTHROPIC_API_KEY`, and any the actor's `env` passes through, such as `VIRTUAL_ENV` or `GITHUB_TOKEN`, which
  Claude Code's tools then see too. troupe masks those values in what it keeps from the run, unless one is listed with
  `mask: false`.

### The person's settings are left out

By default the actor loads no setting sources and no MCP servers but troupe's own, when it declares `delete` or
`move`: none of the person's `~/.claude/settings.json`
hooks, permissions or default mode, and none of the workspace's `.claude/settings.json`. A run then doesn't depend on
whose machine it's on, and the actor doesn't run the hooks of the repository it works in. `settingSources` names the
sources to load instead. Logging in isn't a setting, so the person's existing login still works. `--bare` is never
used, because it never reads OAuth or the keychain. With no setting sources, the workspace's `CLAUDE.md` isn't
loaded either: the live test showed it on Claude Code 2.1.302, and reports it on every run. Add `project` to
`settingSources` for an actor that should read it.

## Pausing

The runner accepts `resume`, so an actor on it can be offered the pausing tools: `wait`, `wait-until`, `ask` and
`wait-for`. troupe's MCP server lists them beside `Delete`, `Move`, `Steps` and `Output`, and the run pauses on a call
to one, to be carried on with its context once its cue is due, answered or seen ([Pausing mid-step](../../contributing/runners.md#pausing-mid-step)).

- **Claude Code 2.1.296 or later.** A run offered pausing tools, or carried on, starts only once `claude --version`
  says so: an older Claude Code, or a version the runner can't read, is refused with `claude-code.cannot-pause`,
  naming what it found and the fix. A run offered no pausing tool doesn't ask.
- **How it pauses.** The runner's own settings file holds a `PreToolUse` hook for exactly the offered pausing tools.
  It runs as a program with its arguments, never through a shell, and answers Claude Code's documented `defer` for a
  valid call, so Claude Code ends the part with the call pending. The result is `paused`, naming the call, with this
  part's turns, usage and cost. A malformed call isn't deferred: it gets the plugin SDK's error result naming the
  input, and the run goes on. A second pausing call in one turn is refused, as in troupe's other runners.
- **Where the session lives.** Claude Code writes the first part's session under its config directory
  (`CLAUDE_CONFIG_DIR`, or `~/.claude`), where it can't be told to write elsewhere. At a pause the runner copies its
  lines, unchanged, into troupe's conversation file, and removes it from the config directory. However a part ends,
  paused, finished, failed or cancelled, the runner removes the session it made from there before it exits. A part
  carried on restores the session in the runner's private directory and resumes it by path, so Claude Code adds to
  it there, never in the config directory. A run offered no pausing tool keeps no session at all.
- **Cost.** Claude Code's total cost spans every part, and its budget is restored with the session, so each part gets
  the same `--max-budget-usd` and reports only its own cost: Claude Code's total less the parts before it.
- **The person's settings.** With `settingSources`, a loaded `PreToolUse` hook runs too, and Claude Code ranks a
  hook's `deny` or `allow` above the runner's `defer`, so such a hook can stop a pause. The runner's warning about
  `settingSources` says so. If a call isn't deferred, Claude Code runs it: troupe's MCP server then answers at once
  that the call couldn't pause the run, never waits, and the runner reports it as a `log` warning. A deferred call
  the runner's hook didn't defer ends the run with an error, never a pause.
- **Two pauses in a row.** When a part carried on pauses again and is carried on too, Claude Code rebuilds the two
  deferred calls as one assistant turn holding both, with both results after it and its "Continue from where you
  left off." twice. The model still gets each call's result against its own call. troupe leaves Claude Code's session
  as Claude Code wrote it, and the run's own events show each pause and result in the order they happened.

## How a run ends

- **Each line Claude Code writes** is sent as a `run/transcript` record, unchanged (`base64` if it isn't UTF-8),
  then mapped onto run events as [the contract's table](../../contributing/runners.md#mapping-an-engine-claude-code)
  says.
- **A run whose context fills fails.** With compaction off, Claude Code ends with an error result when the API
  refuses a request as too long (`terminal_reason` `prompt_too_long`) or before sending one that wouldn't fit
  (`blocking_limit`), and the runner reports it with the reason `context-length`. A long run that got through by
  compacting before this runner turned compaction off now fails: split its task, or let its actor opt in to
  compaction (`troupe config set actors.<name>.onContextFull=compact`). The `compaction` policy `none` refuses that
  actor's runs (`policy.compaction-forbidden`).
- **A run told `compact` carries on past a compaction.** Claude Code writes `system/status` records (`compacting`,
  then a `compact_result`), which become `debug` logs, then a `compact_boundary`, which becomes a `context` event
  (`compacted`, by `engine`, with the tokens before and after) before the next turn's events. A compaction that fails
  ends the run with `context-length`, as above.
- **The runner never invents a result.** When Claude Code ends without one, the runner sends none and troupe derives
  the outcome. When it ends before its init record, the runner sends an `init` of its own and a `log` error naming the
  exit code.
- **`run/cancel` and end of input** stop Claude Code before the runner exits, with no events after. On POSIX that's
  SIGTERM, then a kill after `CLAUDE_STOP_GRACE_SECONDS`. On Windows Claude Code runs in a job of its own, and the whole
  job is terminated at once, so a `claude.cmd` shim's `node` goes too. The runner never exits while Claude Code runs.
- **After the result,** `shutdown` is answered once Claude Code has exited (or has been stopped, after
  `CLAUDE_EXIT_WAIT_SECONDS`).
- **The runner's exit code** is 0 only if Claude Code exited 0. Otherwise it's Claude Code's code from 1 to 255,
  128 + n for POSIX signal n, or 1. The exact code, the path of the `claude` it ran, and Claude Code's own standard
  error all go to the runner's standard error, which troupe keeps with the run.

## Limits

Each has its default in [`defaults.py`](src/troupe_runner_claude_code/defaults.py).

| Setting | Default | What it limits |
|---|---|---|
| `DEFAULT_MAX_BUDGET_USD` | 5 | A run's spend when `maxBudgetUsd` isn't set |
| `SUMMARY_MAX_BYTES` | 4096 | One summary field of an event, before `eventMaxBytes` cuts it further |
| `CLAUDE_STOP_GRACE_SECONDS` | 5 | How long Claude Code has to exit after it's asked to stop, before it's killed |
| `CLAUDE_EXIT_WAIT_SECONDS` | 5 | How long the runner waits for Claude Code to exit after its result, before stopping it |
| `MIN_PAUSING_VERSION` | 2.1.296 | The oldest Claude Code a run offered pausing tools, or carried on, starts with |
| `CLAUDE_VERSION_TIMEOUT_SECONDS` | 10 | How long `claude --version` has to answer before such a run is refused |

## Schemas

The runner publishes its schemas in its package's [`schemas/`](src/troupe_runner_claude_code/schemas/), installed
with it ([Publishing a runner's schemas](../../contributing/runners.md#publishing-a-runners-schemas)):

- [`options.schema.json`](src/troupe_runner_claude_code/schemas/options.schema.json): the options above.
- [`errors.schema.json`](src/troupe_runner_claude_code/schemas/errors.schema.json): its own error codes, each refusing
  `run/start`: `claude-code.unknown-option` and `claude-code.invalid-options` (with `details.where`),
  `claude-code.not-found` (with `details.path`, the `PATH` searched), `claude-code.start-failed`, and, with
  `details.where`, `claude-code.widens-effects` and `claude-code.untranslatable-pattern`, and
  `claude-code.cannot-pause` (with `details.minimum`, and `details.found` when the version could be read) for a run
  offered pausing tools on a Claude Code too old to pause, or one whose version didn't answer.

## Fixtures

[`fixtures/claude-code/`](fixtures/claude-code/) holds recordings of real Claude Code runs: the native stream-json
lines as they came, scrubbed, each paired with the run events it maps to, written by hand and reviewed, with each
fixture's expected outcome and provenance. The mapping is tested against them, and the scripted runner replays them
through troupe's host.

[`tools/capture_claude.py`](tools/capture_claude.py) captures them. Every failure fixture is captured offline, against
a local stand-in for the API or an address nothing listens on, with a deliberately invalid key, so nothing reaches
Anthropic and an agent session can capture it. Only `success-with-tools` needs a real credential, and the owner
captures it.

`context-limit-refused` and `context-limit-blocked` are captured through the runner's own launch, so compaction is
off, against a stand-in that reports a context near the window. The tool refuses to write either one when Claude Code
reported compacting, sent more requests than compaction being off allows, or ended for another reason. A recapture on
a newer Claude Code therefore checks again that the runner's setting still turns compaction off.

`compaction-proactive` and `compaction-reactive` are the opposite: captured through the runner's launch for a run told
`compact`, against a stand-in that reports a context near the window (and, for the reactive one, refuses the next
request as too long), answers Claude Code's compaction request with a summary, then answers `done`. The tool refuses to
write either one unless Claude Code wrote a `compact_boundary`, the stand-in answered exactly one request it took for a
compaction request, and the run finished.

[`fixtures/claude-code-pausing/`](fixtures/claude-code-pausing/) holds `pause-on-wait` and `resume-after-wait`, one
run in two parts, captured offline through the runner's command line, pause hook and MCP server, offered troupe's
`wait`. The stand-in searches for `wait` and calls it, and the first part ends paused. The second carries the session
on with `--resume`, gets troupe's result for the call from the MCP server, and finishes. Each one's `expected.json`
also gives the run's pausing (the tools, the paused call, the carried cost and the result troupe gave), since the
mapping replays a pausing fixture only with it. `capture_claude.py` hands either name to
[`tools/capture_pausing.py`](tools/capture_pausing.py), which captures both and refuses to write them unless the first
part paused on `wait`, the second finished, and the model got troupe's result once.

## Tests

The tests import nothing from troupe. They drive the runner over pipes with a stand-in `claude`
([`tests/fake_claude.py`](tests/fake_claude.py)) first on its `PATH`, and validate every message against the schemas
in `protocol/`, with this runner's own schemas filling the contract's extension points. troupe's own tests run it
through the host, the conformance suite and `troupe perform`, and an opt-in live test runs it against real Claude Code
(`TROUPE_LIVE_CLAUDE_CODE=1`).
