"""Recording one run: its start, each run event and notice in the order they arrive, and its end
(spec: runs, performances; run-notices-in-history design D2 to D7; actor-sequences design D2).

Moved from troupe.core.runs.perform, which re-exports it, when perform became a driver of steps.
"""

import asyncio
import contextlib
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.masking import Masker
from troupe.core.notices import Notice
from troupe.core.runners.limit_layers import ResolvedLimits, as_resolved
from troupe.core.runners.outcome import RunOutcome
from troupe.core.runs import exits, flow_turns, gate, routes
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import Backends as Backends
from troupe.core.runs.backends import lease_dir as lease_dir
from troupe.core.runs.changes import landing
from troupe.core.runs.forks import load_run
from troupe.core.runs.handling import record
from troupe.core.runs.passthrough import Passthrough
from troupe.core.runs.plan import (
    ContextFull,
    PerformanceStart,
    Performed,
    StepPosition,
    _approvers_data,
    _StepPlan,
    _What,
)
from troupe.core.runs.starting import Start, record_start
from troupe.core.runtimes import RunRuntime
from troupe.core.sources.observe import Observation
from troupe.core.workspaces import (
    Worktree,
)
from troupe_plugin_sdk import runner as p


def _as_troupe_error(error: BaseException) -> TroupeError:
    if isinstance(error, TroupeError):
        return error
    return TroupeError(
        "internal.unexpected",
        problem=f"troupe hit an unexpected error: {type(error).__name__}: {error}",
        fix="This is a bug in troupe. Please report it at https://github.com/troupe-run/troupe/issues",
    )


@dataclass(frozen=True)
class _Failure:
    """What wasn't recorded first, and why: a run event by its seq, or a notice by its code."""

    error: TroupeError
    seq: int | None = None
    notice: str | None = None

    def to_data(self) -> dict[str, Any]:
        """The run's end's ``recording``: exactly one of failedAt and notice, and the error."""
        named: dict[str, Any] = (
            {"failedAt": self.seq} if self.seq is not None else {"notice": self.notice}
        )
        return {**named, "error": self.error.to_data()}


@dataclass
class _Entry:
    """One thing to record, in the order it reached the recorder: a run event or a notice."""

    event: p.RunEvent | None = None
    notice: dict[str, Any] | None = None
    clones: tuple[str, ...] | None = None
    """The clone mechanisms of a worktree run's made worktree."""
    done: asyncio.Future[str | None] | None = None


def _settle(entry: _Entry, at: str | None, error: BaseException | None = None) -> None:
    """Tell ``entry``'s waiter how its recording went, unless nobody is waiting any more: a waiter
    that was cancelled (say, by the run host's start timeout) cancels its future, and setting it
    then would raise and end the writer, with every entry after it left unrecorded."""
    if entry.done is None or entry.done.done():
        return
    if error is not None:
        entry.done.set_exception(error)
    else:
        entry.done.set_result(at)


_DRAIN = _Entry()
"""Tells the writer every entry before it is recorded, so the end can follow."""


def _own(
    changes: dict[str, Any] | None, outcome: str | None, position: StepPosition, exit_: str
) -> dict[str, Any] | None:
    """A run's changes as its end records them. A flow's step before the last that succeeded
    changing nothing records no diff so far either: it changed nothing, reaches no gate, and the
    next step is built on the work before it (spec: flows, "Before the last step, approving lets the
    work go on"). A step that stopped the flow keeps it, so the flow can be settled whole."""
    if (
        changes is None
        or position.lands(exit_)
        or outcome != "succeeded"
        or "diff" in changes
        or "sofar" not in changes
    ):
        return changes
    return {key: value for key, value in changes.items() if key != "sofar"}


