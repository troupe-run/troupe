"""perform, status, logs, diff, accept, discard, approve and reject on the command line (spec: cli,
status-and-logs, gates; perform-status-logs design D14; config-model design D14; worktree-stage
design D6).

Each command builds its request as data and calls the core through the client protocol's
dispatcher, in process, then renders the updates and the result. Nothing here decides anything
the core does. ``perform`` names an actor or a flow, and its direction: the runner, its options,
the effect check and the character are each actor's config.
"""

import argparse
import asyncio
import base64
import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TextIO

from troupe.cli.render import (
    actor_shown,
    cue_said,
    exit_lines,
    is_marked,
    render_audit,
    render_cue,
    render_error,
    render_event,
    render_gate,
    render_log_entry,
    render_notice,
    render_observations,
    render_parts,
    render_pause,
    render_performance_line,
    render_question,
    render_run,
    render_run_line,
    role_held,
    step_said,
)
from troupe.cli.runtimes import runtime_lines
from troupe.core.client.dispatch import call
from troupe.core.client.messages import SPLIT, lines_said, split_fix, split_said
from troupe.core.client.session import CancelSignal, Session
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode
from troupe.core.notices import QUESTION_TIMED_OUT, WAIT_FOR_TIMED_OUT, Notice
from troupe.core.theatre import find_theatre
from troupe.platform.interrupts import on_interrupt

Update = Callable[[dict[str, Any]], None]


def _session() -> Session:
    return Session(theatre=find_theatre(Path.cwd()), env=dict(os.environ), cancel=CancelSignal())


def _call(
    method: str,
    params: dict[str, Any],
    session: Session,
    on_update: Update,
    on_cancel: Callable[[int], None],
) -> dict[str, Any]:
    """Call the core, with Ctrl-C asking it to cancel rather than stopping troupe."""
    presses = 0

    async def run() -> dict[str, Any]:
        loop = asyncio.get_running_loop()

        def pressed() -> None:
            nonlocal presses
            presses += 1
            session.cancel.request()
            on_cancel(presses)

        def interrupted() -> None:
            # In the signal handler: hand over to the loop rather than print from here.
            session.cancel.request()
            loop.call_soon_threadsafe(pressed)

        with on_interrupt(interrupted):
            return await call(method, params, session, on_update)

    return asyncio.run(run())


# perform


def _text(summary: dict[str, Any] | None) -> str:
    if summary is None:
        return "none"
    return f"{summary['length']} characters, {summary['hash']}"


def _exits_said(exits: dict[str, Any]) -> str:
    """A rehearsed step's exits: "approve → land, amend → rewrite, reject → discard, failed → ends
    failed, timeout → ends timed-out" (step-exits design D11)."""

    def route(to: dict[str, Any]) -> str:
        if "step" in to:
            return str(to["step"])
        if to.get("lands"):
            return "land"
        return str(to["end"]) if "end" in to else f"ends {to['ends']}"

    return ", ".join(f"{name} → {route(to)}" for name, to in exits.items())


def _render_rehearsal(rehearsal: dict[str, Any], stdout: TextIO) -> None:
    if "steps" in rehearsal:
        # A flow: every step, each as its run would start (spec: flows, "Performing a flow runs
        # its steps in order").
        steps = rehearsal["steps"]
        noun = "step" if len(steps) == 1 else "steps"
        lines = [
            f"would perform the flow {rehearsal['flow']}, {len(steps)} {noun}",
            f"start: {rehearsal['start']}",
        ]
        for step in steps:
            block = _rehearsal_lines(step)
            lines.append(f"step {step['step']}: {block[0]}")
            lines += ["  " + line for line in block[1:]]
            lines.append(f"  exits: {_exits_said(step['exits'])}")
    else:
        lines = _rehearsal_lines(rehearsal)
    lines.append("Rehearsal: nothing was started or recorded.")
    print("\n".join(lines), file=stdout)


def _rehearsal_lines(rehearsal: dict[str, Any]) -> list[str]:
    if "tool" in rehearsal:
        # A tool's step: its tool and inputs, as it would start, and what its start would resolve
        # (spec: tools, "Rehearsing a flow shows its tool steps").
        from troupe.cli.rehearsal_lines import tool_lines

        return tool_lines(rehearsal)
    check = rehearsal["effectCheck"]
    expect = ", ".join(check["paths"]) if check["kind"] == "files" else "no effect check"
    stage = rehearsal["stage"]
    lines = [
        f"would perform {rehearsal['actor']}",
        f"  runner: {rehearsal['runner']}",
        f"  stage: {stage['name']}, effects {stage['effects']}",
        f"  effect check: {expect}",
        f"  effects: {_effects(rehearsal['effects'])}",
        f"  character: {_text(rehearsal.get('character'))}",
        f"  direction: {_text(rehearsal.get('direction'))}",
        f"  config: {', '.join(rehearsal['config'])}",
        f"  workspace: {_planned(rehearsal['workspace'])}",
    ]
    if "runtime" in rehearsal:
        lines += runtime_lines(rehearsal["runtime"], indent="  ")
    if "passthrough" in rehearsal:
        lines.append(f"  env: {_passthrough(rehearsal['passthrough'])}")
    if "approvers" in rehearsal:
        approvers = rehearsal["approvers"]
        lines.append(f"  approvers: {', '.join(approvers['value'])} ({approvers['source']})")
    return lines


