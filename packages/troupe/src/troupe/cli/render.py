"""Turn structured results and errors into text for a terminal."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from troupe.core.errors import TroupeError
from troupe.platform.paths import friendly


def render_error(error: TroupeError) -> str:
    """The text written to standard error for ``error``: problem, then path, then fix."""
    lines = [f"troupe: {error.problem}"]
    if error.path is not None:
        lines.append(f"  path: {friendly(error.path)}")
    lines.append(f"  fix: {error.fix}")
    return "\n".join(lines)


def render_notice(notice: Mapping[str, Any]) -> str:
    """The text written to standard error for a notice (notice.schema.json data)."""
    lines = [f"troupe: {notice['problem']}"]
    if notice.get("path") is not None:
        lines.append(f"  path: {friendly(str(notice['path']))}")
    lines.append(f"  fix: {notice['fix']}")
    return "\n".join(lines)


def _first_line(text: object, limit: int = 100) -> str:
    line = str(text).strip().splitlines()[0] if str(text).strip() else ""
    return line if len(line) <= limit else line[: limit - 1] + "…"


def _amounts(event: Mapping[str, Any]) -> str:
    """A context event's counts, as ``, tokens 41000 → 9000``, with ``?`` for a side it leaves out
    and nothing for a count it carries neither side of."""
    parts = []
    for name in ("tokens", "messages"):
        before, after = event.get(f"{name}Before"), event.get(f"{name}After")
        if before is not None or after is not None:
            shown = ["?" if value is None else str(value) for value in (before, after)]
            parts.append(f"{name} {shown[0]} → {shown[1]}")
    return "".join(f", {part}" for part in parts)


# A run's tokens and cost (spec: status-and-logs, "Status shows a run's tokens and cost" and the
# requirements after it; run-usage-display design D3, D4). One table names each counter, in both
# forms, so status and logs can't name one differently.
COUNTERS = (
    ("inputTokens", "input", "in"),
    ("outputTokens", "output", "out"),
    ("cacheReadTokens", "cache read", "cache read"),
    ("cacheWriteTokens", "cache write", "cache write"),
)
CENT_FRACTION = Decimal("0.0001")
"""A cost is shown to four decimal places."""
COST_KINDS = {
    "reported": "reported by the service",
    "estimated": "estimated from the runtime's price",
}


def _tokens(usage: Mapping[str, Any], *, short: bool) -> str:
    """The counters ``usage`` carries, as ``1,204 input, 9,817 output`` (or ``in``, ``out``); a
    counter it leaves out is left out, never shown as 0."""
    return ", ".join(
        f"{usage[key]:,} {brief if short else name}"
        for key, name, brief in COUNTERS
        if usage.get(key) is not None
    )


def _amount(usd: float, kind: str) -> str:
    """A cost in US dollars to four decimal places, ``~`` before an estimate. A non-zero cost that
    would show as $0.0000 is ``under $0.0001``, and exactly 0 is ``$0``: never a false zero."""
    mark = "~" if kind == "estimated" else ""
    value = Decimal(repr(usd))
    if value == 0:
        return f"{mark}$0"
    shown = value.quantize(CENT_FRACTION, rounding=ROUND_HALF_UP)
    if shown == 0:
        return f"{mark}under ${CENT_FRACTION}"
    return f"{mark}${shown}"


def _result_cost(event: Mapping[str, Any]) -> tuple[float, str] | None:
    """A result event's cost and its kind: ``costUsd`` is reported, ``estimatedCostUsd``
    estimated."""
    if event.get("costUsd") is not None:
        return event["costUsd"], "reported"
    if event.get("estimatedCostUsd") is not None:
        return event["estimatedCostUsd"], "estimated"
    return None


def _result_figures(event: Mapping[str, Any]) -> str:
    """What a result line adds: `` (tokens …; cost …)``, each part only when the result carries it,
    and nothing when it carries neither."""
    parts = []
    tokens = _tokens(event.get("usage") or {}, short=True)
    if tokens:
        parts.append(f"tokens {tokens}")
    cost = _result_cost(event)
    if cost is not None:
        usd, kind = cost
        parts.append(f"cost {_amount(usd, kind)}, {kind}")
    return f" ({'; '.join(parts)})" if parts else ""


def _usage_lines(run: Mapping[str, Any]) -> list[str]:
    """A run summary's ``tokens:`` and ``cost:`` lines, each only when the summary carries it."""
    lines = []
    tokens = _tokens(run.get("usage") or {}, short=False)
    if tokens:
        lines.append(f"  tokens: {tokens}")
    if "cost" in run:
        cost = run["cost"]
        lines.append(f"  cost: {_amount(cost['usd'], cost['kind'])}, {COST_KINDS[cost['kind']]}")
    return lines


