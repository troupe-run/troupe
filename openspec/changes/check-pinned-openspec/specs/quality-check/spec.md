## ADDED Requirements

### Requirement: The check validates OpenSpec strictly at the guard's pinned version
Every local run of `scripts/check.py`, full or scoped, SHALL run OpenSpec's strict validation of every main spec and
active change with exactly the version `.github/workflows/guard.yml` pins as `OPENSPEC_VERSION`, read from that file
on each run, and SHALL fail when the guard's openspec-strict rule would, naming each failing requirement.

#### Scenario: A requirement too long for the pinned version
- **WHEN** an active change holds a requirement that OpenSpec 2.0.0 rejects as too long, `guard.yml` pins 2.0.0,
  and the OpenSpec on PATH is a later version that accepts it
- **THEN** the check fails at the OpenSpec gate, naming the change and the requirement, before any commit is made

#### Scenario: Valid specs and changes
- **WHEN** every main spec and active change passes OpenSpec's strict validation at the pinned version
- **THEN** the OpenSpec gate passes and says which version it ran and how many items it validated

#### Scenario: A scoped commit check
- **WHEN** the guard runs `scripts/check.py --scope openspec` before a commit that stages only OpenSpec artifacts
- **THEN** the OpenSpec gate runs as it does in a full run

#### Scenario: The pin moves
- **WHEN** a delivery changes `OPENSPEC_VERSION` in `guard.yml`
- **THEN** the next run validates with the new version, with no other file changed

### Requirement: The OpenSpec gate refuses a version it can't have
When the check can't run OpenSpec at exactly the pinned version, the OpenSpec gate SHALL fail with a message that
names the pin, what went wrong and how to fix it. It SHALL never pass, skip or validate with another version.

#### Scenario: No Node and no OpenSpec at the pin
- **WHEN** the OpenSpec on PATH, if any, reports another version and `npx` isn't on PATH
- **THEN** the gate fails naming the pin and both fixes: install Node, or install OpenSpec at the pin

#### Scenario: Offline with the pin not cached
- **WHEN** `npx` can't fetch the pinned version and npm's cache doesn't hold it
- **THEN** the gate fails naming the pin, the end of npm's error, and the fix: run the check once online, or install
  OpenSpec at the pin

#### Scenario: Offline with the pin cached
- **WHEN** there's no network and npm's cache holds the pinned version
- **THEN** the gate runs the validation from the cache

#### Scenario: The run reports another version
- **WHEN** the OpenSpec that ran reports a version other than the pin
- **THEN** the gate fails naming both versions, and doesn't judge its report

### Requirement: The OpenSpec gate refuses a malformed pin
When `.github/workflows/guard.yml` is missing, can't be read, or doesn't hold exactly one `OPENSPEC_VERSION` that is
an exact version (`<major>.<minor>.<patch>`), the OpenSpec gate SHALL fail naming the file and what it found, and
that the file comes from troupe-run/infrastructure's delivery.

#### Scenario: A range instead of a version
- **WHEN** `guard.yml` sets `OPENSPEC_VERSION: ^2.0.0`
- **THEN** the gate fails naming the value and that an exact version is needed

#### Scenario: Two pins
- **WHEN** `guard.yml` sets `OPENSPEC_VERSION` twice
- **THEN** the gate fails naming the file, rather than choosing one

### Requirement: CI's legs leave the OpenSpec validation to the guard job
On GitHub Actions, `scripts/check.py` SHALL NOT run the OpenSpec gate, and SHALL print that the guard job runs the
same validation at the same pin, so the leg's log says why it didn't run.

#### Scenario: A CI leg runs the check
- **WHEN** a CI leg runs `scripts/check.py` with `GITHUB_ACTIONS=true`
- **THEN** the OpenSpec gate prints that the guard job validates OpenSpec and passes without running OpenSpec

## MODIFIED Requirements

### Requirement: Only the size gate reads OpenSpec artifacts
No gate in `scripts/check.py` but the size gate and the OpenSpec gate SHALL read a file under `openspec/`, so the
`openspec` scope's check fails only on a file's size or on OpenSpec's strict validation.

#### Scenario: A badly formatted code block in an OpenSpec artifact
- **WHEN** a Markdown file under `openspec/` holds a Python code block that ruff would reformat
- **THEN** `scripts/check.py`'s format gate passes

#### Scenario: The same block in the documentation
- **WHEN** a Markdown file under `docs/` holds the same code block
- **THEN** the format gate fails, naming the file
