# Tasks

## 1. What must stay the same, tested on main's code first (design "What must stay the same")

- [x] 1.1 S1: add a golden-file generator and a differential test for `command.build`. It records main's argv,
      `settings.json` bytes, `mcp.json` bytes, stdin and environment for a seeded set of generated run starts (options,
      effects, character, `onContextFull`, scratch, step tools), with no `pausing`. Generate the golden file from the
      unchanged code and verify the test passes before any runner code changes. The launches are kept as SHA-256
      digests of each case and its launch, so the file is under the size gate.
- [x] 1.2 S2: the stand-in `claude` records whether it was asked to persist a session (no `--no-session-persistence`,
      or `--session-id`/`--resume` given). Add a test that every existing runner test's no-pausing run start was
      launched without persistence. Verify it passes on the unchanged code.
- [x] 1.3 S3: a handshake test parametrised over every subset of `{transcript-kinds, step-tools}` (no `resume`),
      pinning today's answers. Verify it passes on the unchanged code.
- [x] 1.4 S4 and S5: a test that no fixture's `expected.json` differs from `origin/main`'s, and a golden `tools/list`
      for the MCP server's run configs without `pausing` (delete, move, step tools, outputs). Verify both pass on the
      unchanged code.
- [x] 1.5 S8: a test listing `errors.schema.json`'s codes, as on main. Verify it passes on the unchanged code, then
      commit group 1 on its own (`test:`), so later commits show these tests holding.

## 2. The capability (design D9)

- [x] 2.1 The runner answers `resume` when offered it, and `interim.RUNNERS["claude-code"].resumes` is true. Verify
      the capability round-trip test and the S3 test both pass, and that a handshake offering `resume` names it.
