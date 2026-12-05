# sources Specification

## Purpose
Capability: `cap:config`, `cap:plugins`

Signal sources as config: the `sources` kind, troupe's built-in GitHub source, how a theatre overrides it field by
field, how a source's credential is found from a reference without ever being stored, how the default repository is
found, and refusing a source troupe doesn't know.

## Requirements

### Requirement: A source is a named connection with an endpoint and a credential reference
A source in config SHALL have an `endpoint` and a `credential`, which holds only a reference: `env`, the name of the
variable that holds it, and `login`, a tool whose login to ask for it when the variable isn't set. `login` SHALL be
`gh`, and nothing else for now. A credential's value SHALL be refused anywhere in config.

#### Scenario: An unknown login tool
- **WHEN** a person sets `sources.github.credential.login=glab`
- **THEN** it is refused, naming the path and `gh` as the one value

#### Scenario: A variable of troupe's own
- **WHEN** a person sets `sources.github.credential.env=TROUPE_TOKEN`
- **THEN** it is refused, naming the path

### Requirement: troupe has a built-in GitHub source
troupe SHALL define one built-in source, `github`, with endpoint `https://api.github.com` and credential
`GITHUB_TOKEN`, else the `gh` login's token, in one place. A theatre with no `sources` config SHALL have it.

#### Scenario: A theatre with no sources config
- **WHEN** troupe resolves the source `github` in a theatre whose config has no `sources`
- **THEN** it has endpoint `https://api.github.com`, variable `GITHUB_TOKEN` and login `gh`, each from `default`

### Requirement: Theatre config overrides the built-in field by field
A source in the theatre's config SHALL override only the fields it sets, `endpoint`, `credential.env` and
`credential.login` each on its own, and each resolved value SHALL say whether it came from `default`, `theatre` or
`env`.

#### Scenario: GitHub Enterprise's endpoint
- **WHEN** config sets only `sources.github.endpoint=https://ghe.example.com/api/v3`
- **THEN** the source `github` has that endpoint from `theatre`, and `GITHUB_TOKEN` and `gh` from `default`

#### Scenario: Setting a source's endpoint
- **WHEN** a person sets `sources.github.endpoint=https://ghe.example.com/api/v3`
- **THEN** one change is recorded, and the value is typed by the source schema

### Requirement: The person's environment overrides a source's values
`TROUPE_SOURCE_<NAME>_ENDPOINT`, `TROUPE_SOURCE_<NAME>_CREDENTIAL_ENV` and `TROUPE_SOURCE_<NAME>_CREDENTIAL_LOGIN`,
where `<NAME>` is the source's name in capitals with `-` as `_`, SHALL override that field of the theatre's config and
the built-in, with source `env`. An unset or empty variable SHALL count as absent.

#### Scenario: The endpoint from the environment
- **WHEN** config sets `sources.github.endpoint` and `TROUPE_SOURCE_GITHUB_ENDPOINT` is `https://ghe.example/api/v3`
- **THEN** the source `github` has that endpoint, with source `env`

#### Scenario: Empty counts as unset
- **WHEN** `TROUPE_SOURCE_GITHUB_ENDPOINT` is the empty string
- **THEN** the source `github`'s endpoint is the built-in one, with source `default`

### Requirement: A malformed source variable is an error
A source variable that is set but isn't a value its field accepts SHALL be refused with `source.invalid-value`,
naming the variable and what the field accepts, and never the value. It SHALL NOT fall through.

#### Scenario: An endpoint that isn't a URL
- **WHEN** `TROUPE_SOURCE_GITHUB_ENDPOINT` is `ghe.example.com` and troupe resolves the source `github`
- **THEN** it is refused with `source.invalid-value`, naming the variable, and the error holds no part of the value

### Requirement: A source troupe doesn't know is refused
Config SHALL refuse a source whose name isn't one troupe knows, naming the sources there are, and resolving one SHALL
be refused with `source.unknown`, naming them too.

#### Scenario: Setting a GitLab source
- **WHEN** a person sets `sources.gitlab.endpoint=https://gitlab.com/api/v4`
- **THEN** it is refused, naming `sources.gitlab` and the source `github`

#### Scenario: Resolving a GitLab source
- **WHEN** troupe is asked to check the source `gitlab`
- **THEN** it is refused with `source.unknown`, naming `github`

### Requirement: A source's credential is read from its reference when it's used
troupe SHALL read a source's credential when it checks the source: the named variable when it's set and not empty,
else the token of the `login` tool's login for the endpoint's host, else none. For `api.github.com` the host SHALL be
`github.com`. A source SHALL be checked without a credential when none is found.

#### Scenario: The variable is set
- **WHEN** `GITHUB_TOKEN` is set and troupe checks the source `github`
- **THEN** the source is given that value, and `gh` isn't asked

#### Scenario: Only gh is logged in
- **WHEN** `GITHUB_TOKEN` isn't set and `gh` is logged in to `github.com`
- **THEN** the source is given the token `gh auth token --hostname github.com` prints

#### Scenario: Nothing is found
- **WHEN** `GITHUB_TOKEN` isn't set and `gh` isn't installed
- **THEN** the source is checked with no credential

### Requirement: A malformed credential is refused, never skipped
A credential variable that is set but can't be sent in a header, or a `gh` token that isn't one, SHALL be refused with
`source.credential-invalid`, naming where it came from and never its value. troupe SHALL NOT fall through to the next
place when one is malformed.

#### Scenario: A token with a line ending
- **WHEN** `GITHUB_TOKEN` holds a token followed by a newline
- **THEN** troupe refuses with `source.credential-invalid`, naming `GITHUB_TOKEN`, and doesn't ask `gh`

### Requirement: A source's credential never crosses the network unencrypted
A source with a credential whose endpoint is plain `http` to a host other than `localhost` or a literal loopback address
SHALL be refused with `source.insecure-endpoint` before the source is started, as a runtime's is.

#### Scenario: Plain http to another machine
- **WHEN** `TROUPE_SOURCE_GITHUB_ENDPOINT` is `http://ghe.example.com/api/v3` and `GITHUB_TOKEN` is set
- **THEN** troupe refuses with `source.insecure-endpoint`, and starts no source

### Requirement: A source's credential appears nowhere troupe writes
A source's credential value SHALL NOT be written to config, a message or anything troupe keeps, and SHALL be masked
in every error and notice troupe makes while checking the source.

#### Scenario: A source that echoes the credential
- **WHEN** a source's error answer holds the credential's value
- **THEN** troupe's `source.refused` error holds it masked

### Requirement: The default repository is the theatre's origin remote
When a check names no repository, troupe SHALL send the theatre's `origin` remote, with any user info removed, for
the source to resolve. A theatre with no `origin` SHALL be refused with `source.no-remote`.

#### Scenario: A remote with a token in it
- **WHEN** `origin` is `https://x:secret@github.com/troupe-run/troupe.git` and a check names no repository
- **THEN** the source is sent `https://github.com/troupe-run/troupe.git`

#### Scenario: No origin
- **WHEN** a check names no repository and the theatre has no `origin` remote
- **THEN** troupe refuses with `source.no-remote`
