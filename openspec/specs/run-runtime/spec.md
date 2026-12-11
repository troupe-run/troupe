# run-runtime Specification

## Purpose

Capability: `cap:runs`, `cap:actor-runners`

Says how a run uses its runtime: what the run's start records of it and where each value came from, what a
rehearsal shows of it, the only environment variables and credential a runner is given, and the credential masked in
everything troupe keeps from the run.

## Requirements

### Requirement: Perform passes a runner only the variables it is known to need
`perform` SHALL start a runner with only the variables troupe's runner table names for it and those its actor's
pass-through list names, each from `perform`'s own environment when set there and not empty, plus
`TROUPE_RUNTIME_CREDENTIAL` holding the run's runtime credential when it has one. The table SHALL name none for the
scripted and Ollama runners, what Claude Code needs to run and find the login for Claude Code, and only proxy and
certificate variables for OpenAI.

#### Scenario: The Claude Code runner gets its login's variables
- **WHEN** `perform` runs with `PATH`, `HOME` and `CLAUDE_CODE_OAUTH_TOKEN` set, and performs a `claude-code` actor
- **THEN** the runner's environment holds those three with the same values

#### Scenario: Nothing else reaches it
- **WHEN** `perform` runs with `AWS_SECRET_ACCESS_KEY` set, and performs a `claude-code` actor whose resolved
  pass-through list is empty
- **THEN** the runner's environment has no `AWS_SECRET_ACCESS_KEY`

#### Scenario: A name that isn't set
- **WHEN** `ANTHROPIC_API_KEY` isn't set in `perform`'s environment
- **THEN** the runner's environment has no `ANTHROPIC_API_KEY`, rather than an empty one

#### Scenario: The scripted runner gets nothing new
- **WHEN** `perform` runs with `PATH` set, and performs a `scripted` actor with no pass-through list
- **THEN** the runner's environment has only the platform minimum

#### Scenario: The Ollama runner gets nothing new
- **WHEN** `perform` runs with `PATH`, `OLLAMA_HOST` and `HTTPS_PROXY` set, and performs an `ollama` actor with no
  pass-through list
- **THEN** the runner's environment has only the platform minimum

#### Scenario: The credential under troupe's name only
- **WHEN** `MY_KEY` holds a key, a runtime's credential names `MY_KEY`, and a `scripted` actor on it is performed
- **THEN** the runner's environment holds the key as `TROUPE_RUNTIME_CREDENTIAL`, and has no `MY_KEY`

#### Scenario: The OpenAI runner gets its proxy, its certificates and its credential
- **WHEN** `perform` runs with `HTTPS_PROXY`, `SSL_CERT_FILE` and `OPENAI_API_KEY` set, and performs an `openai`
  actor on the runtime `openai`
- **THEN** the runner's environment holds `HTTPS_PROXY` and `SSL_CERT_FILE` with the same values, and the key as
  `TROUPE_RUNTIME_CREDENTIAL`, and has no `OPENAI_API_KEY`

#### Scenario: A listed variable reaches the runner
- **WHEN** `perform` runs with `VIRTUAL_ENV` set to `/work/app/.venv`, and performs a `scripted` actor whose `env` is
  `["VIRTUAL_ENV"]`
- **THEN** the runner's environment holds `VIRTUAL_ENV` with the value `/work/app/.venv`

#### Scenario: A listed variable that's empty
- **WHEN** `GITHUB_TOKEN` is set to the empty string, and an actor whose `env` is `["GITHUB_TOKEN"]` is performed
- **THEN** the runner's environment has no `GITHUB_TOKEN`

### Requirement: A run's start records its runtime and where each value came from
When an actor names a runtime, the run's start SHALL record the runtime's name, its endpoint and model, each with its
source, when it has a credential, the variable's name and its source, when the run's model has a price, that price
with its source, and when the runtime names an engine, the engine with its source. It SHALL NOT record the credential's value.

#### Scenario: A run on a theatre-chosen endpoint
- **WHEN** config sets `runtimes.openai.endpoint=https://gateway.example/v1` and an actor on `openai` is performed
- **THEN** the run's start records the endpoint `https://gateway.example/v1` with source `theatre`, and the variable
  `OPENAI_API_KEY` with source `default`

#### Scenario: A run on a priced model
- **WHEN** config prices `gpt-test` on `openai` and an actor on `openai` with the model `gpt-test` is performed
- **THEN** the run's start records that price with source `theatre`, the same price its `run/start` carried

