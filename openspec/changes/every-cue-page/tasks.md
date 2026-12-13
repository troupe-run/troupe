# Tasks

## 1. The page (design D1, D2, D6, D7)

- [x] 1.1 Write `docs/stagecraft/walk-through-every-cue.md`: the three files a reader saves (`writer.yaml`,
  `reviewer.yaml`, `release.yaml`, as titled blocks), the setup commands, then one section per cue, in the flow's
  order: the output and the `wait`, the question (with a wrong answer refused), the pull request (with `troupe diff`
  while it waits, and the refused resume), the agent's own wait, the gate, then discarding a second performance. Say
  what a real `wait-for` needs. Front matter `status: written`, `prerelease: true`. Verify: the front-matter, links
  and vocabulary docs tests pass (`uv run pytest packages/troupe/tests/unit -m docs -q`).

## 2. The test that runs it (design D3, D4, D5, D8)

- [x] 2.1 Add the page's name and the shown-output check to `user_docs_pages_shared.py`, and
  `packages/troupe/tests/integration/test_user_docs_every_cue_integration.py`, marked `docs`, holding the page's exact
  command list with each command's exit code. It runs every line in a
  new git repository with no `claude` on the path, `TZ=UTC`, and the GitHub GraphQL stand-in behind
  `TROUPE_SOURCE_GITHUB_ENDPOINT`. It asserts each command's exit code, that every line of each shown `text` block is
  one that command printed (ids and times masked), and that the approve lands `CHANGES.md` and `REVIEW.md`. Verify:
  the test passes. Then break the page on purpose, once each: change a shown line, add an extra command, and drop the
  refused answer. Each should fail the test, and each break is reverted.
- [x] 2.2 A unit test for the masking and the "shown lines are printed lines" check: a line that differs only in an
  id or a time matches, and a line that differs in any other word doesn't. Verify: the test passes, and it fails when
  the masks are made looser (for example, masking any word).

## 3. Links (spec: "The glossary links the every-cue page")

- [x] 3.1 Link the page from the glossary's cue, question and waiting meanings, and from `build-a-flow.md`'s
  opening, with a docs test asserting the three glossary links. Verify: the links docs test and the new assertion
  pass, and the assertion fails with one of the links removed.

## 4. Check

- [ ] 4.1 Run the full check (`uv run scripts/check.py`) with the slot. Verify: it passes, and the new docs test runs
  on Linux, macOS and Windows in CI.

## Workflow follow-up

- The docs navigation: troupe-run/website#217 places the page straight after Build a flow (coordinator decision,
  2026-12-13). It's done in a website worktree once this pull request is close to ready.
- Archive the change on the branch before the merge.
- #767 (an ask's inputs read as `None`) is fixed separately.
