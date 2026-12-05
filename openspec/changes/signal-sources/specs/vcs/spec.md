## ADDED Requirements

### Requirement: The VCS port reads a remote's URL
A VCS adapter SHALL give the URL of a named remote, or say there's none. The git adapter SHALL read it from git, and
the plain filesystem adapter, which has no remotes, SHALL say there's none.

#### Scenario: The git adapter's origin
- **WHEN** the git adapter is asked for `origin` in a repository whose `origin` is `git@github.com:o/r.git`
- **THEN** it gives `git@github.com:o/r.git`

#### Scenario: No such remote
- **WHEN** the git adapter is asked for `origin` in a repository with no remotes
- **THEN** it says there's none

#### Scenario: The plain filesystem adapter
- **WHEN** the plain filesystem adapter is asked for any remote
- **THEN** it says there's none
