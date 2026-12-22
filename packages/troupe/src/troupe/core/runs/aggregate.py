"""The run aggregate (spec: runs; perform-status-logs design D8; account-for-every-worktree
design D1 to D4).

A run is its own stream, keyed by its run id (a UUID minted by perform). Its events:

- ``Run.Started``: recorded before the run's workspace is made and its runner starts, once every
  check that can refuse the run has passed. It holds the actor's name, the runner requested, the
  stage's admission, the effect check, the direction as an artifact reference, the config version
  the run used (config-model design D14), its workspace (worktree-stage design D7), and what the
  run does when its context fills, with where that came from (compaction-opt-in design D3), and
  its step in its performance: the step's id, its ``seq`` (its place in the order the
  performance's runs started, from 1) and, after the first, ``came_from``, the run before it and
  the exit that routed here (flow-steps-map design D5; its lineage names the performance). For a
  worktree, that's where the worktree will be, so an event names it before any part of it exists.
- ``Run.WorktreeMade``: a worktree run's clone mechanisms, once its worktree is made and before its
  runner starts.
- ``Run.Reported``: one per run event, holding the runner's ``seq`` and the event as received. The
  ``seq`` is payload, never the stream's version (the library numbers versions from 1). The first
  is the runner's init, which names the runner that reported.
- ``Run.Noticed``: one per notice troupe raised for the run, holding the notice as protocol data, in
  the order troupe raised it among the run's events. Recorded by the person's command, between the
  start and the end; it has no ``seq``, which numbers only the runner's events (run-notices-in-
  history design D1, D4).
- ``Run.Ended``: the outcome the run host derived, whether recording failed part-way, and, for a
  worktree run, the changes captured from its worktree.
- ``Run.Exited``: the exit the step took, with its reason: the one its agent chose with Finish or
  an answer chose, its step's single exit, ``failed`` or ``timeout``, in the same batch as the end,
  never apart from it; a cancelled run takes none (flow-steps-map design D4; step-exits design D4).
- ``Run.GatePassed``: troupe couldn't keep a worktree run's changes at its gate (they conflict
  with the working tree), so it passed the gate to the next approver. At most one, after the end
  and before any cue (manual-gates design D1, D4).
- ``Run.CueRaised``: the gate reached a role other than troupe, with a brief. At most one.
- ``Run.ChangesApproved``: a flow's step before its last was let through its gate, so its work
  goes on to the next step (actor-sequences design D5); or, marked ``atEnd``, the flow's last actor
  step, with tool steps after it, was approved to be kept when the flow ends. That one doesn't
  settle the run: its landing (a pass and cue, an acceptance or a rejection) or a whole discard
  follows (pause-and-resume design D13).
- ``Run.Paused`` and ``Run.Resumed``: a tool's run paused on a cue, and was carried on, once each,
  before its end (pause-and-resume design D6). Only a time cue is resumed. An actor's run pauses
  when its agent calls a pausing tool mid-step, any number of times, each resumed (or, for an
  ``ask``, answered) before the next pause or the end, and reports no run event while it waits
  (runner-resume design D8; mid-step-ask design D7).
- ``Run.Answered``: the question a run paused on was answered, with the typed answer, the role it
  was answered in and whether it was the recommendation. Only after an answer cue, at most once a
  pause, before the end, and never beside a resume (questions design D6). An agent's question
  timed out with a limit that fails the step ends its run ``failed``, only after the timed-out
  notice (mid-step-ask design D9).
- ``Run.Observed``: what a source answered about the pull request transition a wait-for waits on,
  by the source's system actor: as the step starts or the agent calls it (before its pause, or its
  end when it has already happened), and on each resume, any number of times. A run paused on an
  event is resumed only after a ``reached`` observation since its pause, never early; past its
  deadline, a ``wait-for.timed-out`` notice comes before its failed end (wait-for design D4, D5).

A tool's run (pause-and-resume design D4) starts naming ``tool`` (``{name, inputs}``) instead of an
actor, runner, stage, effect check, direction and workspace, and ends with its ``output``,
``failed`` with none and a notice before it when the tool can't do what its step asks (questions
design D5), or ``cancelled`` with none when its performance is discarded while it's paused.
- ``Run.ChangesAccepted``, ``Run.ChangesDiscarded`` or ``Run.ChangesRejected``: what was done with
  a worktree run's changes. At most one of them, after the end: settling is final (worktree-stage
  design D6, D7). While a cue is open, only an acceptance approved in the cue's role, or a
  rejection, settles them; a rejection needs an open cue. One exception: a flow's step let go on
  (``Run.ChangesApproved``) whose work no later step took on, because the flow stopped first, may
  then be accepted or discarded once, as the flow is settled whole (``whole``; actor-sequences
  design D8).

A field with nothing to say (recording that didn't fail, a start with no runtime) is left
out of the stored event, so each such parameter defaults to None and the event reads back without
it (omit-nulls design D4).

The aggregate refuses a ``seq`` that isn't the next one, a report or a notice after the end, a
second end, a worktree made for a run in the theatre, twice, or after the runner reported, and a
second settling of the changes: each is a fault (a bug or a replay), never retried. The commands
that settle changes check the run first (troupe.core.runs.changes), so the aggregate's refusals are
the backstop. The topics are these classes' import paths, so this module isn't moved without
registering the old topics with the library.
"""

