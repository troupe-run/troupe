"""A rehearsed tool step as the CLI shows it: its tool and inputs, then what its start would
resolve, one line each (spec: tools, "Rehearsing a flow shows its tool steps"; rehearse-every-cue
design D6). Split from commands, which shows the rest of a rehearsal."""

from typing import Any

from troupe.core.value_text import duration_text, value_text

DECLARATION = "#/$defs/declaration"
RECOMMENDATION = "#/$defs/recommendation"
DETAIL = "#/$defs/detail"


def tool_lines(rehearsal: dict[str, Any]) -> list[str]:
    """The tool step's first line, its tool and inputs, and a line for each thing its start would
    resolve: an earlier step's output is resolved only then (step-references design D7)."""
    tool = rehearsal["tool"]
    shown = {key: _input_text(value) for key, value in tool["inputs"].items()}
    for key, ref in (rehearsal.get("references") or {}).items():
        shown[key] = f"from step {ref['step']}'s {ref['output']}"
    given = ", ".join(f"{key} {shown[key]}" for key in sorted(shown))
    lines = [f"would run the tool {tool['name']}" + (f" ({given})" if given else "")]
    if "id" in rehearsal:
        lines.append(f"  id: {rehearsal['id']}")
    if "to" in rehearsal:
        lines.append(f"  to: {rehearsal['to']['role']} ({rehearsal['to']['source']})")
    if tool["name"] in ("ask", "wait-for"):
        lines.append(f"  timeout: {_limit(rehearsal.get('timeout'))}")
    if "source" in rehearsal:
        lines += _source_lines(rehearsal["source"])
    return lines


def _input_text(value: dict[str, Any]) -> str:
    """An input as a person reads it: a typed value as ``value_text`` shows it, and an ask's
    answer type, recommendation and detail by what they are, not as raw JSON."""
    shape = value.get("shape")
    data = value.get("data")
    if isinstance(shape, str) and isinstance(data, dict) and shape.endswith(DECLARATION):
        return str(data["type"])
    if isinstance(shape, str) and isinstance(data, dict) and shape.endswith(RECOMMENDATION):
        return value_text(data["answer"])
    if isinstance(shape, str) and isinstance(data, list) and shape.endswith(DETAIL):
        return f"{len(data)} item" + ("" if len(data) == 1 else "s")
    return value_text(value)


def _limit(limit: dict[str, Any] | None) -> str:
    if limit is None:
        return "none"
    return (
        f"{duration_text(limit['timeout'])} ({limit['timeoutSource']}), "
        f"then {limit['onTimeout']} ({limit['onTimeoutSource']})"
    )


def _source_lines(source: dict[str, Any]) -> list[str]:
    """What a wait-for would ask, and the notice it would carry instead of waiting."""
    if "name" not in source:
        return ["  source: from an earlier step's output, resolved when the step starts"]
    lines = [f"  source: {source['name']}"]
    if "endpoint" in source:
        endpoint = source["endpoint"]
        lines[0] += f" at {endpoint['value']} ({endpoint['source']})"
    if "repository" in source:
        repository = source["repository"]
        origin = "step" if repository["source"] == "step" else "origin remote"
        lines.append(f"  repository: {repository['value']} ({origin})")
    if "credential" in source:
        lines.append(f"  credential: {_credential(source['credential'])}")
    if "notice" in source:
        notice = source["notice"]["notice"]
        lines.append(f"  would {source['notice']['would']}: {notice['code']}: {notice['problem']}")
    return lines


def _credential(credential: dict[str, Any]) -> str:
    """Where the credential would come from, never its value: the variable, or the one that
    names it, whether it's set, and the login a rehearsal doesn't ask."""
    parts = []
    if "env" in credential:
        env = credential["env"]
        name = env.get("value") or f"the variable {env['namedBy']} names"
        state = "set" if credential["set"] else "not set"
        parts.append(f"{name} ({env['source']}, {state})")
    if "login" in credential:
        login = credential["login"]
        parts.append(f"the {login['value']} login ({login['source']}, not asked in a rehearsal)")
    return ", else ".join(parts)