def render_event(logged: Mapping[str, Any]) -> str:
    """One line for a recorded run event (run.schema.json#/$defs/loggedEvent data)."""
    event = logged["event"]
    kind = event["type"]
    summaries: dict[str, str] = {
        "init": f"{event.get('runner', {}).get('name')} {event.get('runner', {}).get('version')}",
        "turn": f"{event.get('role')}: {_first_line(event.get('text', ''))}",
        "tool_call": f"{event.get('tool')} {_first_line(event.get('inputSummary', ''))}",
        "tool_result": f"{'error' if event.get('isError') else 'ok'} "
        f"{_first_line(event.get('outputSummary', ''))}",
        "retry": f"attempt {event.get('attempt')}, {event.get('reason')}",
        "context": f"{event.get('kind')} by {event.get('by')}{_amounts(event)}: "
        f"{_first_line(event.get('message', ''))}",
        "log": f"{event.get('level')}: {_first_line(event.get('message', ''))}",
        "served_model": f"{event.get('model')}",
        "result": f"{event.get('status')}"
        + (f" ({event['reason']}" if "reason" in event else "")
        + (f", not retried: {event['notRetried']}" if "notRetried" in event else "")
        + (")" if "reason" in event else "")
        + f": {_first_line(event.get('message', ''))}"
        + _result_figures(event),
        "oversized": f"{event.get('originalType')}, {event.get('bytes')} bytes, {event.get('ref')}",
    }
    return f"  {logged['seq']:>4} {logged['at']} {kind}: {summaries.get(kind, '')}".rstrip()


def render_logged_notice(logged: Mapping[str, Any]) -> str:
    """One line for a notice a run recorded, among its events (run.schema.json#/$defs/loggedNotice
    data): its seq column is blank, since a notice has none."""
    notice = logged["notice"]
    return f"  {'':>4} {logged['at']} notice {notice['code']}: {_first_line(notice['problem'])}"


def render_logged_pause(logged: Mapping[str, Any]) -> str:
    """One line for an actor's run's pause, resume or answer, among its events (runner-resume
    D12; mid-step-ask D10): its seq column is blank, since none has one. ``paused on wait c7
    until ...``; ``paused on ask c3: asked director: "Keep b?"``; ``resumed by ada@example.com,
    cut short: the build is done``; ``answered drop by ada@example.com, as director, at ...:
    nobody uses it``, or ``..., for qa, as an override, at ...`` from someone who didn't hold the
    role."""
    if logged["kind"] == "run-paused":
        call, cue = logged["call"], logged["cue"]
        if cue.get("kind") == "answer":
            question = cue["question"]
            said = (
                f"paused on {call['tool']} {call['callId']}: asked {question['to']}: "
                f'"{question["headline"]}"'
            )
        elif cue.get("kind") == "event":
            said = f"paused on {call['tool']} {call['callId']}: {event_waits(cue)}"
        else:
            said = f"paused on {call['tool']} {call['callId']} until {cue['until']}"
    elif logged["kind"] == "run-answered":
        from troupe.core.value_text import value_text

        by = actor_said(logged["by"])
        recommended = " (the recommendation)" if logged["recommended"] else ""
        said = (
            f"answered {value_text(logged['answer'])}{recommended} by {by}, "
            f"{role_said(logged['role'], holder=logged.get('holder'))}, at {logged['at']}: "
            f"{logged['reason']}"
        )
    else:
        by = actor_said(logged["by"])
        early = ", cut short" if logged["early"] else ""
        reason = f": {logged['reason']}" if "reason" in logged else ""
        said = f"resumed by {by}{early}{reason}"
    return f"  {'':>4} {logged['at']} {said}"


def observation_said(observed: Mapping[str, Any]) -> str:
    """What a source saw, as a log says it (wait-for design D10): ``github@build-01 saw PR #12
    open, not merged yet``, or, once reached, ``github@build-01 saw PR #12 merged by ada at
    2026-12-05T10:31:00Z``."""
    from troupe.core.tools.wait_for import subject_text

    subject = observed["subject"]
    pr = subject_text(int(subject["number"]), subject.get("repo"))
    event = observed.get("event")
    if observed["outcome"] != "reached" or not isinstance(event, Mapping):
        verb = _NOT_YET[str(observed["transition"])]
        return f"{observed['by']} saw {pr} {observed['state']['status']}, {verb} yet"
    said = f"{observed['by']} saw {pr} {_REACHED[str(event['transition'])]}"
    by = event.get("by")
    if isinstance(by, Mapping) and by.get("name"):
        said += f" by {by['name']}"
    if event.get("at"):
        said += f" at {event['at']}"
    reasons = event.get("reasons")
    return said + (f": {', '.join(reasons)}" if reasons else "")


_REACHED = {
    "opened": "opened",
    "ready": "marked ready",
    "blocked": "blocked",
    "merged": "merged",
    "closed": "closed",
}
_NOT_YET = {
    "opened": "not opened",
    "ready": "not ready",
    "blocked": "not blocked",
    "merged": "not merged",
    "closed": "not closed",
}


def render_logged_observation(logged: Mapping[str, Any]) -> str:
    """One line for what a source saw, among an actor's run's events: its seq column is blank,
    since an observation has none."""
    return f"  {'':>4} {logged['at']} {observation_said(logged)}"


