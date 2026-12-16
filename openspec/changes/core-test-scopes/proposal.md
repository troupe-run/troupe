# Proposal

## Why

`packages/troupe` has no scope in `scripts/check-paths.toml`, so any change there, even one test, runs the full check:
all ~13,000 tests (median 510 s). The 0.6.0 time sweep (#823, 2026-12-16) found that on `main`, 55 of 67 test-only
commits and 18 docs commits ran the full suite, and so did 98 review-nit rounds: about 25 slot-hours, plus the waits
behind the one full-check slot. Most of those commits change only test files under core's `tests/unit/` or
`tests/integration/`.

## What Changes

- **Two scopes for core's test files**: `troupe_unit`, covering `packages/troupe/tests/unit/**`, and
  `troupe_integration`, covering `packages/troupe/tests/integration/**`. Those directories hold only `test_*.py`
  modules (and one golden JSON), and nothing outside them imports those modules. Each scope runs its own directory,
  and the flake campaign's selection test, which globs core's test files by name, carries both tags.
- **A commit that changes only core test files runs only those files.** For these two scopes, `scripts/check.py`
  narrows the tests further, to the test files the uncommitted change touches. At commit time, the guard has already
  refused unstaged changes, so that list is exactly the commit. A test that carries another requested scope's tag
  still runs. Every gate still runs. When check.py can't tell what changed, nothing in the scope is uncommitted (CI,
  or a run by hand on a clean tree), or a changed path in the scope isn't an existing test module (a deleted or moved
  test, the golden JSON), it runs the whole scope instead.
- **Everything else in core still runs the full check**: `src/`, the shared test helpers in `tests/` (which every
  suite's pythonpath reaches), `tests/fixtures/`, `README.md`, `CHANGELOG.md` and `pyproject.toml`. "When in doubt,
  run everything" holds: an unscoped path, or a mix with one, runs the full check.
- **Comment-only changes to core source are not scoped**, and a test pins that they still run the full check. The
  commit guard picks scopes from paths alone, and `scripts/guard.py` is delivered from troupe-run/infrastructure. Telling
  a comment-only change apart needs the guard to read staged content, which is a follow-up there, not something this
  repository can do reliably on its own: troupe-run/infrastructure#593 (design D4).
- **Docs need no new scope.** `docs/**` and `contributing/**` are scoped already. Core's README and CHANGELOG are read
  by package builds in subprocesses, which the read check can't see, and the CHANGELOG changes only in release
  commits, which change `pyproject.toml` too (design D5).
- **Measured**: what a unit-test, integration-test, docs, comment-only and source commit each run now, before and
  after, recorded in the design and the pull request.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `check-scopes`: core's unit and integration test directories each get a scope. A scoped check for either one
  narrows to the changed test files, or runs the whole scope when it can't tell. Core's source, helpers and other
  files stay in no scope.

## Impact

- `scripts/check-paths.toml`: the scopes `troupe_unit` and `troupe_integration`.
- `scripts/check.py`: works out the changed test files for those scopes and passes them to pytest.
- New `scripts/narrow_pytest.py`, loaded with the other pytest plugins: deselects a narrowed scope's tests outside the
  changed files, after guard_pytest's directory tags. It's in no scope, like the other plugins every run loads.
- Tests in `scripts/tests/` for each kind of commit (test, docs, comment, source, unscoped path) and for the
  narrowing's wide fallbacks.
- CI: ci.yml's `changes` job already narrows a pull request's legs by scope with `guard.py check-scope`, and the merge
  queue always runs the full check. With these scopes, a pull request that changes only core tests runs that core
  test directory on its legs, whole, because CI has no uncommitted change to narrow by. The owner accepted that, the
  same as every other scope (2026-12-16; design D6).
- Unchanged: `scripts/guard.py` and `scripts/guard_pytest.py`, which are delivered; the merge queue, which runs the full
  check.
