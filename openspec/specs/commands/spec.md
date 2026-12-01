# commands Specification

## Purpose

Capability: `cap:core-api`, `cap:event-store`

Decides whether a command troupe is given may happen, and what it says when it may not: every command is decided by a
pure decider over its consistency boundary's recorded events, and what only this clone can see can refuse a command but
never allow one (Decision troupe#562).

## Requirements

### Requirement: A command is decided by a pure decider over its boundary's events
Whether a command may happen SHALL be decided by a function of its consistency boundary's recorded events (with their
lineage) and the command alone: it gives the events to record, with the effects around them, or a refusal with its
code, problem and fix. It SHALL read no read model, file, lease or clock.

#### Scenario: The same events, the same decision
- **WHEN** two clones hold the same events of a performance and its runs, and see the same clone-local facts
- **THEN** a command on it is decided the same way in both

### Requirement: Every refusal of a command's state comes from its decider
A refusal because of what the command's boundary holds SHALL come from the decider, with the same code, problem and fix
however the command reached it. Refusals made while resolving the command (its reference, its identity), by a
clone-local check, by its claim or lock, or by an effect SHALL be the named exceptions.

#### Scenario: Refused before and inside the locks alike
- **WHEN** another command settles a step while a second one waits for its lock
- **THEN** the second is refused from the same table, as it would have been had it arrived after

### Requirement: What only this clone can see can only refuse
A check only this clone can make (something drives the performance here; it was run in another clone; its lock is held
by a process that has ended) SHALL run in the command's handler, before or after the decider, and SHALL only refuse: it
SHALL never make a command the decider refuses happen.

#### Scenario: A performance run in another clone
- **WHEN** a performance whose recorded state would let accept keep its work was run in another clone, and a person runs
  `troupe accept <performance>` here
- **THEN** it is refused with `performance.elsewhere`, and nothing is recorded

### Requirement: A command is decided again under its locks
A command SHALL be decided again once it holds its claim and lock, from its boundary read again, for the same target
as its first decision, and the fresh decision SHALL be the one it acts on. A check made while holding the claim SHALL
leave out the caller's own hold.

#### Scenario: Beaten to the lock
- **WHEN** two people approve the same waiting step at once
- **THEN** one approval is recorded, and the other is refused because the step is settled

#### Scenario: Waiting for the claim while the flow went on
- **WHEN** a second `troupe approve <performance>` waits for the claim while the first approves step 1 and the flow
  goes on to wait at step 2
- **THEN** the second is refused because step 1 is settled, and step 2's work is neither approved nor kept

#### Scenario: Inside its own claim
- **WHEN** approve holds a performance's claim and decides again
- **THEN** it doesn't read its own claim as something else driving the performance

### Requirement: A refusal names only commands its state allows
A refusal's fix, a command's closing hint, and the settle hint an error exit adds SHALL name only commands the same
state allows, so that following one succeeds or is refused as the first message said.

#### Scenario: Following the fix
- **WHEN** a command is refused, and a person runs a command its fix names, with nothing else changed
- **THEN** that command succeeds, unless the first refusal said to wait and try again (`performance.running`,
  `performance.lock-held`), when it's refused the same way until whatever holds it stops

### Requirement: An aggregate's guards stay as the last line
Events a decider allows SHALL be recorded through their aggregates, whose own guards SHALL still refuse an event out of
sequence, recording nothing.

#### Scenario: A decider's mistake
- **WHEN** a decision would settle a run whose changes are already settled
- **THEN** the run aggregate refuses it, and nothing in the batch is recorded