#### Scenario: A run on a runtime with an engine
- **WHEN** an actor on a runtime whose config sets `engine` `lm-studio` is performed
- **THEN** the run's start records the engine `lm-studio` with source `theatre`, the same engine its `run/start`
  carried

#### Scenario: A run with no runtime
- **WHEN** an actor that names no runtime is performed
- **THEN** the run's start has no `runtime` field

### Requirement: troupe masks the credential in everything it keeps from a run
troupe SHALL replace the run's credential value with `[credential]` in every run event, transcript record and byte of
kept standard error it stores, and in any error or notice, before it is written or sent, including where the value
is split across reads. A transcript record SHALL stay valid in its own format: a record or line that is JSON text, or
a `data:` line holding JSON, is still that after masking, and none of its strings decodes to a form of the value.

#### Scenario: An echoed key in a log event
- **WHEN** a runner sends a `log` event whose message holds the credential
- **THEN** the recorded event's message holds `[credential]` in its place

#### Scenario: A key split across two reads of standard error
- **WHEN** a runner writes the credential to standard error in two writes, split in the middle
- **THEN** the kept standard error holds `[credential]`, and no part of the value that the split left on either side

#### Scenario: The JSON-escaped form
- **WHEN** a credential holds `/` and a runner sends it inside JSON text as `\/`
- **THEN** that form is masked too

#### Scenario: Masking never breaks a valid line
- **WHEN** a runner sends a line that is a valid message, whatever the run's credential and wherever its strings
  hold it
- **THEN** troupe reads the line as the message it is, and masks the strings in it, unless masking would make two keys
  of one object the same, which is a protocol violation rather than a value lost (spec: actor-runners)

#### Scenario: An escape before the rest of the credential
- **WHEN** the run's credential starts with `n`, and a runner sends a string holding a newline followed by the rest of
  the credential
- **THEN** troupe keeps the string with `[credential]` in place of the newline and the rest of the credential, so the
  JSON text it writes for the string doesn't hold the credential

#### Scenario: A key that holds the credential
- **WHEN** a runner sends a message with a duplicated key that holds the credential
- **THEN** the protocol error troupe records names the key with `[credential]` in its place

#### Scenario: A record that is JSON, with an escape before the rest of the credential
- **WHEN** the run's credential is `nsecret-token-0123456789`, and a runner sends the transcript record
  `{"text":"key:\nsecret-token-0123456789"}` as text
- **THEN** troupe stores `{"text":"key:[credential]"}`, which is valid JSON, and keeps the rest of the record byte for
  byte

#### Scenario: Masking never breaks a record that is JSON
- **WHEN** a runner sends a transcript record that is JSON text, as text or as base64 of its UTF-8 bytes, whatever the
  run's credential and wherever and however the record's strings hold it
- **THEN** the stored record is valid JSON, and neither its text nor any string it decodes to holds a form of the
  credential outside `[credential]`

#### Scenario: A streamed answer's data line
- **WHEN** a runner sends the record `data: {"delta":"\nsecret-token-0123456789"}` and the credential is
  `nsecret-token-0123456789`
- **THEN** troupe stores `data: {"delta":"[credential]"}`

#### Scenario: A record of several JSON lines
- **WHEN** a runner sends one record holding several lines, each a JSON value, and one of them holds the credential
  after an escape
- **THEN** each stored line is still valid JSON, and only the line that held the credential changes

#### Scenario: The credential in a number
- **WHEN** the run's credential is all digits and a record that is JSON holds it in a number
- **THEN** that number is stored as the string `"[credential]"`, and the record is still valid JSON

#### Scenario: A credential made of JSON's own syntax
- **WHEN** the run's credential holds JSON syntax (such as `ab","cd`), and a record that is JSON holds it across two of
  its values, so no one string holds it
- **THEN** the smallest array or object (or other value) whose text holds it is stored as the string `"[credential]"`,
  the rest of the record byte for byte as sent, so the record is still valid JSON and holds no form of the credential

#### Scenario: A credential that reaches past every value
- **WHEN** a form of the credential in a record that is JSON reaches outside the line's JSON value, such as into a
  `data:` line's field name
- **THEN** that line's value is stored as `"[credential]"`, a `data:` line keeping its field name

#### Scenario: A record that isn't JSON
- **WHEN** a runner sends a text record that isn't JSON text and holds the credential
- **THEN** it is masked as a string is, with `[credential]` in place of the credential

