# source-protocol Specification

## Purpose
Capability: `cap:protocol`, `cap:plugins`

The signal source contract: how troupe asks a source that watches an outside system whether something has happened,
such as a pull request merging. It covers the handshake, the check, the shared transitions and event shapes that
sources for different hosts share, the contract's errors, troupe's side of the conversation, and the conformance
suite any source can be checked against.

## Requirements

### Requirement: The source contract is JSON Schema in the protocol directory
The source contract SHALL be published as strict JSON Schema in `protocol/schemas/source/`, one schema per message
and one for the shapes sources share. A source SHALL speak JSON-RPC 2.0 over its standard input and output, one
message per line, as a runner does.

#### Scenario: Every message validates
- **WHEN** troupe and the GitHub source exchange a handshake, a check and a shutdown
- **THEN** every line either side sends validates against `protocol/schemas/source/message.schema.json`

### Requirement: The handshake comes first and names the transitions
troupe's first message SHALL be `initialize`, offering protocol versions and the connection: the endpoint, and
whether a credential is in the source's environment. The source SHALL answer with one offered version, its name and
version, and the transitions it can emit: at least one, each one of the five, with no repeats.

#### Scenario: The GitHub source's handshake
- **WHEN** troupe offers version 0 to the GitHub source
- **THEN** it answers version 0 and the transitions `opened`, `ready`, `blocked`, `merged` and `closed`

#### Scenario: No version in common
- **WHEN** troupe offers only version 7
- **THEN** the source answers `source.unsupported-version`, naming the versions it speaks

#### Scenario: A check before the handshake
- **WHEN** a source is sent `source/check` before `initialize`
- **THEN** it answers `source.not-initialized`

#### Scenario: A second handshake
- **WHEN** a source that answered `initialize` is sent another
- **THEN** it answers `source.already-initialized`, and the first handshake stands

