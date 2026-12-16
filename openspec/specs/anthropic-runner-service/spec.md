# anthropic-runner-service Specification

## Purpose

Capability: `cap:actor-runners`

How the Anthropic runner reaches its service: the service, its endpoint and its credential come from the run's runtime,
the library finds nothing of its own, and the credential goes only in the Authorization header, never in the clear,
never echoed and never sent on by a redirect.

## Requirements

### Requirement: The service comes from the run's runtime
The runner SHALL take the endpoint, the model and the credential from the runtime troupe resolves for the run (spec:
runtimes), and from nowhere else. Its options SHALL hold no endpoint, model or credential, and no endpoint or model
SHALL be hard-coded in the runner.

#### Scenario: An endpoint in the options
- **WHEN** a `run/start`'s options hold `endpoint`
- **THEN** `run/start` is refused with `anthropic.unknown-option`, naming `endpoint`

#### Scenario: A run without a runtime
- **WHEN** a `run/start` carries no runtime
- **THEN** `run/start` is refused with `anthropic.no-runtime`, whose fix says to name a runtime for the actor

#### Scenario: The runtime's model is asked for
- **WHEN** a run's runtime names the model `small-model`
- **THEN** every request asks for `small-model`, and the `init` event's `engine.model` is `small-model`

#### Scenario: A local engine through a runtime of your own
- **WHEN** config defines `runtimes.lm-studio-messages.endpoint=http://127.0.0.1:1234` and an `anthropic` actor names
  that runtime and the model `google/gemma-4-e4b`
- **THEN** the actor is accepted, and the run's requests go to `http://127.0.0.1:1234/v1/messages` with no credential

### Requirement: The library finds nothing of its own
The runner SHALL give the library its base URL, its credential or the absence of one, its HTTP client and every
header itself, so that no environment variable or file the library would otherwise read (`ANTHROPIC_API_KEY`,
`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_CUSTOM_HEADERS`, `ANTHROPIC_PROFILE`, a profile on disk, or
workload identity variables) changes where a request goes or what it carries.

#### Scenario: Variables the library reads
- **WHEN** the runner's environment holds `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` and `ANTHROPIC_CUSTOM_HEADERS`,
  and its runtime has no credential and the endpoint of the fake endpoint
- **THEN** every request reaches the fake endpoint with no `Authorization` or `x-api-key` header and none of the
  custom headers, and no request goes to the variable's base URL

#### Scenario: A profile on disk
- **WHEN** `ANTHROPIC_CONFIG_DIR` names a directory holding an active profile with a token, and the runtime has no
  credential
- **THEN** no request carries that token

### Requirement: The runtime's endpoint is the API's base URL
The runner SHALL refuse `run/start` with `anthropic.unsupported-endpoint`, naming `runtime.endpoint`, when the
runtime's endpoint's path ends in `/v1`, or the endpoint holds a query or a fragment, before any request is sent. The
error SHALL say the library adds `/v1/messages` itself and name the endpoint that would fit, and SHALL NOT repeat an
endpoint that holds user info.

#### Scenario: An OpenAI-style base
- **WHEN** a `run/start`'s runtime endpoint is `http://127.0.0.1:1234/v1`
- **THEN** `run/start` is refused with `anthropic.unsupported-endpoint`, naming `http://127.0.0.1:1234` as the
  endpoint to use, and no request is sent

#### Scenario: A gateway's own path
- **WHEN** a `run/start`'s runtime endpoint is `https://gateway.example/anthropic`
- **THEN** the run's requests go to `https://gateway.example/anthropic/v1/messages`

### Requirement: The credential is read from TROUPE_RUNTIME_CREDENTIAL
The runner SHALL read the run's credential only from `TROUPE_RUNTIME_CREDENTIAL`, and only when `run/start`'s
`runtime.credential` is `true`. When the two disagree, it SHALL refuse `run/start` with `anthropic.credential-mismatch`,
saying which way without the value, and send nothing. A credential holding any character other than visible ASCII
SHALL be refused with `anthropic.malformed-credential`, naming the variable and never the value.

#### Scenario: A credential run start promises and the environment lacks
- **WHEN** `runtime.credential` is `true` and `TROUPE_RUNTIME_CREDENTIAL` isn't set
- **THEN** `run/start` is refused with `anthropic.credential-mismatch`, and no request is sent

#### Scenario: A credential run start doesn't mention
- **WHEN** `runtime.credential` is `false` and `TROUPE_RUNTIME_CREDENTIAL` holds a value
- **THEN** `run/start` is refused with `anthropic.credential-mismatch`, and the error holds no part of the value

#### Scenario: A key read with its line ending
- **WHEN** `TROUPE_RUNTIME_CREDENTIAL` holds a key followed by `\r\n`
- **THEN** `run/start` is refused with `anthropic.malformed-credential`, the error holds no part of the key, and no
  request is sent

### Requirement: The credential goes only in the Authorization header
When the runtime has a credential, the runner SHALL send it as `Authorization: Bearer <credential>` on each request to
the runtime's endpoint, and nowhere else. It SHALL NOT appear in any run event, transcript record, log, error or
standard error output, however the library reports what it did.

#### Scenario: A known credential is nowhere troupe can see
- **WHEN** a run with the credential `sk-ant-canary-0123456789` ends in each way the fake endpoint can make it end
- **THEN** the fake endpoint received it in each request's `Authorization` header and in no other header, and no event,
  transcript record, error or standard error line holds it

#### Scenario: A runtime without a credential
- **WHEN** a run's runtime has no credential
- **THEN** its requests carry neither an `Authorization` nor an `x-api-key` header

#### Scenario: A library error that quotes the request
- **WHEN** the library raises an error whose text holds the request's headers
- **THEN** no event, transcript record or log line the runner writes holds the credential

### Requirement: A service's echo of the credential is masked
Where a service's response repeats the credential, whole or with part of it masked, the runner SHALL replace it with
`[credential]` in everything it sends troupe, the transcript included, before sending it.

#### Scenario: A 401 that quotes part of the key
- **WHEN** the run's credential is `sk-ant-canary-0123456789` and a 401's message quotes `sk-ant-ca*********6789`
- **THEN** the result's message and the transcript's record of that body hold `[credential]` in its place

### Requirement: A credential never travels in the clear
The runner SHALL refuse a `run/start` whose runtime has a credential and an `http` endpoint whose host isn't a
loopback address, with `anthropic.insecure-endpoint` naming the endpoint, and send nothing.

#### Scenario: Plain HTTP to another host
- **WHEN** a run's runtime has a credential and the endpoint `http://models.example.com`
- **THEN** `run/start` is refused with `anthropic.insecure-endpoint`, and no request is sent

#### Scenario: Plain HTTP to this machine
- **WHEN** a run's runtime has a credential and the endpoint `http://127.0.0.1:1234`
- **THEN** the run starts and its requests go to that endpoint

### Requirement: Redirects are never followed
A response that redirects SHALL NOT be followed, whatever the library would do by default. The run SHALL end with
`error`, `reason` `configuration`, naming the status and the location it pointed to.

#### Scenario: A redirect to another host
- **WHEN** the endpoint answers 307 with `Location: https://elsewhere.example/v1/messages`
- **THEN** no request reaches `elsewhere.example`, and the run ends with an `error` result naming 307 and that
  location
