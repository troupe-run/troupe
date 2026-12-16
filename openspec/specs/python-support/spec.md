# python-support Specification

## Purpose

Capability: `cap:development`

Which Python versions troupe supports, how that support is declared and enforced, and how the declaration stays
exactly in step with the versions CI tests.

## Requirements

### Requirement: The supported versions are exactly the versions CI tests
troupe SHALL support a contiguous range of Python minor versions, declared as a lower and an upper bound of the form
`>=3.X,<3.Y`. The supported versions SHALL be exactly the Python versions in CI's test matrix, no more and no fewer.

#### Scenario: The bound and the CI matrix agree
- **WHEN** the declared bound is `>=3.12,<3.14`
- **THEN** CI's test matrix lists exactly 3.12 and 3.13

#### Scenario: A version added to CI without widening the bound
- **WHEN** 3.14 is added to CI's matrix but the bound still says `<3.14`
- **THEN** `scripts/check.py` fails, naming `.github/workflows/ci.yml` and the declared bound

#### Scenario: A bound widened without adding the version to CI
- **WHEN** the bound is widened to `<3.15` but CI's matrix still lists only 3.12 and 3.13
- **THEN** `scripts/check.py` fails, naming `.github/workflows/ci.yml` and the missing 3.14

### Requirement: Every package declares the same bound
Every workspace member and the workspace root SHALL declare the same `requires-python` bound. A member that differs,
or a bound that isn't of the form `>=3.X,<3.Y`, SHALL fail the repository's check, naming the file and the expected
value.

#### Scenario: A member with a different bound
- **WHEN** `plugins/runner-scripted/pyproject.toml` says `>=3.12` and the root says `>=3.12,<3.14`
- **THEN** `scripts/check.py` fails, naming `plugins/runner-scripted/pyproject.toml` and `>=3.12,<3.14`

#### Scenario: A bound with no upper limit
- **WHEN** the root's `requires-python` is `>=3.12`
- **THEN** `scripts/check.py` fails, naming `pyproject.toml` and the form a bound must take

### Requirement: An unsupported interpreter is refused
Running or syncing troupe from source on a Python outside the declared bound SHALL be refused, with a message naming
the bound, rather than going ahead on that interpreter.

#### Scenario: Running on a newer Python
- **WHEN** a developer runs `uv run --python 3.14 scripts/check.py` while the bound is `>=3.12,<3.14`
- **THEN** the command is refused, and the message names `>=3.12, <3.14`

### Requirement: The lowest supported version is the default
With no version requested, a developer's commands SHALL run on the lowest supported version. The tools that check
code for a target version (the linter's target and the type checker's version) SHALL also target the lowest
supported version. A default or target that differs SHALL fail the repository's check, naming the file.

#### Scenario: Plain uv run
- **WHEN** a developer runs `uv run scripts/check.py` on a machine with 3.12, 3.13 and 3.15 installed
- **THEN** it runs on 3.12

#### Scenario: A default pinned above the lowest
- **WHEN** `.python-version` says `3.13` while the bound is `>=3.12,<3.14`
- **THEN** `scripts/check.py` fails, naming `.python-version` and `3.12`

### Requirement: Any supported version can be selected in one command
A developer SHALL be able to run any command on any supported version with a single command that names the version.
Each version SHALL have its own environment, so switching versions doesn't rebuild or overwrite another version's
environment. A version outside the bound SHALL be refused, and the refusal SHALL list the supported versions.

#### Scenario: Checking on another supported version
- **WHEN** the bound is `>=3.15,<3.17` and a developer runs `uv run scripts/on.py 3.16 scripts/check.py`
- **THEN** the check runs on 3.16, in an environment separate from the default one

#### Scenario: Switching back and forth
- **WHEN** the bound is `>=3.15,<3.17`, and a developer runs a command on 3.16 and then on 3.15, then on 3.16 again
- **THEN** each version's environment is still there, and neither is rebuilt for the switch

#### Scenario: Selecting an unsupported version
- **WHEN** a developer runs `uv run scripts/on.py 3.13 scripts/check.py` while the bound is `>=3.14,<3.16`
- **THEN** nothing runs, and the refusal names 3.13, lists 3.14 and 3.15, and names the bound

#### Scenario: A malformed version
- **WHEN** a developer runs `uv run scripts/on.py 3.x scripts/check.py` while the bound is `>=3.14,<3.16`
- **THEN** nothing runs, and the refusal names `3.x` and shows the form a version takes with a supported version
  (`3.15`), so the example it gives runs

