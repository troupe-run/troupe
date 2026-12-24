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
- ``Run.LandingConflicted``: troupe's landing check couldn't apply the flow's work, held by this
  run, to the working tree, so it waits on a cue for ``director`` until accept or discard settles
  it. At most one, after the end and before any settle (remove-gates design D3).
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
- ``Run.ChangesAccepted`` or ``Run.ChangesDiscarded``: what was done with a worktree run's
  changes. At most one of them, after the end: settling is final (worktree-stage design D6, D7).
  After a landing conflict, each names the cue's role and whether its actor held it (remove-gates
  design D5).

A troupe before remove-gates also recorded ``Run.GatePassed``, ``Run.CueRaised``,
``Run.ChangesApproved`` and ``Run.ChangesRejected``. They're replayed, so such a performance can be
read as history and discarded, and never recorded (design D10).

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

from troupe.core.errors import TroupeError
from troupe.core.notices import QUESTION_TIMED_OUT, WAIT_FOR_NO_SUCH_PR, WAIT_FOR_TIMED_OUT
from troupe.core.runs import exits
from troupe.core.runs.visit_limits import VISIT_LIMIT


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
        approvers: dict[str, Any] | None = None,  # an older troupe's start: replayed only (D10)
        tool: dict[str, Any] | None = None,
        came_from: dict[str, Any] | None = None,
        person: dict[str, Any] | None = None,
    ) -> None:
        self.run_id = run_id
        self.tool = tool
        """A tool's run: ``{name, inputs}``; None for an actor's run (pause-and-resume D4)."""
        self.person = person
        """A person's step: ``{role}``; None for an actor's or a tool's run (person-steps design
        D9)."""
        self.base: str | None = None
        """A person's step's branch's first commit, as its Run.WorktreeMade recorded it; None for
        any other run, or before its worktree is made."""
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
        self.conflicted: str | None = None
        """The role its landing conflict's cue is for; None unless the landing conflicted
        (remove-gates design D3)."""
        self.cue: str | None = None
        """An older troupe's open gate cue, replayed only (design D10)."""

    def made_worktree(self, clones: list[str], base: str | None = None) -> None:
        """Record that the run's worktree is made, with the clone mechanisms it used and, for a
        person's step, its branch's first commit (``base``, person-steps design D9). Refused for
        a run in the theatre, a second time, and once the runner has reported or the run ended."""
        if (self.workspace or {}).get("kind") != "worktree":
            raise _out_of_sequence(self.run_id, "a worktree was made for a run in the theatre.")
        if self.worktree_made:
            raise _out_of_sequence(self.run_id, "its worktree is already recorded as made.")
        if self.next_seq > 0 or self.ended:
            raise _out_of_sequence(
                self.run_id, "its worktree was made after its runner reported or it ended."
            )
        if (base is None) != (self.person is None):
            raise _out_of_sequence(
                self.run_id, "a worktree's base is recorded for a person's step, and only there."
            )
        self._worktree_made(clones=clones, **({"base": base} if base is not None else {}))

    @event("WorktreeMade")
    def _worktree_made(self, clones: list[str], base: str | None = None) -> None:
        self.worktree_made = True
        self.base = base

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
        role: str | None = None,
        stop: dict[str, Any] | None = None,
    ) -> None:
        """Record how the run ended, with a worktree run's changes, and the exit it took: of
        ``choosable``, its step's exits a run can choose (``done`` when not given), the one
        ``chosen``, else its agent's Finish (step-exits design D4); ``failed``, reason
        ``visit-limit``, when that exit's route met the visit limit ``stop`` (step-loops design
        D2). A role's step's exit records its ``role``, with ``holder: true`` whoever took it
        (agent-roles design D2). Refused if it already has."""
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
        self._exit(
            outcome,
            deadline_failed=timed_out,
            choosable=choosable,
            chosen=chosen,
            role=role,
            stop=stop,
        )

    def end_tool(
        self,
        outcome: dict[str, Any],
        output: dict[str, Any] | None,
        choosable: list[str] | None = None,
        chosen: dict[str, Any] | None = None,
        stop: dict[str, Any] | None = None,
    ) -> None:
        """Record how a tool's run ended, with its output, and its exit as ``end`` records it.
        Refused for an actor's run, a second time, and while it's paused with no resume or
        answer, but for a ``cancelled`` end, with no output, when its performance is discarded
        (pause-and-resume D6, D8; questions D6). Only a ``succeeded`` end has output: a
        ``failed`` one (questions D5) and a ``could-not-start`` one, when a reference resolved to
        a value its tool input refuses (step-references D6), have none."""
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
        self._exit(
            outcome, deadline_failed=timed_out, choosable=choosable, chosen=chosen, stop=stop
        )

    def end_person(
        self,
        outcome: dict[str, Any],
        changes: dict[str, Any] | None = None,
        choosable: list[str] | None = None,
        chosen: dict[str, Any] | None = None,
        *,
        holder: bool = True,
        timed_out: bool = False,
        commit: str | None = None,
        stop: dict[str, Any] | None = None,
    ) -> None:
        """Record how a person's step ended, with its changes once done, and the exit it took:
        ``chosen`` by the person, who held its role or not (``holder``), or troupe's failed exit,
        or its timeout exit once its deadline has passed (``timed_out``), as its role's holder
        (person-steps design D2, D4, D10), and the commit ``done`` took (D5); ``failed``, reason
        ``visit-limit``, when that exit's route met the visit limit ``stop`` (D19). Refused for any
        other run, a second time, and while it waits but for a cancelled end, when its performance
        is discarded, or a could-not-start one before it waited."""
        if self.person is None:
            raise _out_of_sequence(self.run_id, "a run ended as a person's step does.")
        if self.ended:
            raise _out_of_sequence(self.run_id, "the run's end is already recorded.")
        kind = outcome.get("outcome")
        if kind == "succeeded" and (not self.paused or chosen is None):
            raise _out_of_sequence(
                self.run_id, "a person's step succeeds only once done, with the exit chosen."
            )
        if kind == "could-not-start" and self.paused:
            raise _out_of_sequence(self.run_id, "a person's step that waited can't fail to start.")
        if timed_out and (kind != "failed" or not self.paused):
            raise _out_of_sequence(self.run_id, "a person's step times out only while it waits.")
        if commit is not None and kind != "succeeded":
            raise _out_of_sequence(self.run_id, "only a person's step done takes a commit.")
        if commit is not None:
            self._ended(outcome=outcome, changes=changes, commit=commit)
        else:
            self._ended(outcome=outcome, changes=changes)
        self._exit(
            outcome,
            deadline_failed=timed_out,
            choosable=choosable,
            chosen=chosen,
            role=str(self.person["role"]),
            holder=holder,
            stop=stop,
        )

    def _exit(
        self,
        outcome: dict[str, Any],
        *,
        deadline_failed: bool,
        choosable: list[str] | None,
        chosen: dict[str, Any] | None,
        role: str | None = None,
        stop: dict[str, Any] | None = None,
        holder: bool = True,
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
            if stop is not None:
                raise _out_of_sequence(self.run_id, "a run that took no exit met a visit limit.")
            return
        if self.exited is not None:
            raise _out_of_sequence(self.run_id, "its exit is already recorded.")
        # Passed only when it has a role: the event would record a None field (agent-roles D2).
        # A person's step records whether its doer holds the role (person-steps design D2).
        held: dict[str, Any] = {"role": role, "holder": holder} if role is not None else {}
        if stop is not None:
            # Its route met a visit limit: troupe's failed, naming it (step-loops design D2).
            if stop.get("chose") != exited.exit:
                raise _out_of_sequence(
                    self.run_id, "its visit limit names an exit other than the one it took."
                )
            self._exited(exit=exits.FAILED, reason=VISIT_LIMIT, visitLimit=dict(stop), **held)
            return
        self._exited(**exited.to_data(), **held)

    @event("Exited")
    def _exited(
        self,
        exit: str,
        reason: str | None = None,
        role: str | None = None,
        holder: bool | None = None,
        visitLimit: dict[str, Any] | None = None,  # noqa: N803 - the event's field
    ) -> None:
        self.exited = exit

    @event("Ended")
    def _ended(
        self,
        outcome: dict[str, Any],
        recording: dict[str, Any] | None = None,
        changes: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        commit: str | None = None,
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
        if self.person is not None:
            if self.paused or mid_step is not None or not self.worktree_made:
                raise _out_of_sequence(
                    self.run_id, "a person's step paused twice, mid-step, or before its worktree."
                )
        elif self.tool is None and mid_step is None:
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

    def _can_settle(self) -> None:
        self._no_tool("settling changes")
        if not self.ended:
            raise TroupeError(
                "run.not-ended",
                problem=f"Run {self.run_id} has no recorded end, so its changes can't be settled.",
                fix=f"Wait for the run to end, then try again: troupe status {self.run_id}",
                details={"run": self.run_id},
            )
        if self.settled is not None:
            raise TroupeError(
                "run.changes-settled",
                problem=f"Run {self.run_id}'s changes were already {self.settled}.",
                fix="Nothing more can be done with them: settling a run's changes is final.",
                details={"run": self.run_id, "settled": self.settled},
            )

    def _no_tool(self, what: str) -> None:
        """A tool's run changes no files, so it has no changes to land or settle."""
        if self.tool is not None:
            raise _out_of_sequence(self.run_id, f"{what} came for a tool's run, which has none.")

    def conflict_landing(self, files: list[str], role: str) -> None:
        """Record that troupe's landing check couldn't apply the flow's work (``files``
        conflict), so it waits on a cue for ``role`` (remove-gates design D3). Once, after the
        end and before the changes are settled."""
        self._no_tool("a landing conflict")
        if not self.ended or self.settled is not None or self.conflicted is not None:
            raise _out_of_sequence(
                self.run_id, "a landing conflict came before its end, twice, or after it settled."
            )
        self._landing_conflicted(files=files, role=role)

    @event("LandingConflicted")
    def _landing_conflicted(self, files: list[str], role: str) -> None:
        self.conflicted = role

    def accept_changes(
        self, diff: str, files: list[str], *, role: str | None = None, holder: bool | None = None
    ) -> None:
        """Record that the run's diff was applied to the theatre. Refused before the end and once
        the changes are settled. ``role`` and ``holder``: a person settling a landing conflict,
        in its cue's role, and whether they hold it (remove-gates design D5); given exactly when
        the landing conflicted."""
        self._can_settle()
        self._settles_conflict(role, holder)
        self._changes_accepted(diff=diff, files=files, role=role, holder=holder)

    @event("ChangesAccepted")
    def _changes_accepted(
        self, diff: str, files: list[str], role: str | None = None, holder: bool | None = None
    ) -> None:
        self.settled = "accepted"

    def discard_changes(
        self, *, role: str | None = None, holder: bool | None = None, unanswered: bool = False
    ) -> None:
        """Record that the run's worktree was removed. Refused once the changes are settled. An
        interrupted run, which has no end, can be discarded. ``role`` and ``holder``: as
        accept_changes, for a conflicted landing. ``unanswered``: its landing conflict will never
        be settled here, so it's discarded with it: its flow holds progress recorded in another
        clone, or is split across branches."""
        self._no_tool("a discard")
        if self.settled is not None:
            self._can_settle()
        if not unanswered:
            self._settles_conflict(role, holder)
        self._changes_discarded(role=role, holder=holder)

    @event("ChangesDiscarded")
    def _changes_discarded(self, role: str | None = None, holder: bool | None = None) -> None:
        self.settled = "discarded"

    def _settles_conflict(self, role: str | None, holder: bool | None) -> None:
        """A settle names the conflict's role and whether its actor holds it exactly when the
        landing conflicted (remove-gates design D5)."""
        if (role is None) != (holder is None) or (role is not None) != (
            self.conflicted is not None
        ):
            raise _out_of_sequence(
                self.run_id,
                "a settle named a conflict's role and holder where there was no landing "
                "conflict, or none where there was.",
            )
        if role is not None and role != self.conflicted:
            raise _out_of_sequence(self.run_id, f"a settle named {role}, not its cue's role.")

    # Gates' events, recorded by a troupe before remove-gates: replayed only, so an older
    # performance can be read as history and discarded (design D10). Nothing records them.

    @event("GatePassed")
    def _gate_passed(self, approver: str, to: str, reason: str, files: list[str]) -> None:
        pass

    @event("CueRaised")
    def _cue_raised(self, role: str, brief: dict[str, Any]) -> None:
        self.cue = role

    @event("ChangesApproved")
    def _changes_approved(self, role: str, atEnd: bool | None = None) -> None:  # noqa: N803
        # Its work went on, which settles nothing now (design D7): discarding the performance
        # removes its worktree as it does a current step's.
        self.cue = None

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
LANDING_CONFLICTED = "troupe.core.runs.aggregate:Run.LandingConflicted"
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
    LANDING_CONFLICTED,
    PAUSED,
    RESUMED,
    ANSWERED,
    OBSERVED,
)
"""Every topic a run records."""
OLD_TOPICS = (GATE_PASSED, CUE_RAISED, CHANGES_REJECTED, CHANGES_APPROVED)
"""The gates' topics, which a troupe before remove-gates recorded: read only by the old-record
reader and replayed by the aggregate, never recorded (remove-gates design D10)."""
