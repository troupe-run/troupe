# Proposal: signal sources, and a GitHub source for pull request transitions

Issue: troupe-run/troupe#656, slice 11 of 0.6.0 ("Cues", under #641). The owner decided the rules on 2026-12-05:
[#641 scoping question 11, part 1](https://github.com/troupe-run/troupe/issues/641#issuecomment-7432246439) (the
transitions, naming a PR, credentials) and
[question 12](https://github.com/troupe-run/troupe/issues/641#issuecomment-7432300713) (a source contract like the
runner contract, a GitHub plugin, configured like a runtime).

## Why

0.6.0's `wait-for` (#657) lets a flow wait until something happens outside troupe, starting with a pull request
merging. Before it can wait, troupe needs a way to ask an outside system "has it happened yet?" that isn't GitHub
code in core: a contract any source can implement, in any language, with event shapes that a GitLab or Jira source
can share where they overlap. This slice builds that contract and the first source, so `wait-for` only has to call
it.

## What Changes

- **The source contract, `protocol/schemas/source/`**: JSON-RPC 2.0 over the source's standard input and output,
  one message per line, like the runner contract.
  - `initialize`: troupe offers protocol versions and the connection (the endpoint, and whether a credential is in
    the source's environment). The source answers with a version and **the transitions it can emit**.
  - `source/check`: "has pull request 12 in owner/repo reached `merged`?", with the last state the source reported.
    The answer is the event, or "not yet", with the state the source saw either way.
  - `shutdown`, the error response, and the contract's error codes, a closed list (no codes of a source's own in
    version 0).
  - **The shared shapes**: a subject (a pull request, by `repo` or by the theatre's remote, and its number), the
    five transitions `opened`, `ready` (out of draft), `blocked` (with the reasons), `merged` and `closed` (closed
    without merging), a pull request's state, and an event that says what happened, when, and who did it.
- **The SDK side, `troupe_plugin_sdk.source`**: the contract's types, with one definition checked against the
  schemas as the runner contract's are, and a small serving loop so a source in Python only writes its check.
- **`sources` config, like runtimes**: a new config kind, one file per source at `.troupe/sources/<name>.yaml`.
  - A built-in `sources.github`: endpoint `https://api.github.com`, and a credential by reference, `GITHUB_TOKEN`,
    else the `gh` login's token for the endpoint's host. The credential's value is never written anywhere troupe
    keeps.
  - The theatre's config overrides it field by field, such as GitHub Enterprise's endpoint, and the person's
    environment overrides both (`TROUPE_SOURCE_GITHUB_ENDPOINT` and the like), as for runtimes.
  - A source troupe doesn't know is refused, naming the sources there are.
- **Core's side**: resolving a source and its credential, starting it, the handshake and a check, with every limit
  a named setting, and the theatre's `origin` remote read through the VCS port as the default repository.
- **A conformance suite** any source command can be checked against, as runners have.
- **`plugins/source-github`**, built on the SDK alone: one GraphQL query per check. `blocked` means GitHub says the
  pull request can't merge now, for a conflict, a failing required check or a missing required review. It comes with
  troupe-run's base install.
- **Docs**: the contract's reference (`protocol/README.md` and `contributing/sources.md`), building a source
  (`contributing/sources.md`), a user page on the GitHub source's config (`docs/stagecraft/sources.md`), and the
  generated config schema page.

Nothing calls a source in a performance yet: `wait-for` is #657.

## Capabilities

### New Capabilities

- `source-protocol`: the source contract (handshake, check, shutdown, errors, the shared shapes), the SDK's
  definition of it, core's host side, and the conformance suite.
- `sources`: the `sources` config kind, the built-in `github` source, field-by-field overrides, how a source and its
  credential are resolved, and refusing a source troupe doesn't know.
- `github-source`: the GitHub plugin, what each transition means on GitHub, how it finds the repository, and how it
  talks to GitHub's API.

### Modified Capabilities

- `config`: the kinds are actors, runtimes, flows and sources (the requirement still says "actors and runtimes").
- `config-files`: each source in config is projected to its own file, and source files are a known kind.
- `plugin-sdk`: the SDK holds the source contract's types too, checked against its schemas.
- `vcs`: the port can read a remote's URL, for the default repository.

## Impact

- `protocol/schemas/source/` (new) and `protocol/schemas/config/source.schema.json` (new), the error family
  `protocol/schemas/error/source.schema.json` (new), and rows in `protocol/README.md`. A protocol change, so the
  next protocol release is a minor bump.
- `packages/troupe-plugin-sdk`: `troupe_plugin_sdk.source` (new).
- `packages/troupe`: the config kind's wiring (kinds, projection, reading, write-back, values, generated models),
  `troupe.core.sources` (new), `troupe.core.interim`'s table of sources, named limits in `troupe.core.defaults`.
- `packages/troupe-vcs-git` and `packages/troupe-vcs-files`: reading a remote's URL.
- `plugins/source-github` (new), the import-linter contracts, and `troupe-run`'s dependencies.
- New specs, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains three Purposes in a pull request
  merged after this one.
- Out of scope: `wait-for` (#657), installing sources from elsewhere (#38), webhooks through the house (#63), CI
  checks, new issues and triggers (a follow-up Feature), and `troupe config get --resolved` for sources (design
  D7).
