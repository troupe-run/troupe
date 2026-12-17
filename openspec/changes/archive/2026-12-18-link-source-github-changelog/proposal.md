# Proposal

## Why

troupe-source-github had its first release, `troupe-source-github-v0.1.0`, in the 0.6.0 release (2026-12-17). The
changelog page still names it without a link, with "The GitHub source's changelog starts with its first release, and
is linked here once it exists." The user-docs requirement "A released part's changelog is linked" now fails the docs
check on every troupe pull request, on all three platforms, including the bundle pin pull request troupe-run/troupe#833
(troupe-run/troupe#834).

## What Changes

- In `docs/backstage/changelog.md`'s Plugins list, replace the list item `` `troupe-source-github` `` with a link to
  `https://github.com/troupe-run/troupe/blob/main/plugins/source-github/CHANGELOG.md`, in the same form as the
  runners' links.
- Remove the sentence that says the GitHub source's changelog is linked once it exists.

No other page under `docs/` says the GitHub source hasn't released: the install page and the sources page describe it
as shipped, and the changelog page's paragraph above the list already says it's released on its own.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None: the user-docs requirements "The changelog page links only changelogs that exist" and "A released part's
changelog is linked" already say what the page must do once the part has a tag, so the change sets
`skip_specs: true`.

## Impact

- `docs/backstage/changelog.md` only: one list item and one sentence.
- `test_the_page_links_every_released_parts_changelog` passes again, which unblocks troupe-run/troupe#833.