def render_log_entry(entry: Mapping[str, Any]) -> str:
    """One line for an entry of a run's log: a run event, a recorded notice, or an actor's run's
    pause, resume, answer or observation."""
    if entry["kind"] == "run-notice":
        return render_logged_notice(entry)
    if entry["kind"] == "run-observed":
        return render_logged_observation(entry)
    if entry["kind"] in ("run-paused", "run-resumed", "run-answered"):
        return render_logged_pause(entry)
    return render_event(entry)


def _notices(run: Mapping[str, Any]) -> list[str]:
    """The notices a run recorded, for its summary: none when it recorded none."""
    if "notices" not in run:
        return []
    lines = ["  notices:"]
    lines.extend(
        f"    {recorded['at']} {recorded['notice']['code']}: "
        f"{_first_line(recorded['notice']['problem'])}"
        for recorded in run["notices"]
    )
    return lines


def actor_said(actor: Mapping[str, Any]) -> str:
    """An actor as status and logs show it: its id, and the person lineage recorded for a human,
    ``ada@personal.dev (person ada)`` or ``bob@example.com (no person)``; an unknown actor, its
    kind (spec: status-and-logs, "Status and logs name the person beside a human actor";
    lineage-person design D5)."""
    shown = str(actor.get("id", actor["kind"]))
    person = actor.get("person")
    if person is None:
        return shown
    if person["kind"] == "none":
        return f"{shown} (no person)"
    return f"{shown} (person {person['handle']})"


def role_said(role: str, *, holder: bool | None) -> str:
    """The role an answer was given in, as status and logs say it: ``as
    qa`` from someone who held it, ``for qa, as an override`` from someone who didn't, and ``for
    qa`` for troupe's own answer after the deadline, which records no holder (spec: questions,
    "Logs show the question and its answer"; role-holders design D5, D6)."""
    if holder is None:
        return f"for {role}"
    return f"as {role}" if holder else f"for {role}, as an override"


def actor_shown(run: Mapping[str, Any]) -> str:
    """A run's actor as it ran, and its name now when it was renamed since: ``tester (now qa)``
    (config-mv design D4); a tool's run, its tool (pause-and-resume D11)."""
    if "tool" in run:
        return str(run["tool"]["name"])
    if "person" in run:
        return f"a person ({run['person']['role']})"
    now = run.get("actorNow")
    return f"{run['actor']} (now {now})" if now else str(run["actor"])


def _reader_now(now: datetime | None) -> datetime:
    """``now`` in the reader's zone: the machine's own when not given."""
    return now if now is not None else datetime.now().astimezone()


def when_text(instant: str, now: datetime | None = None) -> str:
    """An instant as the reader reads it, in their zone (``now``'s): the time of day alone when
    it's today there, else with its date (pause-and-resume D11)."""
    reader = _reader_now(now)
    at = datetime.fromisoformat(instant).astimezone(reader.tzinfo)
    return at.strftime("%H:%M") if at.date() == reader.date() else at.strftime("%Y-%m-%d %H:%M")


def cue_said(cue: Mapping[str, Any], now: datetime | None = None) -> str:
    """What a paused run waits for: ``waiting until 14:32`` before it's due, ``due since 14:32``
    once it is; ``waiting for an answer from director`` for a question (questions D13);
    ``waiting for PR #12 to merge (open, checked 10:42)`` for a wait-for (wait-for design D10)."""
    if cue.get("kind") == "event":
        return event_said(cue, cue.get("last"), now)
    if cue.get("kind") == "answer":
        question = cue.get("question")
        role = cue.get("to") or (question.get("to") if isinstance(question, Mapping) else None)
        return f"waiting for an answer from {role}"
    if cue.get("kind") == "step":
        return f"waiting for {step_waits_said(cue)}"
    until = str(cue["until"])
    due = datetime.fromisoformat(until) <= _reader_now(now)
    return f"{'due since' if due else 'waiting until'} {when_text(until, now)}"


def event_waits(cue: Mapping[str, Any]) -> str:
    """What a wait-for waits for: ``waiting for PR #12 to merge``."""
    from troupe.core.tools.wait_for import PHRASES, subject_text

    subject = cue["subject"]
    return f"waiting for {subject_text(int(subject['number']), None)} {PHRASES[cue['transition']]}"


def event_said(
    cue: Mapping[str, Any], last: Mapping[str, Any] | None, now: datetime | None = None
) -> str:
    """What a wait-for waits for, and its last check: ``waiting for PR #12 to merge (open,
    checked 10:42)``, or ``(not checked yet)`` when no check has answered, then its limit when it
    has one: ``, until 12:42, then fails the step``, or ``, overdue since 12:42: resume fails the
    step`` (wait-for design D10). The times are read as a wait's are."""
    said = event_waits(cue)
    checked = (
        "not checked yet"
        if last is None
        else f"{last['status']}, checked {when_text(str(last['observedAt']), now)}"
    )
    limit = cue.get("limit")
    if isinstance(limit, Mapping):
        until = str(limit["until"])
        overdue = datetime.fromisoformat(until) <= _reader_now(now)
        action = timeout_said(limit.get("onTimeout"))
        checked += ", " + limit_said(until, action, overdue=overdue, now=now)
    return f"{said} ({checked})"


