# github-source Specification

## Purpose
Capability: `cap:plugins`

troupe's GitHub source: a plugin built on the plugin SDK alone that reports pull request transitions over the source
contract. It covers what each transition means on GitHub, how it finds the repository, and how it talks to GitHub's
API and its credential.

## Requirements

### Requirement: The GitHub source is a plugin on the SDK alone
The GitHub source SHALL be a plugin in `plugins/source-github` that imports nothing of troupe's but the plugin SDK,
depends on nothing else, and comes with troupe-run's base install.

#### Scenario: Its imports
- **WHEN** the import contracts are checked
- **THEN** the GitHub source imports only the plugin SDK and the standard library

### Requirement: Each transition means what GitHub shows
The GitHub source SHALL report `opened` once the pull request exists, `ready` once it's out of draft, `merged` once
it's merged and `closed` once it's closed without merging, each with GitHub's time and account. A pull request that
was never a draft SHALL be `ready` from when it was opened, by its author.

#### Scenario: Merged
- **WHEN** GitHub says pull request 12 was merged by `ada` at 10:31
- **THEN** a check for `merged` is reached, at 10:31, by `ada`

#### Scenario: Still a draft
- **WHEN** a check for `ready` finds a draft pull request that has never left draft
- **THEN** it is not yet, with the state `draft`

#### Scenario: Closed after merging
- **WHEN** a check for `closed` finds a merged pull request
- **THEN** it is not yet, with the state `merged`

### Requirement: A transition undone between checks is still reached
For `ready` and `closed`, the GitHub source SHALL report the transition reached when GitHub's timeline shows it
happened after the last state's time, even if it has since been undone: back to draft, or reopened.

#### Scenario: Ready, then back to draft
- **WHEN** the last state was `draft` at 10:00, and the pull request was marked ready at 10:05 and converted back at
  10:06
- **THEN** a check for `ready` at 10:10 is reached, at 10:05

### Requirement: Blocked means GitHub won't merge it for one of three reasons
The GitHub source SHALL report an open pull request `blocked` when it has a conflict, a required check that failed,
or a required review that's missing or has changes requested, listing each reason. A pending check, or any other
reason GitHub holds a merge, SHALL NOT be `blocked`.

#### Scenario: A failing required check
- **WHEN** a required check on the last commit failed
- **THEN** a check for `blocked` is reached with the reason `failing-check`

#### Scenario: A failing check that isn't required
- **WHEN** only a check that isn't required failed
- **THEN** a check for `blocked` is not yet

#### Scenario: A pending required check
- **WHEN** a required check is still running
- **THEN** a check for `blocked` is not yet

### Requirement: The repository is named or taken from the remote
The GitHub source SHALL take the repository from the subject's `repo` (`owner/name`), or parse it from `remote`: an
HTTPS, `ssh://` or `git@host:` URL on the endpoint's web host, with or without `.git`. A remote on any other host SHALL
be refused with `source.repo-unknown`, and a `repo` not in `owner/name` form with `source.invalid-params`.

#### Scenario: An SSH remote
- **WHEN** the subject's remote is `git@github.com:troupe-run/troupe.git`
- **THEN** the source checks `troupe-run/troupe`

#### Scenario: A remote on another host
- **WHEN** the subject's remote is `https://gitlab.com/troupe-run/troupe.git` and the endpoint is GitHub's
- **THEN** it answers `source.repo-unknown`

### Requirement: Every check on the last commit is read, up to a limit
The GitHub source SHALL read all of the last commit's checks, a page at a time, up to a named limit of pages. A commit
with more checks than that, or whose last commit changes while they're read, SHALL be `source.unavailable` for every
transition, never a state read from part of its checks.

#### Scenario: A failing required check on the second page
- **WHEN** the last commit has more than one page of checks, and a required check on the second page failed
- **THEN** a check for `blocked` is reached with the reason `failing-check`

#### Scenario: More checks than the limit reads
- **WHEN** the last commit has more checks than the limit's pages hold
- **THEN** a check for `merged` answers `source.unavailable`, naming how many checks the source reads

### Requirement: The source talks to the endpoint's GraphQL API and nowhere else
The GitHub source SHALL send its queries to the endpoint's GraphQL URL, the endpoint with `/graphql` added, or for an
endpoint ending in `/api/v3`, `/api/graphql` in its place. It SHALL send the credential only there, in the
`Authorization` header, and SHALL follow no redirect.

#### Scenario: GitHub Enterprise
- **WHEN** the endpoint is `https://ghe.example.com/api/v3`
- **THEN** the source queries `https://ghe.example.com/api/graphql`

#### Scenario: A redirect
- **WHEN** the endpoint answers with a redirect
- **THEN** the source doesn't follow it, and answers `source.unavailable`

### Requirement: GitHub's failures map to the contract's errors
The GitHub source SHALL answer HTTP 401 with `source.credential-refused`, a pull request or repository GitHub can't
find with `source.subject-not-found`, and any other answer it can't read, or no answer, with `source.unavailable`,
naming the HTTP status when there is one. It SHALL NOT guess a state from a partial answer.

#### Scenario: A refused token
- **WHEN** GitHub answers 401
- **THEN** the source answers `source.credential-refused`

#### Scenario: An answer missing a field
- **WHEN** GitHub's answer has no `isDraft`
- **THEN** the source answers `source.unavailable`, naming `isDraft`

### Requirement: The GitHub source passes the conformance suite
The GitHub source SHALL pass troupe's source conformance suite against a stand-in for GitHub's GraphQL API.

#### Scenario: The conformance suite
- **WHEN** the suite runs against the GitHub source pointed at the stand-in
- **THEN** every check passes
