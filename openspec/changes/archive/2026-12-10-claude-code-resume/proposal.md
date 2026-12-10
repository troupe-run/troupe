# Proposal: claude-code-resume, the Claude Code runner keeps and restores its session so it can pause mid-step

Issue: troupe-run/troupe#655, slice 10 of 0.6.0 ("Cues", under #640). It builds on #653 (`runner-resume`, archived as
`openspec/changes/archive/2026-12-09-runner-resume`), whose contract it fills in for Claude Code without changing it.
[#640 Q2](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431713992) decided that keeping Claude Code's
session is its own slice.

## Why

Since #653, an actor can be offered the pausing tools (`wait`, `wait-until`) and pause mid-step, carrying its own
conversation on. Every runner can do it except Claude Code, the engine troupe was designed around: `perform` refuses a
Claude Code actor that lists `tools` (`actor.cannot-pause`). Its runner starts Claude Code with
`--no-session-persistence`, so there's nothing to carry on from.

A spike (design.md, "Spike") found a robust way to do it with a documented Claude Code feature: a PreToolUse hook can
**defer** a tool call in print mode. Claude Code then ends cleanly with the call pending, and `claude -p --resume`
with no prompt runs it later. Tested against a stand-in API, the session carried on with the same version, across
upgrades and a downgrade (2.1.296 to 2.1.340), and moved to another path and config directory. That rules out the
issue's worry that restoring might prove too fragile.

## What Changes

- **The Claude Code runner accepts the `resume` capability.** `interim.RUNNERS["claude-code"].resumes` becomes true,
  so `perform` and `perform --rehearse` no longer refuse a Claude Code actor that lists `tools`.
- **Pausing tools reach Claude Code through the runner's own MCP server**, beside `Delete`, `Move`, `Steps` and
  `Output`, checked by the plugin SDK exactly as troupe's other runners check them.
- **A pausing call is deferred**, by a PreToolUse hook the runner puts in its own settings file, run without a
  shell. Claude Code's `tool_deferred` result maps to the contract's `paused` result, naming the call.
- **The session is kept with the run.** On a run offered pausing tools, Claude Code keeps its session. At a pause the
  runner puts it in the conversation file troupe stores as an artifact (#653 D7), and removes it from the person's
  Claude Code config directory. Carried on, it runs `claude -p --resume <the restored session file>` with no prompt.
  Claude Code runs the deferred call, and the MCP server answers it with `resume.result`.
- **Budget across parts:** a resumed part is given the same `--max-budget-usd` as the first. Claude Code restores
  the earlier parts' cost with the session and counts it against that budget itself (design D7).
- **A minimum Claude Code version for pausing**, a named setting. A run offered pausing tools on an older Claude Code
  is refused at `run/start` with the new `claude-code.cannot-pause`, naming the version found and the fix.
- **Nothing changes for a run with no pausing tools**: the same command line, settings file, MCP config, events and
  exit. design.md lists what must stay the same, and each item is tested against main's behaviour.
- **The person's own Claude Code settings stay out by default**, as today. The only hooks that run are the runner's
  own, unless the actor opts into `settingSources`.
- **Fixtures** captured from real Claude Code, without a credential, for a pause and for the resumed part. The
  stand-in `claude` and the conformance run cover resuming.
- **Docs:** the runner's README, the runner guide (`contributing/runners.md`), and the pages that say Claude Code
  can't pause yet (`roles-and-actors.md`, `build-a-flow.md`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `claude-code-runner`: it accepts `resume`. It keeps the session only for a run offered pausing tools, and pauses by
  deferring the call. It carries the run on from the restored session, and offers the pausing tools through its MCP
  server. It adds the minimum version for pausing, the budget across parts, and fixtures for a pause and a resume. The
  "doesn't accept resume yet" requirement is removed.
- `runner-protocol`: the resume capability's "A runner that can't" scenario no longer names Claude Code.
- `actors`: the `actor.cannot-pause` scenario no longer names Claude Code, which can now pause.

## Impact

- `plugins/runner-claude-code`: `runner.py` (the capability, resume), `command.py` (session flags, the hook, the
  budget), a new `pause_hook.py`, `effects_server.py` (pausing tools and the resumed call's answer), `mapping.py`
  (the `tool_deferred` result, pausing tool names, the resumed start), `defaults.py` (the minimum version),
  `schemas/errors.schema.json` (`claude-code.cannot-pause`), the fixtures, the capture tool, and the stand-in
  `claude`.
- `packages/troupe`: `core/interim.py` (`resumes=True`), plus tests that used Claude Code as the runner that can't
  resume.
- No protocol schema changes, and no spec is added or removed. No Purpose changes, so troupe-run/infrastructure's
  `oob/troupe-spec-purposes.json` is untouched.
- Out of scope: mid-step `ask` (#654) and `wait-for` (#657), which reach Claude Code through the same path once their
  tools have a mid-step form. Moving a performance to another machine (#707).
