## MODIFIED Requirements

### Requirement: The step-tools capability
The host SHALL offer the capability `step-tools` at `initialize`. A runner that accepts it SHALL offer its agent the
step tools (spec: step-tools): `Steps` on every run, `Output` when run start carries outputs, and `Finish` when run
start carries exits. A runner that can't SHALL NOT accept it.

#### Scenario: A runner that offers the tools
- **WHEN** troupe offers `step-tools` to the Ollama runner
- **THEN** its answer's capabilities include `step-tools`

#### Scenario: A runner that can't
- **WHEN** a runner whose engine can't be given troupe's tools is offered `step-tools`
- **THEN** its answer's capabilities don't include `step-tools`

### Requirement: The step tools' definitions are published
The contract SHALL publish the `Steps`, `Output` and `Finish` tools' names, descriptions and closed input schemas in
the protocol directory, `Finish`'s with `exit` as a name its run start's `exits` narrows to an enum, so a runner
outside this repository offers the same tools as troupe's own.

#### Scenario: The SDK's definitions match
- **WHEN** the SDK's `Steps`, `Output` and `Finish` definitions are compared with the published schema
- **THEN** their input schemas are the published ones, `Finish`'s `exit` narrowed to the run's exits

## ADDED Requirements

### Requirement: Run start carries the step's exits
Run start MAY carry `exits`: the names of the exits the step's agent can choose, two or more, in the order the step
declares them. troupe SHALL send `exits` exactly when the step has more than one exit other than `failed` and
`timeout` and the runner accepted `step-tools`; a step of several exits on a runner that didn't accept it SHALL end
`could-not-start`, naming the runner.

#### Scenario: A step of three exits
- **WHEN** the step `review`, with `next: {approve: land, amend: rewrite, reject: discard}`, starts on a runner that
  accepted `step-tools`
- **THEN** run start's `exits` is `approve`, `amend`, `reject`

#### Scenario: A step of one exit
- **WHEN** the step `write`, with `next: review`, starts
- **THEN** run start has no `exits`

### Requirement: A result carries the exit chosen
A result event MAY carry `exit`: `{exit, reason}`, the last choice its agent made with `Finish` in this part. A runner
SHALL send none when run start carried no `exits`, or when nothing was chosen, and troupe SHALL treat an exit sent
then, or one run start didn't name, as a protocol violation.

#### Scenario: A result with an exit
- **WHEN** an agent chose `amend` with reason "the intro repeats itself" and its runner sends its ok result
- **THEN** the result's `exit` is `{"exit": "amend", "reason": "the intro repeats itself"}`

#### Scenario: An exit nobody offered
- **WHEN** run start carried no `exits` and the runner's result carries one
- **THEN** troupe treats it as a protocol violation
