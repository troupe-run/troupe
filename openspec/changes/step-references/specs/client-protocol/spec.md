## MODIFIED Requirements

### Requirement: Perform's request names an actor and a direction
A `perform` request SHALL hold the actor's name, an optional direction, an optional `rehearse` and optional `inputs`
(each input's name with its value as given: text, or a list of texts for a choice of several; spec:
step-references), and no runner, options or effect check.

#### Scenario: An interim field
- **WHEN** a `perform` request holds `runner`
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: Inputs as given
- **WHEN** a `perform` request holds `inputs: {pr: "12"}` for the flow `release`
- **THEN** troupe parses `12` by `pr`'s declaration, as the CLI's `--input pr=12` would

### Requirement: A tool's run's summary names its tool
A tool's run's summary SHALL carry `tool`, its name and inputs as typed values, in place of `actor`, and no runner,
stage, effect check, workspace or changes. A summary naming both an actor and a tool, or neither, SHALL NOT validate.
A tool's run's summary SHALL carry `error` exactly when its outcome is `could-not-start` (a reference resolved to a
value its tool input refuses, spec: step-references), so every surface can say why.

#### Scenario: A summary naming both
- **WHEN** a run summary has an `actor` and a `tool`
- **THEN** it doesn't validate against the client protocol's run schema

#### Scenario: A refused reference's run
- **WHEN** a tool's run ends `could-not-start` with `run.reference-refused`
- **THEN** its summary carries that error, and `troupe perform` or `troupe resume` shows it, naming the reference
  and what the input takes, and exits 1