def _cue_patch(
    approvers: Sequence[str] | None,
    changes: dict[str, Any] | None,
    outcome: str | None,
    position: StepPosition,
    *,
    exit_: str | None = None,
    built: bool,
    read: Callable[[str], bytes] | None,
) -> bytes | None:
    """The diff a landing step's cue counts, read with ``read``: at the landing step a cue names
    what keeping the work lands, the performance's diff so far. None unless the gate's first
    approver is cued (a role other than troupe) and the run reaches the gate there by ``exit_``,
    the exit it took (``done`` for a success, ``failed`` for any other end, when not given)."""
    if exit_ is None:
        exit_ = "done" if outcome == "succeeded" else "failed"
    cued_first = (
        approvers is not None
        and changes is not None
        and gate.first_is_cued(approvers)
        and position.gate(exit_) != "none"
        and gate.reaches_gate(outcome, changes, last=position.lands(exit_), built=built)
    )
    work = landing(changes, built=built) if position.lands(exit_) and changes else None
    return read(work) if cued_first and work is not None and read else None


def performance_began(
    begun: PerformanceStart, config: Sequence[str], direction_ref: str
) -> dict[str, Any]:
    """``Performance.Started``'s arguments: the performance's own direction, not its first
    step's, so carrying a flow on tells later steps what it was given."""
    return {
        "performance_id": begun.performance_id,
        "performed": begun.performed.to_data(),
        "steps": begun.steps,
        "start": begun.start,
        "direction": begun.direction_ref or direction_ref,
        "config": list(config),
        "inputs": begun.inputs_data(),
        "timeout": begun.timeout,
    }


def actor_run_started(
    *,
    run_id: str,
    what: _What,
    admission: dict[str, Any],
    direction_ref: str,
    workspace: dict[str, Any],
    context_full: ContextFull,
    passthrough: Passthrough,
    limits: ResolvedLimits,
    step: _StepPlan,
    came_from: dict[str, str] | None,
    runtime: RunRuntime | None,
) -> dict[str, Any]:
    """An actor step's ``Run.Started`` arguments."""
    return {
        "run_id": run_id,
        "actor": what.actor,
        "runner_requested": what.runner,
        "stage": admission,
        "effect_check": what.effect_check.to_data(),
        "direction": direction_ref,
        "config": list(what.config),
        "workspace": workspace,
        "on_context_full": context_full.to_data(),
        "passthrough": passthrough.to_data(),
        "limits": limits.to_data(),
        "step": step.step_id,
        "seq": step.position.index,
        "came_from": came_from,
        "runtime": runtime.to_data() if runtime is not None else None,
        "approvers": _approvers_data(step),
    }


