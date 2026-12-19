# people Specification

## Purpose

Capability: `cap:identity`, `cap:roles`, `cap:config`

Declares the theatre's people in config, each by a handle, with the emails that are them and the roles they hold, and
gives the rest of troupe one lookup from an identity to the person it is.

## Requirements

### Requirement: A person is declared in config by a handle
A person SHALL be declared as `people.<handle>` in the theatre's config, holding `emails`, a list of the emails that
are them, and `roles`, a list of the roles they hold, each optional. A handle SHALL follow the rule for every entity's
name: lowercase letters, digits and `-`, starting with a letter, at most 64. The handle SHALL be the person's name in
config; troupe SHALL NOT match an identity against it.

#### Scenario: Declaring a person
- **WHEN** a person runs `troupe config set 'people.sam.emails=["sam@example.com"]' 'people.sam.roles=["qa"]'`, and
  config declares `qa`
- **THEN** one change is recorded, and config's people include `sam` with that email and role

#### Scenario: A handle that isn't one
- **WHEN** a person runs `troupe config set 'people.Sam_L.emails=["sam@example.com"]'`
- **THEN** it is refused, naming `people.Sam_L` and the rule for a name, and nothing is recorded

#### Scenario: A field a person doesn't have
- **WHEN** a person runs `troupe config set people.sam.name=Sam`
- **THEN** it is refused, naming `people.sam.name` and saying a person has no such field, and nothing is recorded

#### Scenario: An identity equal to a handle
- **WHEN** config declares the person `ada` with `emails: [ada@example.com]`, and the identity is the OS login `ada`
- **THEN** the identity maps to no person

### Requirement: Only an email identifies a person
Each value in a person's `emails` SHALL be an email: text with exactly one `@`, at least one character on each side
and no white space. Any other value, such as an OS login or a service username, SHALL be refused, recording nothing,
naming `people.<handle>.emails` and the value, and asking for an email.

#### Scenario: A bare name
- **WHEN** a person runs `troupe config set 'people.ada.emails=["ada"]'`
- **THEN** it is refused, naming `people.ada.emails` and `ada` and asking for the email ada commits or answers as, and
  nothing is recorded

#### Scenario: A host's no-reply address
- **WHEN** a person runs `troupe config set 'people.sam.emails=["123+sam@users.noreply.github.com"]'`
- **THEN** the change is recorded

#### Scenario: A hand-written person file with a bare name
- **WHEN** `.troupe/people/ada.yaml` holds its schema lines and `emails: [ada]`, and a person runs `troupe sync`
- **THEN** it is refused, naming `people.ada.emails` and `ada`, and nothing is recorded

### Requirement: An email belongs to one person
Emails SHALL be compared case-insensitively. An email SHALL appear at most once across all people. A change that
would list an email twice SHALL be refused, recording nothing, naming the email and the people listing it: both
people when two list it, or the one person when they list it twice.

#### Scenario: Two people with one email
- **WHEN** `ada` lists `ada@example.com`, and a person runs `troupe config set 'people.sam.emails=["Ada@Example.com"]'`
- **THEN** it is refused, naming `people.sam.emails`, the email, `ada` and `sam`, and nothing is recorded

#### Scenario: One person listing an email twice
- **WHEN** a person runs `troupe config set 'people.ada.emails=["ada@example.com", "ADA@example.com"]'`
- **THEN** it is refused, naming `people.ada.emails` and the email, and nothing is recorded

#### Scenario: A merge that gives two people one email
- **WHEN** one branch adds `ada@example.com` to `ada`, another adds it to `sam`, and they are merged
- **THEN** the merged config is a conflict between the two changes, naming `people.sam` and the email

### Requirement: A person with no emails is told they can't be matched
A person with no emails SHALL be accepted. When a recorded change, by `config set` or by a sweep of hand edits,
touches a person who then has no emails, troupe SHALL send a `config.person-unmatched` notice naming
`people.<handle>` and saying nobody acting can be matched to them until they list an email.

