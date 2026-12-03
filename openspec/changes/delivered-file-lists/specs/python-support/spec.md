## MODIFIED Requirements

### Requirement: Delivered Python is linted at its source
The Python files troupe-run/infrastructure delivers SHALL be left out of troupe's lint and format: they're linted
where they're written. The check SHALL take them from the delivery manifest each time it runs, so a new one needs no
edit in troupe. Ruff's configured exclusions SHALL list no Python file; one that does SHALL fail the check, naming it.
Every other Python file troupe lints SHALL target the lowest supported version.

#### Scenario: A newly delivered file
- **WHEN** the delivery manifest gains `scripts/fresh.py`, and nothing else in troupe changes
- **THEN** `scripts/check.py`'s lint and format leave `scripts/fresh.py` out

#### Scenario: troupe's own script excluded
- **WHEN** ruff's configured exclusions list `scripts/on.py`, which isn't delivered
- **THEN** `scripts/check.py` fails, naming `scripts/on.py`

#### Scenario: A delivered file in the configuration's exclusions
- **WHEN** ruff's configured exclusions list `scripts/guard.py`, which is delivered
- **THEN** `scripts/check.py` fails, naming `scripts/guard.py` and saying the check takes delivered files from the
  manifest

#### Scenario: Delivered code in 3.14-only syntax
- **WHEN** a delivered file uses PEP 758's `except A, B:`
- **THEN** troupe's lint and format leave it as delivered, and `scripts/check.py` passes

## ADDED Requirements

### Requirement: An unreadable delivery manifest stops the check
When the repository's check can't read the delivery manifest, it SHALL stop before linting, naming the manifest and
saying it's written by infrastructure's delivery. It SHALL never treat a broken manifest as "nothing is delivered".

#### Scenario: A manifest that isn't JSON
- **WHEN** `.github/guard-delivery.json` isn't valid JSON
- **THEN** `scripts/check.py` stops before linting, naming `.github/guard-delivery.json`

#### Scenario: A manifest whose files isn't a list of paths
- **WHEN** `.github/guard-delivery.json`'s `files` is a string
- **THEN** `scripts/check.py` stops before linting, naming `.github/guard-delivery.json`

### Requirement: troupe's checks for a delivery have one entry point
`scripts/check.py --delivery` SHALL run the checks troupe-run/infrastructure runs on troupe's main with a delivery
written over it: lint and format with the delivered exclusions, type checks on `scripts/`, and every test of the
`scripts` scope. It SHALL use no git history, run no gate that measures against a base, and change nothing in the
checkout. It SHALL exit 0 only when every check passes, and otherwise name the check that failed.

#### Scenario: A delivery that breaks a scripts test
- **WHEN** a delivered `scripts/guard.py` breaks a test under `scripts/tests/`, and `scripts/check.py --delivery` runs
  on main with it written over the checkout
- **THEN** it exits non-zero, saying the tests failed

#### Scenario: A new test of the scripts
- **WHEN** a contributor adds a test under `scripts/tests/integration/`
- **THEN** `scripts/check.py --delivery` runs it, with no list to update

#### Scenario: Combined with a scope
- **WHEN** `scripts/check.py --delivery --scope docs` runs
- **THEN** it's refused, naming `--delivery` and `--scope`
