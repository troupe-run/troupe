# Proposal

## Why

troupe supports and tests Python 3.14 and 3.15 ("current − 1",
[#593](https://github.com/troupe-run/troupe/issues/593)). Each CI run is 9 jobs, about 125 runner-minutes, with every
OS on both versions. The org's Free plan allows 5 macOS jobs at once, so three overlapping runs fill it: 0.6.0 saw 14
merge-queue drops and 45 macOS cancellations from that. On 2026-12-16 the owner decided
([#822](https://github.com/troupe-run/troupe/issues/822)): "make 3.15 the support version, and drop everything else.
when 3.16 comes out we can have a transition period". Pre-1.0, dropping 3.14 needs no migration.

## What Changes

- **BREAKING: troupe supports Python 3.15 only.** `requires-python = ">=3.15,<3.16"` in the root and all fifteen
  workspace members (none carries a `Programming Language` classifier, so there are none to move), and `uv.lock`
  re-locked for that change alone (no upgrades).
  Installing or syncing troupe on 3.14 is refused, naming the bound.
- **CI tests 3.15 only**: one Python per OS. Windows keeps its two shards, since they were split for the leg's time
  on one Python, not for the number of Pythons (#683). The check legs go from 8 jobs to 4, and the release install
  check from 6 to 3. The coverage leg stays Linux, Python 3.15.
- **The lowest supported version is 3.15**: `.python-version`, ruff's `target-version` (`py315`), mypy's
  `python_version`, the config models' generator and the flake hunt's Dockerfile default.
- **The support rule changes from "exactly two versions" to "one version, two during a transition".** The version
  check (`scripts/python_versions.py`) accepts a bound that allows one minor version, or two while a new CPython is
  brought in, and fails on three or more, naming the rule. The rule itself is written once, centrally, in
  troupe-run/infrastructure ([infrastructure#589](https://github.com/troupe-run/infrastructure/issues/589));
  `contributing/releasing.md` says troupe supports 3.15 and links there, rather than restating it.
- **Every `--python` pin in troupe's own workflows moves to 3.15** (`ci.yml`, `release.yml`,
  `release-install-check.yml`). The delivered files' pins are infrastructure's (#589), which moves them first; this
  change's check passes only once that delivery has landed in troupe.
- **The docs say "Python 3.15"** (README and install page), and say "Python 3.X to 3.Y" only during a transition.
  The README's "run on the other supported version" passage becomes a transition-only note.
- `openspec/config.yaml`'s Python constraint, `contributing/working-on-a-pr.md`'s 3.15 example and other docs that
  named "the current release and the one before it" follow.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `python-support`: the bound allows one version, or two during a transition (replacing "the current release and
  the one before it"); the docs' wording for one version; delivered `--python` pins during and outside a transition.
- `installation`: the install page's Python versions scenario names 3.15.
- `ci-legs`: the Windows shard scenario names one Python.

## Impact

- **Files:** the 16 `pyproject.toml` files, `uv.lock`, `.python-version`, `.github/workflows/ci.yml`, `release.yml`
  and `release-install-check.yml`, `scripts/python_versions.py`, `scripts/generate_models.py` (and regenerated models
  if the output changes), `scripts/flake_hunt.Dockerfile`, their tests, the README, the install page,
  `contributing/releasing.md`, `contributing/working-on-a-pr.md`, `openspec/config.yaml`. Not `scripts/check.py` or
  `scripts/check-paths.toml` (#823 is changing them).
- **Users:** anyone on 3.14 gets a refusal naming the bound; `uv tool install` downloads 3.15 by itself.
- **CI:** 4 check legs instead of 8; the required `check` job judges them as before. Any required check that names a
  3.14 leg is infrastructure's to remove (#589).
- **Order:** infrastructure#589 delivers 3.15 pins for `.githooks/`, `.claude/settings.json` and the delivered
  workflows first. Until it lands in troupe, this change's version check names those files.
