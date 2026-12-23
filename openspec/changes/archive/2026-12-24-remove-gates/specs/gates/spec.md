## REMOVED Requirements

### Requirement: A worktree run that succeeds with changes passes a gate
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A flow's work goes on by its step's exit (spec: flows), and lands through the landing check at the flow's end (spec: landing-check).

### Requirement: Approvers are tried in order
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Write an approval as a flow step, such as an `ask` step whose choices are its exits. An actor's `approvers` are refused (spec: actors).

### Requirement: troupe approves clean changes by itself
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: The landing check applies the whole diff at the landing, all or nothing, and records `troupe: clean` (spec: landing-check).

### Requirement: An approval is recorded in the lineage of the event that keeps the work
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: The landing's acceptance lists every exit chosen on its path, then troupe's landing outcome (spec: landing-check, lineage).

### Requirement: A pass is recorded with its reason
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A conflict at the landing is recorded as `Run.LandingConflicted` with its files (spec: landing-check).

### Requirement: Approving a cue keeps the work
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Answer the flow's approval step with `troupe answer`, or settle a landing conflict with `troupe accept` (spec: landing-check).

### Requirement: Rejecting a cue removes the worktree
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Route an approval step's exit to `discard`, or settle held work with `troupe discard`.

### Requirement: A cue is answered once
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A question is answered once (spec: questions); a landing conflict is settled once (spec: landing-check).

### Requirement: A worktree run's start records its approvers and where they came from
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: None: no run records approvers. A step's exits are recorded in the performance's start (spec: flows).

### Requirement: A run's summary shows its gate
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A run's summary shows its exit; the landing run's shows the landing's outcome (spec: landing-check).

### Requirement: Status lists every open cue
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Status lists open questions and landing conflicts (spec: questions, landing-check).

### Requirement: Logs show a run's gate after its events
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Logs show a landing conflict and its settling after the run's events (spec: landing-check).

### Requirement: Approve and reject commands
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: `troupe approve` and `troupe reject` are refused with `cli.removed` until 1.0 (spec: cli). Use `troupe answer`, `troupe accept` or `troupe discard`.

### Requirement: Status shows open cues and a run's gate
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Status shows a landing conflict with its files and its fix (spec: landing-check).

### Requirement: A cue is answered only in its performance's home
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A landing conflict is settled only in its performance's home (spec: landing-check).

### Requirement: Reaching a role other than troupe raises a cue
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: A role is asked through an `ask` step; a landing conflict is recorded for `director` until #900 (spec: landing-check).

### Requirement: Answering a cue for a role you don't hold needs --override
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: Answering a question keeps its own holder rule (spec: questions). Anyone may settle a landing conflict, with no `--override` (spec: landing-check).

### Requirement: An agent can't answer a cue
**Reason**: Gates are removed in 0.8.0 (#898, #660; owner, 2026-12-22, #881 Q1 and Q2): an approval is an ordinary flow step whose exits are its outcomes, and troupe's automatic keep survives only as the built-in landing check.
**Migration**: An agent can't answer a person's question (spec: questions). An agent identity may accept or discard, a landing conflict included (spec: landing-check; owner, 2026-12-24).