### Requirement: A rehearsal shows the run's runtime
A rehearsed `perform` SHALL show the runtime the run would use, with each value's source, whether its credential's
variable is set, the price of its model when it has one, and its engine when it names one, and SHALL refuse what perform would refuse about the
runtime.

#### Scenario: A rehearsal on openai
- **WHEN** a person rehearses an actor on `openai` and `OPENAI_API_KEY` is set
- **THEN** the rehearsal shows the endpoint, the model and the variable `OPENAI_API_KEY`, set, each with its source,
  and no part of the key

#### Scenario: A rehearsal on a priced model
- **WHEN** a person rehearses an actor on `openai` whose model config prices
- **THEN** the rehearsal shows that price with source `theatre`

#### Scenario: A rehearsal on a runtime with an engine
- **WHEN** a person rehearses an actor on a runtime whose config sets `engine` `lm-studio`
- **THEN** the rehearsal shows the engine `lm-studio` with source `theatre`

### Requirement: An actor's pass-through list resolves by layer
An actor run's pass-through list SHALL be the list of the nearest layer that sets one: the actor's `env`, then the
theatre's `env`, then the setting `runner_env`, then the built-in empty list. A layer's list SHALL win whole; lists
SHALL NOT merge. An empty list SHALL count as set. A tool step's run SHALL have no pass-through list.

#### Scenario: The actor's list wins whole
- **WHEN** the theatre's `env` is `["GITHUB_TOKEN", "VIRTUAL_ENV"]`, the actor's is `["VIRTUAL_ENV"]`, and both are
  set in `perform`'s environment
- **THEN** the runner's environment holds `VIRTUAL_ENV` and has no `GITHUB_TOKEN`

#### Scenario: An empty actor list opts out
- **WHEN** the theatre's `env` is `["GITHUB_TOKEN"]` and the actor's is `[]`
- **THEN** the run's list is empty, with source `actor`

#### Scenario: The theatre's list when the actor sets none
- **WHEN** the theatre's `env` is `["GITHUB_TOKEN"]` and the actor has no `env`
- **THEN** the run's list is `["GITHUB_TOKEN"]`, with source `theatre`

#### Scenario: The environment's list when no config sets one
- **WHEN** `TROUPE_SETTING_RUNNER_ENV` is `AWS_PROFILE, VIRTUAL_ENV`, and neither the actor nor the theatre has `env`
- **THEN** the run's list is `["AWS_PROFILE", "VIRTUAL_ENV"]`, with source `env`

#### Scenario: Config overrides the environment's list
- **WHEN** `TROUPE_SETTING_RUNNER_ENV` is `AWS_PROFILE` and the actor's `env` is `["VIRTUAL_ENV"]`
- **THEN** the run's list is `["VIRTUAL_ENV"]` with source `actor`, and the run's start records `AWS_PROFILE` as the
  environment's list it overrode

#### Scenario: Nothing sets a list
- **WHEN** no layer sets a list
- **THEN** the run's list is empty, with source `default`

### Requirement: A pass-through list troupe can't honour is refused
`perform`, approve and resume SHALL refuse, before anything is recorded or any runner starts, a pass-through list
naming: a `TROUPE_` variable, ignoring case (`runner-env.reserved`); a name twice, ignoring case
(`runner-env.duplicate`); the run's runtime credential variable (`runner-env.credential`); or a masked variable set
under 8 bytes (`runner-env.too-short`). Each names the list, the name and the fix, never a value. An unset or empty
name SHALL NOT be refused.

#### Scenario: troupe's own variable
- **WHEN** an actor's `env` is `["TROUPE_RUNTIME_CREDENTIAL"]` and it is performed
- **THEN** the performance fails with `runner-env.reserved`, naming `actors.<name>.env` and the name
- **AND** nothing is recorded and no runner starts

#### Scenario: A name listed twice in another case
- **WHEN** an actor's `env` is `["Path_Extra", "PATH_EXTRA"]`
- **THEN** the performance fails with `runner-env.duplicate`, naming both

#### Scenario: A name listed alone and with mask: false
- **WHEN** an actor's `env` is `["CI", {"name": "ci", "mask": false}]`
- **THEN** the performance fails with `runner-env.duplicate`, naming both

#### Scenario: The runtime's credential variable
- **WHEN** an actor on the runtime `openai`, whose credential is read from `OPENAI_API_KEY`, lists `OPENAI_API_KEY`
- **THEN** the performance fails with `runner-env.credential`, naming the runtime and the variable

