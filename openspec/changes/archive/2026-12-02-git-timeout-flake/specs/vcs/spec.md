## MODIFIED Requirements

### Requirement: Calls to git are bounded and fail clearly
A call to git SHALL time out after a named setting's limit. A missing `git`, a timeout, or a git failure SHALL fail
with an error naming what was run, in which directory, and the fix. It SHALL NOT wait silently. The limit on a call
that reads or writes refs, config or the index SHALL be a guard against a hang, not a bound on speed: its default,
`GIT_TIMEOUT_SECONDS`, SHALL be 60 s, so that a loaded machine's stall makes a command slower rather than failing it.

#### Scenario: git is not installed
- **WHEN** the git adapter is used and `git` isn't on the path
- **THEN** the command fails with an error that says git wasn't found and how to fix it

#### Scenario: git hangs
- **WHEN** a git call doesn't finish within its timeout
- **THEN** the command fails with an error naming the call and the timeout

#### Scenario: A slow git call is waited for
- **WHEN** a git call takes 12 s, past the 10 s limit that failed a read on a loaded CI runner (#613)
- **THEN** the command waits for it, says what it is waiting on, and goes on with git's answer
