"""A rehearsed tool step as the CLI shows it: its tool and inputs, each read by ``value_text`` as
every surface reads it, then what its start would resolve, one line each (spec: tools, "Rehearsing
a flow shows its tool steps"; rehearse-every-cue design D6; ask-inputs-text design D7). Split from
commands, which shows the rest of a rehearsal."""

from typing import Any

from troupe.core.value_text import duration_text, value_text


def tool_lines(rehearsal: dict[str, Any]) -> list[str]:
    """The tool step's first line, its tool and inputs, and a line for each thing its start would
    resolve: an earlier step's output is resolved only then (step-references design D7)."""
    tool = rehearsal["tool"]
    shown = {key: value_text(value) for key, value in tool["inputs"].items()}
    for key, ref in (rehearsal.get("references") or {}).items():
        shown[key] = f"from step {ref['step']}'s {ref['output']}"
    given = ", ".join(f"{key} {shown[key]}" for key in sorted(shown))
    lines = [f"would run the tool {tool['name']}" + (f" ({given})" if given else "")]
    if "id" in rehearsal:
        lines.append(f"  id: {rehearsal['id']}")
    if "to" in rehearsal:
        lines.append(f"  to: {rehearsal['to']['role']} ({rehearsal['to']['source']})")
    if tool["name"] in ("ask", "wait-for"):
        lines.append(f"  timeout: {limit_text(rehearsal.get('timeout'))}")
    if "source" in rehearsal:
        lines += _source_lines(rehearsal["source"])
    return lines


def limit_text(limit: dict[str, Any] | None) -> str:
    if limit is None:
        return "none"
    # A tool step's deadline takes its timeout exit, which its exits show (step-exits D9).
    return f"{duration_text(limit['timeout'])} ({limit['timeoutSource']}), then exits timeout"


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
