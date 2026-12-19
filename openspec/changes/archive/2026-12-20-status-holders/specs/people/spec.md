## ADDED Requirements

### Requirement: An identity holds a role when it maps to a person who lists the role
An identity SHALL hold a role when it maps to a person whose `roles` name that role. With no people configured,
every identity SHALL hold `director` and no other role, as before people were declared. Whether an identity holds a
role SHALL be decided from its raw value alone, never from its kind, and the same rule SHALL serve every command that
asks it.

#### Scenario: A holder's identity
- **WHEN** `sam` lists `sam@example.com` and holds `qa`, and the identity is `Sam@Example.com`
- **THEN** the identity holds `qa`, and doesn't hold `director`

#### Scenario: An identity nobody lists
- **WHEN** people are configured, and nobody lists `bob@example.com`
- **THEN** `bob@example.com` holds no role, `director` included

#### Scenario: No people configured
- **WHEN** config declares no people, and declares `qa`
- **THEN** every identity holds `director`, and none holds `qa`

#### Scenario: Whatever kind the identity is
- **WHEN** `sam` lists `sam@example.com` and holds `qa`, and the identity's value is `sam@example.com`, whether its
  kind is `human` or `agent`
- **THEN** it holds `qa` either way