### Requirement: The docs name the supported versions
The README and the user docs' install page SHALL say troupe needs `Python 3.X` when the bound allows one version, and
`Python 3.X to 3.Y`, the lowest and the highest, when it allows two. A page that says anything else, including a range
when one version is supported or one version when two are, SHALL fail the repository's check, naming the page and the
words it must hold, so moving the docs or the bound alone fails.

#### Scenario: One version
- **WHEN** the bound is `>=3.15,<3.16` and the README says troupe needs Python 3.15
- **THEN** the check passes for the README

#### Scenario: A range left behind
- **WHEN** the bound is `>=3.15,<3.16` and the README says troupe needs Python 3.14 to 3.15
- **THEN** `scripts/check.py` fails, naming `README.md` and `Python 3.15`

#### Scenario: A range wrapped over two lines
- **WHEN** the bound is `>=3.15,<3.17` and the README's sentence breaks a line between `Python 3.15 to` and `3.16`
- **THEN** the check passes for the README

#### Scenario: Words that only start with the supported version
- **WHEN** the bound is `>=3.15,<3.16` and the install page says troupe needs Python 3.15 or 3.16
- **THEN** `scripts/check.py` fails, naming `docs/opening-night/install.md` and `Python 3.15`

#### Scenario: One version left behind in a transition
- **WHEN** the bound is `>=3.15,<3.17` and the install page says troupe needs Python 3.15
- **THEN** `scripts/check.py` fails, naming `docs/opening-night/install.md` and `Python 3.15 to 3.16`

#### Scenario: The README moved alone
- **WHEN** the README says troupe needs Python 3.13 to 3.15 while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming `README.md` and `Python 3.14 to 3.15`

#### Scenario: The install page moved alone
- **WHEN** the install page says troupe needs Python 3.14 to 3.16 while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming `docs/opening-night/install.md` and `Python 3.14 to 3.15`

### Requirement: A workflow that pins one Python pins a supported one
Each workflow step that runs on one Python version (CI's coverage leg, the mutation and dependency-report jobs), and
the flake hunt's container image, SHALL name a supported version by default. One that names any other SHALL fail the
repository's check, naming the file, the version and the supported versions.

#### Scenario: A workflow pinned to a dropped version
- **WHEN** a workflow step sets `python-version: "3.13"` while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming the workflow, `3.13` and the supported versions

#### Scenario: The flake hunt's image on a dropped version
- **WHEN** `scripts/flake_hunt.Dockerfile` defaults to Python 3.13 while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming `scripts/flake_hunt.Dockerfile` and `3.13`

#### Scenario: The coverage leg on an unsupported version
- **WHEN** CI's coverage leg names Python 3.13 while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming `.github/workflows/ci.yml` and `3.13`

### Requirement: A `--python` pin names a supported version
Each literal `--python 3.X` in a workflow, or in a file delivered from troupe-run/infrastructure, SHALL name a
supported version. One that names any other version, or isn't a minor version, SHALL fail the repository's check,
naming the file, the value and the supported versions. An expression such as `${{ matrix.python }}` or `"$PYTHON"` is
not a pin. Infrastructure moves its pin first, so during a transition either supported version is accepted.

#### Scenario: The delivered pin is the lowest supported version
- **WHEN** a delivered git hook runs `uv run --no-project --python 3.14` while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` passes

#### Scenario: A delivered pin on a dropped version
- **WHEN** a delivered file pins `--python 3.13` while the bound is `>=3.14,<3.16`
- **THEN** `scripts/check.py` fails, naming the file, `3.13` and the supported versions

#### Scenario: A delivered pin left on the version just dropped
- **WHEN** a delivered file pins `--python 3.14` while the bound is `>=3.15,<3.16`
- **THEN** `scripts/check.py` fails, naming the file, `3.14` and 3.15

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

### Requirement: troupe supports one Python version, two during a transition
The declared bound SHALL allow one minor version, or two while a new CPython release is brought in, as
troupe-run/infrastructure's central rule says. A bound that allows three or more SHALL fail the repository's check,
naming `pyproject.toml`, the versions it allows and the contributing doc that links the rule. Before 1.0, dropping a
version is a breaking change like any other.

#### Scenario: Today's bound
- **WHEN** the supported version is 3.15
- **THEN** the bound is `>=3.15,<3.16`, CI tests 3.15 on Linux, macOS and Windows, and the check passes

#### Scenario: A transition
- **WHEN** 3.16 is released and the bound is widened to `>=3.15,<3.17`, with CI's matrices gaining 3.16
- **THEN** `scripts/check.py` passes

#### Scenario: Three versions
- **WHEN** the bound is widened to `>=3.15,<3.18`
- **THEN** `scripts/check.py` fails, naming `pyproject.toml`, the three versions it allows and
  `contributing/releasing.md`
