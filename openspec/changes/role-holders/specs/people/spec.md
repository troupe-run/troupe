## ADDED Requirements

### Requirement: An identity holds a role when it maps to a person who lists the role
When config declares people, an identity SHALL hold a role when it maps to a person (as above) whose `roles` name
it, and no other. An identity that maps to no person SHALL hold no role. When config declares no people, whoever is
acting SHALL hold `director` and no other role. Holding SHALL be worked out from the identity's value alone, whatever
its kind.

#### Scenario: A holder
- **WHEN** `sam` lists `sam@example.com` and holds `qa`, and the identity is `sam@example.com`
- **THEN** the identity holds `qa`, and doesn't hold `director`

#### Scenario: A person who doesn't hold the role
- **WHEN** `ada` lists `ada@example.com` and holds `director`, `sam` holds `qa`, and the identity is `ada@example.com`
- **THEN** the identity doesn't hold `qa`

#### Scenario: An identity nobody lists
- **WHEN** people are configured, and nobody lists `bob@example.com`
- **THEN** `bob@example.com` holds no role, `director` included

#### Scenario: No people configured
- **WHEN** config declares no people, and config declares `qa`
- **THEN** any identity holds `director`, and none holds `qa`

#### Scenario: People configured with nobody holding director
- **WHEN** config declares only `sam`, holding `qa`
- **THEN** no identity holds `director`
