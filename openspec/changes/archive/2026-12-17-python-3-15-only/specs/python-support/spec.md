# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: troupe supports the current CPython release and the one before it
**Reason**: The owner decided on 2026-12-16 (#822) that troupe supports 3.15 only, with a transition period when 3.16
releases, to halve CI's runner time and its pressure on the Free plan's macOS slots.
**Migration**: None needed before 1.0. Use Python 3.15; `uv tool install` downloads it. The replacement requirement is
"troupe supports one Python version, two during a transition".