def _tool_run(run: Mapping[str, Any]) -> list[str]:
    """A tool's run's summary: its tool and inputs, its pause and resume, what a wait-for's source
    saw, and its output."""
    from troupe.core.value_text import value_text

    tool = run["tool"]
    given = ", ".join(f"{key} {value_text(value)}" for key, value in tool["inputs"].items())
    started_by = run["startedBy"]
    lines = [
        f"run {run['runId']}",
        f"  performance: {run['performanceId']} (step {step_and_visit(run)})",
        f"  tool: {tool['name']}" + (f" ({given})" if given else ""),
        f"  started by: {actor_said(started_by)} at {run['startedAt']}",
        f"  state: {run['state']}",
        f"  outcome: {run.get('outcome', '-')}",
        *exit_lines(run),
    ]
    lines.extend(render_pause(run))
    lines.extend(render_observations(run))
    if "output" in run:
        said = ", ".join(f"{key} {value_text(value)}" for key, value in run["output"].items())
        lines.append(f"  output: {said}")
    if "endedAt" in run:
        lines.append(f"  ended: {run['endedAt']}")
    lines.extend(_notices(run))
    return lines


def _person_run(run: Mapping[str, Any]) -> list[str]:
    """A person's step's run's summary (person-steps design D15, D16): its role and branch, who
    did it and the commit taken, and that a person's work isn't checked against declared
    effects."""
    person, workspace = run["person"], run["workspace"]
    started_by = run["startedBy"]
    base = f" (from {person['base'][:7]})" if "base" in person else ""
    lines = [
        f"run {run['runId']}",
        f"  performance: {run['performanceId']} (step {run['step']})",
        f"  person's step: for a person who holds {person['role']}, on the branch "
        f"{workspace['branch']}{base}",
        f"  started by: {actor_said(started_by)} at {run['startedAt']}",
        f"  state: {run['state']}",
        f"  outcome: {run.get('outcome', '-')}",
        *exit_lines(run),
    ]
    lines += done_lines(run)
    pause = run.get("pause")
    if pause is not None and run["state"] == "waiting":
        lines.append(f"  waiting since {pause['pausedAt']} for {step_waits_said(pause['cue'])}")
    elif "changes" in run:
        # Its changes are captured only when it's done (person-steps design D3).
        lines.extend(_changes(run["changes"]))
    if "endedAt" in run:
        lines.append(f"  ended: {run['endedAt']}")
    lines.extend(_notices(run))
    return lines


def done_lines(run: Mapping[str, Any]) -> list[str]:
    """Who did a person's step, as its summary and logs say it (person-steps design D15, D16):
    ``done by sam, as editor (holds it): commit 4e1f2a7``, and that a person's work isn't checked
    against declared effects. Nothing until it's done, or for an end troupe recorded."""
    person = run.get("person") or {}
    if "doneBy" not in person:
        return []
    held = "holds it" if person["holder"] else "as an override: doesn't hold it"
    commit = f": commit {person['commit'][:7]}" if "commit" in person else ": no commit"
    return [
        f"  done by {person['doneBy']}, as {person['role']} ({held}){commit}",
        "  a person's work isn't checked against declared effects",
    ]


def step_waits_said(cue: Mapping[str, Any]) -> str:
    """Who a person's step's cue waits for: ``a person who holds editor``, with its deadline."""
    said = f"a person who holds {cue['role']}"
    return said + (f", until {when_text(str(cue['until']))}" if "until" in cue else "")


def render_observations(run: Mapping[str, Any]) -> list[str]:
    """What a wait-for's source saw, in order, for its run's summary and its logs: the start's
    check and each resume's (wait-for design D10). None for any other run."""
    if "observations" not in run:
        return []
    return [
        "  observations:",
        *(f"    {seen['at']} {observation_said(seen)}" for seen in run["observations"]),
    ]


def render_pause(run: Mapping[str, Any]) -> list[str]:
    """A tool's run's pause, with its cue, and its resume, with who and, when early, why, for its
    summary and its logs (spec: pauses, "Logs show the pause and the resume")."""
    pause = run.get("pause")
    if pause is None:
        return []
    if pause["cue"]["kind"] == "answer":
        return _question_and_answer(pause)
    cue = pause["cue"]
    if cue["kind"] == "event":
        # What it waited for; what the source saw is the summary's observations (wait-for D10).
        lines = [f"  paused at {pause['pausedAt']}, {event_waits(cue)}"]
    else:
        lines = [f"  paused at {pause['pausedAt']}, until {cue['until']}"]
    resumed = pause.get("resumed")
    if resumed is not None:
        by = actor_said(resumed["by"])
        early = ", cut short" if resumed["early"] else ""
        reason = f": {resumed['reason']}" if "reason" in resumed else ""
        lines.append(f"  resumed by {by} at {resumed['at']}{early}{reason}")
    return lines


