# Design

## Context

`scripts/check-paths.toml` tells the commit guard, and CI through `guard.py check-scope`, what a change's paths need
from `scripts/check.py`: nothing (`[skip]`), every gate with the tests narrowed to a scope's tag (`[scopes.<name>]`), or
the full check. A scope that no test is tagged with runs every gate and no tests: pytest selects nothing, and
`check.py` treats exit 5 under a scope as "nothing to test" (spec: quality-check, "A scope with no tagged tests passes
and says so").

The check's gates are ruff lint and format, mypy, the import contracts, the complexity, size and bundle-pin gates, and
the tests. The size gate measures every file a change adds or changes except what `quality-gates.toml`'s
`[size] exclude` matches (`**/fixtures/**`, `openspec/changes/archive/**`, `uv.lock`, `**/CHANGELOG.md`), binary files
and the files infrastructure delivers. So it measures `openspec/specs/**`, `openspec/config.yaml` and the active
changes, all of which `[skip]` covers today. `openspec/**` is the only `[skip]` entry.

troupe-run/infrastructure#548 closed the same gap there (change `openspec-scope-and-test-deadlines`, design D1, D2).
This change follows it, so the three repositories (with troupe-run/website#214) read the same way.

## Goals / Non-Goals

**Goals:** a commit or pull request that changes only OpenSpec files runs the size gate; a test fails when any skip
entry covers a file the size gate measures; the docs and specs stop saying troupe skips `openspec/**`.

**Non-Goals:** changing `scripts/guard.py`, `scripts/guard_pytest.py` or `scripts/quality_gates.py` (delivered);
splitting `openspec/specs/quality-check/spec.md` (see Risks); infrastructure's or website's declarations.

## Decisions

### D1. `openspec/**` becomes a scope with no tests, and `[skip]` goes

`[scopes.openspec]` with `paths = ["openspec/**"]` and no `tests` key, as `docs` has none. guard_pytest registers the
scope as a marker and tags nothing with it, so `check.py --scope openspec` runs every gate and no tests. The guarantee
guard_pytest gave for the skip carries over: a test that reads a file under `openspec/` still fails, now naming the
`openspec` tag rather than the skip entry. `scripts/check_paths_reach.py` leaves alone a scope its analysis doesn't
cover, so the new scope needs no `tests` list.

Two test helpers tag a test with every declared scope: `reads_every_package` in
`scripts/tests/unit/test_check_paths_reach.py` (every scope but `docs`) and `reads_every_scope` in
`scripts/tests/workspace/integration/test_runner_licences_integration.py`. Neither reads `openspec/`, so both leave
`openspec` out; otherwise four tests would run on every OpenSpec-only commit (found in task 3.1's first run).

A skip for `openspec/changes/archive/**` alone can't be kept: a path can't be both skipped and in a scope, and the
active changes sit beside `archive/` under `openspec/changes/`, so no scope entry could cover them without overlapping
it. An archive commit stages the moved change and the synced spec together, so it would run the gates anyway.

Alternative: leave `openspec/**` in no group, so it runs the full check. Rejected: no test reads these files, so the
full test run would buy nothing.

### D2. The pinning test works from the tracked files

Ported from infrastructure's `test_no_file_the_size_gate_measures_is_skipped`: list the tracked text files
(`git grep -I --name-only -z -e ''`, which leaves out binary files as the size gate does), keep those the size gate
measures (not delivered, not matched by `[size] exclude`, using `quality_gates.excluded` and
`quality_gates.delivered_paths`), and fail naming each one a `[skip]` entry covers, with that entry. It reads the real
`scripts/check-paths.toml` and `quality-gates.toml`, so it fails on today's declaration and on any later skip entry that
covers a measured file. It runs `git`, so it lives in `scripts/tests/integration/`. Neither file it reads is in a scope,
so it needs no tag; `git grep` reads `openspec/` in a subprocess, which guard_pytest doesn't see, as in infrastructure.

It must be seen failing on today's declaration first (tasks 1.1–1.2), before `check-paths.toml` changes.

### D3. Which other skip paths the size gate measures

None: `openspec/**` is the only `[skip]` entry, and after D1 `[skip]` is empty. D2's test covers any later entry.

### D4. Spec requirements renamed, not removed and re-added

Two quality-check requirement names become false ("The declaration skips OpenSpec artifacts…", "No gate reads OpenSpec
artifacts"). They're renamed with RENAMED and their text changed with MODIFIED, which keeps them in place. Removing and
re-adding them would append them at the end and repeat their text in the delta. The new pinning requirement is ADDED.

## Risks / Trade-offs

- **OpenSpec-only commits and pull requests take longer.** They ran nothing; now they run ruff, mypy, the import
  contracts and the diff gates on every CI leg. Measured in task 3.1. That's the cost of catching the size failure
  before CI, which #733 asks for.
- **`openspec/specs/quality-check/spec.md` stays near its limit.** It's 48,364 bytes today; a trial archive of this
  delta leaves it at 49,131, 21 bytes under 49,152. The next change that grows it will need a split. The size gate this
  change wires in will say so at that change's archive commit, which is the point. A split issue is raised alongside
  this change (task 4.4) rather than splitting here.

## Migration Plan

None beyond merging.
