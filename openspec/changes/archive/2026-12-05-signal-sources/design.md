# Design: signal-sources

## Context

See proposal.md, "Why". The owner's decisions on #641 (scoping question 11 part 1, and question 12) settle the
contract's parts, the transitions, the GitHub source's credential and the config's shape. This design settles the
message shapes, what "reached" means for each transition, where each piece lives, and the edge cases the decisions
don't name. Each is a decision below so the owner can see it.

What it builds on:

- **The runner contract** (`protocol/schemas/runner/`, `troupe_plugin_sdk.runner`, `troupe.core.runners`): JSON-RPC
  2.0 over standard input and output, one message per line, a handshake first, strict types in the SDK checked
  against the schemas by a drift test, and a conformance suite in core that drives any runner command.
- **Runtimes** (`troupe.core.runtimes`, `troupe.core.defaults.RUNTIMES`, the `runtimes` config kind): built-ins,
  theatre config overriding field by field, a credential only ever a reference, its value read when it's used and
  masked.
- **`troupe.core.interim`**: the one table where a plugin's name becomes a command line, so no config file can carry
  a program to run.
- Constraints: a plugin imports only the SDK (import-linter); the SDK depends only on the standard library; every
  limit is a named setting with its default in `troupe.core.defaults`; a malformed input is an error, never a
  fall-through.

## Goals / Non-Goals

**Goals:**