#### Scenario: A person with only roles
- **WHEN** a person runs `troupe config set 'people.lee.roles=["qa"]'`, and config declares `qa`
- **THEN** the change is recorded, and a `config.person-unmatched` notice names `people.lee`

#### Scenario: A change to someone else
- **WHEN** `lee` has no emails, and a person runs `troupe config set 'people.sam.emails=["sam@example.com"]'`
- **THEN** no `config.person-unmatched` notice is sent

### Requirement: A person's roles are declared roles
Each value in a person's `roles` SHALL name a declared role (spec: roles): `director` or a role config declares. A
change that would leave a person naming any other role, `troupe` among them, SHALL be refused, recording nothing,
naming `people.<handle>.roles`, the role and the declared roles. A role SHALL appear at most once in a person's
`roles`.

#### Scenario: An undeclared role
- **WHEN** config declares `qa`, and a person runs `troupe config set 'people.sam.roles=["ops"]'`
- **THEN** it is refused, naming `people.sam.roles`, `ops`, and the roles `director` and `qa`, and nothing is
  recorded

#### Scenario: troupe as a role
- **WHEN** a person runs `troupe config set 'people.sam.roles=["troupe"]'`
- **THEN** it is refused, naming `people.sam.roles` and `troupe`, and nothing is recorded

#### Scenario: director without declaring it
- **WHEN** config declares no roles, and a person runs `troupe config set 'people.ada.roles=["director"]'`
- **THEN** the change is recorded

#### Scenario: Removing a role someone holds
- **WHEN** `sam` holds `qa`, and a person runs `troupe config unset roles.qa`
- **THEN** it is refused, naming `people.sam.roles`, and nothing is recorded

### Requirement: Roles are advisory
Nothing SHALL be refused because a role has no holder: a declared role nobody holds, removing the last holder of a
role, and people configured with nobody holding `director` SHALL each be accepted.

#### Scenario: Nobody holds director
- **WHEN** a person runs `troupe config set 'people.sam.emails=["sam@example.com"]' 'people.sam.roles=["qa"]'`, and
  config declares `qa`
- **THEN** the change is recorded, though nobody holds `director`

#### Scenario: Removing the last holder
- **WHEN** only `sam` holds `qa`, and a person runs `troupe config unset people.sam`
- **THEN** the change is recorded, and `qa` is still declared

### Requirement: An identity maps to the person whose emails hold it
The person an identity maps to SHALL be the one whose `emails` hold the identity's raw value, whichever source
resolved it, compared case-insensitively. An identity that no person lists, or that isn't an email, SHALL map to no
person. A role's holders SHALL be the people whose `roles` name it, in handle order.

#### Scenario: A git email in another case
- **WHEN** `ada` lists `ada@example.com`, and git's `user.email` is `Ada@Example.com`
- **THEN** the identity maps to `ada`

#### Scenario: An override's email
- **WHEN** `ada` lists `ada@personal.dev`, and `TROUPE_ACTOR` is `human:ada@personal.dev`
- **THEN** the identity maps to `ada`

#### Scenario: An identity nobody lists
- **WHEN** the identity is `bob@example.com`, and no person lists it
- **THEN** it maps to no person

#### Scenario: A role's holders
- **WHEN** `sam` and `ada` hold `qa`, and `lee` doesn't
- **THEN** `qa`'s holders are `ada` and `sam`

### Requirement: A person's shape doesn't say what kind of actor holds a role
Holding a role SHALL mean the same whatever holds it. Nothing in a role, and nothing in how a person's roles are
checked or looked up, SHALL depend on the holder being a person, so that agents holding roles later is an addition,
not a change to people or roles.

#### Scenario: The lookup takes the identity's value
- **WHEN** an identity's value is `ada@example.com`, whether its kind is `human` or `agent`
- **THEN** the lookup gives the same person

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
