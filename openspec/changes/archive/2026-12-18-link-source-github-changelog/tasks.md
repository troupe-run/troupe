# Tasks

## 1. The page

- [x] 1.1 Before the edit, run
  `uv run pytest packages/troupe/tests/integration/test_user_docs_changelog_integration.py`. Verify: it fails,
  saying `docs/backstage/changelog.md names troupe-source-github without linking its changelog, but it has released
  (troupe-source-github-v0.1.0)`. It failed so on main 1e16da4e.
- [x] 1.2 In `docs/backstage/changelog.md`, link `troupe-source-github` to
  `https://github.com/troupe-run/troupe/blob/main/plugins/source-github/CHANGELOG.md` in the runners' form, and
  remove the sentence "The GitHub source's changelog starts with its first release, and is linked here once it
  exists." Verify: the diff is the list item and the sentence (with its blank line), and
  `plugins/source-github/CHANGELOG.md` exists on main (`git cat-file -e`).
- [x] 1.3 Search `docs/` for other wording that says the GitHub source hasn't released
  (`grep -rniE "source.?github|github source" docs/`). Verify: nothing besides the removed sentence says so:
  install.md and sources.md describe it as shipped.

## 2. Check

- [x] 2.1 The test from 1.1 passes. Verify: 1 passed.
- [x] 2.2 The user docs tests pass: `uv run pytest -m docs packages/troupe/tests`. Verify: 268 passed.
- [x] 2.3 `openspec validate link-source-github-changelog --strict` passes.
- [x] 2.4 `uv run scripts/check.py` passes, with the slot, through the commit's guard. Verify: the commit lands.
  The guard ran the scopes the commit touches, `--scope docs --scope openspec`: all gates passed in 61s. CI runs the
  full check on Linux, macOS and Windows.

## Workflow follow-up

- Archive the change in the last implementation commit once the review is clean.
- After the merge, check troupe-run/troupe#834 closed and its card says Done, and that #833 is still open.
