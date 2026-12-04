# Design: the bundle doesn't release at pins that lag its components

See [proposal.md](proposal.md) for why, and the [releases delta](specs/releases/spec.md) for the behaviour.

## Context

- **release-please reads its config from the repository**, at the target branch, through the API: the action's
  `config-file` names a file on `main`, not one on the runner. A workflow can't hand it an edited config. It can name
  another committed file.
- **`exclude-paths` defers, it doesn't drop.** For a component, release-please 17.6.0 drops a commit when every file
  it changes under the component's directory is under an excluded path (`src/util/commit-exclude.ts`). A dropped
  commit is still a commit since the last release, so once the exclusion goes, the next release pull request counts
  it. The bare-member exclusion already relies on this (refuse-bare-bundle-member D2).
- **A release pull request is one commit on top of `main`**, written by release-please on
  `release-please--branches--main`, a branch only the release App can write. Its manifest is the manifest that
  merging it makes. It doesn't change the bundle's pins, but it adds a section to each released component's
  changelog.
- **A check that fails the release pull request deadlocks it.** Only the App commits there, and nothing on `main` can
  take the bundle out of it (refuse-bare-bundle-member D1, which rejected the same for bare members).
- **`scripts/check.py` already takes `--base`.** CI passes the pull request's merge commit's first parent (`main`), a
  merge group's base, or the commit before a push. Locally it's where the work left `origin/main`.
- **#552's shape:** at its merge (d5bf691c), `.release-please-manifest.json` gives every component a new minor
  version and `troupe-run` 0.5.0, while `packages/troupe-run/pyproject.toml` pins each component at the version
  before it (`troupe @ ...@troupe-v0.4.0...`). Its parent's manifest gave `troupe-run` 0.4.0.

## Goals / Non-Goals

**Goals:**
- No release pull request releases `troupe-run` while a pin is below its component's version in that pull request's
  manifest. That covers both #552's shape and a bundle commit that lands while a pinning pull request is pending.
- Nothing deadlocks, and nothing waits on a person: the components release, the pinning pull request follows, and
  the bundle releases after it, at its size.
- The pinning pull request's path is unchanged.

**Non-Goals:**
- Changing the install check, which stays the backstop for published tags.
- Releasing the bundle when only its own commits are pending while a member is bare. The existing exclusion covers
  that, and stays.
- Automating the 0.5.0 repair. It's a one-off.

## Decisions

### D1. The release workflow defers the bundle (owner, 2026-12-04)

Of three options put to the owner, the workflow defers the bundle:

- **Chosen:** a second committed config, `release-please-config.bundle-deferred.json`, differs from
  `release-please-config.json` only in that `troupe-run`'s entry has `"exclude-paths": ["packages/troupe-run"]`.
  After release-please has built the release pull request with the main config, a gate (D2) reads that pull request.
  If it releases the bundle at lagging pins, release-please runs again with the deferred config and
  `skip-github-release`, which rewrites the same pull request without the bundle.
- **Rejected: a separate release pull request for the bundle** (`separate-pull-requests` on its entry), with a
  required check that fails it while its pins lag. It doesn't deadlock, but every release would need two release pull
  requests merged, the check would need the API to see the other one, and a red bundle release pull request would be
  normal while it waited.
- **Rejected: a permanent exclusion of every bundle path but a file only the pinning step writes.** Genuine bundle
  commits (a new extra, the yearly Python bump) would then never reach its changelog or count towards its size.

The order (main config first, deferred only when needed) means a release pull request is rewritten twice only in the
case being prevented. The reverse would rewrite it twice whenever the bundle is due to release.

### D2. The gate's rule, and where it runs

`scripts/bundle_gate.py` judges a tree against a base:

- **The tree releases the bundle** when the bundle's `CHANGELOG.md` has a release heading (`## [x.y.z]` or `## x.y.z`,
  as `pin_bundle.py` reads them) that the base's doesn't. Not the manifest: `release-as` can release the version
  the manifest already gives (D5), and the changelog section is what a release always writes.
- **A pin lags** when the tree's manifest gives its component a version above the pin, or the bundle names the
  member bare. A bare member counts as lagging: the bare exclusion should keep such a bundle from releasing, so a
  release here means something else went wrong.
- **Stale** = it releases the bundle and some pin lags. The script names each lagging pin with both versions, and
  exits 1. It exits 0 when not stale, and 2 when it can't judge (a malformed file, or a base that isn't a commit).
- **Inputs come from the config, not the workspace.** The bundle's path and each component's path come from
  `release-please-config.json`'s `package-name`s, the pins from the bundle's `pyproject.toml` (`release_config.read_pin`,
  dependencies and extras), and the base's changelog from `git show <base>:<path>`. A tree is therefore five files,
  so #552's real ones can be test fixtures.

It runs in two places:

1. **The release workflow (the gate).** A `bundle-gate` job runs after the `release-please` job, even a failed one,
   which may have rewritten the pull request before failing. It finds the open release pull request's head
   (`gh pr list --head release-please--branches--main`), checks that commit out with its parent (`fetch-depth: 2`),
   and runs the script with `--base HEAD^1`. Exit 1 runs the deferred release-please step. Exit 2 fails the job. No
   open pull request means nothing to judge. It's a job of its own, not steps after release-please's, so a gate
   that can't judge fails visibly without skipping `pin-bundle`, which keys off `release-please` alone. In
   release-please's own job, a failed gate would skip `pin-bundle`, so the push that merges a release pull request
   would release components and never pin them (review of #639).
2. **`scripts/check.py` (the safety net).** It runs as a gate with check.py's `--base` (or `origin/main`'s merge
   base). On every pull request but a release pull request, the bundle's changelog doesn't gain a heading, so it
   passes. On a release pull request it fails only if the workflow's gate didn't defer, that is, if the gate broke.
   That's a real stop, not a deadlock: any fix on `main` runs the release workflow again, which rewrites the pull
   request.

