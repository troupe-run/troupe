# Design

## Context

See proposal.md, "Why". The commit guard (`scripts/guard.py`, delivered from troupe-run/infrastructure) runs
`uv run scripts/check.py`, or `--scope <name>...`, as the pre-commit hook, and refuses the commit on any non-zero exit.
CI's legs and the merge queue run the same script on GitHub Actions. So the commit gate can change only in
`scripts/check.py`, and what it does there has to tell a local run from CI by the environment: `narrowings` already
does, with `GITHUB_ACTIONS == "true"` (core-test-scopes design D2, D6).

The tests gate is one `pytest -n auto --dist worksteal --durations=25 ...` subprocess, and `run_gates` sees only its
exit code. pytest's own plugins are loaded from `pyproject.toml`'s `addopts` (`guard_pytest`, `kinds_pytest`,
`narrow_pytest`, `shard_pytest`, ...), all in `scripts/`. Under pytest-xdist, test reports reach the controller
serialised, with `keywords` and `user_properties` kept (kinds_pytest already reads a report's keywords there).

## Goals / Non-Goals

**Goals:**
- One timing flake in a marked test doesn't refuse a local check, so it doesn't refuse a commit.
- The re-run costs seconds: only the failed marked tests, once, in one process.
- Every re-run that passes leaves a line anyone can read later, across all of a clone's worktrees.

**Non-Goals:**
- Fixing any flaky test. Each keeps its own issue.
- Changing CI, the merge queue, `guard.py`, or the flake hunt and campaign. Choosing the campaign's selection by the
  marker is a possible follow-up, not this change.
- Filing issues automatically. A commit hook doesn't write to GitHub; the refusal says what to file.
- Re-running from `pytest` run directly. Only `scripts/check.py` re-runs.

## Decisions

### D1. One marker, `timing_sensitive`, declared and checked by a new plugin

`scripts/timing_pytest.py`, loaded from `addopts` like the other plugins, registers `timing_sensitive` (so
`--strict-markers` accepts it) and holds the name and the rule in its docstring, the one place they're declared. At
collection it checks each item's `timing_sensitive` marks: no positional arguments, and only `issue`, a positive
`int` (not `bool`). A malformed one fails the collection of its module, naming the test, the argument and the
allowed form (malformed input is an error, never "unmarked"). It's checked in a wrapper of
`pytest_make_collect_report`, not in `pytest_collection_modifyitems`: a usage error raised there inside an xdist worker
surfaces only as the controller's INTERNALERROR about a crashed item, without the message, while a failed collect
report reads the same in one process and with workers, and the failure report lists it as unattributed. A whole module MAY carry it as `pytestmark` when every test in
it meets the rule; a parametrised case carries it through `pytest.param(..., marks=...)` when only that case does.

*Alternatives:* registering it in `pyproject.toml`'s `markers` (no place to validate `issue`); reusing
`pytest-rerunfailures`'s `flaky` marker (a new dependency, and it re-runs everywhere, CI included, inside the same
session, which is what the issue rules out).

### D2. The plugin writes a failure report only when the check asks

`--timing-report PATH` makes the plugin, on the controller only, write a JSON report at `pytest_sessionfinish`:
pytest's exit status, and each failed report (any phase: setup, call, teardown) with its node id, whether it's marked,
the marker's issue, and the first lines of its crash message. Which test is marked travels as a `user_properties`
entry the plugin adds in `pytest_runtest_makereport` on the process that ran the test, because a report's keywords
carry the marker's name but not its `issue`. A failed collection report is listed as unattributed. A report that
xdist makes up for a crashed worker has no such entry, so it counts as unmarked. Without the option the plugin writes
nothing, so pytest run directly and the flake hunt behave exactly as before.

### D3. When the check re-runs, and how

