# Spec Delta

## MODIFIED Requirements

### Requirement: Following notices a run that stops without an end
While following, a run whose `perform` stops without recording an end SHALL be noticed within
`LOGS_LEASE_CHECK_SECONDS`, though nothing was written. Following SHALL then stop with the notice `run.interrupted`.

#### Scenario: Perform dies while the run is followed
- **WHEN** a person follows a running run's logs, with the store's fallback poll and check intervals set past the
  test's length so that nothing else wakes following, and its `perform` is killed once following has made its first
  lease check
- **THEN** following stops at its first lease check that starts after `perform` has ended, so within
  `LOGS_LEASE_CHECK_SECONDS` plus the time to read the run, with the run `interrupted` and the notice `run.interrupted`
