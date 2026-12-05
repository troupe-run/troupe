# Tasks: signal-sources

## 1. The contract's schemas

- [x] 1.1 Write `protocol/schemas/source/` (D1): `jsonrpc`, `initialize`, `check`, `shutdown`, `error-response`,
  `errors` (D6), `shapes` (D3) and `message`. Verify: `test_protocol_strict.py` and `scripts/package_schemas.py` pass
  with the new files packaged.
- [x] 1.2 Write `protocol/schemas/config/source.schema.json` (D7) and the error family
  `protocol/schemas/error/source.schema.json` (D8), referred to from `error.schema.json`. Verify: strict test.
- [x] 1.3 Rows in `protocol/README.md` (the changelog is written by release-please from the commits).

## 2. The SDK

- [x] 2.1 `troupe_plugin_sdk.source`: the contract's types (subject, state, event, actor, transitions, reasons,
  initialize, check, results, errors), strict `from_data`/`to_data`. Verify: round-trip tests validate every written
  message against its schema.
- [x] 2.2 A drift test like `test_runner_types_drift.py` for the source types. Verify: it fails when a schema field is
  added (checked by hand once, then reverted).
- [x] 2.3 `serve()` (D11): handshake, refusals, dispatch, shutdown, end of input. Verify: unit tests for each refusal
  and each scenario of source-protocol's handshake and check requirements.

## 3. Config: the `sources` kind

- [x] 3.1 `defaults.SOURCES`, the interim table of sources, and the kind's wiring: kinds registry and problems
  (unknown names refused, naming the known ones), projection and field order, reading's schema pattern, write-back,
  `cli/values.py`'s kinds, generated models, moves. Verify: config set/unset tests, projection tests (source file
  holds only set fields, no directory without sources, stray file refused), schema near-miss tests.
- [x] 3.2 Update the tests that list the kinds, and config's kinds requirement wording in messages.

## 4. Core's side

- [x] 4.1 `troupe.core.sources`: resolve (`TROUPE_SOURCE_<NAME>_*`, then theatre, then built-in; the step layer is
  #657's), each with its source; `source.invalid-value` for a malformed variable), `source.unknown`, credential lookup (variable,
  then `gh auth token --hostname`, malformed refused, none allowed), with named limits in `defaults`. Verify: unit
  tests for each `sources` spec scenario, `gh` faked.
- [x] 4.2 The VCS port's `remote_url` (git, files) and the default repository with user info removed;
  `source.no-remote`. Verify: git adapter tests with and without `origin`; files adapter test.
- [x] 4.3 `check()`: start from the interim table with only the credential variable, handshake, check, shutdown,
  limits, `source.timeout`, `source.protocol-violation`, `source.refused`, masking. Verify: integration tests against
  stand-in sources that misbehave on purpose.
- [x] 4.4 The conformance suite (D12). Verify: it passes on a conforming stand-in and fails, naming the check, on a
  source that answers a second handshake and one that repeats a transition.

## 5. The GitHub source

- [x] 5.1 `plugins/source-github` package: pyproject, README, LICENSE, `__main__` (its CHANGELOG is written by
  release-please at its first release, as every plugin's is); import-linter contracts,
  `scripts/plugin_imports.py`, root workspace, troupe-run's dependency, release-please config. Verify: `uv sync`,
  import contracts and plugin_imports pass.
- [x] 5.2 The repository from `repo` or `remote` (D9), the GraphQL URL (D10), the query and its mapping to state and
  events (D4, D5), the error mapping. Verify: unit tests for every github-source scenario against canned GraphQL
  answers.
- [x] 5.3 A stand-in GraphQL server for tests, and the conformance suite run against the plugin through core.
  Verify: the conformance test passes.

## 6. Docs

- [x] 6.1 `contributing/sources.md`: the contract's reference and how to build a source. Verify: docs link checks.
- [x] 6.2 `docs/stagecraft/sources.md`: the GitHub source, its credential and overriding the endpoint; regenerate
  `docs/prompt-book/config-schema.md`; `contributing/config.md`'s kinds; `plugins/README.md`'s table. Verify: the user
  docs page tests pass.

## 7. Finish

- [x] 7.1 Full `scripts/check.py` (ask the orchestrator for the slot first). Verify: it passes.
- [x] 7.2 Draft pull request closing #656 (#677); act on the review. Verify: the review of the last push leaves no
  must-fix or decision open.

After the merge, outside these tasks: the infrastructure pull request for the three new spec Purposes
(source-protocol, sources, github-source) in `oob/troupe-spec-purposes.json`.
