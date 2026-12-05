# Signal sources

A signal source is a plugin that watches an outside system and answers one question for troupe: has this subject
reached this transition yet? troupe's first is the GitHub source ([`plugins/source-github`](../plugins/source-github/README.md)),
for pull requests. `wait-for` ([#657](https://github.com/troupe-run/troupe/issues/657)) is what will ask it, from a
flow. This page is the contract a source speaks, how troupe runs one, and how to build one. The decisions behind it
are [#641](https://github.com/troupe-run/troupe/issues/641)'s scoping questions 11 and 12, and the design is
[signal-sources' design](../openspec/changes/archive/2026-12-05-signal-sources/design.md).

## The contract

JSON-RPC 2.0 over the source's standard input and output, one message per line, like the
[runner contract](runners.md). The schemas in [`protocol/schemas/source/`](../protocol/schemas/source/) are the source
of truth; [`troupe_plugin_sdk.source`](../packages/troupe-plugin-sdk/README.md) holds the same contract as Python types,
checked against them. Version 0 is a draft: it changes in place, with no compatibility promise, until troupe commits to
version 1.

troupe sends three requests, in order, and a source sends only their answers: no requests or notifications of its
own.

| Method | Params | Result |
|---|---|---|
| `initialize` | `protocolVersions` (troupe offers `[0]`), `host` (`name`, `version`), `connection`: the `endpoint` and `credential`, whether one is in the source's environment | `protocolVersion`, `source` (`name`, `version`), `transitions`: the ones the source can emit, at least one, each named once |
| `source/check` | `subject`, `transition`, and `last`, the state the source reported in its previous answer about the same subject (absent the first time) | `outcome` `reached` with the `event`, or `not-yet`; either way the resolved `subject` and the `state` the source saw |
| `shutdown` | `{}` | `{}`, then the source exits |

A source exits after answering `shutdown`, and when its input closes.

### The shapes sources share

[`shapes.schema.json`](../protocol/schemas/source/shapes.schema.json) holds what a GitHub source and, later, a GitLab or
Jira one share:

- **A subject** is `{"kind": "pull-request", "number": n}` with exactly one of `repo`, the host's own name for the
  repository (`owner/name` on GitHub), and `remote`, the theatre's remote URL for the source to parse, since only it
  knows its host's URL shapes. The resolved subject in an answer always has `repo`.
- **The transitions** are `opened`, `ready` (out of draft), `blocked` (the host won't merge it now), `merged` and
  `closed` (closed without merging).
- **A state** is `{"status": "draft" | "open" | "merged" | "closed", "blockedBy"?: [...], "observedAt": instant}`.
  `blockedBy` is there only for an open or draft pull request the host won't merge, listing each reason.
- **An event** is `{"transition", "at"?, "by"?, "reasons"?}`. `at` is when it happened, as the host says, and is
  absent only for `blocked`, which hosts don't time. `by` is `{"name": ...}`, absent when the host names nobody.
  `reasons` is there exactly for `blocked`: `conflict`, `failing-check` and `missing-review`, a closed list.
- **Instants** are UTC, RFC 3339 with `Z` and whole seconds: `2026-12-05T10:31:00Z`.

`last` lets a source catch the two transitions that can be undone between checks: `ready` (back to draft) and `closed`
(reopened). A source reports either as reached when the host shows it happened after `last.observedAt`. Not reached is
never an error: a merged pull request asked about `closed` is `not-yet`.

### The credential

When `connection.credential` is true, the credential is in the source's environment as `TROUPE_SOURCE_CREDENTIAL`, and
in no message. A source sends it only to the connection's endpoint, and follows no redirect that could carry it
elsewhere. It may go through the proxy the source's environment names, except to an endpoint on the person's own machine
(`localhost` or a literal loopback address, such as `127.0.0.1` or `[::1]`), which a source reaches directly, so the
credential never goes to a proxy over plain `http`.

### Errors

A source refuses a request with a JSON-RPC error response whose `data` is troupe's error shape (`code`, `problem`,
`fix`, and `details` for the codes that have them), with a code from the contract's closed list
([`errors.schema.json`](../protocol/schemas/source/errors.schema.json)). A source has no codes of its own in version 0.

| Code | When |
|---|---|
| `source.parse-error` | A line isn't JSON |
| `source.invalid-request` | A message isn't a request with an id, a method and params |
| `source.not-initialized` | A request came before `initialize` |
| `source.unknown-method` | The contract has no such method |
| `source.invalid-params` | A request's params aren't the contract's, or a `repo` isn't in the host's form |
| `source.unsupported-version` | troupe offered no version the source speaks (`details.supportedVersions`) |
| `source.already-initialized` | A second `initialize`: the first handshake stands |
| `source.unsupported-transition` | A check for a transition the source didn't name (`details.transitions`) |
| `source.subject-not-found` | The subject doesn't exist, or the credential can't see it |
| `source.repo-unknown` | The subject's remote isn't a repository on the source's host |
| `source.credential-refused` | The host refused the credential, or needs one and was given none |
| `source.unavailable` | The host couldn't be reached, or answered in a way the source can't read (`details.status`, the HTTP status, when there is one) |

## How troupe checks a source

`troupe.core.sources` resolves a source and its credential ([config.md](config.md) has the fields, the built-in
`github` source and the overrides), and `troupe.core.sources.host.check` checks it once:

1. It starts the source from troupe's table of sources (`troupe.core.interim.SOURCES`) in a private directory of its
   own, with only the variables its entry names (a proxy, certificates) and, when there is one,
   `TROUPE_SOURCE_CREDENTIAL`.
2. It sends `initialize`, one `source/check` and `shutdown`, each bounded by a named limit, and waits for the source
   to exit. A source that passes one is stopped and refused with `source.timeout`, naming the step and the limit.
3. It parses every answer with the SDK's strict types. A message the contract doesn't allow (a request from the
   source, a result that doesn't validate, an answer to another id, an event for another transition) is
   `source.protocol-violation`, naming what was wrong; one that ends its output early has the end of its standard
   error quoted. An error answer is `source.refused`, carrying the source's error in `details.error`.
4. The credential is masked as `[credential]` in everything troupe keeps from the source, its answers included.

The limits are in `troupe.core.defaults`, listed in [config.md](config.md).

## Building a source

A source is a plugin like a runner ([plugins/README.md](../plugins/README.md)): its own package, importing only the
plugin SDK. In Python, `troupe_plugin_sdk.source.serve` runs the whole contract (the handshake and its refusals,
dispatch, shutdown, end of input), so a source writes only its check:

```python
import os
import sys

from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.runner import Named


def check(params: s.CheckParams, connection: s.Connection, credential: str | None) -> s.CheckResult:
    # Ask connection.endpoint about params.subject, with credential; raise s.SourceError to refuse.
    ...


s.serve(
    Named("my-host", "0.1.0"),
    s.TRANSITIONS,
    check,
    stdin=sys.stdin.buffer,
    stdout=sys.stdout.buffer,
    environ=os.environ,
)
```

`serve` refuses a check for a transition the source didn't name, and an `initialize` whose `credential` doesn't match
whether `TROUPE_SOURCE_CREDENTIAL` is set. A source in another language implements the same lines against the
schemas.

Until plugins are named in config ([#38](https://github.com/troupe-run/troupe/issues/38)), troupe starts only the
sources in its own table, and config accepts only their names.

## Checking a source

`troupe.core.sources.conformance.check_source` runs troupe's conformance suite against any source command, each check
on a fresh process: the handshake (a version offered, transitions each named once), a second `initialize` refused with
`source.already-initialized`, a check before `initialize` refused, an unknown method refused, malformed params refused,
a transition the handshake doesn't name refused (when the source names fewer than five), a check's result, `shutdown`
answered and then exit, and exit when its input closes. Give it the command, the endpoint, and a check about a subject
that exists there, since only you know one. A credential is passed to the source as troupe passes it, and masked in
every check's problem.

The GitHub source runs it against a stand-in for GitHub's GraphQL API, in
`packages/troupe/tests/integration/test_source_github.py`.
