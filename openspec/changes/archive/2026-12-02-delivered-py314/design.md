# Design

## Context

See proposal.md, Why. Today `scripts/python_versions.py` derives a list of files that must keep ruff's `py312` target
(python-current-minus-one design D4): every delivered `.py` file, every script a workflow runs with `python3`, and
their imports, transitively. `pyproject.toml`'s `[tool.ruff.per-file-target-version]` must match it. Six troupe
scripts are on that list only because a workflow runs them with the runner's `python3`: `queue_passed`, `check_range`,
`check_result` (ci.yml), `release_tags`, `release_notes` (release.yml), `release_check_report`
(release-install-check.yml), plus `release_config`, which two of them import.

infrastructure#455 delivers its files formatted at `py314`, calling them with a literal pin:
`uv run --quiet --no-project --python 3.14 python …` in the git hooks and `.claude/settings.json`,
`uv run --no-config --no-project --python 3.14 …` in workflows, and
`shell: uv run --no-config --no-project --python 3.14 python {0}` for claude-review's inline steps. Its pin is its own
`requires-python` lower bound.

## Goals / Non-Goals

**Goals:**
- troupe's check stays green when py314-formatted delivered files land.
- No troupe workflow step runs a script on the runner's `python3`.
- A delivered or troupe pin on a version troupe doesn't support fails troupe's check.

**Non-Goals:**
- Checking delivered workflows for `python3` (infrastructure's check does, at the source).
- Moving the CI matrix, the coverage leg or any other pin; they're already 3.14 and 3.15.

## Decisions

### D1. Delivered Python is excluded from ruff, not given a py314 target

The `.py` files in `.github/guard-delivery.json` go in `[tool.ruff] extend-exclude`, and `force-exclude = true` makes
ruff skip them even when a path names one (an editor or hook running ruff on a single file). A delivered file must stay
byte-for-byte what infrastructure delivers, and infrastructure lints and formats it with its own config. Giving them
troupe's `py314` target instead would still lint and format them under troupe's settings (line length, rule set,
ruff version), so any difference would show up as a red check in troupe for a file troupe can't edit.

mypy and the tests still read them: mypy at 3.14 parses PEP 758, and every leg runs 3.14 or 3.15.

*Alternative:* derive the exclusion at run time. Rejected: ruff reads a static `pyproject.toml`. The list is written
out and the check keeps it in step with the manifest, as it did the old per-file list.

### D2. The check replaces the 3.12 derivation

`OLD_TARGET`, `_RUNNER_PYTHON`, `old_target_files()`, `_imported_scripts()` and `_old_target_problems()` go. In their
place, `python_versions.problems()` adds:

- **Exclusions match the manifest.** Each delivered `.py` file not in `extend-exclude` is named; each `.py` entry in
  `extend-exclude` that isn't delivered is named. Non-`.py` entries (`openspec`) are left alone.
- **No per-file targets.** Any `[tool.ruff.per-file-target-version]` entry is named: every Python file troupe lints
  targets the lowest supported version, which `target-version` already checks.
- **`--python` pins.** Every `--python <value>` (space or `=`) in `.github/workflows/*.yml` and in the delivered
  files that aren't `.py` (hooks, `.claude/settings.json`, workflows) is a pin, unless its value starts with `$` or
  `"$` (`${{ matrix.python }}`, `"$PYTHON"`). Quotes around a literal are dropped. A pin that isn't `3.X` is named as
  malformed; one that isn't supported is named with the supported versions, in the same words as the
  `python-version:` pins. Each value is named once per file: a delivered workflow repeats its pin in every step.
  Delivered `.py` files aren't scanned: they build commands in strings, and what they run is the delivered callers'
  business.
- **No `python3` in troupe's workflows.** In each `.github/workflows/*.yml` not in the manifest, a line with
  `python3` as a word (a `run:` command or `shell: python3 {0}`) is named with its line number and the form to use:
  `uv run --no-config --no-project --python <lowest> scripts/<name>.py`.

### D3. troupe's steps pin the lowest supported version, literally

`uv run --no-config --no-project --python 3.14 scripts/….py`, the same literal form infrastructure delivers, so one
reading of a workflow says which Python runs. `--no-config` keeps a `uv.toml` in a pull request's checkout from
changing how uv runs (a Python download mirror, say), which #455's review found as a must-fix for the same form; the
`changes` job runs on the pull request's head. `ci.yml`'s `guard.py check-scope` step, which already ran under uv
on the checkout's default Python, takes the same form. `--no-project` keeps uv from syncing the workspace: these
scripts are standard library only (`release_tags` and `release_notes` declare empty inline dependencies, which uv
honours). uv downloads 3.14 to the runner when it isn't there. The lowest version, because it's the one every
supported range keeps longest; the pin check accepts either supported version, so the October move can land in either
order.

### D4. Where setup-uv goes

- `ci.yml`, `changes`: the push path gains its own `setup-uv` after its checkout, before `queue_passed.py`; the
  pull-request path keeps its existing one. Two steps with opposite `if:`s keep each path's order intact.
- `ci.yml`, `check`; `release.yml`, `release-tags` and `release-notes`; `release-install-check.yml`, `report`: one
  `setup-uv` after the checkout, at the same pinned SHA as every other use.
- A test fails when a job in a troupe workflow runs `uv run` before a `setup-uv` step: the release and report jobs
  run only on main or after a release, so a missing setup would otherwise first fail there.
- The report job's `python3 -c '…["body"]'` becomes `jq -r .body "$RUNNER_TEMP/issue.json"`: jq is on the runner, and
  it prints the same text with the same trailing newline.

## Risks / Trade-offs

- **[A step takes a few seconds longer]** setup-uv plus a Python download on jobs that had none. → Acceptable: these
  jobs run once per push, and the cache makes later runs faster.
- **[The `python3` scan could flag a comment]** → It names the line, and the fix is a rewording; no troupe workflow
  comment says `python3` today.
- **[Delivered files lose troupe's lint]** → infrastructure lints them at their source before delivering, which is
  where they can be fixed anyway.
