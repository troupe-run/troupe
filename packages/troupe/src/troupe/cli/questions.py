"""``troupe question``: an open question, shown whole (spec: questions, "Troupe question shows the
whole brief"; questions design D13).

The question is shown in the order a person answering reads it: the headline, the synopsis, the
detail with links as links, what an answer is (with each option's or answer's consequence, or a
number's bounds and unit), the recommendation and why, who it's for, who asked and when, and the
command that answers it.
"""

import argparse
import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, TextIO

from troupe.cli.render import holding_said, timeout_said, when_text
from troupe.core.exit_codes import ExitCode
from troupe.core.value_text import duration_text

SOURCES = {
    "step": "the step's with.to",
    "call": "the call's to",
    "actor": "the actor's questions.to",
    "theatre": "the theatre's questions.to",
    "default": "default",
}
"""Where a question's role came from, as the reader is told it."""


def run_question(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    """Print the open question the performance ``arguments.run`` names asks."""
    from troupe.cli.commands import _call, _ignore_cancel, _session

    del stderr  # a refusal is rendered by the CLI's error handling
    result = _call(
        "question", {"run": arguments.run}, _session(), lambda update: None, _ignore_cancel
    )
    if arguments.json:
        print(json.dumps(result, ensure_ascii=False), file=stdout)
        return ExitCode.OK
    print("\n".join(question_lines(result)), file=stdout)
    return ExitCode.OK


ANSWER_FORMS = ("<value>", "--choice", "--other", "--recommended")
"""The forms an answer takes, of which exactly one is given (questions design D10)."""


def answer_params(arguments: argparse.Namespace) -> dict[str, Any]:
    """The answer request ``arguments`` give: exactly one form of answer, with the reason, which
    the parser requires. More than one form, or none, is a usage error with its own code."""
    from troupe.cli.parser import conflicting, missing_one_of

    forms: dict[str, Any] = {}
    if arguments.value is not None:
        forms["<value>"] = ("value", arguments.value)
    if arguments.choice:
        forms["--choice"] = ("choices", list(arguments.choice))
    if arguments.other is not None:
        forms["--other"] = ("other", arguments.other)
    if arguments.recommended:
        forms["--recommended"] = ("recommended", True)
    if len(forms) > 1:
        raise conflicting("answer", list(forms)[:2])
    if not forms:
        raise missing_one_of("answer", list(ANSWER_FORMS))
    [(key, given)] = forms.values()
    params: dict[str, Any] = {"run": arguments.run, key: given, "reason": arguments.reason}
    if arguments.rehearse:
        params["rehearse"] = True
    if arguments.override:
        params["override"] = True
    return params


def run_answer(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    """Answer the question a performance asks and carry it on, in the foreground, printing and
    exiting as perform does (questions design D10, D11)."""
    from troupe.cli.commands import _call, _on_cancel, _perform_updates, _performed, _session

    params = answer_params(arguments)
    steps = {"total": 1}
    pressed: list[int] = []
    cancelling = _on_cancel(stderr)

    def on_cancel(presses: int) -> None:
        pressed.append(presses)
        cancelling(presses)

    result = _call("answer", params, _session(), _perform_updates(stderr, steps), on_cancel)
    carried = result["carriedOn"]
    run = carried.get("run") or {}
    # Still asking after a Ctrl-C: nothing was recorded. With none, an agent carried on as the
    # same run has paused again mid-step, and says so as perform does (mid-step-ask design D7).
    still = run.get("runId") == result["run"] and run["state"] == "waiting"
    if not result["rehearsed"] and pressed and still:
        print(
            f"troupe: answer was cancelled before it was recorded: run {result['run']} still "
            "asks its question.",
            file=stderr,
        )
        return ExitCode.CANCELLED
    if result["rehearsed"]:
        print(f"answering run {result['run']} would carry its performance on:", file=stdout)
        if "rehearsal" not in carried:
            print("  it was the flow's last step: nothing more runs.", file=stdout)
            return ExitCode.WOULD_CHANGE
    return _performed(carried, stdout, stderr, flow=True)


def question_lines(result: Mapping[str, Any], now: datetime | None = None) -> list[str]:
    """A question result (question-result.schema.json data) as the lines ``troupe question``
    prints, read in the reader's zone (``now``'s)."""
    question = result["question"]
    short = str(result["performance"])[:8]
    lines = [str(question["headline"])]
    if "synopsis" in question:
        lines += ["", str(question["synopsis"])]
    if "detail" in question:
        lines += ["", "Detail:"]
        lines += [f"  - {_item(item)}" for item in question["detail"]]
    lines += ["", f"Answer: {_answer_type(question['answer'])}"]
    lines += [f"  {line}" for line in _consequences(question["answer"])]
    recommendation = question.get("recommendation")
    if recommendation is not None:
        from troupe.core.value_text import value_text

        lines.append(
            f"Recommended: {value_text(recommendation['answer'])}, because "
            f"{recommendation['rationale']}"
        )
    performed = result["performed"]
    lines += [
        "",
        _for_line(result),
        _asked_by(result, performed, now),
    ]
    if "limit" in question:
        lines.append(_limit_line(question["limit"], result.get("timeoutRoute"), now))
    lines += [
        "",
        "Answer it:",
    ]
    lines += [f"  {command}" for command in answer_commands(short, question)]
    return lines


def _for_line(result: Mapping[str, Any]) -> str:
    """The role it's for, where that came from, and who holds it: ``For: qa (the step's with.to);
    held by sam``, or ``; nobody holds qa`` (status-holders design D5). With no people configured,
    a question for director reads as before."""
    question = result["question"]
    role = str(question["to"])
    line = f"For: {role} ({SOURCES[question['toSource']]})"
    said = holding_said(role, result["holders"], yours=result["yours"], you=result.get("you"))
    return f"{line}; {said[1:-1]}" if said else line


def _asked_by(result: Mapping[str, Any], performed: Mapping[str, Any], now: datetime | None) -> str:
    """Who asked: the flow's ask step, or the actor whose agent asked mid-step (mid-step-ask
    D10)."""
    when = when_text(str(result["askedAt"]), now)
    if "actor" in result:
        return (
            f"Asked by: {result['actor']}, at step {result['step']} of "
            f"{performed['kind']} {performed['name']}, {when}"
        )
    return f"Asked by: {performed['kind']} {performed['name']}, step {result['step']}, at {when}"


def _limit_line(
    limit: Mapping[str, Any], route: Mapping[str, Any] | None, now: datetime | None
) -> str:
    """A question's time limit as ``troupe question`` shows it: ``Time limit: 2d, until 09:00;
    then resume takes the recommendation``, or ``Overdue since 09:00: resume fails the step``
    once the deadline has passed; an ask step's says where its timeout exit goes, ``then resume
    exits timeout to discard`` (spec: question-limits, "Troupe question shows the limit")."""
    until = str(limit["until"])
    when, action = when_text(until, now), timeout_said(limit.get("onTimeout"), route)
    if datetime.fromisoformat(until) <= (now or datetime.now().astimezone()):
        return f"Overdue since {when}: resume {action}"
    return f"Time limit: {duration_text(int(limit['timeout']))}, until {when}; then resume {action}"


def _item(item: Mapping[str, Any]) -> str:
    """A detail item: text as itself, a URL as itself, a path, and a troupe reference as the
    command that shows it."""
    if "text" in item:
        return str(item["text"])
    if "url" in item:
        return str(item["url"])
    if "path" in item:
        return f"path: {item['path']}"
    short = str(item["performance"])[:8]
    if item["ref"] == "diff":
        return f"its work so far: troupe diff {short}"
    return f"the performance: troupe status {short}"


def _bounds(declared: Mapping[str, Any]) -> str:
    low, high = declared.get("min"), declared.get("max")
    if low is not None and high is not None:
        return f", from {low} to {high}"
    if low is not None:
        return f", at least {low}"
    if high is not None:
        return f", at most {high}"
    return ""


def _number(declared: Mapping[str, Any]) -> str:
    precision = declared.get("precision")
    if precision == 0:
        said = "a whole number"
    elif precision is not None:
        said = f"a number with up to {precision} decimal places"
    else:
        said = "a number"
    unit = f", in {declared['unit']}" if "unit" in declared else ""
    return said + _bounds(declared) + unit


def _answer_type(declared: Mapping[str, Any]) -> str:
    """What an answer is, in words, for a type declaration (value.schema.json data)."""
    type_ = declared["type"]
    if type_ == "number":
        return _number(declared)
    if type_ == "choice":
        several = "one or more of" if declared.get("several") else "one of"
        other = ", or your own answer" if declared.get("other") == "allowed" else ""
        labels = ", ".join(str(option["label"]) for option in declared["options"])
        return f"{several} {labels}{other}"
    if type_ == "time":
        zone = declared.get("zone", "this machine's zone")
        return f"a time of day, HH:MM, in {zone}{_bounds(declared)}"
    said = {
        "text": "any text",
        "duration": "a duration, such as 10m or 2h30m",
        "date": "a date, YYYY-MM-DD",
        "datetime": "a datetime, YYYY-MM-DDTHH:MM",
        "zone": "an IANA zone name, such as Europe/London",
        "yes-no": "yes or no",
    }[type_]
    return said + _bounds(declared)


def _consequences(declared: Mapping[str, Any]) -> list[str]:
    """Each option's or answer's consequence, one per line: a choice's options, or yes and no."""
    if declared["type"] == "choice":
        return [
            f"{option['label']}: {option['consequence']}"
            if "consequence" in option
            else str(option["label"])
            for option in declared["options"]
        ]
    if declared["type"] == "yes-no":
        consequences = declared.get("consequences") or {}
        return [
            f"{answer}: {consequences[answer]}"
            for answer in ("yes", "no")
            if answer in consequences
        ]
    return []


def answer_commands(short: str, question: Mapping[str, Any]) -> list[str]:
    """The commands that answer ``question``: a value, or a choice's labels or free text, and the
    recommendation when there is one."""
    declared = question["answer"]
    if declared["type"] == "choice":
        commands = [f"troupe answer {short} --choice LABEL --reason TEXT"]
        if declared.get("other") == "allowed":
            commands.append(f"troupe answer {short} --other TEXT --reason TEXT")
    else:
        commands = [f"troupe answer {short} <value> --reason TEXT"]
    if "recommendation" in question:
        commands.append(f"troupe answer {short} --recommended --reason TEXT")
    return commands