### D3. The deferred config is kept in step by the check

`scripts/release_config.py` gains a problem: the deferred config must be the main config with `troupe-run`'s entry
holding `"exclude-paths": ["<its path>"]`, and nothing else different. That holds whether or not the main config
excludes it already (while a member is bare), so `pin_bundle.py`'s removal of the bare exclusion needs no second
edit. The message names each top-level key or package entry that differs, and says to copy the main config and add
the exclusion. A missing file is a problem too.

### D4. The deferring run builds pull requests only

The deferring release-please step uses `skip-github-release: true`. Releases of a merged release pull request were
made by the `release-please` job in the same run, and the deferred config must never decide what gets tagged. Its
outputs aren't used, and `pin-bundle` still keys off the `release-please` job's `releases_created`.

### D5. The 0.5.0 repair (owner, 2026-12-04)

The owner deleted the `troupe-run-v0.5.0` release and tag, and approved two exceptions to `releasing.md` for this
case only:

- `"release-as": "0.5.0"` on `troupe-run`'s entry (in both configs, by D3). #637 is `troupe-run` 0.6.0 because the
  pinning commit is `feat!`. With `release-as` it rebuilds as 0.5.0 at the pins #635 moved.
- The stale 0.5.0 section of `packages/troupe-run/CHANGELOG.md` is removed by hand, so the rebuilt 0.5.0 section is
  the only one.
- A top-level `"bootstrap-sha": "c0ccaf9fa12a9591e336de58088002df9b71ed38"`, `troupe-run-v0.4.0`'s commit (owner,
  2026-12-04). release-please 17.6.0 finds each component's last release by its GitHub release, then its tag, at the
  manifest's version. With both gone for `troupe-run` 0.5.0, it bootstraps: it reads commits back to `bootstrap-sha`,
  or to `commit-search-depth` (1000) without one, and keeps every one of them for the path it found no release for.
  Every other component found its release at #552's merge, so their commits still start there. Only `troupe-run` reads
  back to c0ccaf9f, which is on `main`'s linear history 171 commits back. Its commits since then are ee037496 (`feat!`,
  the Python 3.12/3.13 drop), a39a1bee (`chore`), d5bf691c (`chore: release main`) and 398c310a (`feat(bundle)!`). So
  the rebuilt section is an honest 0.4.0 → 0.5.0 changelog. It has both breaking footers and both features, and no
  compare link, because release-please has no previous release to compare with. `bootstrap-sha` is read only while a
  release is missing, so it does nothing once the tag exists again.

- `scripts/tests/unit/test_release_notes.py` compares every manifest version with its changelog section, and found
  none for `troupe-run` 0.5.0 once the stale one was removed. The owner chose, on 2026-12-04, a narrow exemption in
  that test alone. It skips only a component whose config entry sets `release-as` to its manifest version (a version
  being released again, whose section the release pull request hasn't written yet), and expects it to be reported as
  having no release. `release_notes.py` is unchanged, and a test shows a missing section with no `release-as`, or
  with one for another version, still fails. The exemption lapses when the follow-up removes `release-as`.

**The follow-up, after `troupe-run-v0.5.0` is released again:** a commit that removes `release-as` from both configs,
and `bootstrap-sha`, as "Forcing a version" says. It's `chore`, touches no component, and releases nothing. Until then, `release-as` would
hold every later bundle release at 0.5.0. Since the tag would then exist, release-please would skip the release, and
`release-tags` would pass while the bundle never moved. So the follow-up must land before any later bundle release.
The pull request names it, for the owner to raise.

### D6. This change's commits release nothing

Each commit touches only paths outside every component (`scripts/`, `.github/`, `openspec/`, `contributing/`, the
two root configs), apart from the changelog edit under `packages/troupe-run/`. That one is `chore`, a hidden type,
so it isn't counted. The PR lists each commit's paths against `release-please-config.json`'s package paths.

## Risks / Trade-offs

- [release-please changes how it writes the release pull request (more than one commit, another branch name)] → The
  gate's `--base HEAD^1` and branch name are pinned by the workflow test, and the safety net in `check.py` fails the
  pull request if the gate misjudges. The action is pinned to a sha, so a change arrives only through a reviewed bump.
- [Someone edits only one of the two configs] → The check fails, naming what differs (D3).
- [A pinning pull request and a component's commit land between two release runs] → Each run judges the pull request
  release-please just built, against its own parent, so the latest build is always the one judged.
- [The deferred config holds a stale `release-as` after the follow-up] → D3 keeps them identical, so the follow-up
  edits both or fails the check.

## Migration Plan

1. This pull request merges. The release workflow runs on the merge. #637 rebuilds with `release-as` as `troupe-run`
   0.5.0, its pins match its manifest, and the gate lets it through.
2. The owner merges #637. release-please tags `troupe-run-v0.5.0` again, and the install check runs on it.
3. The follow-up removes `release-as` (D5).

Rollback: revert the workflow's gate steps. The deferred config is then unused. `release-as` stays until the
follow-up.