def _question_and_answer(pause: Mapping[str, Any]) -> list[str]:
    """An ask run's question, then its answer once given, with who, in which role and why, in the
    order they were recorded (spec: questions, "Logs show the question and its answer")."""
    from troupe.core.value_text import value_text

    question = pause["cue"]["question"]
    lines = [f'  asked {question["to"]}: "{question["headline"]}" at {pause["pausedAt"]}']
    answered = pause.get("answered")
    if answered is not None:
        by = actor_said(answered["by"])
        taken = ", the recommendation" if answered["recommended"] else ""
        lines.append(
            f"  answered {value_text(answered['answer'])} by {by}, "
            f"{role_said(answered['role'], holder=answered.get('holder'))}{taken}, "
            f"at {answered['at']}: {answered['reason']}"
        )
    return lines


ON_TIMEOUT_SAID = {"recommendation": "takes the recommendation", "fail": "fails the step"}
"""What resume does after a question's deadline, as the CLI says it (question-timeouts D9)."""


def timeout_said(on_timeout: object, route: Mapping[str, Any] | None = None) -> str:
    """What resume does after a deadline: what an agent's question's ``onTimeout`` says, or for a
    step whose deadline takes its timeout exit, where that goes: ``exits timeout to discard``,
    ``exits timeout to chase``, or unrouted ``exits timeout and ends timed-out`` (step-exits design
    D9); ``exits timeout`` when the route isn't known, as a wait-for's cue doesn't carry it."""
    if isinstance(on_timeout, str):
        return ON_TIMEOUT_SAID[on_timeout]
    if route is None:
        return "exits timeout"
    if "step" in route:
        return f"exits timeout to {route['step']}"
    if "end" in route:
        return f"exits timeout to {route['end']}"
    if route.get("lands"):
        return "exits timeout to land"
    return f"exits timeout and ends {route['ends']}"


def limit_said(until: str, action: str, *, overdue: bool, now: datetime | None = None) -> str:
    """A limit as status ends its line, ``action`` being what resume does after it
    (``timeout_said``): ``until 09:00, then fails the step`` before the deadline, ``overdue since
    09:00: resume takes the recommendation`` after it, the time read as a wait's is (spec:
    question-limits, "Status shows an open question's limit")."""
    when = when_text(until, now)
    return f"overdue since {when}: resume {action}" if overdue else f"until {when}, then {action}"


def holding_said(role: str, holders: Sequence[str], *, yours: bool, you: str | None) -> str:
    """Who holds ``role``, as status, question and perform say it after the role, in the words
    ``people.holders_said`` gives every message (status-holders design D5): ``(held by you,
    sam)``, ``(held by sam)``, or ``(nobody holds qa)``; nothing when it's yours with nobody
    listed, which is ``director`` with no people configured, read as before people existed."""
    from troupe.core.people import holders_said

    if yours and not holders:
        return ""
    return f"({holders_said(role, list(holders), you=you if yours else None)})"


def role_held(role: str, item: Mapping[str, Any], you: str | None) -> str:
    """``role`` followed by who holds it, as ``item`` (an open question or cue, or a perform
    result's ``waits``) says: ``qa (held by sam)``, or ``director`` alone with no people."""
    said = holding_said(role, item["holders"], yours=item["yours"], you=you)
    return f"{role} {said}" if said else role


def is_marked(item: Mapping[str, Any]) -> bool:
    """Whether status marks an open question or cue as yours: you hold its role as a person
    config lists (status-holders design D5). With no people configured, nothing is marked."""
    return bool(item["yours"] and item["holders"])


def render_question(
    question: Mapping[str, Any], now: datetime | None = None, you: str | None = None
) -> str:
    """An open question as status lists it: ``<performance>  <performed>  step <id> asks
    <role> (held by sam): "<headline>"``, or ``... step <id>: <actor> asks ...`` for an agent's
    question mid-step (spec: questions, "Status lists open questions first";
    status-and-logs, "Status names the holders of each waiting item's role"), ending with its
    limit when it has one, overdue as status's clock saw it."""
    line = (
        f"{str(question['performance'])[:8]}  {question['performed']['name']}  "
        f"{step_said(question['step'], steps=question['steps'], actor=question.get('actor'))} "
        f"asks {role_held(question['to'], question, you)}: "
        f'"{question["headline"]}"'
    )
    if "until" in question:
        action = timeout_said(question.get("onTimeout"), question.get("timeoutRoute"))
        said = limit_said(str(question["until"]), action, overdue=question["overdue"], now=now)
        line += f" ({said})"
    return line


def render_step(
    step: Mapping[str, Any], now: datetime | None = None, you: str | None = None
) -> list[str]:
    """A person's step waiting, as status lists it (person-steps design D7): ``<performance>
    <performed>  step <id> waits for you to do it, as <role> (held by you, ada)`` for a holder,
    else ``... waits for a person who holds <role> (held by ada)``, with its deadline; then where
    to work on it, and the command that finishes it."""
    short = str(step["performance"])[:8]
    at = step_said(step["step"], steps=step["steps"])
    held = holding_said(step["role"], step["holders"], yours=step["yours"], you=you)
    if step["yours"] and step["holders"]:
        waits = f"waits for you to do it, as {step['role']}"
    else:
        waits = f"waits for a person who holds {step['role']} to do it"
    line = f"{short}  {step['performed']['name']}  {at} {waits}{' ' + held if held else ''}"
    if "until" in step:
        action = timeout_said(None, step.get("timeoutRoute"))
        line += f" ({limit_said(str(step['until']), action, overdue=step['overdue'], now=now)})"
    branch, exits = step["branch"], list(step["exits"])
    chosen = f" --exit {'|'.join(exits)}" if len(exits) > 1 else ""
    return [
        line,
        f"    {where_to_work(str(step['step']), branch, str(step['worktree']))}",
        f'    finish:  troupe done {short}{chosen} --message "what you did" '
        "[--commit <commit or branch>]",
    ]