In `check.py`, the tests gate (and only it) passes `--timing-report <temp file>` off GitHub Actions. When it exits 1
(pytest's "tests failed"), a pure function reads the report and decides:

- **re-run** the failed node ids, when there is at least one failure, every failure is marked, nothing is
  unattributed, and the report's exit status is 1;
- **refuse at once** otherwise, naming why (an unmarked failure, a collection error, no report, a failure no test
  owns), and the check fails as it does today with pytest's exit code.

Any other exit code (2 interrupted, 3 internal error, 4 usage error, 5 no tests) never re-runs. The re-run is
`pytest -n 0 --timing-report <second file> <node id>...`: one process, so it adds no load and starts no workers, with
no `-m`, `--narrow` or `--shard`, since the node ids already select exactly what failed. Every other addopts plugin
still runs, so a re-run is checked as strictly as the first run, and hypothesis replays a failing example from the
shared database, so a real counterexample fails again. If the re-run exits 0, the gate passes, the check prints which
tests it re-ran and where they're recorded, and goes on. Otherwise the gate fails: each test that failed twice is
named, with `its marker names #<n>: add this failure there`, or with the `gh issue create -R troupe-run/troupe
--project "troupe roadmap" --title "Flaky: ..."` to file one (the roadmap rule). A re-run's new unmarked failure can't
happen (only marked tests run), but its report is read the same way, so anything else it shows fails the gate too.

A full check's tests gate also makes protocol_guard's check that every catalogued code was raised, but only when the
run passes. After a flake, the first run failed and the re-run is a run of node ids, which isn't a full run, so
neither makes it. When the re-run passes in a full check, the check says so (`the catalogued-codes check didn't run
in this check`) and that CI's full run still makes it. *Alternative:* carry the codes the first run saw into the
re-run and check the union. That couples the check to protocol_guard's internals for a check CI makes anyway.

There's no cap on how many marked tests one check re-runs: a loaded machine can flake several at once, each is
re-run once, and a real failure still fails twice. *Alternative:* a cap (say 3) that refuses at once above it. That
treats a burst of load as a real failure, which is the cost this change removes.

### D4. Local means "not GitHub Actions", in every form of the check

The re-run happens wherever `GITHUB_ACTIONS` isn't `true`: the full check, every scoped check (the commit guard's
forms), `--shard`, and `--delivery`. That's the same test `narrowings` uses, so "local" means one thing in check.py.
On GitHub Actions the tests gate's command line is unchanged: no `--timing-report`, so CI's legs and the merge queue
behave exactly as before, and a test pins that.

### D5. The record: JSON lines in the clone's shared git directory, and a command to read it

`<git common dir>/troupe-check/timing-reruns.jsonl` (`git rev-parse --git-common-dir`), appended with one line per
re-run test that passed: `time` (UTC, ISO 8601), `branch`, `commit` (HEAD's SHA; at commit time that's the parent of
the commit being made), `worktree`, `test`, `issue` (or null), `failure` (the first lines of the crash message), and
the check's `scopes`. It's text, one record per line, append-only, like troupe's own state.

- *Why there:* every worktree of the clone shares that directory, so the owner reads one file for every session's
  flakes; it's outside every working tree, so it's never committed, never makes a tree dirty, and never widens a
  narrowed scope (an untracked file in the tree would); and it outlives a removed worktree.
- *Alternatives:* a file in the working tree (dirty tree, narrowing, and lost with the worktree); `~/.cache` (not per
  clone); a GitHub comment on the marker's issue (a commit hook writing to GitHub, and nothing for a test with no
  issue).
- The line is written with one `write` call on a file opened for appending, so lines from worktrees committing at
  the same moment don't interleave.
- If the directory can't be found (no git checkout) or the line can't be written, the tests gate fails, naming the
  file and the error: a flake that passes unrecorded would hide the very thing the record is for.

`uv run scripts/timing_reruns.py` prints the record grouped by test, most re-runs first: count, last time, issue, the
branches it held, and the last failure's first line. `--since <days>` narrows it. A line that isn't a valid record is
an error naming the file and the line number. The script is in the `scripts` scope; `timing_pytest.py` isn't, like
the other plugins every run loads, so changing it runs the full check.

### D6. When a test earns the marker

Written in `contributing/testing.md`, "Timing-sensitive tests":

- **Earns it:** its result can change with the machine's load alone. It waits for a filesystem event (a watcher, a
  listener, a poll for another writer's change); it depends on how fast another process reaches a state (a child
  starting, a lease or heartbeat check, a kill or interrupt landing); or it asserts a time bound a loaded machine can
  miss (an elapsed-time limit, a short idle or wait timeout). A test named in an open `Flaky:` issue gets it with
  `issue=<n>` when that issue is filed, and loses the `issue` (or the marker) when the fix lands.
- **Doesn't:** a test with only a generous hang guard (a timeout many times the operation's time), a test on a fake or
  injected clock, and a test that fails for any reason other than load. The marker isn't a way to quieten a failing
  test: a twice-failing marked test still refuses, and CI runs it normally.

### D7. The tests marked now

Each test named by an open flaky-test issue, with that issue, and the tests a scan of the suite's waits, bounds and
watchers found that meet D6: 89 in all. #830's test carries it on the whole function, not only its 504 case: every
case builds its client with `IDLE = 0.3`, so any of them can miss it under load. A module where every test meets D6
takes `pytestmark`. Borderline tests (a 5 to 20 s bound on a sub-second operation, a fake server's close seen within 5
to 10 s) aren't marked: they need a much heavier load to miss, and a flake there earns the marker with its issue.