from typing import Any
from uuid import UUID

from eventsourcing.domain import Aggregate, event

from troupe.core import gates
from troupe.core.errors import TroupeError
from troupe.core.notices import QUESTION_TIMED_OUT, WAIT_FOR_NO_SUCH_PR, WAIT_FOR_TIMED_OUT
from troupe.core.runs import exits


def _out_of_sequence(run_id: str, problem: str, **details: object) -> TroupeError:
    return TroupeError(
        "run.out-of-sequence",
        problem=f"Run {run_id}: {problem}",
        fix="This is a fault in troupe, or a replay of events already recorded: nothing was "
        "written for it. Report it, with the run id, at https://github.com/troupe-run/troupe/issues",
        details={"run": run_id, **details},
    )


class Run(Aggregate):
    """One run of an actor, from its start to its end."""

    @staticmethod
    def create_id(run_id: str) -> UUID:
        return UUID(run_id)

    @event("Started")
    def __init__(
        self,
        run_id: str,
        config: list[str],
        step: str | int,
        seq: int | None = None,
        actor: str | None = None,
        runner_requested: str | None = None,
        stage: dict[str, Any] | None = None,
        effect_check: dict[str, Any] | None = None,
        direction: str | None = None,
        workspace: dict[str, Any] | None = None,
        on_context_full: dict[str, Any] | None = None,
        passthrough: dict[str, Any] | None = None,
        limits: dict[str, Any] | None = None,
        runtime: dict[str, Any] | None = None,
        approvers: dict[str, Any] | None = None,
        tool: dict[str, Any] | None = None,
        came_from: dict[str, Any] | None = None,
    ) -> None:
        self.run_id = run_id
        self.tool = tool
        """A tool's run: ``{name, inputs}``; None for an actor's run (pause-and-resume D4)."""
        self.paused = False
        self.waiting_for: str | None = None
        """The kind of cue a pause waits for: ``time``, ``answer`` or ``event``; None before a
        pause."""
        self.seen = False
        """Its latest pause, on an event, has a ``reached`` observation since it (wait-for design
        D4)."""
        self.unseeable = False
        """Its latest pause, an agent's on an event, has a ``wait-for.no-such-pr`` notice since it:
        troupe carries the agent on with the error as the call's result (wait-for design D7)."""
        self.resumed = False
        self.answered = False
        self.timed_out = False
        """Its question's deadline passed and its limit failed the step: a ``question.timed-out``
        notice came after its pause on an answer (question-timeouts design D8)."""
        self.at_end = False
        """The changes were approved to be kept at the flow's end (pause-and-resume D13)."""
        self.step = step
        """The step's id in its flow, or the actor's name for an actor's performance (flow-steps-map
        design D5, D6); a number in a start an older troupe recorded, read only as history (D8)."""
        self.seq = seq
        """Its place in the order its performance's runs started, from 1; None in a start an older
        troupe recorded (D8). Every start this troupe records has it (run-started.schema.json)."""
        self.came_from = came_from
        """The run before it and the exit that routed here, ``{run, exit}``; None for the first."""
        self.exited: str | None = None
        """The exit its ``Run.Exited`` recorded; None before it, or for a run that ended with
        none."""
        self.approvers = approvers
        self.runtime = runtime
        self.on_context_full = on_context_full
        self.passthrough = passthrough
        """An actor's run's pass-through list, names only (env-passthrough design D9); None for a
        tool's run."""
        self.limits = limits
        """An actor's run's limits as resolved at its start, which its later parts run under
        (run-limits design D8); None for a tool's run."""
        self.actor = actor
        self.runner_requested = runner_requested
        self.stage = stage
        self.effect_check = effect_check
        self.direction = direction
        self.config = config
        self.workspace = workspace
        self.worktree_made = False
        self.next_seq = 0
        self.ended = False
        self.settled: str | None = None
        self.passed = False
        self.cue: str | None = None
        """The role an open cue is for; None while no cue is raised."""

    def made_worktree(self, clones: list[str]) -> None:
        """Record that the run's worktree is made, with the clone mechanisms it used. Refused for a
        run in the theatre, a second time, and once the runner has reported or the run ended."""
        if (self.workspace or {}).get("kind") != "worktree":
            raise _out_of_sequence(self.run_id, "a worktree was made for a run in the theatre.")
        if self.worktree_made:
            raise _out_of_sequence(self.run_id, "its worktree is already recorded as made.")
        if self.next_seq > 0 or self.ended:
            raise _out_of_sequence(
                self.run_id, "its worktree was made after its runner reported or it ended."
            )
        self._worktree_made(clones=clones)

    @event("WorktreeMade")
    def _worktree_made(self, clones: list[str]) -> None:
        self.worktree_made = True

    @property
    def carried_on(self) -> bool:
        """Whether its latest pause was carried on: resumed, or, for a question, answered
        (mid-step-ask design D7)."""
        return self.resumed or self.answered

    def report(self, seq: int, run_event: dict[str, Any]) -> None:
        """Record the run event numbered ``seq``. Refused unless it is the next one."""
        if self.ended:
            raise _out_of_sequence(
                self.run_id, f"run event {seq} arrived after the run ended.", seq=seq
            )
        if self.paused and not self.carried_on:
            raise _out_of_sequence(
                self.run_id, f"run event {seq} arrived while the run was paused.", seq=seq
            )
        if seq != self.next_seq or run_event.get("seq") != seq:
            raise _out_of_sequence(
                self.run_id,
                f"run event {seq} isn't the next one; the run expects {self.next_seq}.",
                seq=seq,
                expected=self.next_seq,
            )
        self._reported(seq=seq, event=run_event)

    @event("Reported")
    def _reported(self, seq: int, event: dict[str, Any]) -> None:
        self.next_seq = seq + 1

    def notice(self, notice: dict[str, Any]) -> None:
        """Record a notice troupe raised for the run (notice.schema.json data). Refused once the
        run has ended. It doesn't count as a run event: the next ``seq`` is unchanged."""
        if self.ended:
            raise _out_of_sequence(
                self.run_id, f"notice {notice.get('code')} arrived after the run ended."
            )
        self._noticed(notice=notice)

    @event("Noticed")
    def _noticed(self, notice: dict[str, Any]) -> None:
        if notice.get("code") == QUESTION_TIMED_OUT and self.waiting_for == "answer":
            self.timed_out = True
        if notice.get("code") == WAIT_FOR_TIMED_OUT and self.waiting_for == "event":
            self.timed_out = True
        if notice.get("code") == WAIT_FOR_NO_SUCH_PR and self.waiting_for == "event":
            self.unseeable = self.tool is None and self.paused and not self.resumed

    def observe(self, observation: dict[str, Any]) -> None:
        """Record what a source answered about the transition a wait-for waits on (Run.Observed's
        payload, wait-for design D4, D5): as the step starts or the agent calls it, before its pause
        or its end, and while it waits on an event, any number of times. Refused once it has ended,
        while it waits on a time or an answer, and for a tool's run carried on."""
        if self.ended:
            raise _out_of_sequence(self.run_id, "an observation came after the run ended.")
        waiting = self.paused and not self.carried_on
        if waiting and self.waiting_for != "event":
            raise _out_of_sequence(
                self.run_id, "an observation came while it waits on a time or an answer."
            )
        if self.tool is not None and self.paused and self.carried_on:
            raise _out_of_sequence(self.run_id, "an observation came after a tool's run resumed.")
        self._observed(**observation)

    @event("Observed")
    def _observed(
        self,
        source: str,
        subject: dict[str, Any],
        transition: str,
        outcome: str,
        state: dict[str, Any],
        event: dict[str, Any] | None = None,
    ) -> None:
        if self.paused and not self.carried_on and outcome == "reached":
            self.seen = True

    def end(
        self,
        outcome: dict[str, Any],
        recording: dict[str, Any] | None,
        changes: dict[str, Any] | None = None,
        choosable: list[str] | None = None,
        chosen: dict[str, Any] | None = None,
    ) -> None:
        """Record how the run ended, with a worktree run's changes, and the exit it took: of
        ``choosable``, its step's exits a run can choose (``done`` when not given), the one
        ``chosen``, else its agent's Finish (step-exits design D4). Refused if it already has."""
        if self.ended:
            raise _out_of_sequence(self.run_id, "the run's end is already recorded.")
        if self.tool is not None:
            raise _out_of_sequence(self.run_id, "a tool's run ended as an actor's run does.")
        # Discarding it while it waits ends it cancelled (runner-resume design D8, D12). An agent's
        # question carries it on once answered, and a limit that fails the step ends it failed,
        # only after its timed-out notice (mid-step-ask design D7, D9).
        cancelled = outcome.get("outcome") == "cancelled"
        timed_out = self.timed_out and not self.answered and outcome.get("outcome") == "failed"
        if self.paused and not self.carried_on and not (cancelled or timed_out):
            raise _out_of_sequence(
                self.run_id, "it ended while still paused, with no resume or answer."
            )
        self._ended(outcome=outcome, recording=recording, changes=changes)
        self._exit(outcome, deadline_failed=timed_out, choosable=choosable, chosen=chosen)

    def end_tool(
        self,
        outcome: dict[str, Any],
        output: dict[str, Any] | None,
        choosable: list[str] | None = None,
        chosen: dict[str, Any] | None = None,
    ) -> None:
        """Record how a tool's run ended, with its output. Refused for an actor's run, a second
        time, and while it's paused with no resume or answer, but for a ``cancelled`` end, with no
        output, when its performance is discarded (pause-and-resume D6, D8; questions D6). Only a
        ``succeeded`` end has output: a ``failed`` one (questions D5) and a ``could-not-start`` one,
        when a reference resolved to a value its tool input refuses (step-references D6), have
        none."""
        if self.tool is None:
            raise _out_of_sequence(self.run_id, "an actor's run ended as a tool's run does.")
        if self.ended:
            raise _out_of_sequence(self.run_id, "the run's end is already recorded.")
        cancelled = outcome.get("outcome") == "cancelled"
        # A question whose limit failed the step ends failed, with no answer (question-timeouts
        # D8): only after its timed-out notice.
        timed_out = self.timed_out and not self.answered and outcome.get("outcome") == "failed"
        if self.paused and not self.carried_on and not (cancelled or timed_out):
            raise _out_of_sequence(
                self.run_id, "it ended while still paused, with no resume or answer."
            )
        succeeded = outcome.get("outcome") == "succeeded"
        if succeeded != (output is not None):
            raise _out_of_sequence(
                self.run_id, "a tool's end carries its output exactly when it succeeded."
            )
        self._ended(outcome=outcome, output=output)
        self._exit(outcome, deadline_failed=timed_out, choosable=choosable, chosen=chosen)

    def _exit(
        self,
        outcome: dict[str, Any],
        *,
        deadline_failed: bool,
        choosable: list[str] | None,
        chosen: dict[str, Any] | None,
    ) -> None:
        # In the same batch as its end, so no run ends without its exit (flow-steps-map D4).
        if not self.ended:
            raise _out_of_sequence(self.run_id, "an exit came before its end.")
        offered = choosable or [exits.DONE]
        picked = chosen if chosen is not None else exits.chosen_in(outcome)
        if picked is not None and len(offered) > 1 and picked.get("exit") not in offered:
            raise _out_of_sequence(
                self.run_id, "its exit chosen isn't one its step can choose (step-exits D4)."
            )
        exited = exits.exit_of(
            outcome, choosable=offered, chosen=chosen, deadline_failed=deadline_failed
        )
        if exited is None:
            return
        if self.exited is not None:
            raise _out_of_sequence(self.run_id, "its exit is already recorded.")
        self._exited(**exited.to_data())

    @event("Exited")
    def _exited(self, exit: str, reason: str | None = None) -> None:
        self.exited = exit

    @event("Ended")
    def _ended(
        self,
        outcome: dict[str, Any],
        recording: dict[str, Any] | None = None,
        changes: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
    ) -> None:
        self.ended = True

    def pause(self, cue: dict[str, Any], mid_step: dict[str, Any] | None = None) -> None:
        """Record that the run paused on ``cue`` (cue data, pause-and-resume D6). A tool's run
        pauses once, after the start and before the end. An actor's run pauses mid-step, with
        ``mid_step`` (Run.Paused's actor form: ``call``, ``conversation``, ``part``, ``scratch``, a
        worktree run's ``workspace`` and an expecting run's ``expected``), any number of times,
        each after the last one's resume, or its answer when it asked a question (runner-resume
        design D8, D10; mid-step-ask design D7)."""
        if self.ended or (self.paused and not self.carried_on):
            raise _out_of_sequence(self.run_id, "a pause came while it was paused, or late.")
        if self.tool is not None and (self.paused or mid_step is not None):
            raise _out_of_sequence(self.run_id, "a tool's run paused twice, or mid-step.")
        if self.tool is None and mid_step is None:
            raise _out_of_sequence(self.run_id, "an actor's run paused other than mid-step.")
        self._paused(cue=cue, **(mid_step or {}))

    @event("Paused")
    def _paused(
        self,
        cue: dict[str, Any],
        call: dict[str, Any] | None = None,
        conversation: str | None = None,
        part: dict[str, Any] | None = None,
        workspace: dict[str, Any] | None = None,
        scratch: str | None = None,
        expected: dict[str, str] | None = None,
    ) -> None:
        self.paused = True
        self.resumed = False
        # Each of an agent's pauses is answered, or times out, on its own (mid-step-ask D7).
        self.answered = False
        self.timed_out = False
        self.seen = False
        self.unseeable = False
        self.waiting_for = str(cue.get("kind"))

    def resume(self, *, early: bool) -> None:
        """Record that a paused run was carried on, ``early`` when cut short before its cue was
        due. Once, only after a pause on a time, or on an event troupe has since seen happen, or
        an agent's whose pull request troupe found isn't there (never early: wait-for design D4,
        D7), and before the end."""
        on_event = self.waiting_for == "event" and (self.seen or self.unseeable) and not early
        if (self.waiting_for != "time" and not on_event) or self.resumed or self.ended:
            raise _out_of_sequence(
                self.run_id,
                "a resume came with no pause on a time or a seen event, twice or late.",
            )
        self._resumed(early=early)

    @event("Resumed")
    def _resumed(self, early: bool) -> None:
        self.resumed = True

    def answer(
        self, answer: dict[str, Any], role: str, *, holder: bool | None, recommended: bool
    ) -> None:
        """Record that the question the run paused on was answered with ``answer`` (a typed value's
        data), in ``role``, and whether whoever answered held it (``holder``), None, left out, for
        troupe's own answer after the question's deadline (role-holders design D5). Once a pause,
        only after a pause on an answer cue and before the end (questions D6). An agent's question
        is never followed by a resume: the answer carries its run on (mid-step-ask design D7)."""
        if self.waiting_for != "answer" or self.answered or self.timed_out or self.ended:
            raise _out_of_sequence(
                self.run_id,
                "an answer came with no question asked, twice, after it timed out, or late.",
            )
        self._answered(answer=answer, role=role, holder=holder, recommended=recommended)

    @event("Answered")
    def _answered(
        self, answer: dict[str, Any], role: str, recommended: bool, holder: bool | None = None
    ) -> None:
        self.answered = True

    def _can_settle(self, *, whole: bool = False) -> None:
        self._no_tool("settling changes")
        if not self.ended:
            raise TroupeError(
                "run.not-ended",
                problem=f"Run {self.run_id} has no recorded end, so its changes can't be settled.",
                fix=f"Wait for the run to end, then try again: troupe status {self.run_id}",
                details={"run": self.run_id},
            )
        if self.settled is not None and not (self.settled == "approved" and (whole or self.at_end)):
            # A step let go on isn't final (#553 deep review pass 9, N9-1).
            fix = (
                "Its work went on to its flow's next step, so it's settled with the flow's work: "
                "through its performance, with troupe accept or troupe discard, once the flow has "
                "stopped."
                if self.settled == "approved"
                else "Nothing more can be done with them: settling a run's changes is final."
            )
            raise TroupeError(
                "run.changes-settled",
                problem=f"Run {self.run_id}'s changes were already {self.settled}.",
                fix=fix,
                details={"run": self.run_id, "settled": self.settled},
            )

    def _no_tool(self, what: str) -> None:
        """A tool's run changes no files, so it reaches no gate and has no changes to settle."""
        if self.tool is not None:
            raise _out_of_sequence(self.run_id, f"{what} came for a tool's run, which has none.")

    def _at_gate(self, what: str) -> None:
        self._no_tool(what)
        landing = self.settled == "approved" and self.at_end
        if not self.ended or (self.settled is not None and not landing):
            raise _out_of_sequence(self.run_id, f"{what} came before its end or after it settled.")

    def pass_gate(self, approver: str, to: str, files: list[str]) -> None:
        """Record that ``approver`` couldn't keep the changes (``files`` conflict) and passed the
        gate to ``to``. Only troupe passes, once, before any cue."""
        self._at_gate("a pass")
        if self.passed or self.cue is not None or approver != gates.TROUPE:
            raise _out_of_sequence(self.run_id, f"{approver} passed its gate out of turn.")
        self._gate_passed(approver=approver, to=to, reason="conflict", files=files)

    @event("GatePassed")
    def _gate_passed(self, approver: str, to: str, reason: str, files: list[str]) -> None:
        self.passed = True

    def raise_cue(self, role: str, brief: dict[str, Any]) -> None:
        """Record a cue for ``role``, with its brief. Once, after the end and before settling."""
        self._at_gate("a cue")
        if self.cue is not None:
            raise _out_of_sequence(self.run_id, "its cue is already raised.")
        self._cue_raised(role=role, brief=brief)

    @event("CueRaised")
    def _cue_raised(self, role: str, brief: dict[str, Any]) -> None:
        self.cue = role

    def accept_changes(
        self,
        diff: str,
        files: list[str],
        *,
        approved_as: str | None = None,
        whole: bool = False,
    ) -> None:
        """Record that the run's diff was applied to the theatre. Refused before the end, once
        the changes are settled, and while a cue is open unless approved in its role
        (``approved_as``: the role of the approval the acceptance's lineage carries). ``whole``:
        a stopped flow settled through this step, whose work went on to a step that never took
        it on, so its approval isn't final (actor-sequences design D8)."""
        self._can_settle(whole=whole)
        if self.cue is not None and approved_as != self.cue:
            raise gates.waiting_at_gate(self.run_id, self.cue, discarding=False)
        self._changes_accepted(diff=diff, files=files)

    @event("ChangesAccepted")
    def _changes_accepted(self, diff: str, files: list[str]) -> None:
        self.settled = "accepted"

    def discard_changes(self, *, whole: bool = False, unanswered: bool = False) -> None:
        """Record that the run's worktree was removed. Refused once the changes are settled. An
        interrupted run, which has no end, can be discarded. ``whole``: as accept_changes.
        ``unanswered``: its cue, still open, will never be answered, so it's discarded with it:
        its flow holds progress recorded in another clone (#553, design D12, E3), or is split
        across branches (owner, 2026-11-30)."""
        self._no_tool("a discard")
        if self.settled is not None:
            self._can_settle(whole=whole)
        if self.cue is not None and not unanswered:
            raise gates.waiting_at_gate(self.run_id, self.cue, discarding=True)
        self._changes_discarded()

    @event("ChangesDiscarded")
    def _changes_discarded(self) -> None:
        self.settled = "discarded"

    def approve_changes(self, role: str, *, at_end: bool = False) -> None:
        """Record that ``role`` let a flow's step's work go on to the next step (spec: flows,
        "Before the last step, approving lets the work go on"), or, ``at_end``, approved the
        flow's last actor step's work to be kept when the flow ends (pause-and-resume D13).
        Refused before the end and once the changes are settled; while a cue is open, only in the
        cue's role."""
        self._can_settle()
        if self.settled is not None:  # approved at the end already: only the landing follows
            raise _out_of_sequence(self.run_id, "its changes were approved a second time.")
        if self.cue is not None and role != self.cue:
            raise gates.waiting_at_gate(self.run_id, self.cue, discarding=False)
        self._changes_approved(role=role, atEnd=True if at_end else None)

    @event("ChangesApproved")
    def _changes_approved(self, role: str, atEnd: bool | None = None) -> None:  # noqa: N803
        self.settled = "approved"
        self.at_end = bool(atEnd)
        self.cue = None  # answered
        self.passed = False  # a pass at the landing is the landing's own

    def reject_changes(self, role: str, holder: bool) -> None:
        """Record that the open cue's role rejected the changes, and whether whoever rejected
        held it (role-holders design D5). Needs an open cue for ``role``."""
        self._can_settle()
        if self.cue != role:
            raise gates.no_cue(self.run_id, "pending")
        self._changes_rejected(role=role, holder=holder)

    @event("ChangesRejected")
    def _changes_rejected(self, role: str, holder: bool) -> None:
        self.settled = "rejected"