def where_to_work(step: str, branch: str, worktree: str) -> str:
    """Where a person does a step: troupe's worktree, which has its branch checked out, or their
    own checkout on a branch of their own from it, since git checks a branch out in only one
    place (person-steps design D7)."""
    return (
        f"work in {worktree}, on the branch {branch}, or in your checkout on a branch of your "
        f"own from it: git switch -c {step} {branch}"
    )


def render_run(run: Mapping[str, Any]) -> list[str]:
    """A run's summary (run.schema.json#/$defs/summary data), one fact per line. A field the
    summary leaves out has nothing to say, so its line is left out too (or shows -)."""
    if "tool" in run:
        return _tool_run(run)
    if "person" in run:
        return _person_run(run)
    reported = run["runner"].get("reported")
    started_by = run["startedBy"]
    lines = [
        f"run {run['runId']}",
        f"  performance: {run['performanceId']} (step {step_and_visit(run)})",
        f"  actor: {actor_shown(run)}",
        f"  started by: {actor_said(started_by)} at {run['startedAt']}",
        f"  runner: {run['runner']['requested']}"
        + (f" ({reported['name']} {reported['version']})" if reported else ""),
        f"  stage: {run['stage']['name']}, effects {run['stage']['effects']}",
        f"  workspace: {_workspace(run['workspace'])}",
        f"  state: {run['state']}",
        f"  outcome: {run.get('outcome', '-')}",
        *exit_lines(run),
        f"  events: {run['events']}",
        *_usage_lines(run),
    ]
    if "error" in run:
        lines.append(f"  error: {run['error']['code']}: {run['error']['problem']}")
    lines.extend(render_audit(run))
    if "endedAt" in run:
        lines.append(f"  ended: {run['endedAt']}")
    if "parts" in run:
        lines.extend(render_parts(run))
    else:
        if "transcript" in run:
            kinds = " (kinds)" if run.get("transcriptFormat") == "kinds" else ""
            lines.append(f"  transcript: {run['transcript']}{kinds}")
        if "stderr" in run:
            lines.append(f"  stderr: {run['stderr']}")
    if "recording" in run:
        failed = run["recording"]
        at = f"event {failed['failedAt']}" if "failedAt" in failed else f"notice {failed['notice']}"
        lines.append(f"  recording stopped at {at}: {failed['error']['code']}")
    if "changes" in run:
        lines.extend(_changes(run["changes"]))
    lines.extend(render_landing(run))
    lines.extend(_notices(run))
    return lines


def render_parts(run: Mapping[str, Any]) -> list[str]:
    """An actor's run that paused: each runner process's transcript and stderr, under ``part 1 of
    2`` and on, for its summary and its logs (runner-resume D9; owner, 2026-12-09). None for a
    run that never paused."""
    parts = run.get("parts") or []
    lines: list[str] = []
    for number, part in enumerate(parts, 1):
        kinds = " (kinds)" if part["transcriptFormat"] == "kinds" else ""
        lines += [
            f"  part {number} of {len(parts)}:",
            f"    transcript: {part['transcript']}{kinds}",
            f"    stderr: {part['stderr']}",
        ]
    return lines


def render_landing(run: Mapping[str, Any]) -> list[str]:
    """What troupe's landing check did with a flow's landing run's work, for its summary and its
    logs (spec: landing-check, "Logs show a landing's outcome after the run's events"): kept clean
    by troupe, or the conflict with its files, then who settled it, in which role and whether
    they held it. Nothing for any other run."""
    landing = run.get("landing")
    if landing is None:
        return []
    if landing["outcome"] == "clean":
        return [f"  landing: clean, kept by troupe at {landing['at']}"]
    lines = [f"  landing: conflicts in {', '.join(landing['files'])} at {landing['at']}"]
    settled = landing.get("settled")
    if settled is not None:
        reason = f": {settled['reason']}" if "reason" in settled else ""
        # Anyone may settle it, so not holding the role isn't an override (remove-gates D5).
        holding = "holding it" if settled["holder"] else "not holding it"
        said = f"for {settled['role']}, {holding}"
        lines.append(
            f"  landing: {settled['by']} by {actor_said(settled['actor'])} {said} at "
            f"{settled['at']}{reason}"
        )
    return lines


def render_cue(cue: Mapping[str, Any], you: str | None = None) -> str:
    """One line for an open landing conflict in status's list, naming its role's holders and what
    settles it (spec: landing-check, "Status lists a landing conflict first, with its fix")."""
    short = str(cue["performanceId"])[:8]
    return (
        f"{short}  {cue['performed']['name']}  waiting for {role_held(cue['role'], cue, you)}: "
        f"the landing conflicts in {', '.join(cue['files'])}: troupe accept {short} once it "
        f"applies, or troupe discard {short}"
    )


