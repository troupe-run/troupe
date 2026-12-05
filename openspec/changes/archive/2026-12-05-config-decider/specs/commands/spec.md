## MODIFIED Requirements

### Requirement: A command is decided again under its locks
A command SHALL be decided again once it holds its claim and lock, from its boundary read again, for the same target
as its first decision, and the fresh decision SHALL be the one it acts on. A check made while holding the claim SHALL
leave out the caller's own hold. A command whose boundary can only be read under its lock SHALL take it before its
first read, and is then decided once, holding it.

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

#### Scenario: Config is read under its files' lock
- **WHEN** one `troupe config set` is staging and replacing config files and a second waits for the config files'
  lock
- **THEN** the second sweeps the files only once it holds the lock, and is decided from what the first left

## ADDED Requirements

### Requirement: Config's changes are decided over the config stream
config set, unset and mv, init's change, sync, the sync other commands run first, and config get's record SHALL be
decided by one decider over the config stream's events. It SHALL give one batch: the settling event when the stream
has forked, the sweep's hand edits by the unknown author, then the command's own change, each with its own lineage.
Otherwise it SHALL give a refusal.

#### Scenario: A hand edit and a change in one batch
- **WHEN** a person has edited `.troupe/actors/tester.yaml` by hand, the config stream has forked, and they run
  `troupe config set actors.reviewer.runner=scripted`
- **THEN** one batch records the settling event, the hand edit by an unknown author, then the person's change

#### Scenario: Refused as a whole
- **WHEN** a hand edit is valid alone but the person's change makes config break a rule with it
- **THEN** the command is refused with `config.invalid`, and neither the hand edit nor the change is recorded

### Requirement: The store checks a config batch before any file is staged
Before staging any file, a config command SHALL check its batch against the store's own rules for insert, and a
refusal SHALL stage, write and record nothing. A rehearsal SHALL hold the config files' lock and run the same checks,
the store's included.

#### Scenario: A rehearsal the store would refuse
- **WHEN** the store would refuse the batch a `troupe config set` records, and the person runs it with `--rehearse`
- **THEN** the rehearsal is refused with the store's code, as the command would be

#### Scenario: A real command the store would refuse
- **WHEN** the store would refuse the batch a `troupe config set` records
- **THEN** it is refused with the store's code, and no staged file is left beside its target

### Requirement: Every config state's fixes are followed by a test
A follow-the-suggestion test SHALL build each of config's states (forked, conflicting, hand-edited, merged or
conflicted by git, hand-written, holding an unknown file, moved by hand, with an abandoned edit), ask config set,
unset, mv, sync, sync --force and config get of each, and follow every command a refusal's fix names.

#### Scenario: A fix's command succeeds
- **WHEN** a config command is refused in one of those states, and the test runs a command its fix names
- **THEN** that command succeeds
