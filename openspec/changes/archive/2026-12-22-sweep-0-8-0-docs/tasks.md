# Tasks

## 1. Docs

- [x] 1.1 #455: `quality-gates.md` says nightly, describes what a finished run reports, and describes `mutation-pr`'s
  once-at-ready run. Verify: no "weekly" or "hasn't completed" is left on the page; each claim matches infrastructure's
  `mutation.yml` and `scripts/mutation.json` (cron `23 3 * * *`, `budget_minutes` 240, `min_mutants` 10, `threshold`
  60, `max_new_issues` 5), troupe's `mutation-pr.yml` header, run 50608252058's `keep the issues` log, #814's body,
  and #865's comment. Done: `grep -i "weekly\|hasn't completed\|each push"` finds nothing on the page.
- [x] 1.2 #836: `releasing.md` documents the close and reopen of a pinning pull request that `main` broke. Verify: the
  "release branches" ruleset exists (`gh api repos/troupe-run/troupe/rulesets`), and #833's timeline shows the
  owner's close, reopen and auto-merge set again. Done: the ruleset is id 25004049; #833 was closed and reopened at
  21:43 on 2026-12-17 and auto-merge was set again five seconds later.
- [x] 1.3 #809: `openspec_pinned.py`'s docstring matches website's sentence. Verify: the diff with website's
  `scripts/openspec_pinned.py` docstring leaves only the lines the two repositories mean to differ in. Done: lines
  1-9 match; only website's planning-scope and port sentences differ.

## 2. Tests

- [x] 2.1 #513: the unit half's docstring describes its tests (D7, D9) and points at the integration half (D6). The
  integration half's docstring, which also claimed finding, says starting and stopping (D6). Verify: each unit test
  finds `claude` or maps an exit status, each integration test starts and stops a process, and each docstring points
  at the other half. Done: four `find_claude` tests and one `exit_code` test; three `stop` tests.
- [x] 2.2 #514: the local stage is defined once, as `runtesting.STAGE`, and the other six modules use it (owner,
  2026-12-22). Verify: `grep -rn '"allowedBy": {"setting": "allow_unenforced_local_stage"'` in core's test helpers
  and modules finds no module-level copy outside `runtesting.py` (the inline ones are #885); `test_run_queries.py`
  imports it from `runtesting`; the touched modules' tests and troupe-store-text's, which import `event_schemas`,
  pass. Done: 1150 passed.

## 3. Check

- [x] 3.1 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit lands.
  Done: dc6ccb71 landed; the check passed in 596s (14375 passed, 22 skipped).