def render_audit(run: Mapping[str, Any]) -> list[str]:
    """What the audit of a run's changes found, for its summary and its logs (spec: status-and-logs,
    "Status and logs show a run's audit"). A run with no audit recorded shows nothing."""
    # Loaded only to show an audit: the effects module is slow to load (cli-starts-fast D4).
    from troupe.core.runners.effects import Change

    audit = run.get("audit")
    if audit is None:
        return []
    if "error" in audit:
        return [f"  audit couldn't run: {audit['error']['code']}: {audit['error']['problem']}"]
    outside = audit["outside"]
    if not outside:
        return ["  audit: every change the run made was declared"]
    count = f"{len(outside)} {'change' if len(outside) == 1 else 'changes'}"
    lines = [f"  audit: {count} outside the declaration"]
    lines.extend(
        "    " + Change(c["path"], c["change"], c["needs"], to=c.get("to")).shown() for c in outside
    )
    if run["workspace"]["kind"] == "theatre":
        lines.append(
            "    A run in the theatre counts every change made there while it ran, by anyone."
        )
    return lines


def _workspace(workspace: Mapping[str, Any]) -> str:
    if workspace["kind"] == "theatre":
        return "the theatre"
    dirty = ", the theatre had uncommitted changes it didn't see" if workspace["dirty"] else ""
    return f"its own worktree at {workspace['base'][:12]}{dirty}"


def _changes(changes: Mapping[str, Any]) -> list[str]:
    """A worktree run's changes, for its summary."""
    state = changes["state"]
    line = f"  changes: {state}"
    if state == "went-on":
        line = "  changes: went on"
    if "conflict" in changes:
        line = f"  changes: conflicted: {', '.join(changes['conflict']['files'])}"
    if "added" in changes:
        line += (
            f" ({changes['added']} added, {changes['modified']} modified, "
            f"{changes['deleted']} deleted"
            + (f", {changes['leftOut']} under .troupe/ left out" if changes["leftOut"] else "")
            + ")"
        )
    if "settledAt" in changes:
        line += f" at {changes['settledAt']}"
    lines = [line]
    for end in changes.get("ends", []):
        # A run whose own history forked: every end, none picked (#572).
        where = f"on {end['branch']}" if "branch" in end else "on one branch"
        lines.append(f"    {end['state']} {where} at {end['at']} ({end['file']})")
    if "diff" in changes:
        lines.append(f"  diff: {changes['diff']}")
    if "worktree" in changes:
        lines.append(f"  worktree: {changes['worktree']}")
    if "error" in changes:
        lines.append(f"  capture failed: {changes['error']['code']}: {changes['error']['problem']}")
    for kind, entries in changes.get("shared", {}).items():
        named = ", ".join(f"{entry['name']} {entry['change']}" for entry in entries)
        lines.append(f"  changed in git while it ran ({kind}): {named}")
    return lines


def counted_steps(performance: Mapping[str, Any]) -> int:
    """How many steps a line counts a performance as having, to say whether it names them: its
    steps, or its runs once a one-step flow has gone round its own loop (step-loops; #931
    review)."""
    return max(int(performance.get("steps", 1)), len(performance.get("runs") or ()))


def step_said(step: str, *, steps: int, tool: str | None = None, actor: str | None = None) -> str:
    """How a line names a step (flow-steps-map design D5, owner Q9): ``step <id>``; a tool's step
    ``step <id> (<tool>)``, with no brackets when its id is its tool's name; an agent's call
    mid-step ``step <id>: <actor> called <tool>``, or ``<actor> called <tool>`` when an actor is
    performed alone. ``tool`` is the tool called, ``actor`` the actor that called it mid-step."""
    if actor is not None:
        called = f"{actor} called {tool}" if tool is not None else actor
        return called if steps == 1 else f"step {step}: {called}"
    if tool is not None and tool != step:
        return f"step {step} ({tool})"
    return f"step {step}"