class _Recorder:
    """Records one run's events and notices, in the order they arrive, and its end.

    One writer task records every run event and notice through a worker thread, one at a time,
    in the order they reached its queue (run-notices-in-history design D3). A notice can arrive
    from the event loop or from another thread (a workspace operation's timer), and is sent live at
    once, masked; it is queued before the start is recorded too, and the writer starts once the
    start is. A run event's caller waits for it to be recorded; a notice's doesn't. The end waits
    for the queue to empty first.
    """

    def __init__(
        self,
        performance_id: str,
        run_id: str,
        what: _What,
        store: EventStore,
        person: Command,
        agent: Command,
        admission: dict[str, Any],
        direction_ref: str,
        send: Send,
        cancel: asyncio.Event,
        context_full: ContextFull,
        runtime: RunRuntime | None = None,
        *,
        passthrough: Passthrough,
        limits: ResolvedLimits | None = None,
        step: _StepPlan | None = None,
        start: PerformanceStart | None = None,
        read: Callable[[str], bytes] | None = None,
        came_from: dict[str, str] | None = None,
    ) -> None:
        self.read = read
        """Reads an artifact: a last step's cue counts the diff so far it shows."""
        self.came_from = came_from
        """The run before this one and the exit that routed here; None for the first."""
        self.performance_id = performance_id
        self.run_id = run_id
        self.what = what
        self.step = (
            step if step is not None else _StepPlan(what, StepPosition(1, 1, step=what.actor))
        )
        self.start_of = start
        """The performance's start, recorded with this run's: the first step's only."""
        self.runtime = runtime
        self.context_full = context_full
        self.passthrough = passthrough
        self.limits = limits if limits is not None else as_resolved(None)
        """The limits its run is held to, which its start records (run-limits design D8)."""
        self.store = store
        self.stale = False
        self.person = person
        self.agent = agent
        self.admission = admission
        self.direction_ref = direction_ref
        self.workspace: dict[str, Any] = {"kind": "theatre"}
        self.send = send
        self.cancel = cancel
        self.mask = Masker(runtime.value if runtime is not None else None, passthrough.masked())
        self.loop = asyncio.get_running_loop()
        self.loop_thread = threading.get_ident()
        self.queue: asyncio.Queue[_Entry] = asyncio.Queue()
        self.writer: asyncio.Task[None] | None = None
        self.run: Run | None = None
        self.failure: _Failure | None = None

    def _start(self) -> None:
        began = None
        if self.step.position.first:
            begun = self.start_of or PerformanceStart(
                self.performance_id,
                Performed("actor", self.what.actor),
                {self.step.step_id: self.step.recorded()},
                start=self.step.step_id,
            )
            began = performance_began(begun, self.what.config, self.direction_ref)
        # The config version must still be here as the start is written: a person's drop of an
        # abandoned edit between this perform's sync and now refuses the start, never leaving a
        # run naming events that are gone (abandoned-edits design D4). The performance's start is
        # in the same batch, so neither is recorded without the other (performances design D2).
        record_start(self.store, self.person, self.starting(began))
        loaded = load_run(self.store, self.run_id)
        if not isinstance(loaded, Run):
            raise TypeError(f"run {self.run_id}'s stream doesn't hold a run")
        self.run = loaded

    def starting(self, began: dict[str, Any] | None) -> Start:
        """The run's start as the decider takes it (#591), with ``began``, its performance's."""
        return Start(
            actor_run_started(
                run_id=self.run_id,
                what=self.what,
                admission=self.admission,
                direction_ref=self.direction_ref,
                workspace=self.workspace,
                context_full=self.context_full,
                passthrough=self.passthrough,
                limits=self.limits,
                step=self.step,
                came_from=self.came_from,
                runtime=self.runtime,
            ),
            tuple(self.what.config),
            began,
        )

    async def start(self, workspace: dict[str, Any]) -> None:
        """Record the run's start, in ``workspace``, before its workspace is made and its runner
        starts; then start recording what's queued, notices raised before the start first."""
        self.workspace = workspace
        await asyncio.to_thread(self._start)
        self.writer = asyncio.create_task(self._write())
        self.unset_notice()

    def _reopened(self) -> None:
        loaded = load_run(self.store, self.run_id)
        if not isinstance(loaded, Run):
            raise TypeError(f"run {self.run_id}'s stream doesn't hold a run")
        self.run = loaded
        self.workspace = dict(loaded.workspace or {"kind": "theatre"})

    async def reopen(self) -> None:
        """Carry on recording a run whose start is recorded: an actor's run paused mid-step, which
        resume carries on as the same run (runner-resume design D10). Records nothing itself but
        the notice of its listed names that aren't set where it's carried on."""
        await asyncio.to_thread(self._reopened)
        self.writer = asyncio.create_task(self._write())
        self.unset_notice()

    def unset_notice(self) -> None:
        """Say which of the run's listed names aren't set, so its runner doesn't get them
        (env-passthrough design D5): once, as the run starts or is carried on."""
        unset = self.passthrough.unset
        if not unset:
            return
        listed_by = self.passthrough.set_by or "troupe's built-in list"
        names = ", ".join(unset)
        self.notice(
            Notice(
                "run.passthrough-unset",
                problem=f"{listed_by} lists variables that aren't set here, so the run doesn't "
                f"get them: {names}.",
                fix=f"Set them where you run troupe if the run needs them, or remove them from "
                f"{listed_by}.",
                details={"names": list(unset), "setBy": listed_by},
            )
        )

    def _made(self, clones: tuple[str, ...]) -> None:
        run = self._run()
        run.made_worktree(list(clones))
        self.person.record(run.collect_events())

    async def made(self, worktree: Worktree) -> None:
        """Record that the run's worktree is made, with its clone mechanisms, after every notice
        raised before it. A failure to record it raises, as before: the run can't start. Once
        something else failed to record, it isn't recorded, and the run is already cancelled."""
        done: asyncio.Future[str | None] = self.loop.create_future()
        self.queue.put_nowait(_Entry(clones=worktree.clones, done=done))
        await done

    def _run(self) -> Run:
        if self.run is None:
            raise RuntimeError(f"run {self.run_id}'s start isn't recorded")
        return self.run

    # Notices

    def notice(self, notice: Notice) -> None:
        """Send ``notice`` live, masked, and queue it for recording. Safe from any thread."""
        data = self.mask.data(notice.to_data())
        if not isinstance(data, dict):
            raise TypeError("a masked notice is still a JSON object")
        self.send(m.NoticeUpdate(notice=m.NoticeData.from_data(data)))
        if threading.get_ident() == self.loop_thread:
            self.queue.put_nowait(_Entry(notice=data))
        else:
            with contextlib.suppress(RuntimeError):  # the loop has closed: perform has returned
                self.loop.call_soon_threadsafe(self.queue.put_nowait, _Entry(notice=data))

    def _note(self, notice: dict[str, Any]) -> None:
        run = self._run()
        run.notice(notice)
        self.person.record(run.collect_events())

    # Run events

    def _record(self, event: p.RunEvent) -> str:
        run = self._run()
        run.report(event.seq, event.to_data())
        [recorded] = self.agent.record(run.collect_events())
        return recorded.at

    async def on_event(self, event: p.RunEvent) -> None:
        if self.failure is not None:
            return
        done: asyncio.Future[str | None] = self.loop.create_future()
        self.queue.put_nowait(_Entry(event=event, done=done))
        at = await done
        if at is None:
            return
        self.send(
            m.LoggedEvent.from_data(
                {
                    "kind": "event",
                    "runId": self.run_id,
                    "seq": event.seq,
                    "at": at,
                    "event": event.to_data(),
                }
            )
        )

    # The writer

    async def _write(self) -> None:
        """Record each queued entry in turn, until told to drain. Once a run event or a notice
        fails to record, nothing more is: a gap would break the seq rule, and the history would
        read as whole."""
        while (entry := await self.queue.get()) is not _DRAIN:
            if entry.clones is not None:
                await self._write_made(entry)
                continue
            at: str | None = None
            if self.failure is None:
                try:
                    if entry.event is not None:
                        at = await asyncio.to_thread(self._record, entry.event)
                    elif entry.notice is not None:
                        await asyncio.to_thread(self._note, entry.notice)
                except Exception as error:  # any failure to record stops the run
                    # The aggregate may have counted what wasn't recorded; the end reloads it.
                    self.stale = True
                    self.failure = _Failure(
                        _as_troupe_error(error),
                        seq=entry.event.seq if entry.event is not None else None,
                        notice=str(entry.notice["code"]) if entry.notice is not None else None,
                    )
                    self.cancel.set()
            _settle(entry, at)

    async def _write_made(self, entry: _Entry) -> None:
        if entry.done is None or entry.clones is None:
            raise TypeError("a worktree's made entry has clones and a waiter")
        if self.failure is not None:
            _settle(entry, None)
            return
        try:
            await asyncio.to_thread(self._made, entry.clones)
        except Exception as error:
            # The aggregate may have counted what wasn't recorded; the end reloads it (_end).
            self.stale = True
            _settle(entry, None, error)
            return
        _settle(entry, None)

    async def _drain(self) -> None:
        """Wait until every entry queued so far is recorded, or dropped after a failure."""
        if self.writer is None:
            return
        self.queue.put_nowait(_DRAIN)
        await self.writer
        self.writer = None

    def stop(self) -> None:
        """Stop the writer if perform is leaving without an end (it failed part-way)."""
        if self.writer is not None:
            self.writer.cancel()
            self.writer = None

    # A mid-step pause

    def _pause(
        self,
        cue: dict[str, Any],
        mid_step: dict[str, Any],
        *,
        due: bool,
        observed: Observation | None = None,
        notice: Notice | None = None,
        failed: bool = False,
    ) -> None:
        if self.stale:
            loaded = load_run(self.store, self.run_id)
            if not isinstance(loaded, Run):
                raise TypeError(f"run {self.run_id}'s stream doesn't hold a run")
            self.run = loaded
            self.stale = False
        run = self._run()
        if observed is not None and not observed.reached:
            # What troupe saw before the run waits on it, by the source (wait-for design D5).
            self._observe(run, observed)
        run.pause(cue, mid_step)
        self.agent.record(run.collect_events())
        if observed is not None and observed.reached:
            # Seen already: the pause, what the source saw, and troupe carrying it on (D5).
            self._observe(run, observed)
        if notice is not None:
            data = self.mask.data(notice.to_data())
            if not isinstance(data, dict):
                raise TypeError("a masked notice is still a JSON object")
            self.send(m.NoticeUpdate(notice=m.NoticeData.from_data(data)))
            run.notice(data)
        if notice is not None and failed:
            # The pull request isn't there: troupe says why, and carries the agent on with the
            # error as the call's result (wait-for design D7).
            run.resume(early=False)
            gate.troupe_command(self.store, self.person, notice.problem).record(
                run.collect_events()
            )
        elif notice is not None:
            # The source couldn't answer: the run waits unchecked, and says why (D7).
            self.person.record(run.collect_events())
        elif due:
            # Due at once: troupe carries it on, so the log shows the call paused and why it went
            # on (runner-resume design D8).
            run.resume(early=False)
            gate.troupe_command(self.store, self.person).record(run.collect_events())

    def _observe(self, run: Run, observed: Observation) -> None:
        run.observe(observed.to_data())
        gate.source_command(self.store, self.person, observed.source).record(run.collect_events())

    async def pause(
        self,
        cue: dict[str, Any],
        mid_step: dict[str, Any],
        *,
        due: bool,
        observed: Observation | None = None,
        notice: Notice | None = None,
        failed: bool = False,
    ) -> None:
        """Record the run's pause on its agent's pausing call, by the agent, once every run event
        and notice raised before it is recorded, so it comes after the call's ``tool_call``.
        With ``due``, troupe's resume follows, and recording carries on for the next part. A
        wait-for's observation is recorded by its source, before the pause when the run waits
        and after it when troupe carries it on. A wait-for's ``notice`` is sent and recorded
        after the pause: with ``failed``, a pull request that isn't there, troupe's resume follows
        it (wait-for design D5, D7)."""
        await self._drain()
        await asyncio.to_thread(
            self._pause, cue, mid_step, due=due, observed=observed, notice=notice, failed=failed
        )
        if due:
            self.writer = asyncio.create_task(self._write())

    # The end

    def _end(self, outcome: dict[str, Any], changes: dict[str, Any] | None) -> None:
        """Record the run's end, and what the flow engine decides goes with it in the same batch
        (``flow_turns.decide_step_end``): troupe letting the work go on, a role's cue, or the
        performance's end."""
        if self.stale:
            loaded = load_run(self.store, self.run_id)
            if not isinstance(loaded, Run):
                raise TypeError(f"run {self.run_id}'s stream doesn't hold a run")
            self.run = loaded
        self._run()
        recording = self.failure.to_data() if self.failure is not None else None
        position = self.step.position
        exited = exits.exit_of(outcome, choosable=position.choosable)
        exit_ = exited.exit if exited is not None else ""
        changes = _own(changes, outcome.get("outcome"), position, exit_)
        approvers = self.step.approvers
        # Built on earlier work: a flow's first actor step isn't, even after a tool step (D5).
        built = bool(self.workspace.get("builtOn"))
        patch = _cue_patch(
            approvers.value if approvers is not None else None,
            changes,
            outcome.get("outcome"),
            position,
            exit_=exit_,
            built=built,
            read=self.read,
        )
        decided = flow_turns.decide_step_end(
            flow_turns.StepEnded(
                performance=self.performance_id,
                run=self.run_id,
                actor=self.what.actor,
                outcome=outcome,
                recording=recording,
                changes=changes,
                first=position.first,
                built=built,
                last=position.lands(exit_),
                approvers=tuple(approvers.value) if approvers is not None else None,
                cue_patch=patch,
                ends_flow=position.ends(exit_),
                exit=exit_,
                choosable=tuple(position.choosable),
                gate=position.gate(exit_) if exited is not None else "none",
                ending=routes.ending(exit_, position.route(exit_)),
            )
        )
        record(
            self.store,
            decided.emits,
            {},
            {
                "agent": self.agent,
                "command": self.person,
                "troupe": gate.troupe_command(self.store, self.person),
            },
        )

    async def end(self, outcome: dict[str, Any], changes: dict[str, Any] | None) -> None:
        """Record the run's end, once every run event and notice raised before it is recorded."""
        await self._drain()
        await asyncio.to_thread(self._end, outcome, changes)


