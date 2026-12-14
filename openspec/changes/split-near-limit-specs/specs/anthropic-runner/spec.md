## REMOVED Requirements

### Requirement: The service comes from the run's runtime
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: The library finds nothing of its own
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: The runtime's endpoint is the API's base URL
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: The credential is read from TROUPE_RUNTIME_CREDENTIAL
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: The credential goes only in the Authorization header
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: A service's echo of the credential is masked
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: A credential never travels in the clear
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: Redirects are never followed
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-service/spec.md`.

### Requirement: Transient failures are retried by the runner, not the library
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: A rate limit's Retry-After is honoured within a named cap
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: Failures retrying can't fix end the run at once
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: An endpoint or service that can't serve the run is a configuration failure
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: A broken stream is retried as a network failure
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: A reply the runner can't read ends the run
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: The runner's unexpected failure is a runner failure
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.

### Requirement: A context-length refusal ends the run with context-length
**Reason**: Moved unchanged, to keep the anthropic-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/anthropic-runner-failures/spec.md`.
