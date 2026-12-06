# Spec Delta: installation

## ADDED Requirements

### Requirement: A leg split into shards checks the install on its first shard
Where CI splits a platform and Python leg's tests into shards, the install check SHALL run on that leg's first shard
and on no other, so each platform and Python still checks the documented install exactly once per full check.

#### Scenario: A leg split into shards
- **WHEN** CI runs the full check on a pull request, and a Windows Python's tests run as shards 1/2 and 2/2
- **THEN** the shard 1/2 job runs the install check for that Python, and the shard 2/2 job doesn't

#### Scenario: A leg that isn't split
- **WHEN** CI runs the full check on a pull request
- **THEN** each Linux and macOS leg runs the install check, as before
