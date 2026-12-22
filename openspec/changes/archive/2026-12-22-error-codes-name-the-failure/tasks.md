# Tasks

## 1. `usage.invalid-value` without the value (#815, `--input`)

- [x] 1.1 Make `value` optional in `protocol/schemas/error/usage.schema.json` and the package's copy, with the
  description in design D1. Verify: the schema tests and the copy-matches-protocol check pass.
- [x] 1.2 `config set`'s `path=value` with no `=` raises `usage.invalid-value` with
  `{"command": "config set", "argument": "path=value <n>"}`, problem and fix unchanged. Update the tests that named
  `config.invalid` or exit 1 for it (`test_cli_config_unit.py`, `test_config_value_echo.py`, `test_cli_config.py`).
  Verify: they pass, and assert the code, the details, exit 2 and the canary absent.
- [x] 1.3 `perform --input <x>` with no `=` raises `usage.invalid-value` with
  `{"command": "perform", "argument": "--input <n>"}`, problem and fix unchanged. Verify: a test asserts the code, the
  details with no `value`, exit 2, the canary nowhere in the error, and nothing recorded.
- [x] 1.4 Check that a unit test asserts the parser's own `usage.invalid-value` (`troupe status --limit notanumber`)
  still carries `value`: `test_cli.py`'s `test_a_value_its_type_rejects_is_an_invalid_value_naming_it` does. Verify:
  it passes.
- [x] 1.5 Update `docs/prompt-book/cli.md` (the `--input` refusal) and `contributing/runs.md`'s
  `performance.input-refused` row so neither claims the no-`=` case. Verify by reading both against specs D1.

## 2. `config.path-malformed` exits 2

- [x] 2.1 Change `config.path-malformed`'s exit in `core/error_codes.py` to `ExitCode.USAGE`. Verify: a CLI test
  asserts `troupe config unset 'a]b'` exits 2. Any test that expected 1 is updated.
- [x] 2.2 Check `contributing/config.md`'s `config.path-malformed` row and `docs/prompt-book/cli.md` for an exit code,
  and correct any. Verify by reading both.

## 3. `workspace.not-removed` for a worktree directory that can't be deleted (#817)

- [x] 3.1 Add `workspace.not-removed` to `CODES` (exit 1, meaning in design D3) and to
  `protocol/schemas/error/workspace.schema.json` and the copy, with `worktree` and `reason`. Reword `vcs.failed`'s
  meaning. Verify: the catalogue-agreement and meaning tests pass.
- [x] 3.2 `remove_worktree` in `troupe_vcs_git/worktrees.py` raises `workspace.not-removed` with
  `{"worktree": str(path), "reason": ...}`, fix unchanged. Its comment says why it's no longer `vcs.failed`. Rename and
  update `test_a_worktree_that_cant_be_deleted_is_refused_as_vcs_failed_every_time` to assert the code, the details,
  and that both tries are refused. Verify: it passes on macOS (it's skipped on Windows and as root).
- [x] 3.3 Update the unit fake in `test_run_settling_unit.py` that simulates a failed removal with `vcs.failed` to raise
  `workspace.not-removed`. Verify: the settle tests pass, and the notice they assert is unchanged.
- [x] 3.4 Add the error to `contributing/runs.md`'s code table beside the notice row. Verify by reading.

## 4. Generated docs and the full check

- [x] 4.1 Regenerate `docs/prompt-book/error-codes.md` with `uv run scripts/docs_reference.py`. Verify: the diff shows
  the three code changes and nothing else.
- [x] 4.2 Run `uv run scripts/check.py` with the slot. Verify: it passes.
- [x] 4.3 Commit as one `fix(protocol)!:` commit, with the `BREAKING CHANGE:` footer in design D4, `Closes #815` and
  `Closes #817`, and `Refs #890`. Use `git commit -s`. Verify: `git log -1` shows the footer and the sign-off.

## Workflow follow-up

- Open a draft PR, act on Claude's review, then amend the archive into the commit and lease-push.
- Mark it ready once the review is clean, and send the orchestrator the queue command once CI is green.