def _passthrough(passing: dict[str, Any]) -> str:
    """The variables a run would pass through, by name, where the list came from and which aren't
    set here: never a value (env-passthrough design D4)."""
    if not passing["names"]:
        return "none passed through" + (f" ({passing['setBy']})" if "setBy" in passing else "")
    shown = f"{', '.join(passing['names'])} ({passing['setBy']})"
    if passing["unmasked"]:
        shown += f"; unmasked: {', '.join(passing['unmasked'])}"
    return shown + (f"; not set here: {', '.join(passing['unset'])}" if passing["unset"] else "")


def _effects(effects: dict[str, list[str]]) -> str:
    """What a run may change, as a person reads it: each declared effect and its patterns."""
    declared = [
        f"{effect} {', '.join(effects[effect])}"
        for effect in ("write", "delete", "move")
        if effects[effect]
    ]
    return "; ".join(declared) if declared else "none declared, so the actor is read-only"


def _planned(workspace: dict[str, Any]) -> str:
    if workspace["kind"] == "theatre":
        return "the theatre"
    return f"its own worktree, made at {workspace['base']}"


def _gate_passed(run: dict[str, Any]) -> dict[str, Any] | None:
    passed = [step for step in run.get("gate", []) if step["step"] == "passed"]
    return passed[-1] if passed else None


def _as_is(role: str) -> str:
    return role


def _holders_of(result: Mapping[str, Any]) -> Callable[[str], str]:
    """How a perform result's stop names a role: with its holders when it's the role the result
    waits for (``qa (held by sam)``), else as it is (status-holders design D5, D6)."""
    waits = result.get("waits")
    if waits is None:
        return _as_is
    you = result.get("you")

    def held(role: str) -> str:
        return role_held(role, waits, you) if role == waits["role"] else role

    return held


def _settle_hint(
    run: dict[str, Any], *, flow: bool = False, held: Callable[[str], str] = _as_is
) -> str | None:
    """What became of a worktree run's changes, and what to do next; None for a run in the
    theatre (spec: cli, "Perform says where a worktree run works")."""
    changes = run.get("changes")
    if changes is None:
        return None
    short = run["runId"][:8]
    if changes["state"] == "accepted":
        approved = [step for step in run.get("gate", []) if step["step"] == "approved"]
        by = f", approved by {approved[-1]['role']}" if approved else ""
        files = ", ".join(changes.get("files", []))
        return f"troupe: run {short}'s changes were kept{by}, unstaged: {files}."
    if "worktree" not in changes:
        return None
    where = changes["worktree"]
    # A flow's later step is settled whole, and its work so far shown whole, through its
    # performance (actor-sequences D8; #553 deep review, nit).
    settle = run["performanceId"][:8] if flow or run.get("seq", 1) > 1 else short
    if changes["state"] == "waiting":
        role = changes["cue"]["role"]
        passed = _gate_passed(run)
        because = (
            f" because {', '.join(passed['files'])} conflicts with your files"
            if passed is not None
            else ""
        )
        # Only a run that succeeded reaches a gate (gate.reaches_gate), so a waiting one did
        # (changelog-size-and-waiting-exit design D2).
        return (
            f"troupe: run {short} succeeded, and its work waits at its gate for {held(role)}"
            f"{because}: "
            f"exit 4 means waiting for {role}, not failure. Its changes are in its worktree, "
            f"{where}. See them with `troupe diff {settle}`, then `troupe approve {settle}` or "
            f"`troupe reject {settle}`."
        )
    if changes["state"] == "pending":
        return (
            f"troupe: run {short}'s changes are in its worktree, {where}, not yet in your files. "
            f"See them with `troupe diff {settle}`, then `troupe accept {settle}` or "
            f"`troupe discard {settle}`."
        )
    if changes["state"] == "none":
        return (
            f"troupe: run {short} changed nothing. `troupe discard {settle}` removes its "
            f"worktree, {where}."
        )
    return (
        f"troupe: run {short}'s changes weren't captured. Look at what it wrote in {where}, then "
        f"`troupe discard {settle}`."
    )


def _last(update: Mapping[str, Any]) -> dict[str, Any]:
    """A pause's last check as its cue carries it in status: nothing when it has none."""
    return {"last": update["last"]} if "last" in update else {}


def _paused_name(run: dict[str, Any], steps: int) -> str:
    """A step as a pause names it: ``step <id> (<tool>)``, or ``<actor> called <tool>`` for an
    agent's call mid-step (runner-resume design D12; flow-steps-map design D5)."""
    if "tool" in run:
        return step_said(run["step"], steps=steps, tool=str(run["tool"]["name"]))
    return step_said(
        run["step"], steps=steps, tool=str(run["pause"]["call"]["tool"]), actor=run["actor"]
    )