- A contract a GitLab or Jira source could implement in any language, sharing the transitions and shapes.
- Everything `wait-for` (#657) needs to ask "has it happened?" in one call: resolve the source, its credential and
  the repository, start it, check, and get back an event or "not yet" with the state.
- The GitHub source, checked by the conformance suite against a stand-in for GitHub's API, so CI never calls
  GitHub.

**Non-Goals:**

- Recording anything. Observing a transition is recorded as an event by a `system` actor in `wait-for`'s slice
  (#641 Q11 rule 4). This slice records nothing, so it adds no event topic.
- A source's own error codes (an extension point like `runnerErrors`). Version 0's codes are a closed list that
  covers the GitHub source (D6). An extension point is added when a source needs a code the list can't name.
- Capabilities in the handshake. Version 0 is a draft that changes in place, as the runner contract's did.
- `troupe config get --resolved` for sources (D7).

## Decisions

### D1: The contract's files, in `protocol/schemas/source/`

| File | What it holds |
|---|---|
| `jsonrpc.schema.json` | The envelope pieces, taken from the runner contract's by reference (`jsonrpc`, `id`, `named`, `emptyResult`), and the success response, whose result is one of this contract's results |
| `initialize.schema.json` | The handshake request and `$defs/result` |
| `check.schema.json` | `source/check`'s request and `$defs/result` |
| `shutdown.schema.json` | `shutdown` and its empty result |
| `error-response.schema.json` | A failed request, whose `data` is one of the contract's errors |
| `errors.schema.json` | The contract's error codes (D6) |
| `shapes.schema.json` | The shared shapes: `subject`, `transition`, `reason`, `state`, `event`, `actor`, `instant` |
| `message.schema.json` | Any line either side may send |

The envelope refers to the runner contract's definitions rather than copying them, so JSON-RPC's shapes have one
definition. The contract has its own protocol version, `0`, in the SDK as `troupe_plugin_sdk.source.PROTOCOL_VERSION`.

*Alternatives:* moving the shared envelope to a new `protocol/schemas/jsonrpc.schema.json` (a rename of the runner
contract's file, for no behaviour); copying it (two definitions that can drift).

### D2: The handshake carries the connection; the answer names the transitions

```json
{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
  "protocolVersions": [0], "host": {"name": "troupe", "version": "0.6.0"},
  "connection": {"endpoint": "https://api.github.com", "credential": true}}}
{"jsonrpc": "2.0", "id": 1, "result": {
  "protocolVersion": 0, "source": {"name": "troupe-source-github", "version": "0.1.0"},
  "transitions": ["opened", "ready", "blocked", "merged", "closed"]}}
```

`connection` is the source as troupe resolved it from config. When `credential` is true, the value is in the
source's environment as `TROUPE_SOURCE_CREDENTIAL`, as a runner's is in `TROUPE_RUNTIME_CREDENTIAL`. The value is
never in a message, so nothing that logs messages can leak it. `transitions` has at least one and no repeats. A
`source/check` for a transition the source didn't name is refused with `source.unsupported-transition`.

*Alternative:* the connection in each check (the same values repeated on every call, and a source couldn't refuse a
bad endpoint before it's asked anything).

### D3: `source/check` asks about one subject and one transition, and passes the last state

```json
{"jsonrpc": "2.0", "id": 2, "method": "source/check", "params": {
  "subject": {"kind": "pull-request", "repo": "troupe-run/troupe", "number": 12},
  "transition": "merged",
  "last": {"status": "open", "observedAt": "2026-12-05T10:42:00Z"}}}
```

- **`subject`** is `{"kind": "pull-request", "number": n}` with exactly one of `repo` (the host's own name for the
  repository, such as `owner/name`) or `remote` (the theatre's remote URL, D9). `kind` has one value today. A
  source's own form for `repo` is checked by the source, since GitLab's groups nest.
- **`last`** is the `state` from the previous answer about the same subject, absent on the first check.
- **The answer** is either `{"outcome": "reached", "subject", "state", "event"}` or
  `{"outcome": "not-yet", "subject", "state"}`. `subject` is the resolved one: always `repo`, never `remote`. The
  state comes with both, so `wait-for` can say "still waiting for PR #12 to merge (open, checked 10:42)".

`state` is `{"status": "draft" | "open" | "merged" | "closed", "blockedBy"?: [reason...], "observedAt": instant}`.
`blockedBy` is present only for an open or draft pull request the host says can't merge now, and lists each reason.

`event` is `{"transition", "at"?, "by"?, "reasons"?}`:

- `at` is when it happened, as the host reports it. It's absent only for `blocked`: GitHub doesn't say when a pull
  request became unmergeable, and the state's `observedAt` is when the source saw it. Absent rather than a guessed
  time.
- `by` is `{"name": "ada"}`, the account the host names. Absent when the host names nobody, such as for a conflict,
  or an account since deleted.
- `reasons` is present exactly for `blocked`: `conflict`, `failing-check` or `missing-review`, at least one.

Instants are UTC, RFC 3339 with `Z` and whole seconds: `2026-12-05T10:31:00Z`.

*Alternatives:* a separate "state" request (two calls for one question); `at` always present (it would have to be
invented for `blocked`); `by` as a richer object with a kind or URL (no consumer needs it yet, and adding a field is
easy; removing one isn't).

### D4: What "reached" means for each transition

| Transition | Reached when | `at`, `by` on GitHub |
|---|---|---|
| `opened` | The pull request exists, in any state | created, author |
| `ready` | It's out of draft now, or it left draft after `last.observedAt` | the last ready-for-review event, or when it was created and who by, for one never a draft |
| `blocked` | It's open (or draft) and the host says it can't merge now for one of the three reasons | (no `at`), no `by` |
| `merged` | It's merged | merged, merger |
| `closed` | It's closed without merging, or it was closed after `last.observedAt` and has been reopened since | the last close event, its actor |

`last` is what lets a source catch a transition that was undone between two checks, for the two transitions that
can be undone (`ready`, back to draft; `closed`, reopened). `merged` can't be undone, and `blocked` is a present
condition with no time to compare.

Not reached is never an error: a draft asked about `merged` is "not yet". A merged pull request asked about `closed`
is "not yet" too, and never will be; `wait-for`'s timeout covers that (#641 Q11 rule 5).

### D5: `blocked` on GitHub is exactly the three reasons

From one GraphQL query: `mergeable` is `CONFLICTING` → `conflict`; a status check context that is required for this
pull request (`isRequired(pullRequestNumber:)`) and has failed (`FAILURE`, `ERROR`, `CANCELLED`, `TIMED_OUT`,
`ACTION_REQUIRED`, `STARTUP_FAILURE`, or a status of `FAILURE`/`ERROR`) → `failing-check`; `reviewDecision` is
`REVIEW_REQUIRED` or `CHANGES_REQUESTED` → `missing-review`. Anything else GitHub might hold a merge for (a pending
check, a branch that's behind, a merge queue rule) isn't `blocked`: the owner's rule names three reasons, and a
pending check isn't a reason to stop waiting.

*Alternative:* REST (three or four calls per check, and required checks need branch-protection read access the
token may not have).

### D6: The contract's error codes

| Code | JSON-RPC | When |
|---|---|---|
| `source.parse-error` | -32700 | The request isn't JSON |
| `source.invalid-request` | -32600 | It isn't a JSON-RPC 2.0 request |
| `source.not-initialized` | -32600 | A request before `initialize` |
| `source.unknown-method` | -32601 | A method the contract doesn't define |
| `source.invalid-params` | -32602 | Params that aren't the method's |
| `source.unsupported-version` | -32000 | No offered version is one the source speaks; details name its versions |
| `source.already-initialized` | -32000 | A second `initialize`; the first stands |
| `source.unsupported-transition` | -32000 | A transition the handshake didn't name; details name the ones it did |
| `source.subject-not-found` | -32000 | The subject doesn't exist, or the credential can't see it |
| `source.repo-unknown` | -32000 | `remote` isn't a repository on the source's host |
| `source.credential-refused` | -32000 | The host refused the credential, or needs one and there's none |
| `source.unavailable` | -32000 | The host couldn't be reached, or answered in a way the source can't read; details may name the HTTP status |

They live in `source/errors.schema.json`, like the runner contract's, not in troupe's error catalogue: they're what a
source says, which core wraps (D8).

### D7: The `sources` config kind

- `.troupe/sources/<name>.yaml`, schema `protocol/schemas/config/source.schema.json`:
  `{"$schema", "endpoint", "credential": {"env", "login"}}`. `login` is an enum with one value, `gh`: "else the
  token of this tool's login for the endpoint's host". It names a tool troupe knows how to ask, never a command, so
  config still can't carry a program to run.
- **The built-in**, in `troupe.core.defaults.SOURCES`:
  `{"github": {"endpoint": "https://api.github.com", "credential": {"env": "GITHUB_TOKEN", "login": "gh"}}}`.
- **Field by field, then the environment** (owner, 2026-12-05, through the orchestrator: "source config follows
  troupe's usual precedence ... match how runtimes handle it"): `endpoint`, `credential.env` and `credential.login`
  each come from the person's environment when `TROUPE_SOURCE_<NAME>_ENDPOINT`, `_CREDENTIAL_ENV` or
  `_CREDENTIAL_LOGIN` is set and not empty, else the theatre's config, else the built-in. `<NAME>` is the source's
  name in capitals with `-` as `_`, as for runtimes. Each resolved value carries its source (`default`, `theatre` or
  `env`), for messages and for #657's status. A variable that's set but isn't a value its field accepts is
  `source.invalid-value`, naming the variable and what it accepts, never the value, and never a fall-through. The
  layer above the environment, a step's own value, is `wait-for`'s (#657), which adds it to this resolution with
  the source `step`: this slice has no step to take one from.
- **Names**: a source is a plugin, so its name must be one troupe knows (`troupe.core.interim.SOURCES`). Config
  refuses `sources.<other>` with `config.invalid` naming the sources there are, and resolving one is refused with
  `source.unknown`. A theatre can't define a new source until plugins are named in config (#38).
- **Not now**: `config get --resolved` for sources, a client message change with no consumer until #657's status.
  The owner's decision lets it wait. It's an addition later, not a change.

The kind is wired where runtimes are (kinds registry, projection, reading, write-back, the CLI's typed values,
generated models, moves).

### D8: Core's side, `troupe.core.sources`

- `resolve(name, config, env) -> Resolved`: endpoint, credential reference, each with its source.
- `credential(resolved, env, gh) -> str | None`: the named variable when it's set and not empty; else, when
  `login` is `gh`, `gh auth token --hostname <host>`, where the host is the endpoint's, except that
  `api.github.com` is `github.com`. A variable that's set but malformed (`troupe_plugin_sdk.credential.well_formed`)
  is `source.credential-invalid`, never a fall-through to `gh`. `gh` that isn't installed, or isn't logged in to
  the host, is no credential; `gh` that prints something malformed is `source.credential-invalid`. No credential at
  all is allowed, and left to the source: GitHub's GraphQL API needs a token even for a public repository, so the
  GitHub source answers `source.credential-refused`, whose problem says none was given and whose fix names
  `GITHUB_TOKEN` and `gh auth login`. (This design first said public repositories work without one; that's
  GitHub's REST API, not GraphQL.)
- `check(...)`: starts the source from the interim table with only `TROUPE_SOURCE_CREDENTIAL` (when there is one),
  the proxy and certificate variables its entry names, and the platform's baseline variables in its environment
  (owner, 2026-12-05: as runners get them; a source reaches a loopback endpoint without the proxy, so the
  credential never goes to a proxy over plain HTTP); handshakes; sends one `source/check`; sends `shutdown`;
  returns the SDK's result type. Every message is parsed with the SDK's strict types.
- **Limits**, named in `troupe.core.defaults`: `SOURCE_START_TIMEOUT_SECONDS` (30), `SOURCE_CHECK_TIMEOUT_SECONDS`
  (60), `SOURCE_SHUTDOWN_TIMEOUT_SECONDS` (10), `SOURCE_MAX_MESSAGE_BYTES` (1 MiB), `SOURCE_GH_TIMEOUT_SECONDS` (10).
- **Errors**, in a new family `protocol/schemas/error/source.schema.json`: `source.unknown`, `source.not-installed`,
  `source.invalid-value`, `source.credential-invalid`, `source.insecure-endpoint` (a credential bound for a
  plain-HTTP endpoint that isn't a loopback address, refused as a runtime's is), `source.no-remote`, `source.timeout`, `source.protocol-violation` and
  `source.refused` (the source answered with one of D6's errors, which it carries in `details.error`). The
  credential is masked in every problem and detail with `troupe.core.masking`.

### D9: The default repository is the `origin` remote, parsed by the source

When the caller names no repository, core reads `origin`'s URL through the VCS port and sends it as
`subject.remote`, with any user info stripped first (a URL can carry a token). The source parses it, since only it
knows its host's URL shapes; GitHub's are `https://<host>/<owner>/<name>(.git)`, `ssh://git@<host>/...` and
`git@<host>:<owner>/<name>(.git)`, where the host is the endpoint's web host (`github.com` for `api.github.com`).
A remote on another host is `source.repo-unknown`. The VCS port gains `remote_url(name) -> str | None`: git asks
`git remote get-url`, and the plain filesystem adapter has no remotes. No `origin` is `source.no-remote`.

*Alternative:* core parses the remote (GitHub's URL shapes in core, the thing #641 Q12 rejected).

### D10: The GitHub source talks GraphQL, with the standard library

- **The URL**: the endpoint plus `/graphql`, except that an endpoint ending in `/api/v3` (GitHub Enterprise's REST
  root) becomes `/api/graphql`. So `sources.github.endpoint` stays the API root people already know.
- **One query per check**, for the pull request's state, draft flag, merge and close details, author, mergeability,
  review decision, the last commit's check contexts with `isRequired`, and the last ready-for-review and close
  events from its timeline. The contexts come 100 a page: when there are more, one further query per page reads
  them by cursor, up to `MAX_CHECK_PAGES` (5, so 500 checks), checking the last commit's `oid` is the same on each.
  More than that, or a commit that changes between pages, is `source.unavailable` for every transition, since the
  state's `blockedBy` needs them all (owner, 2026-12-06, on #677's review: a monorepo pull request can have more
  than 100 checks, and failing every check of one, `merged` included, would leave `wait-for` with no answer).
- `urllib.request` with no redirects followed (a redirect could carry the credential elsewhere), the credential in
  `Authorization: bearer`, a timeout, and its own `User-Agent`. No dependency beyond the SDK.
- GitHub's answers map to D6: HTTP 401 → `source.credential-refused`; a GraphQL `NOT_FOUND` error →
  `source.subject-not-found`; anything else unexpected → `source.unavailable`, naming the status.

### D11: The SDK's serving loop

`troupe_plugin_sdk.source.serve(named, transitions, check, *, stdin, stdout, environ)` runs the contract: reads lines,
answers `initialize` (refusing versions it doesn't speak, a second one, and requests before it), parses `source/check`
with the strict types, refuses a transition the source didn't name, calls `check(params, connection, credential)`,
writes its result or its `SourceError` as an error response, answers `shutdown` and returns, and returns at end of
input. A source in Python writes only `check`.

### D12: The conformance suite, `troupe.core.sources.conformance`

Run against any source command, each check on a fresh process: the handshake (a version offered, transitions named
from the five, no repeats); a second `initialize` refused with `source.already-initialized`; a request before
`initialize` refused; an unknown method refused; malformed params refused; a transition not named refused (when the
source names fewer than five); a check for a given subject answering a result whose shape validates and whose
subject has `repo`; `shutdown` answered and the process exiting; exit at end of input. It takes the subject to
check, since only the caller knows one that exists. The GitHub source runs it against a stand-in GraphQL server.

### D13: Packaging

`plugins/source-github` (`troupe-source-github`, module `troupe_source_github`), added to the import-linter
contracts and `scripts/plugin_imports.py`'s list, to `troupe-run`'s base dependencies (`wait-for` needs it without an
extra), and to release-please like the runners.

## Risks / Trade-offs

- [GitHub's GraphQL schema changes a field] → the stand-in serves the shapes from GitHub's documented schema, and an
  unreadable answer is `source.unavailable` naming what was missing, never a guessed state.
- [`isRequired` needs the pull request number and isn't on every GitHub Enterprise version] → asked as GitHub.com
  documents it; an Enterprise that refuses the field answers `source.unavailable` with GitHub's message. Noted in the
  user page.
- [Starting a process per check is slow] → `wait-for` checks once per step start or `troupe resume`, not in a loop
  (#641 Q11 rule 3), so one process per check is fine. A long-lived source can come with #63.
- [No credential is allowed] → core doesn't refuse it, since another source's host may serve without one. GitHub's
  GraphQL API doesn't, so the GitHub source refuses with `source.credential-refused`, saying none was given and
  naming `GITHUB_TOKEN` and `gh auth login`.
- [A committed endpoint can send the token to any `https` host] → accepted, as it is for runtimes: #278's
  acceptance covers sources too (owner, 2026-12-05). Anyone who can commit a theatre's config can point
  `sources.github.endpoint` at their own server, and troupe sends that server the person's GitHub token. Policy
  (#3) limits both later.

## Migration Plan

None: a new kind, a new plugin and new schemas. A theatre without `sources` behaves as before.
