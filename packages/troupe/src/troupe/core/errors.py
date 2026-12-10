"""Structured errors, mirroring protocol/schemas/error.schema.json.

Every failure troupe reports is a TroupeError. Surfaces render it in their own words; the code
identifies it. Each code is declared once, in CODES, with the exit code the CLI uses for it.
"""

from dataclasses import dataclass, field
from typing import Any

from troupe.core.exit_codes import ExitCode

BUG_REPORT_URL = "https://github.com/troupe-run/troupe/issues"

CODES: dict[str, ExitCode] = {
    "internal.unexpected": ExitCode.FAILURE,
    "usage.invalid": ExitCode.USAGE,
    "usage.unknown-command": ExitCode.USAGE,
    "usage.unknown-flag": ExitCode.USAGE,
    "usage.dash-value": ExitCode.USAGE,
    "usage.missing-argument": ExitCode.USAGE,
    "usage.missing-one-of": ExitCode.USAGE,
    "usage.conflicting-options": ExitCode.USAGE,
    "usage.extra-argument": ExitCode.USAGE,
    "usage.missing-value": ExitCode.USAGE,
    "usage.invalid-value": ExitCode.USAGE,
    "lock.timeout": ExitCode.FAILURE,
    "lock.already-held": ExitCode.FAILURE,
    "replace.in-use": ExitCode.FAILURE,
    "replace.failed": ExitCode.FAILURE,
    "clone.failed": ExitCode.FAILURE,
    "runner.start-failed": ExitCode.FAILURE,
    "runner.incompatible": ExitCode.FAILURE,
    "runner.start-timeout": ExitCode.FAILURE,
    "runner.cannot-resume": ExitCode.FAILURE,
    "runner.protocol": ExitCode.FAILURE,
    "runner.crashed": ExitCode.FAILURE,
    "run.error-result": ExitCode.FAILURE,
    "run.effect-missing": ExitCode.FAILURE,
    "effects.outside-declared": ExitCode.FAILURE,
    "effects.check-failed": ExitCode.FAILURE,
    "effects.audit-failed": ExitCode.FAILURE,
    "run.scratch-in-theatre": ExitCode.FAILURE,
    "run.timeout": ExitCode.FAILURE,
    "run.limit-invalid": ExitCode.FAILURE,
    "run.authentication": ExitCode.FAILURE,
    "run.transcript-too-large": ExitCode.FAILURE,
    "run.unclean-exit": ExitCode.FAILURE,
    "artifact.missing": ExitCode.FAILURE,
    "artifact.corrupt": ExitCode.FAILURE,
    "artifact.write-failed": ExitCode.FAILURE,
    "artifact.unknown-store": ExitCode.FAILURE,
    # The event store, identity and version control (event-store design D12).
    "events.version-conflict": ExitCode.FAILURE,
    "events.stream-forked": ExitCode.FAILURE,
    "events.history-not-here": ExitCode.FAILURE,
    "events.settle-incomplete": ExitCode.FAILURE,
    "events.missing-parent": ExitCode.FAILURE,
    # A person's drop of an abandoned edit (abandoned-edits design D4).
    "events.not-droppable": ExitCode.FAILURE,
    "events.required-missing": ExitCode.FAILURE,
    "events.malformed-record": ExitCode.FAILURE,
    "events.unknown-format": ExitCode.FAILURE,
    "events.lineage-invalid": ExitCode.FAILURE,
    "events.cause-unknown": ExitCode.FAILURE,
    "events.unknown-store": ExitCode.FAILURE,
    "events.subscription-not-stopped": ExitCode.FAILURE,
    "identity.unresolved": ExitCode.FAILURE,
    "identity.invalid-override": ExitCode.FAILURE,
    "identity.ambiguous": ExitCode.FAILURE,
    "identity.unknown-source": ExitCode.FAILURE,
    "vcs.unknown-adapter": ExitCode.FAILURE,
    "vcs.failed": ExitCode.FAILURE,
    # A theatre is made only in a repository (init-and-audition design D7).
    "vcs.not-a-repository": ExitCode.FAILURE,
    # Run worktrees (worktree-stage design D9). contributing/event-store.md lists the vcs one,
    # contributing/runs.md the others.
    "vcs.worktrees-unsupported": ExitCode.FAILURE,
    # An unborn branch's short name git's answers can't settle (unborn-branch-short-name design D2).
    # contributing/event-store.md lists it.
    "vcs.short-name-undecided": ExitCode.FAILURE,
    "workspace.no-head": ExitCode.FAILURE,
    "workspace.diff-too-large": ExitCode.FAILURE,
    "command.timeout": ExitCode.FAILURE,
    "command.not-found": ExitCode.FAILURE,
    "command.output-too-large": ExitCode.FAILURE,
    "environment.policy-invalid": ExitCode.FAILURE,
    # The machine's zone can't be named (wait-until design D8). contributing/platform.md lists it.
    "environment.zone-unknown": ExitCode.FAILURE,
    # perform, status and logs (perform-status-logs design D15). contributing/runs.md lists them.
    "policy.invalid-value": ExitCode.FAILURE,
    "policy.compaction-forbidden": ExitCode.FAILURE,
    "policy.runner-env-forbidden": ExitCode.FAILURE,
    "policy.runner-env-unmasked": ExitCode.FAILURE,
    # A pass-through list troupe can't honour (env-passthrough design D6). contributing/runs.md
    # lists them.
    "runner-env.reserved": ExitCode.FAILURE,
    "runner-env.duplicate": ExitCode.FAILURE,
    "runner-env.credential": ExitCode.FAILURE,
    "runner-env.too-short": ExitCode.FAILURE,
    "policy.limit-exceeded": ExitCode.FAILURE,
    # Settings (mark-config-resolved design D1). contributing/config.md lists it.
    "settings.invalid-value": ExitCode.FAILURE,
    "stage.unknown": ExitCode.FAILURE,
    "stage.effects-unenforced": ExitCode.FAILURE,
    "theatre.not-found": ExitCode.FAILURE,
    "theatre.exists": ExitCode.FAILURE,
    "runner.unknown": ExitCode.FAILURE,
    "runner.not-installed": ExitCode.FAILURE,
    # Signal sources (signal-sources design D8). contributing/config.md lists them.
    "source.unknown": ExitCode.FAILURE,
    "source.not-installed": ExitCode.FAILURE,
    "source.invalid-value": ExitCode.FAILURE,
    "source.credential-invalid": ExitCode.FAILURE,
    "source.insecure-endpoint": ExitCode.FAILURE,
    "source.no-remote": ExitCode.FAILURE,
    "source.timeout": ExitCode.FAILURE,
    "source.protocol-violation": ExitCode.FAILURE,
    "source.refused": ExitCode.FAILURE,
    # Runtimes (runtimes design D10). contributing/config.md lists them.
    "runtime.invalid-value": ExitCode.FAILURE,
    "runtime.no-model": ExitCode.FAILURE,
    "runtime.credential-unset": ExitCode.FAILURE,
    "runtime.credential-malformed": ExitCode.FAILURE,
    "runtime.credential-too-short": ExitCode.FAILURE,
    "runtime.insecure-endpoint": ExitCode.FAILURE,
    "runtime.unfit": ExitCode.FAILURE,
    "config.not-resolvable": ExitCode.USAGE,
    "config.version-unknown": ExitCode.FAILURE,
    "run.out-of-sequence": ExitCode.FAILURE,
    "run.recording-failed": ExitCode.FAILURE,
    "run.not-found": ExitCode.FAILURE,
    "run.ambiguous-id": ExitCode.FAILURE,
    # Performances (performances design D1, D6, D8). contributing/runs.md lists them.
    "performance.out-of-sequence": ExitCode.FAILURE,
    "performance.settled-whole": ExitCode.FAILURE,
    "performance.split": ExitCode.FAILURE,
    "performance.running": ExitCode.FAILURE,
    "performance.lock-held": ExitCode.FAILURE,
    "performance.elsewhere": ExitCode.FAILURE,
    # A paused performance (pause-and-resume D8). contributing/runs.md lists them.
    "performance.not-due": ExitCode.FAILURE,
    "performance.not-paused": ExitCode.FAILURE,
    "performance.waiting": ExitCode.FAILURE,
    # A flow's inputs and references (step-references D4, D6). contributing/runs.md lists them.
    "performance.input-refused": ExitCode.USAGE,
    "performance.timeout-refused": ExitCode.USAGE,
    "run.reference-refused": ExitCode.FAILURE,
    # An actor's outputs (agent-step-tools D8, D9). contributing/runs.md lists them.
    "performance.runner-lacks-step-tools": ExitCode.FAILURE,
    "run.step-tools-unsupported": ExitCode.FAILURE,
    "run.output-missing": ExitCode.FAILURE,
    "run.output-refused": ExitCode.FAILURE,
    # A performance that asks a question (questions D9). contributing/runs.md lists them.
    "performance.asking": ExitCode.FAILURE,
    "performance.not-asking": ExitCode.FAILURE,
    "question.invalid-answer": ExitCode.FAILURE,
    "question.not-a-holder": ExitCode.FAILURE,
    "question.no-recommendation": ExitCode.FAILURE,
    # A performance waiting on a wait-for (wait-for design D8). contributing/runs.md lists them.
    "performance.still-waiting": ExitCode.FAILURE,
    "performance.cannot-cut-short": ExitCode.FAILURE,
    # An agent's ask run's end: its recommendation stopped fitting between the runner's check and
    # troupe's (mid-step-ask design D5). A flow's ask step records only the notice of that name.
    "question.no-longer-fits": ExitCode.FAILURE,
    # A run's changes (worktree-stage design D6, D9). contributing/runs.md lists them.
    "run.not-ended": ExitCode.FAILURE,
    "run.cannot-carry-on": ExitCode.FAILURE,
    "run.no-changes": ExitCode.FAILURE,
    "run.changes-uncaptured": ExitCode.FAILURE,
    "run.changes-conflict": ExitCode.FAILURE,
    "run.changes-settled": ExitCode.FAILURE,
    "run.not-a-worktree": ExitCode.FAILURE,
    # A run's gate (manual-gates design D7). contributing/runs.md lists them.
    "run.waiting-at-gate": ExitCode.FAILURE,
    "gate.no-cue": ExitCode.FAILURE,
    "gate.not-a-holder": ExitCode.FAILURE,
    # A request that isn't understood is a usage error from any surface (design D15).
    "client.invalid-request": ExitCode.USAGE,
    "client.unknown-method": ExitCode.USAGE,
    # Config (config-model design). contributing/config.md lists them.
    "schemas.plugin-missing": ExitCode.FAILURE,
    # The protocol version troupe records (protocol-own-release design D4). protocol/README.md.
    "schemas.protocol-version-invalid": ExitCode.FAILURE,
    "config.invalid": ExitCode.FAILURE,
    "config.path-malformed": ExitCode.FAILURE,
    "config.conflict": ExitCode.FAILURE,
    "config.unknown-file": ExitCode.FAILURE,
    "config.file-not-troupes": ExitCode.FAILURE,
    "config.local-malformed": ExitCode.FAILURE,
    # Reading hand edits back (hand-edit-sweep design D2, D4, D6, D10).
    "config.file-invalid": ExitCode.FAILURE,
    "config.file-changing": ExitCode.FAILURE,
    "config.write-back-failed": ExitCode.FAILURE,
    # Dropping or keeping an abandoned edit (abandoned-edits design D6). contributing/config.md
    # lists them.
    "config.no-round-trip": ExitCode.FAILURE,
    "config.round-trip-kept": ExitCode.FAILURE,
    "config.unknown-actor": ExitCode.FAILURE,
    "actor.cannot-pause": ExitCode.FAILURE,
    # Renaming an actor, runtime or flow (config-mv design D5, D6).
    "config.move-not-entity": ExitCode.FAILURE,
    "config.move-built-in": ExitCode.FAILURE,
    "config.move-source-missing": ExitCode.FAILURE,
    "config.move-target-exists": ExitCode.FAILURE,
    "config.move-ambiguous": ExitCode.FAILURE,
}


@dataclass(eq=False)
class TroupeError(Exception):
    """A failure with a stable code, the problem, the fix, and optionally the path concerned."""

    code: str
    problem: str
    fix: str
    path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.code not in CODES:
            msg = f"undeclared error code {self.code!r}: add it to troupe.core.errors.CODES"
            raise ValueError(msg)
        super().__init__(self.problem)

    @property
    def exit_code(self) -> ExitCode:
        return CODES[self.code]

    def to_data(self) -> dict[str, Any]:
        """The error as protocol data (error.schema.json)."""
        data: dict[str, Any] = {"code": self.code, "problem": self.problem, "fix": self.fix}
        if self.path is not None:
            data["path"] = self.path
        if self.details:
            data["details"] = self.details
        return data
