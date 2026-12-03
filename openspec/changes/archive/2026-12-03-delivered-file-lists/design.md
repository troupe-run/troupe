# Design

## Context

See proposal.md, "Why". `.github/guard-delivery.json` is delivered with the files it lists, in the same commit, so
anything troupe works out from it at check time is always in step with the delivery. Anything troupe writes down
itself is in step only until the next delivery.

The survey of every place in troupe that lists or assumes delivered files (searching for each delivered name, the
manifest's path, and "delivered"):

| Place | What it holds | After this change |
|---|---|---|
| `pyproject.toml` `[tool.ruff] extend-exclude` | the 12 delivered `.py` files, by hand | none; check.py passes them (D1) |
| `scripts/python_versions.py` `_ruff_problems` | compares that list with the manifest | names any `.py` in the list (D2) |
| `scripts/python_versions.py` pins and `python3` checks | the manifest, read at check time | unchanged |
| `scripts/quality_gates.py` (delivered) | the manifest, read by `delivered_paths` | unchanged |
| `[tool.coverage.run]` | nothing: the coverage gate reads the manifest | unchanged |
| `test_python_versions.py` | `scripts/guard.py`, `.githooks/pre-commit` with exactly one pin, `claude-review.yml` | chosen from the manifest (D3) |
| `scripts/check_paths_reach.py` `FULL_CHECK_SCRIPTS` | `check`, `guard`, `guard_pytest` | unchanged: it names the modules every check runs, a choice troupe makes, not a delivery list |
| `scripts/check-paths.toml` `[scopes.scripts]` | troupe's own scripts | unchanged: delivered scripts are left out on purpose, so a change to one runs the full check |
| `[tool.mypy] files` | the `scripts` directory | unchanged: not a list of files (see Non-Goals) |

## Goals / Non-Goals

**Goals:**

- No list of delivered files in troupe that a delivery can make wrong.
- The Python-version tests hold for any manifest whose files keep the shapes the spec requires.

**Non-Goals:**

- mypy. Its `files` names the `scripts` directory, not delivered files, so a new delivered file needs no edit. A
  delivered file that fails troupe's strict mypy would still break main. infrastructure runs the same strict mypy at
  its source, and troupe-run/infrastructure#460 checks each target before the apply.
- Delivered files themselves.
- Preventing a delivery from breaking main. That's troupe-run/infrastructure#460.

## Decisions

### D1: check.py builds ruff's delivered exclusions from the manifest

`scripts/check.py`'s `ruff check` and `ruff format --check` gates get `--extend-exclude <path>` for each `.py` file
in the manifest, read when the gates are built. `force-exclude = true` stays in `pyproject.toml`, so the flags
apply even to files named on the command line. Paths are given as the manifest has them, relative to the repository
root, where check.py runs ruff.

Alternatives:
- **Keep the list in `pyproject.toml`, pinned by the existing test.** That's what broke main on #458: the test can
  only fail after the delivery has landed. It doesn't meet #622's outcome.
- **A glob in `extend-exclude`.** No glob tells delivered scripts from troupe's own: both live in `scripts/`.
- **Ruff reading the JSON.** Ruff has no such setting.

Cost: a bare `uv run ruff check .`, run by hand or by an editor, lints the delivered files too. Today all 12 pass
troupe's ruff and format (checked 2026-12-03 with `--no-force-exclude`). If they ever differ, the editor shows the difference, and check.py still passes.

check.py reads the manifest itself, with the standard library, as `quality_gates.delivered_paths` does. It doesn't
import that delivered function: its name and signature are infrastructure's to change, and a rename would break
check.py on delivery, the class this change removes. A missing manifest means nothing is delivered, as in
infrastructure. A manifest that can't be read, isn't JSON, or whose `files` isn't a list of strings stops the check
with a message naming the file (spec: "An unreadable delivery manifest stops the check").

### D2: pyproject's ruff exclusions may list no Python file

`python_versions._ruff_problems` stops comparing the list with the manifest. It names each `.py` entry in
`[tool.ruff] extend-exclude`: a delivered one ("check.py takes delivered files from the manifest: remove it") and
troupe's own ("remove it, so troupe's lint and format check it"). Directory entries such as `openspec` stay
allowed. `force-exclude` must still be `true`.

### D3: the Python-version tests choose delivered examples from the manifest

- The delivered Python file: the first `.py` in the manifest (the test asserts there is one).
- The delivered pinned file, for the hook tests: the first non-Python file in the manifest with a `--python 3.X`
  pin. Pinning it replaces every such pin, and the test asserts there's at least one, not exactly one.
- The delivered workflow: the first `.github/workflows/*.yml` in the manifest.

Each assertion says what the manifest must hold for the test to mean anything, so a delivery that removes the last
example fails with that message rather than passing vacuously.

### D4: proving it

A test copies the repository's manifest, adds `scripts/fresh.py`, and checks that check.py's ruff gates exclude it,
with no other edit. An integration test runs the two ruff gates' commands in a temporary repository whose manifest
lists a badly formatted `scripts/fresh.py`: both pass, and both fail on the same file when the manifest doesn't list
it.

## Risks / Trade-offs

- [A delivered file troupe's ruff disagrees with shows up in editors] → check.py, the hook and CI still pass; the
  file is fixed at its source.
- [Someone adds a delivered file to `extend-exclude` by habit] → the check names it (D2).

### D5: `scripts/check.py --delivery`, the checks infrastructure runs with a delivery overlaid

Owner decision (2026-12-03, for troupe-run/infrastructure#460): each target owns the checks infrastructure runs on
its main with a delivery written over it, through one entry point. troupe's is `uv run scripts/check.py --delivery`,
run from the repository's root on a checkout of main with the delivered files overwritten and nothing committed.

It runs, in order, stopping at the first failure with `check: <gate> failed`:

1. `ruff check` and `ruff format --check`, with D1's exclusions from the overlaid manifest.
2. `mypy scripts`: the delivered scripts and everything of troupe's that imports them (5 s).
3. pytest on the tests of check-paths.toml's `scripts` scope (`-m scripts`), in parallel: every test under
   `scripts/tests/`, unit and integration (1,019 tests, about 3 minutes locally).

Why the `scripts` scope, and not a list of the tests that read delivered files: #460 found four such integration
tests by searching for delivered paths. That's a list a new test can fall out of, and the search misses tests that
reach delivered code indirectly (`test_guard_pytest_workers.py` runs the delivered pytest plugin without naming it;
every `check` test reaches `guard.py` through an import). Every delivered `.py` file is repository tooling under
`scripts/`, and the scope already says which tests a change there needs. A new test under `scripts/tests/` is in it
without anyone listing it. The scope's name is checked against check-paths.toml when `--delivery` runs, so renaming
it stops the run rather than selecting nothing, and a run that selects no tests fails.

It leaves out what would be wrong on an uncommitted overlay or doesn't concern delivered files: the complexity and
size gates (they measure a change against a base; owner, 2026-12-03), the import contracts, coverage and the audit,
and turning the git hooks on (it changes nothing in the checkout). It reads no `GITHUB_*` variable. `--delivery`
with `--scope` or `--base` is refused, naming both flags.

Alternative: a `delivery` pytest marker on each test that reads delivered files, with a test that fails when a
file naming a manifest path isn't marked. It catches only direct mentions, so it would still miss the indirect
cases above.
