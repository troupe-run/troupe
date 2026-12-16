# Design

## Context

`scripts/python_versions.py` (run as a test inside `scripts/check.py`) treats the root `pyproject.toml`'s
`requires-python` as the one decision, and fails when any other place disagrees: the members' bounds, CI's and the
release install check's matrices, `.python-version`, ruff's and mypy's targets, the models' generator, the flake
hunt's Dockerfile, single-version workflow pins, `--python` pins in workflows and delivered files, and the README and
install page. Since #593 it also requires the bound to allow exactly two versions (`WINDOW = 2`). `scripts/on.py`
reads the supported versions from it.

The delivered files (`.github/guard-delivery.json`) pin `--python 3.14`: `.githooks/*`, `.claude/settings.json`,
`claude-review.yml`, `guard.yml`, `mutation-pr.yml`, `rerun-capacity.yml`. They're infrastructure's, and #589 moves
them. troupe's own workflows (`ci.yml`, `release.yml`, `release-install-check.yml`) pin `--python 3.14` in helper
steps and matrix both versions.

## Goals / Non-Goals

**Goals:** one supported and tested Python (3.15); a check that accepts a later transition without a code change and
still refuses drift; the docs say it; the lock moves only as the floor forces.

**Non-goals:** editing delivered files (infrastructure#589); writing the transition rule here (#589 writes it
centrally); `scripts/check.py` and `scripts/check-paths.toml` (#823 is changing them, and nothing here needs them);
dependency upgrades.

## Decisions

### D1. The window is one or two versions, not exactly one

`python_versions.problems()` accepts a bound allowing one or two minor versions and fails on three or more, naming
`pyproject.toml`, the versions, and `contributing/releasing.md` ("Supported Python versions"), which links the
central rule.

- *Exactly one, and the 3.16 change edits the constant to 2*: catches a transition left open, but the check can't
  know when a transition period ends anyway (it's a time, set in the rule), and the transition change would edit
  check code as well as the bound. The period's end is tracked where the rule says, not by the check.
- *Keep exactly two*: contradicts the owner's decision.

The owner chose this on 2026-12-16 (#822, through the coordinator). It matches infrastructure#589's own pin check,
which accepts `[S]` or `[S, S+1]`.

### D2. The docs' words follow the window

One version: `Python 3.15`. Two: `Python 3.15 to 3.16`. The check collapses each page's whitespace, so a phrase
wrapped over lines still reads whole. Every sentence that says which Python troupe needs (`troupe needs ... Python`,
in any wording or case) must hold exactly those words, followed only by a comma, a full stop or a closing bracket. So
a page left at `Python 3.15` during a transition, at a range after one, with a second stale sentence, or with more
after the version (`3.15 or later`, `3.15 - 3.16`, `3.15/3.16`, `3.15.0`) fails. A substring test would pass `Python
3.15 to 3.16` when `Python 3.15` is needed. A strict ending was chosen over a list of refused words: two review rounds
each found another way to write a range that the list missed. Its limit: what a sentence says after the comma (`Python
3.15, or 3.16 if ...`) isn't read. The README's bound sentence (`requires-python = "..."`) stays checked as today.

### D3. Windows keeps two shards

The shards came from Windows' saturated 4 workers making one Python's whole suite take 19-32 minutes (#683), not from
the number of Pythons. One Python per OS doesn't change a Windows leg's time, so the shards stay: Linux 1, macOS 1,
Windows 2 = 4 check jobs. The coverage leg's `include` (`ubuntu-latest`, `"3.15"`, `gates: true`) still merges into
the one Linux leg. `test_ci_workflow.py`'s shard-completeness test already works per Python, so it needs only its
fixtures' second version dropped.

### D4. Every pin in troupe's own workflows moves to 3.15; delivered pins wait for #589

`ci.yml`, `release.yml` and `release-install-check.yml` move their `--python 3.14` to 3.15, so they run what
`requires-python` allows. The check keeps naming a delivered pin that isn't supported (the requirement is unchanged
apart from "each October"), so on this branch it names the eight delivered files until #589's delivery lands on troupe's
main and the branch is rebased onto it. The PR isn't opened for review before then.

### D5. The lowest-version targets move to 3.15

`.python-version`, ruff `py315`, mypy `3.15`, the generator's `--target-python-version 3.15` (datamodel-codegen
supports it; the models are regenerated and any diff kept), the Dockerfile's `ARG PY=3.15`. ruff with `py315` reports
nothing new on today's tree. mypy's 3.15 target is checked in the task that makes the move.

### D6. The lock moves only where the floor forces

Edit the bounds, then `uv lock` (no `--upgrade`). Compare `uv.lock` by package against main's: the `requires-python`
header, resolution markers and wheels or forks for 3.14 only may change; no package version may. Anything else is
reset and redone.

### D7. The rule is linked, not restated

`contributing/releasing.md`'s "Supported Python versions" says troupe supports 3.15 only, where the bound is declared,
that every place follows it and the check enforces it, and links infrastructure#589's central rule for adding the next
version. The README and `openspec/config.yaml` point at that section. The link target is infrastructure's
`docs/tool-versions.md`, "Supported Python", which #589 writes.

## Risks / Trade-offs

- [Order] The branch can't pass its full check until #589 delivers → build and verify everything else now, and rebase
  once it lands; tell the coordinator.
- [Required checks] A required check naming a `Python 3.14` leg would wait forever → #589 changes the delivered
  settings; this PR waits for it (the coordinator confirms before review).
- [Release] Dropping a version is `feat!:`, so every component releases a minor version; the bundle gate (#638)
  already handles a release that touches every package.
- [Transition left open] D1 doesn't catch a transition held too long → the central rule sets the period and its end.
