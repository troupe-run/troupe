## REMOVED Requirements

### Requirement: troupe is reserved
**Reason**: `discard` and `stop` are reserved too, for actors and flows as well as roles: config's "Some names are
reserved" holds the one set, with this requirement's scenarios.
**Migration**: None. A role named `troupe` is still refused, saying it's troupe's own automatic approver.
