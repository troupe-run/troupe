"""``troupe done`` on the command line (spec: person-steps, "troupe done finishes a person step",
"troupe done can be rehearsed"; person-steps design D6, D16): finish the person's step a
performance waits at, in the foreground, printing and exiting as answer does. Its own module,
loaded only when the command runs (cli design D2)."""

import argparse
from typing import Any, TextIO

from troupe.core.exit_codes import ExitCode


def done_params(arguments: argparse.Namespace) -> dict[str, Any]:
    """The done request ``arguments`` give."""
    params: dict[str, Any] = {"run": arguments.run, "message": arguments.message}
    if arguments.commit is not None:
        params["commit"] = arguments.commit
    if arguments.exit is not None:
        params["exit"] = arguments.exit
    if arguments.override:
        params["override"] = True
    if arguments.rehearse:
        params["rehearse"] = True
    return params


def run_done(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    """Do the person's step a performance waits at and carry it on, in the foreground, printing
    and exiting as perform does."""
    from troupe.cli.commands import _call, _on_cancel, _perform_updates, _performed, _session

    steps = {"total": 1}
    pressed: list[int] = []
    cancelling = _on_cancel(stderr)

    def on_cancel(presses: int) -> None:
        pressed.append(presses)
        cancelling(presses)

    params = done_params(arguments)
    result = _call("done", params, _session(), _perform_updates(stderr, steps), on_cancel)
    carried = result["carriedOn"]
    run = carried.get("run") or {}
    still = run.get("runId") == result["run"] and run.get("state") == "waiting"
    if not result["rehearsed"] and pressed and still:
        print(
            f"troupe: done was cancelled before it was recorded: run {result['run']} still "
            "waits for a person to do its step.",
            file=stderr,
        )
        return ExitCode.CANCELLED
    if result["rehearsed"]:
        doing = result.get("doing")
        if doing is not None:
            for line in doing_lines(arguments.run, doing):
                print(line, file=stdout)
        else:
            print(f"doing run {result['run']}'s step would carry its performance on:", file=stdout)
        if "rehearsal" not in carried:
            if doing is None:
                print("  it was the flow's last step: nothing more runs.", file=stdout)
            return ExitCode.WOULD_CHANGE
    return _performed(carried, stdout, stderr, flow=True)


def doing_lines(run: str, doing: dict[str, Any]) -> list[str]:
    """What a rehearsed done would record (person-steps design D6): who, as which role, the
    step's changes, and where its exit goes, with the landing's check for ``land``."""
    held = "holds it" if doing["holder"] else "doesn't hold it: an override"
    lines = [
        f"troupe: rehearsal: troupe done {run} would record step {doing['step']} as done by "
        f"{doing['by']}, as {doing['role']} ({held})."
    ]
    counts = [(doing[kind], kind) for kind in ("added", "modified", "deleted") if doing[kind]]
    if counts and "commit" in doing:
        files = sum(count for count, _ in counts)
        said = ", ".join(f"{count} {kind}" for count, kind in counts)
        lines.append(
            f"  changes: {files} file{'s' if files != 1 else ''} ({said}), from "
            f"{doing['branch']}'s start to {doing['commit'][:7]}"
        )
    else:
        lines.append("  changes: none: the step changed nothing")
    goes = f"  exit: {doing['exit']} → {doing['goes']}"
    stop = doing.get("visitLimit")
    if stop is not None:
        # --override took an exit to a step past its visit limit (person-steps design D19).
        times = "time" if stop["limit"] == 1 else "times"
        lines.append(
            f"  exit chosen: {stop['chose']}, to step {stop['step']}, which has already run "
            f"{stop['limit']} {times}, its visit limit: so step {doing['step']} would exit "
            "failed (reason visit-limit)"
        )
    if doing.get("lands") is True:
        goes += ": the landing would apply cleanly to your files"
    elif doing.get("lands") is False:
        goes += f": the landing would conflict in {', '.join(doing.get('conflicts') or [])}"
    elif doing["goes"] == "discard":
        goes += ": the work would be thrown away"
    elif doing["goes"] == "stop":
        goes += ": the performance would stop, its work held"
    elif doing["goes"] == "failed":
        goes += ": the performance would fail, its work held"
    else:
        goes += ", then:"
    lines.append(goes)
    return lines
