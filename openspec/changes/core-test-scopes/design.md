# Design

## Context

The commit guard (`scripts/guard.py`, delivered from troupe-run/infrastructure) reads `scripts/check-paths.toml`,
matches the staged paths against each scope's `paths`, and runs `scripts/check.py --scope <name>...`. A scope's
paths are exact paths or `dir/**`, with no exclusions. check.py runs every gate, and runs the tests with
`-m "<a> or <b>"`. guard_pytest (also delivered) tags each test with the scopes whose `tests` directories hold its
file, before `-m` deselects. CI's `changes` job asks the same question with `guard.py check-scope`, and the merge
queue always runs the full check.

Core's tests are laid out like this (test-split design D2, D3a):

- `packages/troupe/tests/unit/` and `packages/troupe/tests/integration/` hold only `test_*.py` modules. The one
  exception is `unit/rehearse_actor_golden.json`, which a unit test reads.
- No module imports another test module, and core has no `conftest.py`.
- The ~70 helpers (`*_shared.py`, stand-ins, `storetesting.py`, ...) sit in `tests/` itself, on pytest's
  `pythonpath`, where other packages' suites import them too.

Collection counts on `main` at 5561c899: unit 6,284 tests, integration 1,735, out of ~13,000.

## Goals / Non-goals

**Goals:**
- A commit that changes only core test modules runs every gate and only those modules' tests (plus the flake
  campaign's selection test).
- Anything that can't be classified runs more, never less.

**Non-goals:**
- Scoping core's helpers, source, fixtures or packaging files.
- Comment-only scoping (D4).
- Any change to `guard.py` or `guard_pytest.py`.

## Decisions

### D1. One scope per core test directory, by path

`troupe_unit` covers `packages/troupe/tests/unit/**`, and `troupe_integration` covers
`packages/troupe/tests/integration/**`. Each one's `tests` is its own directory. One test outside them depends on core's test
files: `test_each_selection_pattern_matches_something_in_the_repository` in the scripts workspace suite, because the
flake campaign's selection (`scripts/flake_campaign.py`) globs them by name. That one test carries both tags in its
module, so a rename there is tested. The whole workspace suite would have cost about 110 s of test time (summed) on a
one-module change, mostly in its install-check and licence tests, which don't read core's tests. `tests/` itself (the helpers) and `tests/fixtures/` stay in no scope.

The guard can only express "this directory". Two scopes, rather than one over both directories, let a unit-only
commit skip the slow integration directory even where it can't be narrowed further (CI, D6).

check_paths_reach.py's reach check covers only package and `scripts` scopes, so these two need no entry there. Their
directories are leaves: nothing imports their modules, so no other suite reaches them.

guard_pytest's read check now applies to both directories. A test elsewhere that opens a file in them must carry the
tag, and the full run shows any that don't.

*Alternative:* list core's test modules one by one, as exact paths. Rejected: 347 entries to keep up to date, and a
new test module would run the full check until it was listed.

### D2. check.py narrows the two scopes to the changed test modules

The guard runs `check.py --scope troupe_unit` for the whole directory, and check.py narrows it further. The list of
changed files is `git diff --name-only --no-renames HEAD` (the working tree and index against `HEAD`), plus untracked
files (`git ls-files --others --exclude-standard`).

At commit time, this is the commit. The guard refuses a commit while tracked files have unstaged changes against the
index it commits. With `git commit -a` or `git commit <path>`, that index is the working tree's tracked content. So
the working tree's tracked changes are what's being committed. Untracked files can only widen the list.

For each narrowed scope, check.py keeps the changed paths under that scope's `paths`. It narrows the scope to them
only when all of these hold:

- git listed the changes;
- at least one changed path is in the scope;
- every changed path in the scope is an existing `test_*.py` file.

Otherwise it runs the whole scope and says why. That covers a clean tree, as in CI or a run by hand; a deleted or
moved module; the golden JSON; and git failing. Going wide on doubt is the safe side of "when in doubt, run
everything". It's not a fall-through to a weaker default.

On GitHub Actions (`GITHUB_ACTIONS=true`), check.py doesn't list changes at all, and runs every narrowed scope whole.
CI's checkout has no change of its own. Anything git listed there, such as a file a step wrote or a line-ending
difference on Windows, would narrow the scope by mistake.

The narrowing applies only to these two scopes, named in one constant in check.py. It's not a general key in
`check-paths.toml`, which the guard reads and refuses unknown keys in.

### D3. A pytest plugin of ours deselects the rest

`scripts/narrow_pytest.py` is loaded with `-p` like the other plugins. check.py passes it:

- `--narrow-within <scope>=<entry>` for each path a narrowed scope declares;
- `--narrow <scope>=<path>` for each test module it runs;
- `--narrow-beside <scope>` for each other requested scope, which runs whole.

