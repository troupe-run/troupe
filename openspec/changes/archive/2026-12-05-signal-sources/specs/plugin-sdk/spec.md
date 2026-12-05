## ADDED Requirements

### Requirement: The source contract's types have one definition
The source contract's message types, its protocol version and its error codes SHALL be defined in the SDK alone, and
core and every source plugin SHALL use the SDK's. The SDK SHALL serve the contract for a source in Python, so the
source writes only its check.

#### Scenario: Core and the GitHub source read the same result type
- **WHEN** core parses the GitHub source's answer to a check
- **THEN** both use the SDK's result type, and neither defines its own

### Requirement: The SDK's source types are checked against the contract's schemas
Every source message type in the SDK SHALL be checked by tests against its schema in `protocol/schemas/source/`: what
a type writes SHALL validate, and each type SHALL have exactly its schema's fields, so a schema that changes fails
the tests until the type follows.

#### Scenario: A field added to the event
- **WHEN** a field is added to `shapes.schema.json`'s event and not to the SDK's type
- **THEN** the SDK's tests fail, naming the type and the field