def render_performance_line(
    performance: Mapping[str, Any],
    now: datetime | None = None,
    last: Mapping[str, Any] | None = None,
) -> str:
    """A flow's line in a list: its id, what it performed, and where it is (spec: performances,
    "A run is listed and summarised with its performance"); a paused one says what it waits for,
    with ``now`` (aware, in the reader's zone) telling today and due. ``last``: its latest run's
    summary, whose exit says where an ended one ended (spec: status-and-logs)."""
    at = f"step {performance['step']}"
    state = performance["state"]
    cue = performance.get("cue")
    if cue is not None and cue.get("kind") == "landing":
        # Its landing conflicts: anyone settles it (remove-gates design D3, D5).
        where = f"waiting for {cue['role']}: the landing conflicts in {', '.join(cue['files'])}"
    elif cue is not None:
        named = step_said(
            cue["step"],
            steps=counted_steps(performance),
            tool=cue.get("tool"),
            actor=cue.get("actor"),
        )
        where = f"{named}: {cue_said(cue, now)}"
    elif state == "ended":
        outcome = performance["outcome"]
        where = "completed" if outcome == "completed" else f"{outcome} at {at}"
        taken = ((last or {}).get("exit") or {}).get("exit")
        if outcome != "completed" and taken is not None:
            where = _ended_at_exit(performance, outcome, taken)
    elif state == "split":
        # Branches that each carried it on were merged: what each left, none picked (owner,
        # 2026-11-30, "One idea: 'split'").
        from troupe.core.client.messages import SPLIT, lines_said, split_said

        outcome = performance.get("outcome")
        said = (
            lines_said(
                [(ln["phase"], ln["step"], ln.get("outcome")) for ln in performance["lines"]]
            )
            if performance.get("lines")
            else split_said(
                outcome if outcome != SPLIT else None,
                [end["outcome"] for end in performance.get("ends", [])],
                [(part["seq"], part["step"], part["state"]) for part in performance["open"]],
            )
        )
        where = f"split across branches: {said}"
    elif state == "running":
        where = f"running {at}"
    elif state == "waiting":
        where = f"waiting at {at}"
    elif state == "interrupted":
        where = f"interrupted at {at}"
    else:
        where = f"unfinished elsewhere at {at}"
    if performance.get("recordedBefore"):
        # History an older troupe recorded, with no step names: only discard ends an open one
        # (flow-steps-map design D8).
        where = (
            performance["outcome"] if state == "ended" else state
        ) + ", recorded by an older troupe"
        if state != "ended":
            where += f": troupe discard {str(performance['performanceId'])[:8]} ends it"
    return f"{performance['performanceId']}  {performance['performed']['name']}  {where}"


def _ended_at_exit(performance: Mapping[str, Any], outcome: str, taken: str) -> str:
    """Where a performance an exit ended ended, and what settles it: ``stopped at step review
    (exit hold): troupe accept p3 or troupe discard p3`` (spec: status-and-logs)."""
    short = str(performance["performanceId"])[:8]
    step = performance["step"]
    settle = [
        f"troupe {verb} {short}"
        for verb in ("accept", "discard")
        if verb in performance.get("settle", [])
    ]
    then = f": {' or '.join(settle)}" if settle else ", with nothing to do"
    if outcome == "rejected":
        return f"rejected at step {step}'s exit {taken}{then}"
    held = ", its work held" if "accept" in performance.get("settle", []) else ""
    return f"{outcome} at step {step} (exit {taken}){held}{then}"


def step_and_visit(run: Mapping[str, Any]) -> str:
    """A run's step as status and logs name it in a run's ``performance:`` line: ``write``, or
    ``write, visit 2`` from its second visit (step-loops design D6)."""
    visit = run.get("visit")
    return f"{run['step']}, visit {visit}" if visit else str(run["step"])


def exit_lines(run: Mapping[str, Any]) -> list[str]:
    """A run's exit, its reason, and where it went: ``exit: amend ("the intro repeats itself")
    on to rewrite`` (spec: status-and-logs)."""
    taken = run.get("exit")
    if taken is None:
        return []
    said = f"  exit: {taken['exit']}"
    stop = taken.get("visitLimit")
    if stop is not None:
        # Its chosen exit met a visit limit (step-loops design D2).
        times = "time" if stop["limit"] == 1 else "times"
        said += (
            f" (it chose {stop['chose']}, but {stop['step']} had already run {stop['limit']} "
            f"{times}, its visit limit)"
        )
    elif "reason" in taken:
        said += f' ("{taken["reason"]}")'
    sep = ""
    if "by" in taken:
        # A role's step's agent took it: who, and as what (agent-roles design D5).
        said += f" by {taken['by']}, as {taken['role']}"
        sep = ","
    to = taken.get("route")
    if to is None:
        return [said]
    if "step" in to:
        return [f"{said}{sep} on to {to['step']}"]
    if to.get("lands"):
        return [f"{said}{sep} to land"]
    if "end" in to:
        return [f"{said}{sep} to {to['end']}"]
    return [f"{said}, ending the performance {to['ends']}"]


def render_run_line(run: Mapping[str, Any]) -> str:
    """One line for a run in a list: its performance's id, then its own, by the first 8
    characters, then the run (performances design D7). A one-step performance's line is its
    run's; a flow's runs are listed under its line."""
    status = run["outcome"] if run["state"] == "ended" else run["state"]
    if (run.get("changes") or {}).get("state") == "conflicted":
        status = f"{status}, waiting"  # its landing conflicts (remove-gates design D3)
    count = len(run.get("notices", []))
    noticed = f", {count} {'notice' if count == 1 else 'notices'}" if count else ""
    cost = run.get("cost")
    costed = ""
    if cost is not None:
        estimated = " estimated" if cost["kind"] == "estimated" else ""
        costed = f", {_amount(cost['usd'], cost['kind'])}{estimated}"
    return (
        f"{run['performanceId']}  run {run['runId'][:8]}  {status:<20} {actor_shown(run):<16} "
        f"{run['startedAt']}  "
        f"{run['events']} events{noticed}{costed}"
    )
