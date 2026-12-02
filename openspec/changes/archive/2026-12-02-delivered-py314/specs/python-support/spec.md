## ADDED Requirements

### Requirement: A `--python` pin names a supported version
Each literal `--python 3.X` in a workflow, or in a file delivered from troupe-run/infrastructure, SHALL name a
supported version. One that names any other version, or isn't a minor version, SHALL fail the repository's check,
naming the file, the value and the supported versions. An expression such as `${{ matrix.python }}` or `"$PYTHON"` is
not a pin. Infrastructure moves its pin first each October, so either supported version is accepted.

#### Scenario: The delivered pin is the lowest supported version
- **WHEN** a delivered git hook runs `uv run --no-project --python 3.14` while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` passes

#### Scenario: A delivered pin on a dropped version
- **WHEN** a delivered file pins `--python 3.13` while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming the file, `3.13` and the supported versions

#### Scenario: A malformed pin
- **WHEN** a workflow pins `--python 3.x`
- **THEN** `scripts/check.py` fails, naming the workflow and `3.x`

### Requirement: troupe's own workflows run no script on the runner's python3
A workflow troupe owns (one not in the delivery manifest) SHALL run its scripts with uv on a supported Python, never
with the runner's own `python3`. A troupe workflow that runs `python3` SHALL fail the repository's check, naming the
workflow and the line. Delivered workflows are checked where they're written, in troupe-run/infrastructure.

#### Scenario: A troupe workflow runs python3
- **WHEN** `.github/workflows/ci.yml` runs `python3 scripts/check_result.py`
- **THEN** `scripts/check.py` fails, naming `.github/workflows/ci.yml`, the line and the uv form to use

#### Scenario: A delivered workflow runs python3
- **WHEN** a workflow listed in `.github/guard-delivery.json` has a step with `shell: python3 {0}`
- **THEN** troupe's check doesn't name it

### Requirement: Delivered Python is linted at its source
The Python files troupe-run/infrastructure delivers SHALL be excluded from troupe's lint and format, since they're
linted and formatted where they're written. The exclusion list SHALL match the delivery manifest: a delivered `.py`
file missing from it, or a `.py` file in it that isn't delivered, SHALL fail the repository's check, naming the file.
Every other Python file troupe lints SHALL target the lowest supported version.

#### Scenario: A newly delivered file
- **WHEN** the delivery manifest gains `scripts/fresh.py` and ruff's exclusions don't list it
- **THEN** `scripts/check.py` fails, naming `scripts/fresh.py` and the exclusion list

#### Scenario: troupe's own script excluded
- **WHEN** ruff's exclusions list `scripts/on.py`, which isn't delivered
- **THEN** `scripts/check.py` fails, naming `scripts/on.py`

#### Scenario: Delivered code in 3.14-only syntax
- **WHEN** a delivered file uses PEP 758's `except A, B:`
- **THEN** troupe's lint and format leave it as delivered, and `scripts/check.py` passes