def _tool_waits(
    run: dict[str, Any],
    performance: dict[str, Any],
    stdout: TextIO,
    stderr: TextIO,
    landing: dict[str, Any] | None = None,
    held: Callable[[str], str] = _as_is,
) -> ExitCode | None:
    """A flow left waiting by a tool's step, or an actor's step whose agent called a pausing tool
    mid-step: paused on its cue, or ended as the flow's last step with the landing's work waiting
    at its gate. Exit 4 for either (pause-and-resume D11; runner-resume D12); None when it isn't
    waiting."""
    short = run["performanceId"][:8]
    at = _paused_name(run, int(performance.get("steps", 1)))
    if run["state"] == "waiting" and run["pause"]["cue"]["kind"] == "answer":
        question = run["pause"]["cue"]["question"]
        print(
            f"performance {run['performanceId']}: {at}: waiting for an answer from "
            f"{held(question['to'])}",
            file=stdout,
        )
        print(f"  {question['headline']}", file=stdout)
        print(f"  see it whole: troupe question {short}", file=stdout)
        print(f"  answer it:    troupe answer {short} <value> --reason TEXT", file=stdout)
        print(
            f"troupe: exit 4 means the performance waits for an answer, not failed. "
            f"`troupe answer {short}` carries it on; `troupe discard {short}` ends it.",
            file=stderr,
        )
        return ExitCode.WAITING
    if run["state"] == "waiting" and run["pause"]["cue"]["kind"] == "event":
        # The pause's own last check: never an earlier pause's (wait-for design D10).
        last = {"last": run["pause"]["last"]} if "last" in run["pause"] else {}
        print(
            f"performance {run['performanceId']}: {at}: {cue_said(run['pause']['cue'] | last)}; "
            f"`troupe resume {short}` checks it again",
            file=stdout,
        )
        print(
            f"troupe: exit 4 means the performance waits for something outside troupe, not "
            f"failed. `troupe resume {short}` checks it again and carries it on once it has "
            f"happened; `troupe status` shows the last check; `troupe discard {short}` ends it.",
            file=stderr,
        )
        return ExitCode.WAITING
    if run["state"] == "waiting":
        cue = run["pause"]["cue"]
        print(
            f"performance {run['performanceId']}: {at}: {cue_said(cue)}; "
            f"`troupe resume {short}` carries it on",
            file=stdout,
        )
        print(
            f"troupe: exit 4 means the performance is paused, not failed. `troupe resume {short}` "
            f"carries it on once it's due (`troupe resume {short} --now --reason TEXT` before "
            f"then); `troupe discard {short}` ends it.",
            file=stderr,
        )
        return ExitCode.WAITING
    if run.get("outcome") == "succeeded" and performance.get("state") == "waiting":
        step = performance["step"]
        print(
            f"performance {run['performanceId']}: {at} succeeded; the flow's work waits at step "
            f"{step}'s gate",
            file=stdout,
        )
        # The landing run says who the gate waits for, which files conflict, and where the work
        # is (spec: cli, "Perform says where a worktree run works").
        said = _settle_hint(landing, flow=True, held=held) if landing is not None else None
        print(
            "troupe: troupe checked the work again at the flow's end. "
            + (
                said.removeprefix("troupe: ")
                if said is not None
                else f"It conflicts with your files: exit 4 means waiting, not failure. See it "
                f"with `troupe diff {short}`, then `troupe approve {short}` or "
                f"`troupe reject {short}`."
            ),
            file=stderr,
        )
        return ExitCode.WAITING
    return None


