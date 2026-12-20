## ADDED Requirements

### Requirement: Answering for a role you don't hold needs --override
A person whose identity doesn't hold the question's role (spec: people), an unmatched identity included, SHALL be
refused with `question.not-held` unless they give `--override`, recording nothing. The refusal SHALL name the
performance, the role and its holders, or say nobody holds it, and its fix SHALL name `--override`. With
`--override`, the answer SHALL be recorded. Nothing SHALL be refused because a role has no holder.

#### Scenario: Answering a question you don't hold the role of
- **WHEN** `sam` holds `qa`, a performance 01JD6… asks `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok"`
- **THEN** it is refused with `question.not-held`: "01JD6… is for qa (held by sam); you don't hold qa", its fix
  naming `--override` to answer anyway, and the question stays open

#### Scenario: Answering anyway
- **WHEN** `sam` holds `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok" --override`
- **THEN** the answer is recorded, and the performance carries on

#### Scenario: A role nobody holds
- **WHEN** a question asks `qa`, which nobody holds, and a person answers it without `--override`
- **THEN** it is refused with `question.not-held`, saying nobody holds qa, and its fix names `--override`

#### Scenario: A holder answering
- **WHEN** `sam` holds `qa`, and sam answers a question for `qa` without `--override`
- **THEN** the answer is recorded

#### Scenario: No people configured
- **WHEN** config declares no people, and a person answers a question for `director` without `--override`
- **THEN** the answer is recorded, as a holder's

#### Scenario: An identity nobody lists
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob answers a question for `director` without
  `--override`
- **THEN** it is refused with `question.not-held`, naming the role's holders

### Requirement: An agent can't answer a question
An answer from an identity whose kind is `agent` SHALL be refused with `question.not-a-holder`, naming the role and
saying that, for now, only a person can answer for a role, with or without `--override`, and nothing SHALL be
recorded.

#### Scenario: An agent answering
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine"` is run
- **THEN** it is refused with `question.not-a-holder`, saying only a person can answer for a role for now, and the
  question stays open

#### Scenario: An agent overriding
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine" --override` is run
- **THEN** it is refused with `question.not-a-holder`, and the question stays open

### Requirement: troupe's own answer records no holder
troupe's own answer to a question, taken when its deadline passed, SHALL record no `holder`: it says nothing about
holding the role. Status and logs SHALL show it for the role, neither as a holder's nor as an override.

#### Scenario: troupe's answer after the deadline
- **WHEN** a question for `director` whose deadline takes the recommendation passes unanswered, and a person resumes
  the performance
- **THEN** the answer event's lineage names troupe, its payload holds role `director` and no `holder`, and `troupe logs`
  shows the answer by troupe, for director, the recommendation

## MODIFIED Requirements

### Requirement: Answering can be rehearsed
`troupe answer <id> <value> --reason TEXT --rehearse` SHALL make every check answering makes, the value's parse and
whether the person holds the question's role included, show the remaining steps as perform's rehearsal does, and
record nothing.

#### Scenario: Rehearsing a wrong answer
- **WHEN** a person runs `troupe answer 01JD6 maybe --reason "x" --rehearse` on a yes-no question
- **THEN** it is refused with `question.invalid-answer`, and nothing is recorded

#### Scenario: Rehearsing a right answer
- **WHEN** a person runs `troupe answer 01JD6 yes --reason "fine" --rehearse`
- **THEN** it shows the remaining steps' rehearsal, the question stays open, and nothing is recorded

#### Scenario: Rehearsing an answer for a role you don't hold
- **WHEN** `sam` holds `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok" --rehearse` on a question for `qa`
- **THEN** it is refused with `question.not-held`, and nothing is recorded

### Requirement: Logs show the question and its answer
An ask run's log SHALL show the question asked (its headline and role) and, once answered, the answer with who gave
it, in which role and their reason, in the order they were recorded. An answer from someone who didn't hold the role
SHALL be shown as an override: for the role, as an override. `troupe status <run>` SHALL show the same for an ask run.

#### Scenario: Logs of an answered question
- **WHEN** a person runs `troupe logs` on an ask run that ada answered yes with "looks fine"
- **THEN** it shows the question for director, then ada's answer yes, as director, with "looks fine", then the end

#### Scenario: Logs of an override
- **WHEN** `sam` holds `qa`, and ada, whose email `ada` lists, answered a question for `qa` yes with `--override`
- **THEN** `troupe logs` shows `answered yes by ada@example.com (person ada), for qa, as an override`, with their reason
- **AND** `troupe status <run>` shows the same

### Requirement: The question and its answer are events with lineage
The question SHALL be recorded in its run's pause, with troupe's lineage. The answer SHALL be its own event on the ask
run, recorded with the run's end in one batch, whose lineage names who answered, via the surface they used, with their
reason, and whose payload holds the answer as a typed value, the role they answered in, whether they held it
(`holder`, never what kind of actor it is), and whether it was the recommendation.

#### Scenario: The answer's lineage
- **WHEN** ada answers yes with `--reason "looks fine"`
- **THEN** the answer event's lineage names ada, via cli, with reason "looks fine", and its payload holds `yes`, role
  `director`, `holder` true and that it wasn't the recommendation

#### Scenario: An override's record
- **WHEN** `sam` holds `qa`, and ada answers a question for `qa` with `--override`
- **THEN** the answer event's payload holds role `qa` and `holder` false, and its lineage actor names the person `ada`

## REMOVED Requirements

### Requirement: For now, any person can answer a question for any role
**Reason**: troupe now checks whether the person answering holds the question's role: a person who doesn't must give
`--override`, and an agent stays refused.
**Migration**: Answer a question for a role you don't hold with `troupe answer <performance> <value> --reason TEXT
--override`. The agent refusal is kept in "An agent can't answer a question".