#### Scenario: A value too short to mask
- **WHEN** an actor's `env` is `["CI"]` and `CI` is `1`
- **THEN** the performance fails with `runner-env.too-short`, naming `CI`, its length 1 and the minimum 8, and not
  its value, and its fix offers listing `CI` with `mask: false`

#### Scenario: A listed name that isn't set
- **WHEN** an actor's `env` is `["GITHUB_TOKEN"]` and `GITHUB_TOKEN` isn't set
- **THEN** the performance runs, the runner's environment has no `GITHUB_TOKEN`, and a notice at the run's start
  names `GITHUB_TOKEN` and `actors.<name>.env` as listed but not set

### Requirement: A run's start records its pass-through list
An actor run's start SHALL record its pass-through list: the names, their source (`actor`, `theatre`, `env` or
`default`), what set them except for `default`, the environment's list when a nearer layer overrode it, the names
that weren't set, those the runner table already gives, and those listed with `mask: false`. It SHALL NOT record any
variable's value.

#### Scenario: A run with an actor's list
- **WHEN** an actor whose `env` is `["VIRTUAL_ENV", "GITHUB_TOKEN"]` is performed with only `VIRTUAL_ENV` set
- **THEN** its run's start records the names `VIRTUAL_ENV` and `GITHUB_TOKEN`, source `actor`, set by
  `actors.<name>.env`, and `GITHUB_TOKEN` as unset, and holds neither value

#### Scenario: A name the runner already gets
- **WHEN** a `claude-code` actor whose `env` is `["HTTPS_PROXY"]` is performed
- **THEN** its run's start records `HTTPS_PROXY` among the names the runner already gets

### Requirement: A run carried on keeps its pass-through names
A run paused mid-step and carried on by resume SHALL pass the names its start recorded, with values read from the
resuming command's own environment, whatever config now says. A step that approve or resume starts as a new run
SHALL resolve its own list, as perform does.

#### Scenario: A resumed run keeps its names
- **WHEN** a run paused with the names `["VIRTUAL_ENV"]` recorded, the actor's `env` is then changed to
  `["GITHUB_TOKEN"]`, and the run is resumed
- **THEN** the resumed part's runner gets `VIRTUAL_ENV` and not `GITHUB_TOKEN`

### Requirement: troupe masks passed values in everything it keeps from a run
troupe SHALL mask each passed-through variable's value as it masks the credential, replacing it with `[credential]`
in every run event, transcript record and byte of kept standard error it stores, and in any error or notice,
including where the value is split across reads or meets another masked value, and keeping a JSON record valid. A
name the runner table already gives SHALL NOT be masked.

#### Scenario: A short value listed with mask: false
- **WHEN** an actor's `env` is `[{"name": "CI", "mask": false}, "GITHUB_TOKEN"]`, `CI` is `1`, and its runner logs
  `CI=1 token <the token>`
- **THEN** the runner's environment holds `CI` with the value `1`, the stored message is `CI=1 token [credential]`,
  and the run's start records `CI` as unmasked, and not its value

#### Scenario: A token echoed by a tool
- **WHEN** an actor's `env` is `["GITHUB_TOKEN"]`, and its runner sends a `log` event whose message holds the token's
  value
- **THEN** the stored event's message holds `[credential]` in its place, and no form of the value

#### Scenario: A value split across two reads of standard error
- **WHEN** a passed value is written to the runner's standard error across two reads
- **THEN** the kept standard error holds `[credential]` and no part of the value

#### Scenario: Two passed values that overlap in the text
- **WHEN** two passed values are `secret-AAAA1234` and `1234-BBBB-token`, and a runner logs `secret-AAAA1234-BBBB-token`
- **THEN** the stored message holds `[credential]` and no part of either value

### Requirement: A rehearsal shows the pass-through list
A rehearsed `perform` SHALL show each actor step's pass-through list, its source and what set it, and for each name
whether it's set, unset, already given by the runner, or unmasked, and never a value. It SHALL refuse what `perform` would refuse
about the list.

#### Scenario: A rehearsal with a list
- **WHEN** a person rehearses an actor whose `env` is `["VIRTUAL_ENV", "GITHUB_TOKEN"]` with only `VIRTUAL_ENV` set
- **THEN** the rehearsal shows `VIRTUAL_ENV` set and `GITHUB_TOKEN` unset, source `actor`, and neither value

#### Scenario: A rehearsal of a refused name
- **WHEN** a person rehearses an actor whose `env` is `["TROUPE_POLICY_COMPACTION"]`
- **THEN** the rehearsal fails with `runner-env.reserved`