With an issue (10): `test_repos.py::test_a_lock_file_in_the_template_is_left_out_of_the_copy` (#561),
`test_flake_hunt.py::test_an_interrupt_stops_the_rounds_and_the_load_and_summarises_what_finished` (#559),
`test_run_queries.py::test_a_run_whose_perform_is_alive_in_another_process_is_running` (#807),
`::test_following_an_interrupted_run_returns_at_once_saying_why` (#808) and
`::test_killing_perform_while_its_run_is_followed_stops_following_within_the_lease_check` (#805),
`test_platform_watching.py::test_removing_the_watched_directory_during_a_wait_wakes_it_and_the_next_wait_names_it`
(#799), store-text `test_processes.py::test_a_refused_watch_falls_back_to_an_announced_poll_at_its_interval_and_delivers_at_next_look`
(#806), `test_ollama_client_differential.py::test_the_client_does_what_it_did_before_the_move_to_httpx2` (#830),
`test_flows_mid_step_ask.py::test_a_recommendation_that_stops_fitting_between_the_runners_check_and_troupes_fails_the_run`
(#820), `test_flows_answer.py::test_two_answers_at_once_record_one_and_refuse_the_other_not_asking` (#780).

By module (`pytestmark` where marked *whole*):

| Module | Tests | Kind |
|---|---|---|
| core `integration/test_platform_processes.py` | 8 | process timing, bounds of 5 ms to 10 s |
| core `integration/test_run_queries.py` | 4 more | following another process through the watch, `FOLLOW_BOUND` |
| core `unit/test_platform_watching.py` | 3 more | watch quiet window, `BOUND` 0.25 s |
| core `integration/test_platform_watching_integration.py` | *whole*, 5 | filesystem events, `BOUND` 0.25 s |
| core `integration/test_event_subscription.py` | *whole*, 1 | another writer's events under `BOUND` |
| core `integration/test_run_host.py` | 2 | cancel grace against a runner's process |
| core `integration/test_cli_runs.py` | 2 | kill and Ctrl-C landing in the cancel grace |
| core: `test_platform_locks.py`, `test_platform_locks_unit.py`, `test_flows_races.py`, `test_performance_lease.py`, `test_storetesting.py`, `test_config_files_integration.py`, `test_config_commands.py`, `test_run_workspaces.py`, `test_run_notices.py`, `test_ollama_host.py`, `test_claude_code_host.py` | 1 each | lock release, claim and probe waits, a 1 s announcement against a 2.5 s hold, cancel within the grace |
| store-text `integration/test_processes.py` | 6 more | watches and listeners under `BOUND`, check and poll intervals |
| store-text `unit/test_subscription_stop.py` | 2 | a stop's 0.5 to 2.5 s window |
| store-text `unit/test_processes_unit.py` | 1 | `heard.wait(2)` |
| vcs-git `integration/test_git_adapter.py` | 1 | a hung git stopped within 5 s |
| scripts `integration/test_flake_hunt.py` | 7 more | rounds overlapping, trees and load gone within 5 to 10 s, round timeouts |
| scripts `integration/test_stop_tree.py` | *whole*, 4 | trees gone within 10 s, 5 s per line |
| runner-ollama: `test_ollama_client_differential.py` (2 more), `test_ollama_client.py` (2), `test_ollama_conversation.py` (1), `test_ollama_runner.py` (4) | 9 | idle timeout 0.3 s, close within 1.2 s, cancel and preflight bounds |
| runner-openai `test_openai_runner.py` | 2 | stopped within 3 s |
| runner-anthropic `test_anthropic_runner.py` | 3 | stopped within 3 s, within the grace |
| runner-mistralrs `test_mistralrs_stopping.py` | *whole*, 5 | exit within `GRACE` 5 s |
| runner-mistralrs `test_mistralrs_live.py` | 1 | exit within the stop grace |
| runner-claude-code `test_claude_code_processes_integration.py` | 2 | child ready within 10 s, killed after the grace |

The test ids are in the pull request, and `uv run pytest -m timing_sensitive --collect-only -q` lists them.

## Risks / Trade-offs

- [A real intermittent bug in a marked test passes a local commit] → CI and the merge queue still run it with no
  re-run, and the record shows every pass that needed one, grouped by test, so a test that keeps flaking stands out.
- [Over-marking hides real regressions locally] → D6's rule, the review of each marked test, and a marker that is
  never a fix: a test that fails twice still refuses.
- [The re-run adds time to a commit] → only the failed tests, one process, usually seconds; the guard allows 1800 s.
- [A test passes alone but fails in the parallel run for a reason other than load (shared state between tests)] →
  that's an ordering bug, not a timing one; the record shows it, and CI fails it.
- [A flake in a full local check skips the catalogued-codes check] → the check says so after the re-run, and CI's
  full run still makes it, so an unraised code fails later, not never.
- [The record grows without bound] → a line is about 300 bytes; a thousand flakes is 300 KB. Deleting the file is safe.

## Migration Plan

None: nothing stored changes. Rolling back is reverting the change; the record file can be deleted.