- [x] 2.2 Move the tests and scenarios that used Claude Code as the runner that can't resume (`actor.cannot-pause` in
      perform and rehearse, the runner-protocol capability test) to a runner table patched to `resumes=False`. Add the
      test that rehearsing a Claude Code actor with `tools: [wait]` isn't refused. Verify with `uv run pytest -k
      "cannot_pause or resume_capability"`.

## 3. The minimum version (design D8)

- [x] 3.1 Add `MIN_PAUSING_VERSION` and the version-check timeout to `defaults.py`, and `claude-code.cannot-pause` to
      `errors.schema.json` with its `details` (`found`, `minimum`). Update the S8 test's list by exactly that code.
- [x] 3.2 When `run/start` carries `pausing` or `resume`, run `claude --version` before answering, and refuse with
      `claude-code.cannot-pause` for a version below the minimum, one that isn't `<major>.<minor>.<patch>`, or a check
      that times out. Verify unit tests for 2.1.200, 2.1.296, garbage output and a timeout, plus a no-pausing run that
      starts with 2.1.200 (the stand-in `claude` gains a settable `--version` answer).

## 4. The pause hook and the first part's command line (design D1, D2, D5)

- [x] 4.1 Add `pause_hook.py`: it reads `pause.json` and the PreToolUse input on stdin, and decides as D2 says (the
      resumed call, a malformed call, a second pausing call, a defer recorded exclusively to the pause file). It uses
      only the standard library and the SDK. Verify unit tests with a real PreToolUse input shape (copied from the
      spike's recorded input) for each decision, plus a crash path that exits non-zero with its reason on stderr.
- [x] 4.2 With `pausing`, `command.build` writes `pause.json`, adds the hook in exec form (`command` + `args`) with
      the exact matcher, `disableAllHooks: false`, an allow rule per pausing tool, and `--session-id <uuid4>` in place
      of `--no-session-persistence`. Verify unit tests for each, including a private directory whose path holds a
      space, and that the S1 golden test still passes.
- [x] 4.3 Extend the `settingSources` warning to say a loaded source's PreToolUse hook can stop a pause (D10). Verify
      the warning test.

## 5. The MCP server's pausing tools (design D3)

- [x] 5.1 `write_config` takes `pausing` and, on a resume, `resumed`. The server builds `Tools(…, pausing=…)` and
      lists each pausing tool. Verify `tools/list` with `wait` and `wait-until` against the SDK's input schemas, and
      that the S5 golden still passes.
- [x] 5.2 A pausing `tools/call`: the resumed call is answered with `resume.result` exactly once, a malformed call gets
      the SDK's error result, and any other valid call gets "couldn't pause" at once, with a note for the runner.
      Verify a unit test for each, including a second call matching the resumed one getting "couldn't pause".

## 6. The mapping (design D4, D6, D7)

- [x] 6.1 A `tool_deferred` result whose call matches the pause file maps to `paused`, with `pause` from the hook's
      record and `message` `paused on <tool>`. A deferred result with no pause file, or another call's, maps to
      `error` with reason `other` and a `log` error. Verify unit tests for all three.
- [x] 6.2 Report a pausing tool's `tool_call`, `tool_result` and `init` tools by its troupe name, and leave other
      `mcp__troupe__` names alone. Verify a test where a run with `wait` and `Delete` reports `wait` and
      `mcp__troupe__Delete`.
- [x] 6.3 The resumed start: records before `system/init` are held, `init` goes out at `resume.seq`, then the SDK's
      `tool_result` for the resumed call. Claude Code's replayed `tool_result` record maps to no event and no warning.
      `command_lifecycle` and `attachment` get one `debug` log each. Verify with a unit test built from the spike's
      resumed stream, and one built from its two-pause stream pinning what the second resume reports (design D11).
- [x] 6.4 Cost per part: `costUsd` is `total_cost_usd` minus the conversation's carried `costUsd`, floored at 0 with a
      `log` warning when negative. Verify unit tests for a first part, a resumed part (0.05 − 0.025) and a negative
      difference.

## 7. Keeping and restoring the session (design D5, D6, D7)

- [x] 7.1 At a pause, read the session file named by the pause record (refusing a path that doesn't end
      `<session-id>.jsonl`), write the conversation with `conversation.write` (`sessionId`, `claudeCodeVersion`,
      `costUsd`, `session` lines as text), and remove the session file from Claude Code's config directory. Verify
      with the stand-in: the conversation holds the lines byte for byte, and the config directory holds no session.
- [x] 7.2 A run offered pausing tools that ends `ok` or `error` without pausing, or is cancelled, or loses troupe's
      input, removes its session file before the runner exits, and writes no conversation. Verify a test for each of
      the three.
- [x] 7.3 On `resume`: read the conversation (refusing another runner's, or another format's, with
      `runner.invalid-params` before Claude Code starts), restore `<private>/session/<id>.jsonl`, and start with
      `--resume <path>`, empty stdin and the same `--max-budget-usd`. Verify unit tests for the argv and stdin, the
      refusals, and that a second pause reads the appended file.

## 8. The stand-in claude and conformance (design D12)

- [x] 8.1 Give the stand-in `claude` a defer mode. It runs the PreToolUse hook from the settings it's given (exec form,
      the real input shape), writes a session file at the `transcript_path` it gives the hook, and writes a deferred
      result. With `--resume <path>` it reads that file, runs the hook, calls the MCP server, appends to the file and
      writes the resumed lines. Verify its own tests and that no stand-in process outlives a test (`pgrep` check).
- [x] 8.2 Run the conformance suite against the runner with the stand-in in defer mode. Verify every check passes,
      resume checks included.

## 9. Fixtures (spec: "Fixtures pair real Claude Code output…")

- [x] 9.1 Add `pause-on-wait` and `resume-after-wait` to the capture tool: through the runner's command, against a
      stand-in API that calls `wait` then answers once the result arrives, with no credential. The second fixture
      carries on the first's session. Capture both with the installed Claude Code, and verify the fixture mapping,
      replay and secrets tests pass with them. They're in `fixtures/claude-code-pausing/` (design, Testing): the
      mapping replays them with their pausing, and the stand-in replays them through the runner and its hook, in
      place of the scripted runner's replay through the host.

## 10. troupe end to end

- [x] 10.1 With the stand-in `claude` on PATH: `troupe perform` pauses a Claude Code actor mid-step (exit 4, status
      line), `troupe resume --now --reason` carries it on to its gate, the run's cost is the sum of its parts, and
      `troupe discard` while it waits leaves no session in Claude Code's config directory. Verify with the new core test.

## 11. Live test

- [x] 11.1 Add the live pausing run (spec: "The live test pauses and carries on"), skipped without
      `TROUPE_LIVE_CLAUDE_CODE=1`. Verify it's skipped in the suite, and ask the owner, through the coordinator, to run
      it once with a credential. Record the result in the PR.

## 12. Docs

- [x] 12.1 The runner's README (pausing, where the session lives, the minimum version, settingSources and hooks,
      and how two pauses in a row look in Claude Code's session, design D11) and
      `contributing/runners.md` (Claude Code's mapping table gains `tool_deferred` and the resumed start). Verify the
      docs check passes and each documented flag matches `command.py`.
- [x] 12.2 `docs/the-company/roles-and-actors.md` and `docs/stagecraft/build-a-flow.md` no longer say Claude Code
      can't pause. Verify that `grep -rn -i "claude-code. can't\|can't yet" docs` finds nothing about pausing, and that
      the docs build passes.

## 13. Integration

- [x] 13.1 With the coordinator's slot, run `uv run scripts/check.py`. Verify it passes on all gates, and that
      `pgrep -fl "python.*(fake_claude.py|while True: pass)"` finds nothing afterwards.

## Workflow follow-up

- Open the draft PR (`Closes #655`), act on Claude's review, mark it ready, archive the change on the branch, and send
  ready-to-queue to the coordinator.
- After the merge: check that #655 is closed and its card says Done, and comment on it with the PR and the archived
  change.