### Requirement: The transitions are named generically
A transition SHALL be one of `opened`, `ready` (out of draft), `blocked` (the host says it can't merge now), `merged`
and `closed` (closed without merging), so sources for different hosts share them. Any other name SHALL be refused
with `source.invalid-params`.

#### Scenario: An unknown transition
- **WHEN** a source is asked whether a pull request reached `approved`
- **THEN** it answers `source.invalid-params`

### Requirement: A check names a subject and a transition
`source/check` SHALL name a subject, a pull request by its number and exactly one of `repo` or `remote`, and a
transition, and MAY pass the last state the source reported for that subject. A transition the handshake didn't name
SHALL be refused with `source.unsupported-transition`, naming the ones it did.

#### Scenario: Both repo and remote
- **WHEN** a check's subject has both `repo` and `remote`
- **THEN** the source answers `source.invalid-params`

#### Scenario: A transition the source doesn't emit
- **WHEN** a source that named only `merged` is asked about `ready`
- **THEN** it answers `source.unsupported-transition`, naming `merged`

### Requirement: The answer is the event or not yet, with the state
A check's result SHALL be `reached`, with the event, or `not-yet`, and either way SHALL carry the subject with its
`repo` (never `remote`) and the state the source saw: `draft`, `open`, `merged` or `closed`, the reasons it can't
merge when it's blocked, and when the source looked.

#### Scenario: Not merged yet
- **WHEN** a source is asked whether an open pull request reached `merged`
- **THEN** it answers `not-yet` with the state `open` and the time it looked

#### Scenario: Asked by remote
- **WHEN** a source is asked about a subject given by `remote`
- **THEN** the result's subject has the `repo` it resolved, and no `remote`

### Requirement: An event says what happened, when, and who did it
An event SHALL name its transition, when it happened as the host reports it, and the account that did it, as the
host names it. When it happened SHALL be absent only for `blocked`, which hosts don't time. The account SHALL be
absent only when the host names nobody. A `blocked` event SHALL list its reasons.

#### Scenario: A merge
- **WHEN** a source reports that a pull request merged
- **THEN** the event has `merged`, the time it merged and the account that merged it

#### Scenario: A conflict
- **WHEN** a source reports that a pull request is blocked by a conflict
- **THEN** the event has `blocked` and the reason `conflict`, and no time

### Requirement: Blocked reasons are a closed list
A `blocked` event's reasons, and a state's, SHALL each be one of `conflict`, `failing-check` (a required check
failed) and `missing-review` (a required review is missing), at least one, with no repeats.

#### Scenario: Two reasons
- **WHEN** a pull request has a conflict and a failing required check
- **THEN** the source reports `blocked` with both reasons

### Requirement: Failures use the shared error shape
A source SHALL answer a request it can't serve with a JSON-RPC error response whose data is one of the contract's
errors, with a code from its closed list, a problem and a fix. A subject that doesn't exist SHALL be
`source.subject-not-found`, and a refused credential `source.credential-refused`.

#### Scenario: A pull request that doesn't exist
- **WHEN** a source is asked about pull request 99999 in a repository that has none
- **THEN** it answers `source.subject-not-found`

### Requirement: The credential's value is in the source's environment
When the handshake says there's a credential, its value SHALL be in the source's environment as
`TROUPE_SOURCE_CREDENTIAL`, and in no message. A source SHALL send it only to the connection's endpoint. It MAY go
through the proxy the source's environment names, except for an endpoint on the person's own machine (`localhost` or a
literal loopback address, such as `127.0.0.1` or `[::1]`), which a source SHALL reach directly, so the credential never
goes to a proxy over plain `http`.

#### Scenario: No message holds the credential
- **WHEN** troupe checks a source with a credential and the messages are captured
- **THEN** no message holds the credential's value

#### Scenario: An endpoint on the person's machine skips the proxy
- **WHEN** a source whose environment names a proxy checks an endpoint on `127.0.0.1`
- **THEN** it sends the request to the endpoint directly, and nothing to the proxy

### Requirement: A source exits when its input closes and after shutdown
A source SHALL answer `shutdown` and exit, and SHALL exit when its standard input closes.

#### Scenario: Input closes
- **WHEN** troupe closes a source's standard input after the handshake
- **THEN** the source exits

### Requirement: Version 0 is the draft source contract
The source contract's version 0 SHALL be a draft that changes in place, with no compatibility promise, until troupe
commits to version 1.

#### Scenario: The version troupe offers
- **WHEN** troupe starts a source
- **THEN** it offers exactly version 0

### Requirement: troupe checks a source in one call
troupe SHALL check a source by starting its plugin, handshaking, sending one check and shutting it down. The source's
environment SHALL hold the credential when there is one and the proxy and certificate variables troupe's entry for
it names, and nothing else of the person's. Each step SHALL be
bounded by a named limit, and a source that passes one SHALL be stopped and refused with `source.timeout`.

#### Scenario: A source that never answers
- **WHEN** a source reads its input and never answers the check
- **THEN** troupe stops it and refuses with `source.timeout`, naming the check and the limit

### Requirement: troupe refuses a source that breaks the contract
A message from a source that isn't one the contract allows, or a result that doesn't validate, SHALL be refused with
`source.protocol-violation`, naming what was wrong. A source's error answer SHALL be refused with `source.refused`,
carrying the source's error.

#### Scenario: A malformed result
- **WHEN** a source answers a check with a result that has no state
- **THEN** troupe refuses with `source.protocol-violation`, naming `state`

#### Scenario: A source's error answer
- **WHEN** a source answers `source.subject-not-found`
- **THEN** troupe refuses with `source.refused`, carrying that error

### Requirement: Any source can be checked for conformance
troupe SHALL provide a conformance suite that runs against any source command and a subject that exists, checking
the handshake, refusing a second handshake, a check before the handshake, an unknown method, malformed params and a
transition the source doesn't emit, a check's result, shutdown, and exit at end of input.

#### Scenario: The GitHub source conforms
- **WHEN** the suite runs against the GitHub source pointed at a stand-in for GitHub's API
- **THEN** every check passes

#### Scenario: A source that answers a second handshake
- **WHEN** the suite runs against a source that answers a second `initialize` with a handshake
- **THEN** the suite fails, naming the second `initialize` and `source.already-initialized`

#### Scenario: A source that names a transition twice
- **WHEN** the suite runs against a source whose handshake names `merged` twice
- **THEN** the suite fails, naming the handshake's transitions
