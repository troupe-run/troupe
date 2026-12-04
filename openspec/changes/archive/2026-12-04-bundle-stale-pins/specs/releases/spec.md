## ADDED Requirements

### Requirement: The bundle doesn't release at pins that lag its components
No release pull request SHALL release `troupe-run` while any workspace member it ships is named bare, or pinned below
that member's version in the manifest the pull request would merge. The release workflow SHALL rebuild such a pull
request with the bundle's commits deferred, so it releases the other components and not the bundle. The deferred
commits SHALL count towards the bundle's next release.

#### Scenario: The same release pull request releases the components (#552)
- **WHEN** release-please builds a release pull request that releases `troupe` at 0.5.0 and 13 other components, and
  releases `troupe-run` because a releasable commit changed `packages/troupe-run/`, while the bundle pins each
  component at its previous release
- **THEN** the release workflow rebuilds the pull request without `troupe-run`, and it still releases the 14
  components

#### Scenario: A bundle commit while a pinning pull request is pending
- **WHEN** components have released, their pinning pull request hasn't merged, and a releasable commit changes
  `packages/troupe-run/`
- **THEN** the release pull request doesn't release `troupe-run`

#### Scenario: The pinning pull request merged
- **WHEN** the pinning pull request that moves every pin to the manifest's versions has merged, after a deferral
- **THEN** the next release pull request releases `troupe-run` at the size of the largest change since its last
  release, the deferred commits and the pinning commit included

#### Scenario: A pinning pull request with nothing deferred
- **WHEN** a pinning pull request with a `feat!` commit merges and nothing else touched the bundle
- **THEN** the next release pull request releases `troupe-run` at its next minor version, as before

### Requirement: The check refuses a release of the bundle at lagging pins
The repository's check SHALL fail when, against its base, the work adds a release section to the bundle's changelog
while any member the bundle ships is bare or pinned below its manifest version. It SHALL name each such member, its pin
and its manifest version. It SHALL pass whenever the bundle's changelog gains no release section.

#### Scenario: #552's release pull request
- **WHEN** the check runs on #552's merge against its parent
- **THEN** it fails, naming each of the 14 components with its pin and its manifest version

#### Scenario: A release pull request that releases only the bundle
- **WHEN** the check runs on a release pull request whose manifest gives each member the version the bundle pins
- **THEN** it passes

#### Scenario: Any other pull request
- **WHEN** the check runs on work that adds no release section to the bundle's changelog, whatever its pins
- **THEN** this part of the check passes

### Requirement: The deferring release config matches the main one
The repository SHALL hold a second release config that release-please runs with to defer the bundle. The check SHALL
fail unless it equals `release-please-config.json` with `troupe-run`'s entry excluding exactly its own directory,
naming each key or entry that differs, or the missing file.

#### Scenario: A setting changed in one config only
- **WHEN** `release-please-config.json` gains a key the deferring config doesn't have
- **THEN** `scripts/check.py` fails, naming the key and both files

#### Scenario: The bundle excluded in the main config while a member is bare
- **WHEN** the main config excludes the bundle's directory because a member is bare, and the deferring config is the
  same
- **THEN** this part of the check passes
