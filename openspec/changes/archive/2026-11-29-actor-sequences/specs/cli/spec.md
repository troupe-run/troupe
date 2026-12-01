## REMOVED Requirements

### Requirement: Perform's exit code follows the run's outcome
**Reason**: A performance can now fail though its last run succeeded, so perform's exit code follows the performance's
outcome, and approve exits the same way when it carries a flow on (owner, 2026-11-29). The requirement moves to the
performances spec, as "Perform's exit code follows the performance's outcome", with every scenario it had.
**Migration**: None for a run that fails, is cancelled or waits. A run that succeeded in a performance that failed,
as when its changes couldn't be captured, now exits 1 instead of 0.