STARTED = "troupe.core.runs.aggregate:Run.Started"
WORKTREE_MADE = "troupe.core.runs.aggregate:Run.WorktreeMade"
REPORTED = "troupe.core.runs.aggregate:Run.Reported"
NOTICED = "troupe.core.runs.aggregate:Run.Noticed"
ENDED = "troupe.core.runs.aggregate:Run.Ended"
EXITED = "troupe.core.runs.aggregate:Run.Exited"
CHANGES_ACCEPTED = "troupe.core.runs.aggregate:Run.ChangesAccepted"
CHANGES_DISCARDED = "troupe.core.runs.aggregate:Run.ChangesDiscarded"
GATE_PASSED = "troupe.core.runs.aggregate:Run.GatePassed"
CUE_RAISED = "troupe.core.runs.aggregate:Run.CueRaised"
CHANGES_REJECTED = "troupe.core.runs.aggregate:Run.ChangesRejected"
CHANGES_APPROVED = "troupe.core.runs.aggregate:Run.ChangesApproved"
PAUSED = "troupe.core.runs.aggregate:Run.Paused"
RESUMED = "troupe.core.runs.aggregate:Run.Resumed"
ANSWERED = "troupe.core.runs.aggregate:Run.Answered"
OBSERVED = "troupe.core.runs.aggregate:Run.Observed"
TOPICS = (
    STARTED,
    WORKTREE_MADE,
    REPORTED,
    NOTICED,
    ENDED,
    EXITED,
    CHANGES_ACCEPTED,
    CHANGES_DISCARDED,
    GATE_PASSED,
    CUE_RAISED,
    CHANGES_REJECTED,
    CHANGES_APPROVED,
    PAUSED,
    RESUMED,
    ANSWERED,
    OBSERVED,
)
"""Every topic a run records."""
