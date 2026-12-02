## ADDED Requirements

### Requirement: troupe supports the current CPython release and the one before it
The declared bound SHALL allow exactly two minor versions: the newest CPython release and the one before it ("current
− 1"). When a new CPython releases, one change SHALL add it and drop the oldest, so the bound never allows three. A
bound that allows any other number of versions SHALL fail the repository's check, naming `pyproject.toml`, the
versions it allows and where the rule is written. Before 1.0, dropping a version is a breaking change like any other.

#### Scenario: Today's bound
- **WHEN** the newest CPython release is 3.15
- **THEN** the bound is `>=3.14,<3.16`, and CI tests 3.14 and 3.15 on Linux, macOS and Windows

#### Scenario: A version added without dropping the oldest
- **WHEN** the bound is widened from `>=3.14,<3.16` to `>=3.14,<3.17` and CI's matrix gains 3.16
- **THEN** `scripts/check.py` fails, naming `pyproject.toml`, the three versions it allows and the contributing doc
  that holds the rule

#### Scenario: One version only
- **WHEN** the bound is narrowed to `>=3.15,<3.16`
- **THEN** `scripts/check.py` fails, naming `pyproject.toml` and the rule

### Requirement: The docs name the supported versions
The README and the user docs' install page SHALL say troupe needs `Python 3.X to 3.Y`, the lowest and the highest
version the bound allows. A page that says anything else SHALL fail the repository's check, naming the page and the
words it must hold, so moving the docs or the bound alone fails.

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

## MODIFIED Requirements

### Requirement: Any supported version can be selected in one command
A developer SHALL be able to run any command on any supported version with a single command that names the version.
Each version SHALL have its own environment, so switching versions doesn't rebuild or overwrite another version's
environment. A version outside the bound SHALL be refused, and the refusal SHALL list the supported versions.

#### Scenario: Checking on another supported version
- **WHEN** a developer runs `uv run scripts/on.py 3.15 scripts/check.py`
- **THEN** the check runs on 3.15, in an environment separate from the default one

#### Scenario: Switching back and forth
- **WHEN** a developer runs a command on 3.15 and then on 3.14, then on 3.15 again
- **THEN** each version's environment is still there, and neither is rebuilt for the switch

#### Scenario: Selecting an unsupported version
- **WHEN** a developer runs `uv run scripts/on.py 3.13 scripts/check.py` while the bound is `>=3.14,<3.16`
- **THEN** nothing runs, and the refusal names 3.13, lists 3.14 and 3.15, and names the bound

#### Scenario: A malformed version
- **WHEN** a developer runs `uv run scripts/on.py 3.x scripts/check.py` while the bound is `>=3.14,<3.16`
- **THEN** nothing runs, and the refusal names `3.x` and shows the form a version takes with a supported version
  (`3.15`), so the example it gives runs