In `pytest_collection_modifyitems`, after guard_pytest's `tryfirst` tagging, the plugin leaves alone a test that
carries no narrowed scope's tag. A test that carries one is kept when one of its tags is a beside scope, or when, for
a narrowed scope it carries, its file is outside that scope's entries or is one of its modules. Otherwise it's
deselected.

The rule is per scope, which the full check showed is needed. `test_hypothesis_profiles.py`, in the integration
directory, reads the unit module `test_hypothesis_profiles_unit.py`, so guard_pytest's read check requires it to carry
`troupe_unit` by hand. When a commit changes that unit module and some integration module, both scopes narrow. That
test is outside `troupe_unit`'s directory, so `troupe_unit` keeps it, although `troupe_integration` would drop it.

It reports deselected tests through `pytest_deselected`. Every xdist worker gets the same arguments and collects the
same files, so every worker deselects the same tests.

The "beside" set has to be passed explicitly. Every core test also carries every package scope's tag, because each
package scope's `tests` names `packages/troupe/tests/**`. So "keep a test that has any other tag" would keep them
all. With `--scope store_text --scope troupe_unit`, `store_text` is beside, and all of core runs.

Without `--narrow`, the plugin does nothing, so the full check and every other scope are unchanged.
`narrow_pytest.py` goes in no scope, like the other plugins every run loads (spec: the scripts scope leaves them
out).

*Alternative:* pass the narrowed files to pytest as arguments. Rejected: pytest then collects only those files, and
the other requested scopes' tests elsewhere would be lost.

### D4. Comment-only changes stay on the full check

The guard picks scopes from paths alone. A comment-only change to `packages/troupe/src/` is a path in no scope, so it
runs the full check. check.py can't scope it either. The full check without `--scope` is also what CI's coverage leg
and the merge queue run, and check.py can't tell reliably whether the commit hook started it.

A reliable test, a token-stream comparison (`tokenize`) with only `#` comments dropped and tool-steering comments
counted as changes, belongs in the guard. The owner agreed (2026-12-16), and it's filed as
troupe-run/infrastructure#593. A test here pins the current behaviour, so that change shows up when it lands.

### D5. No new docs scope

`docs/**` and `contributing/**` are scoped already. Core's `README.md` is the package's readme, read by builds
(install check, package tests) in subprocesses, which guard_pytest's read check can't see. Its `CHANGELOG.md` is
written by release-please in release commits, which change `pyproject.toml` too. Scoping either would risk a missed
test and save nothing.

### D6. PR CI narrows by these scopes; the merge queue runs everything

ci.yml's `changes` job already narrows a pull request's legs by scope. With these scopes, a pull request that changes
only core tests runs that whole core test directory on its legs: CI's checkout has no uncommitted change, so D2 goes
wide. The merge queue still runs the full check. The owner accepted this, the same as every other scope (2026-12-16).

## Risks / Trade-offs

- **A test module that depends on another test module's side effects** (a shared module-level state, a hypothesis
  database entry) would be missed when only one of the two is run. Today no module imports another, and the merge
  queue runs everything.
- **A changed test that only some other suite exercises**, such as through the flake campaign, is covered by the
  tagged selection test. Anything else that names a core test file by path goes through files in no scope
  (`quality-gates.toml`, workflows), which run the full check.
- **Narrowing by hand.** `check.py --scope troupe_unit` with uncommitted test edits narrows to them. That's the
  intended quick loop, and check.py says so.

## Measurements

Timed on this branch at 894b1306 on 2026-12-16, on the owner's Mac (6 xdist workers). Other sessions kept the
1-minute load between 30 and 38 throughout, so every figure is slower than on a quiet machine. Each scoped run
includes about 25–45 s of collecting all ~13,300 tests and the gates (ruff, mypy, import contracts, complexity,
size, bundle pins, openspec strict) before any test runs.

| Kind of commit | What runs | Tests | Wall time |
|---|---|---|---|
| Before: any change under `packages/troupe/` | full check | ~13,300 | median 510 s (#823) |
| Unit test (`test_policy.py`), through the commit guard | `--scope troupe_unit`, narrowed | 38 | 29 s |
| Integration test (`test_run_host.py`) | `--scope troupe_integration`, narrowed | 122 | 35 s |
| Unit test, on a PR's CI legs (whole scope) | `--scope troupe_unit` | 6,290 | 74 s |
| Integration test, on a PR's CI legs (whole scope) | `--scope troupe_integration` | 1,735 | 395 s |
| Docs (unchanged by this change) | `--scope docs` | 391 | 56 s |
| Comment-only core source, or source | full check | 13,325 | 772 s (tests 756 s) |

The narrowed unit run counts `test_policy.py`'s tests, the flake campaign's selection tests and the tagged
`test_hypothesis_profiles.py` test. The guard's own run of the narrowed commit (task 3.2) announced
`--scope troupe_unit`, and check.py printed `narrowing troupe_unit to packages/troupe/tests/unit/test_policy.py`.