def recording_failed(
    run_id: str,
    failure: _Failure | None,
    outcome: RunOutcome,
    *,
    ended: TroupeError | None,
    paused: str | None = None,
) -> TroupeError:
    """run.recording-failed. ``paused``: the performance of a run whose part paused after its
    recording failed, so neither its pause nor an end was recorded."""
    transcript = outcome.transcript
    first = failure.error if failure is not None else ended
    if first is None:
        raise ValueError("a recording failure needs something that failed")
    if failure is None:
        where = "for the run's end"
    elif failure.seq is not None:
        where = f"from run event {failure.seq} on"
    else:
        where = f"from the notice {failure.notice} on"
    if paused is not None:
        end = "Its agent paused it, but neither the pause nor an end was recorded, so status "
        end += "shows it as interrupted."
    elif ended is not None:
        end = "Its end couldn't be recorded either, so status shows it as interrupted."
    else:
        end = "Its end was recorded, saying where recording stopped."
    return TroupeError(
        "run.recording-failed",
        problem=f"Run {run_id} couldn't be recorded {where}: {first.problem} The run was "
        f"stopped. {end}",
        fix=f"{first.fix} The run's transcript is kept as {transcript or 'nothing'}.",
        details=_recording_details(run_id, failure, first, outcome, ended=ended),
    )


def _recording_details(
    run_id: str,
    failure: _Failure | None,
    first: TroupeError,
    outcome: RunOutcome,
    *,
    ended: TroupeError | None,
) -> dict[str, object]:
    """run.recording-failed's details, leaving out what it can't name: no seq when no run event
    failed, no notice when no notice failed, no end error when the end was recorded, no transcript
    or its format when the runner never started."""
    details: dict[str, object] = {"run": run_id, "error": first.to_data()}
    if failure is not None and failure.seq is not None:
        details["failedAt"] = failure.seq
    if failure is not None and failure.notice is not None:
        details["notice"] = failure.notice
    if ended is not None:
        details["endError"] = ended.to_data()
    if outcome.transcript is not None and outcome.transcript_format is not None:
        details["transcript"] = outcome.transcript
        details["transcriptFormat"] = str(outcome.transcript_format)
    return details
