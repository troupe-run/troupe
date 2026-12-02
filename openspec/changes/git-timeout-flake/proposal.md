# Proposal

## Why

#613: in the merge queue for #605 (run 46871692628, ubuntu, Python 3.14), a test's `perform` child died before it
printed `STARTED`. One of its git reads (`for-each-ref`, reading the unborn branch's short name) was still running
after `GIT_TIMEOUT_SECONDS`, 10 s, so it was stopped and the command failed. The test wasn't waiting too briefly. The
production limit on one git call fired inside the code under test.

The cause is general. Every test whose code runs git through the git adapter runs under that 10 s limit: in process,
in a `perform` child and in a CLI subprocess. Nothing can raise it. The event-store design (2026-10-12) answered
"a local git call times out" with "`GIT_TIMEOUT_SECONDS` can be overridden", but the CLI and every harness build
`GitAdapter(theatre)` with the default. A user's loaded machine meets the same limit that a loaded runner did.

The test's own wait has a second problem. `Child` reads the child's first line with no bound. If a child hangs
before `STARTED` without exiting, the test blocks until the suite's 300 s stall dump. When it exits early (as here),
the assertion shows only `[]`, and its stderr is left in the captured output.

## What Changes

- **The git per-call limit becomes a hang guard, not a speed bound** (owner decision pending, see design D1): the
  recommended option raises `GIT_TIMEOUT_SECONDS` from 10 s to 60 s in production. A real hang still fails, naming
  the call and the limit. troupe already says what it's waiting on after `GIT_ANNOUNCE_AFTER_SECONDS` (1 s).
- **A test's wait for a `perform` child to start is bounded, and a miss shows the child's state.** The bound is
  longer than the git limit. If the child exits first, the test fails with its exit status and stderr. If it's still
  running at the bound, the child's own stack, dumped by the child, is in that stderr, and the test then kills it.
- A differential test: a child that never starts still fails the start wait, within the bound, with its state.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `vcs`: "Calls to git are bounded and fail clearly" says the limit is a hang guard that a loaded machine's stall
  doesn't reach, and names its default.

## Impact

- `packages/troupe-vcs-git/src/troupe_vcs_git/defaults.py` (`GIT_TIMEOUT_SECONDS`), and any test or doc that cites
  the 10 s.
- `packages/troupe/tests/run_queries_shared.py` (`Child`) and `packages/troupe/tests/perform_child.py`.
- No protocol, schema or error-code change. `command.timeout` is unchanged and its `timeoutSeconds` reports the new
  limit.