def run_perform(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    session = _session()
    params: dict[str, Any] = {"actor": arguments.actor}
    if arguments.direction is not None:
        params["direction"] = arguments.direction
    if arguments.timeout is not None:
        params["timeout"] = arguments.timeout
    if arguments.rehearse:
        params["rehearse"] = True
    if arguments.inputs:
        params["inputs"] = _inputs(arguments.inputs)
    steps = {"total": 1}
    result = _call("perform", params, session, _perform_updates(stderr, steps), _on_cancel(stderr))
    return _performed(result, stdout, stderr, flow=steps["total"] > 1)


def _inputs(raw: list[str]) -> dict[str, object]:
    """Each ``--input <name>=<value>``, split at the first ``=``, as given: a name given more than
    once carries each of its values in order, for troupe to parse by the flow's declarations
    (step-references design D4). One with no ``=`` is named by its position, never repeated: it
    could be a value typed after a space. It's a malformed argument, so a usage error, and its
    details carry no value (cli-errors, "A value that may hold a secret is never in a usage
    error")."""
    found: dict[str, list[str]] = {}
    for position, each in enumerate(raw, start=1):
        name, equals, value = each.partition("=")
        if not equals:
            raise TroupeError(
                "usage.invalid-value",
                problem=f"--input {position} gives no value: an input is written <name>=<value>. "
                "Nothing was recorded.",
                fix="Write it as --input <name>=<value>, with no space around the =.",
                details={"command": "perform", "argument": f"--input {position}"},
            )
        found.setdefault(name, []).append(value)
    return {name: given[0] if len(given) == 1 else given for name, given in found.items()}


def _perform_updates(stderr: TextIO, steps: dict[str, int]) -> Update:
    """How perform's updates are shown: the performance, each step's run as it starts, and the
    runs' events and notices. ``steps`` learns the performance's number of steps."""

    def on_update(update: dict[str, Any]) -> None:
        if update["kind"] == "performance-started":
            performed, steps["total"] = update["performed"], update["steps"]
            shown = performed["name"]
            if performed["kind"] == "flow":
                shown += f", {update['steps']} step" + ("" if update["steps"] == 1 else "s")
            print(
                f"troupe: performance {update['performanceId']} ({shown}) starting",
                file=stderr,
                flush=True,
            )
        elif update["kind"] == "started":
            run_id = update["runId"]
            # A flow's step is named by its id (spec: flows, "Perform names each step as it
            # starts"), approve's carrying a flow on too; a single run's line names no step.
            steps["total"] = update["steps"]
            step = f"step {update['step']}: " if update["steps"] > 1 else ""
            print(
                f"troupe: {step}run {run_id} starting; follow it from another terminal with "
                f"`troupe logs {run_id[:8]} --follow`",
                file=stderr,
                flush=True,
            )
            if "worktree" in update:
                print(
                    f"troupe: run {run_id[:8]} works in its own worktree, {update['worktree']}; "
                    "your files change only when its work is kept at its gate.",
                    file=stderr,
                    flush=True,
                )
        elif update["kind"] == "paused":
            # A tool step, or an agent's call mid-step, paused on its cue: the drive stops here
            # (pause-and-resume D11; runner-resume D12).
            name = step_said(
                update["step"],
                steps=update["steps"],
                tool=update["tool"],
                actor=update.get("actor"),
            )
            print(
                f"troupe: {name}: {cue_said(update['cue'] | _last(update))}.",
                file=stderr,
                flush=True,
            )
        elif update["kind"] == "event":
            print(render_event(update), file=stderr, flush=True)
        else:
            print(render_notice(update["notice"]), file=stderr, flush=True)

    return on_update


def _on_cancel(stderr: TextIO) -> Callable[[int], None]:
    def on_cancel(presses: int) -> None:
        notice = Notice(
            "run.cancelling",
            problem="Cancelling the run: the runner has been asked to stop, and will be stopped "
            "if it doesn't within its grace period."
            + (" troupe is already cancelling it." if presses > 1 else ""),
            fix="Wait: troupe records how the run ended before it exits, so the run isn't left "
            "unrecorded.",
            details={"presses": presses},
        )
        print(render_notice(notice.to_data()), file=stderr, flush=True)

    return on_cancel


def _split_line(performance: dict[str, Any], run: dict[str, Any]) -> str:
    """What a split performance's branches left, and what settles it, from where this run left
    it (#553 review r7, R7-3): whether troupe kept its work, and only commands that would go
    through (wait for a run still going here, then discard)."""
    outcome = performance.get("outcome")
    said = (
        lines_said([(ln["phase"], ln["step"], ln.get("outcome")) for ln in performance["lines"]])
        if performance.get("lines")
        else split_said(
            outcome if outcome != SPLIT else None,
            [end["outcome"] for end in performance.get("ends", [])],
            [(part["seq"], part["step"], part["state"]) for part in performance.get("open", [])],
        )
    )
    short = performance["performanceId"][:8]
    kept = (run.get("changes") or {}).get("state") == "accepted"
    running = any(part["state"] == "running" for part in performance.get("open", []))
    fix = split_fix(short, running, performance.get("settle", []), quote="`")
    return (
        f"troupe: performance {performance['performanceId']} is split across branches whose "
        f"histories were merged: {said}. troupe picks none of them"
        + ("" if kept else ", and kept nothing")
        + f". {fix}"
    )


def _performed_split(
    performance: dict[str, Any], run: dict[str, Any], stdout: TextIO, stderr: TextIO
) -> ExitCode:
    """A perform or approve whose performance reads split once it's done: the run's own result
    first (Ctrl-C stays 130, a failed run shows its error), then what its branches left."""
    if run["outcome"] == "cancelled":
        print(f"troupe: run {run['runId']} was cancelled.", file=stderr)
        print(_split_line(performance, run), file=stderr)
        return ExitCode.CANCELLED
    if run["outcome"] not in ("succeeded", "cancelled") and run.get("error"):
        error = TroupeError(**run["error"])
        print(f"{render_error(error)}\n  run: {run['runId']} ({run['outcome']})", file=stderr)
    else:
        print(
            f"performance {run['performanceId']}: run {run['runId']} {run['outcome']}", file=stdout
        )
    print(_split_line(performance, run), file=stderr)
    return ExitCode.FAILURE


def _last_run(performance: dict[str, Any], result: dict[str, Any]) -> dict[str, Any] | None:
    """The summary of a performance's latest run, among those status returned."""
    runs = performance.get("runs") or []
    if not runs:
        return None
    return next((run for run in result.get("runs", []) if run["runId"] == runs[-1]), None)


def _ended_at(run: dict[str, Any], performance: dict[str, Any], stdout: TextIO) -> bool:
    """Say where a step's exit ended the performance, when it ended it other than completed or
    failed: stopped or timed-out, naming only what settles it, its work held when accept does, as
    status says it (``render._ended_at_exit``), or rejected by an exit to ``discard`` (step-exits
    design D7, D10). Whether it said so: perform then exits 1."""
    outcome = performance.get("outcome")
    if outcome not in ("stopped", "timed-out", "rejected"):
        return False
    short = str(run.get("performanceId", ""))[:8]
    step = run.get("step", "")
    exit_ = (run.get("exit") or {}).get("exit")
    verbs = performance.get("settle", [])
    settle = " or ".join(
        f"troupe {verb} {short}" for verb in ("accept", "discard") if verb in verbs
    )
    if outcome == "stopped":
        then = f": {settle}" if settle else ", with nothing to do"
        print(f"{short} stopped at step {step} (exit {exit_}){then}", file=stdout)
    elif outcome == "timed-out":
        held = "its work is held, and " if "accept" in verbs else ""
        then = f": {held}{settle} settles it" if settle else ", with nothing to do"
        print(f"{short} timed out at step {step}{then}", file=stdout)
    elif outcome == "rejected" and exit_ is not None:
        print(f"{short} ended at step {step}: its exit {exit_} discarded the work", file=stdout)
    else:
        return False
    return True


def _succeeded(
    run: dict[str, Any], performance: dict[str, Any], stdout: TextIO, stderr: TextIO
) -> ExitCode:
    """A performance's last run that succeeded, shown: its exit code follows the performance's
    outcome, cancelled between steps or failed after the run, or the run's own work."""
    if performance.get("outcome") == "cancelled":
        # Cancelled between a flow's steps: the next one didn't start (#553 deep review, nit).
        short = run["performanceId"][:8]
        # Only what settles it: discard alone when it kept nothing (#553 review r1, R1-7).
        waits = " or ".join(f"`troupe {verb} {short}`" for verb in performance.get("settle", []))
        print(
            f"troupe: performance {run['performanceId']} was cancelled after step "
            f"{run.get('step', 1)}" + (f"; its work so far waits for {waits}." if waits else "."),
            file=stderr,
        )
        return ExitCode.CANCELLED
    if performance.get("outcome") == "failed":
        # The exit code follows the performance's outcome (owner, 2026-11-29, on #553): a run
        # that succeeded doesn't make a failed performance a success.
        uncaptured = (run.get("changes") or {}).get("state") == "uncaptured"
        why = "its changes couldn't be captured" if uncaptured else "the performance stopped"
        print(
            f"performance {run['performanceId']}: run {run['runId']} succeeded, but {why}: "
            "performance failed",
            file=stdout,
        )
        return ExitCode.FAILURE
    print(f"performance {run['performanceId']}: run {run['runId']} succeeded", file=stdout)
    waiting = (run.get("changes") or {}).get("state") == "waiting"
    return ExitCode.WAITING if waiting else ExitCode.OK


def _performed(
    result: dict[str, Any], stdout: TextIO, stderr: TextIO, *, flow: bool = False
) -> ExitCode:
    """A perform result shown, and its exit code: a rehearsal, or the last run of the
    performance, waiting (4), succeeded, cancelled or failed. ``flow``: the performance has more
    than one step, so its work is settled through it."""
    if "rehearsal" in result:
        _render_rehearsal(result["rehearsal"], stdout)
        return ExitCode.WOULD_CHANGE
    run = result["run"]
    performance = result.get("performance") or {}
    landing = result.get("landing")
    held = _holders_of(result)
    if ("tool" in run or run.get("state") == "waiting") and performance.get("state") != "split":
        paused = _tool_waits(run, performance, stdout, stderr, landing, held)
        if paused is not None:
            return paused
    if landing is not None:
        # The landing step's work, kept as the flow ended after a tool step (D13).
        kept = _settle_hint(landing, flow=True, held=held)
        if kept is not None:
            print(kept, file=stderr)
    if performance.get("state") == "split":
        # Branches merged while it was performed: troupe kept nothing, and only discard settles
        # it (#553 review r6, R6-2).
        return _performed_split(performance, run, stdout, stderr)
    hint = _settle_hint(run, flow=flow, held=held)
    if hint is not None:
        print(hint, file=stderr)
    ended = _ended_at(run, performance, stdout)
    if run["outcome"] == "succeeded" and ended:
        return ExitCode.FAILURE
    if run["outcome"] == "succeeded":
        return _succeeded(run, performance, stdout, stderr)
    if run["outcome"] == "cancelled":
        print(f"troupe: run {run['runId']} was cancelled.", file=stderr)
        return ExitCode.CANCELLED
    if run.get("error") is None and "tool" in run:
        # A tool's step that failed, such as an ask whose recommendation no longer fits, carries
        # no error: the notice already printed says why (questions design D5).
        name = step_said(
            run["step"], steps=int(performance.get("steps", 1)), tool=run["tool"]["name"]
        )
        print(
            f"troupe: {name} failed: performance {run['performanceId']} failed; the notice "
            "above says why.",
            file=stderr,
        )
        return ExitCode.FAILURE
    # Every other outcome but succeeded and cancelled has an error, a tool's could-not-start
    # included (step-references D6); a run without one still says how it ended rather than crash.
    if run.get("error") is None:
        print(f"troupe: run {run['runId']} ended {run['outcome']}.", file=stderr)
        return ExitCode.FAILURE
    error = TroupeError(**run["error"])
    print(f"{render_error(error)}\n  run: {run['runId']} ({run['outcome']})", file=stderr)
    return ExitCode.FAILURE


# status and logs


def _notices(result: dict[str, Any], stderr: TextIO) -> None:
    for notice in result["notices"]:
        print(render_notice(notice), file=stderr)


def _ignore_cancel(presses: int) -> None:
    del presses


def run_status(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params: dict[str, Any] = {}
    if arguments.run is not None:
        params["run"] = arguments.run
    if arguments.limit is not None:
        params["limit"] = arguments.limit
    if arguments.mine:
        params["mine"] = True
    result = _call("status", params, _session(), lambda update: None, _ignore_cancel)
    _notices(result, stderr)
    if arguments.json:
        print(json.dumps(result, ensure_ascii=False), file=stdout)
    elif arguments.run is not None and not _names_a_flow(arguments.run, result):
        print("\n".join(render_run(result["runs"][0])), file=stdout)
    elif arguments.run is not None:
        # A flow's performance: its line, then every step in full, in step order.
        [performance] = result["performances"]
        blocks = [render_performance_line(performance, last=_last_run(performance, result))]
        for run in sorted(result["runs"], key=lambda run: run["seq"]):
            blocks.append("\n".join(render_run(run)))
        print("\n\n".join(blocks), file=stdout)
    elif arguments.mine:
        print("\n".join(_waiting_lines(result)) or "Nothing waits for you.", file=stdout)
    elif result["runs"]:
        print("\n".join([*_waiting_lines(result), *_status_lines(result)]), file=stdout)
    else:
        print("No runs yet.", file=stdout)
    return ExitCode.OK


def _shown_as_a_flow(performance: dict[str, Any]) -> bool:
    """Whether a performance gets a flow's line: a flow of more than one step, or one paused on a
    tool's cue, whose line says what it waits for (spec: pauses, "Status shows what a waiting
    performance waits for")."""
    return performance["steps"] > 1 or "tool" in (performance.get("cue") or {})


def _names_a_flow(ref: str, result: dict[str, Any]) -> bool:
    """Whether ``status <ref>`` named a flow's performance, not one of its runs: the flow's line
    is shown then, however many of its steps have run (#553 deep review, nit)."""
    performances = result["performances"]
    if len(performances) != 1 or not _shown_as_a_flow(performances[0]):
        return False
    return not any(run["runId"].startswith(ref) for run in result["runs"])


def _waiting_lines(result: dict[str, Any]) -> list[str]:
    """The open questions and cues, yours first: your questions, your cues, then the others'
    (status-holders design D4), each yours marked ``→`` when any is (design D5)."""
    you = result.get("you")
    items = [(question, render_question(question, you=you)) for question in result["questions"]] + [
        (cue, render_cue(cue, you=you)) for cue in result["cues"]
    ]
    items.sort(key=lambda item: not item[0]["yours"])  # stable: questions before cues in each
    if not any(is_marked(item) for item, _ in items):
        return [line for _, line in items]
    return [("→ " if is_marked(item) else "  ") + line for item, line in items]


def _status_lines(result: dict[str, Any]) -> list[str]:
    """One line per performance, newest first: a one-step performance's is its run's, and a
    flow's names it and where it is, with its runs listed under it."""
    runs = {run["runId"]: run for run in result["runs"]}
    lines: list[str] = []
    listed: set[str] = set()
    flows = {p["performanceId"]: p for p in result["performances"] if _shown_as_a_flow(p)}
    for run in result["runs"]:
        performance = flows.get(run["performanceId"])
        if performance is None:
            lines.append(render_run_line(run))
            continue
        if performance["performanceId"] in listed:
            continue
        listed.add(performance["performanceId"])
        lines.append(render_performance_line(performance, last=_last_run(performance, result)))
        lines += ["  " + render_run_line(runs[r]) for r in performance["runs"] if r in runs]
    return lines


_LOGGED = ("event", "run-notice", "run-paused", "run-resumed", "run-answered", "run-observed")
"""The kinds of a run's log entries, each its history: standard output, in recorded order."""


def run_logs(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params: dict[str, Any] = {"run": arguments.run}
    if arguments.follow:
        params["follow"] = True
    shown = 0

    headed: set[str] = set()

    def heading(run_id: str, step: str, tool: str | None) -> None:
        # A performance of several steps: its steps' logs follow one another, each headed by its
        # step (spec: performances, "A performance id is taken wherever a run id is").
        if run_id not in headed:
            headed.add(run_id)
            print(f"{step_said(step, steps=2, tool=tool)}: run {run_id}", file=stdout, flush=True)

    def on_update(update: dict[str, Any]) -> None:
        nonlocal shown
        if arguments.json:
            print(json.dumps(update, ensure_ascii=False), file=stdout, flush=True)
        elif update["kind"] in _LOGGED:
            # Both are the run's history: standard output, in the order they were recorded.
            print(render_log_entry(update), file=stdout, flush=True)
            shown += 1
        elif update["kind"] == "started":
            heading(update["runId"], update["step"], update.get("tool"))
        else:
            print(render_notice(update["notice"]), file=stderr, flush=True)

    session = _session()
    result = _call("logs", params, session, on_update, _ignore_cancel)
    _notices(result, stderr)
    if arguments.json:
        print(json.dumps(result, ensure_ascii=False), file=stdout)
        return ExitCode.CANCELLED if session.cancel.requested else ExitCode.OK
    steps = {step["runId"]: step for step in result.get("steps", [])}
    for entry in result["log"][shown:]:
        if entry["runId"] in steps:
            step = steps[entry["runId"]]
            heading(step["runId"], step["step"], (step.get("tool") or {}).get("name"))
        print(render_log_entry(entry), file=stdout)
    for run in result.get("steps", [result["run"]]):
        print(f"run {run['runId']}: {run.get('outcome', run['state'])}", file=stdout)
        for line in exit_lines(run):
            print(line, file=stdout)
        if "actorNow" in run:
            print(f"  actor: {actor_shown(run)}", file=stdout)
        for line in render_audit(run):
            print(line, file=stdout)
        for line in render_parts(run):
            print(line, file=stdout)
        for line in render_gate(run):
            print(line, file=stdout)
        for line in [] if "tool" not in run else [*render_pause(run), *render_observations(run)]:
            # A tool's run: its pause and resume, after its start (pause-and-resume D11), and what
            # a wait-for's source saw (wait-for D10). An actor's are among its events
            # (runner-resume D12).
            print(line, file=stdout)
    return ExitCode.CANCELLED if session.cancel.requested else ExitCode.OK


# diff, accept and discard


def _write_exactly(data: bytes, stdout: TextIO) -> None:
    """``data`` on standard output byte for byte: no newline added, none translated."""
    stdout.flush()
    buffer = getattr(stdout, "buffer", None)
    if buffer is not None:
        buffer.write(data)
        buffer.flush()
    else:  # a text stream with no bytes underneath, as in tests
        stdout.write(data.decode("utf-8", "surrogateescape"))


def run_diff(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    result = _call("diff", {"run": arguments.run}, _session(), lambda update: None, _ignore_cancel)
    if arguments.json:
        print(json.dumps(result, ensure_ascii=False), file=stdout)
        return ExitCode.OK
    if "patch" not in result:
        print(f"troupe: run {result['run'][:8]} changed nothing.", file=stderr)
        return ExitCode.OK
    patch = result["patch"]
    data = base64.b64decode(patch) if result["encoding"] == "base64" else patch.encode("utf-8")
    _write_exactly(data, stdout)
    return ExitCode.OK


def _settle_params(arguments: argparse.Namespace) -> dict[str, Any]:
    params: dict[str, Any] = {"run": arguments.run}
    if arguments.reason is not None:
        params["reason"] = arguments.reason
    if arguments.rehearse:
        params["rehearse"] = True
    return params


def _answer_params(arguments: argparse.Namespace) -> dict[str, Any]:
    """approve's and reject's request: a settle's, with ``override`` when it's given
    (role-holders design D7)."""
    params = _settle_params(arguments)
    if arguments.override:
        params["override"] = True
    return params


def _on_notice(stderr: TextIO) -> Update:
    def show(update: dict[str, Any]) -> None:
        print(render_notice(update["notice"]), file=stderr, flush=True)

    return show


def run_accept(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params = _settle_params(arguments)
    result = _call("accept", params, _session(), _on_notice(stderr), _ignore_cancel)
    files = "\n".join(f"  {name}" for name in result["files"])
    if result["rehearsed"]:
        print(f"accepting run {result['run']} would change:\n{files}", file=stdout)
        return ExitCode.WOULD_CHANGE
    print(f"run {result['run']} accepted, unstaged:\n{files}", file=stdout)
    return ExitCode.OK


def run_approve(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params = _answer_params(arguments)
    # Approving a flow's step before its last carries the flow on in the foreground, sending
    # perform's updates (spec: flows, "Approving a waiting flow carries it on").
    steps = {"total": 1}
    started: list[dict[str, Any]] = []
    shown = _perform_updates(stderr, steps)

    def on_update(update: dict[str, Any]) -> None:
        if update["kind"] == "started":
            started.append(update)
        shown(update)

    cancelling = _on_cancel(stderr)

    def on_cancel(presses: int) -> None:
        # Only a flow carried on has a run to cancel: until a step starts, a Ctrl-C only stops
        # the carrying on, and a plain approve finishes (#553 deep review pass 2, P2-5).
        if started:
            cancelling(presses)

    result = _call("approve", params, _session(), on_update, on_cancel)
    files = "\n".join(f"  {name}" for name in result["files"])
    carried = (result.get("carriedOn") or {}).get("run") or {}
    if (
        carried.get("runId") == result["run"]
        and (carried.get("changes") or {}).get("state") == "waiting"
    ):
        print(
            f"troupe: approve was cancelled before it was recorded: run {result['run']} still "
            "waits at its gate.",
            file=stderr,
        )
        return ExitCode.CANCELLED
    if "carriedOn" in result:
        if result["rehearsed"]:
            print(
                f"approving run {result['run']} would let its work go on, changing:\n{files}",
                file=stdout,
            )
        else:
            print(
                f"run {result['run']} approved: its work goes on to the next step, with:\n{files}",
                file=stdout,
            )
        return _performed(result["carriedOn"], stdout, stderr, flow=True)
    if result["rehearsed"]:
        print(f"approving run {result['run']} would change:\n{files}", file=stdout)
        return ExitCode.WOULD_CHANGE
    print(f"run {result['run']} approved, its changes kept, unstaged:\n{files}", file=stdout)
    return ExitCode.OK


def run_resume(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    """Carry a paused performance on, in the foreground, printing and exiting as perform does
    (pause-and-resume D9, D11)."""
    if arguments.now and arguments.reason is None:
        raise TroupeError(
            "usage.missing-argument",
            problem="`troupe resume --now` needs --reason: cutting a wait short is a decision, "
            "and its reason is recorded.",
            fix="Say why: troupe resume <performance> --now --reason TEXT.",
            details={"command": "resume", "argument": "--reason"},
        )
    params = _settle_params(arguments)
    if arguments.now:
        params["now"] = True
    steps = {"total": 1}
    codes: list[str] = []
    shown = _perform_updates(stderr, steps)

    def on_update(update: dict[str, Any]) -> None:
        if update["kind"] == "notice":
            codes.append(str(update["notice"]["code"]))
        shown(update)

    pressed: list[int] = []
    cancelling = _on_cancel(stderr)

    def on_cancel(presses: int) -> None:
        pressed.append(presses)
        cancelling(presses)

    result = _call("resume", params, _session(), on_update, on_cancel)
    carried = result["carriedOn"]
    run = carried.get("run") or {}
    # Still waiting after a Ctrl-C: nothing was recorded. With none, an actor's run carried on
    # has paused again mid-step, and says so as perform does (runner-resume D12).
    still = run.get("runId") == result["run"] and run["state"] == "waiting"
    if not result["rehearsed"] and pressed and still:
        print(
            f"troupe: resume was cancelled before it was recorded: run {result['run']} is still "
            "paused.",
            file=stderr,
        )
        return ExitCode.CANCELLED
    if result["rehearsed"] and {QUESTION_TIMED_OUT, WAIT_FOR_TIMED_OUT}.intersection(codes):
        # Its question's or its wait-for's limit would fail the step, which exits timeout: the
        # notice above says why, and where that exit goes (question-timeouts D7; wait-for design
        # D9; step-exits D9).
        print(
            f"resuming run {result['run']} would fail its step, which exits timeout; the notice "
            "above says why, and where that goes.",
            file=stdout,
        )
        return ExitCode.WOULD_CHANGE
    if result["rehearsed"]:
        print(f"resuming run {result['run']} would carry its performance on:", file=stdout)
        if "rehearsal" not in carried:
            print("  it was the flow's last step: nothing more runs.", file=stdout)
            return ExitCode.WOULD_CHANGE
    return _performed(carried, stdout, stderr, flow=True)


def run_reject(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params = _answer_params(arguments)
    result = _call("reject", params, _session(), _on_notice(stderr), _ignore_cancel)
    if result["rehearsed"]:
        print(f"rejecting run {result['run']} would remove {result['worktree']}", file=stdout)
        return ExitCode.WOULD_CHANGE
    print(f"run {result['run']} rejected: removed {result['worktree']}", file=stdout)
    print(
        "troupe: rejecting removes files, not git state: any branches, tags, stashes, config or "
        "hooks the run made are still there (troupe status shows what it saw change).",
        file=stderr,
    )
    return ExitCode.OK


def run_discard(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    params = _settle_params(arguments)
    result = _call("discard", params, _session(), _on_notice(stderr), _ignore_cancel)
    if result.get("discarded"):
        # Every run it settled, each with its worktree (#553 review r6, R6-3).
        for each in result["discarded"]:
            where = each.get("worktree")
            if result["rehearsed"]:
                said = where if where is not None else "no worktree: none is left here"
                print(f"discarding run {each['run']} would remove {said}", file=stdout)
            else:
                said = f"removed {where}" if where is not None else "no worktree was left here"
                print(f"run {each['run']} discarded: {said}", file=stdout)
        if result["rehearsed"]:
            return ExitCode.WOULD_CHANGE
    elif result["rehearsed"]:
        removes = result.get("worktree")
        print(
            f"discarding run {result['run']} would remove {removes}"
            if removes is not None
            else f"discarding run {result['run']} would remove no worktree: none is left",
            file=stdout,
        )
        return ExitCode.WOULD_CHANGE
    else:
        removed = result.get("worktree")
        print(
            f"run {result['run']} discarded: removed {removed}"
            if removed is not None
            else f"run {result['run']} discarded: no worktree was left to remove",
            file=stdout,
        )
    print(
        "troupe: discarding removes files, not git state: any branches, tags, stashes, config or "
        "hooks the run made are still there (troupe status shows what it saw change).",
        file=stderr,
    )
    return ExitCode.OK
