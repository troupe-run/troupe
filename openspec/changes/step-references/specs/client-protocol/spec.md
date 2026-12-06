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
