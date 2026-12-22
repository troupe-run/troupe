"""troupe init on the command line (spec: init; init-and-audition design D1, D4, D8, D9).

It builds the request as data and calls the core's ``init`` through the dispatcher, in a session
whose theatre is the working directory: there's no theatre to find yet, and the core checks for
one here or above. It then phrases the result's steps as commands to copy, for this platform.
"""

import argparse
import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from troupe.cli.commands import _call, _ignore_cancel, _notices
from troupe.cli.render import render_notice
from troupe.core.client.session import CancelSignal, Session
from troupe.core.defaults import RUNTIMES
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode
from troupe.core.gates import DIRECTOR, TROUPE
from troupe.core.runtimes import VARIABLE_PATTERN, env_name
from troupe.core.schemas import INSTALL_PAGE
from troupe.core.theatre import THEATRE_DIR

COMMAND = "troupe init"
COMMIT_MESSAGE = "Add a troupe theatre"
"""The message the printed commit step suggests."""


def _missing_audition() -> TroupeError:
    """--runner without --audition: the parser has no "requires" shape (design D4)."""
    return TroupeError(
        "usage.missing-argument",
        problem=f"{COMMAND}: --runner names the example actors' runner, so it needs --audition.",
        fix=f"Add --audition, or leave out --runner. Run `{COMMAND} --help` to see the options.",
        details={"command": COMMAND, "argument": "--audition"},
    )


def _show_notice(update: dict[str, Any], stderr: TextIO) -> None:
    if update.get("kind") == "notice":
        print(render_notice(update["notice"]), file=stderr, flush=True)


@dataclass(frozen=True)
class Shell:
    """How the allow step is phrased for one family of shells: the line that sets a variable, and
    where to keep it so every new shell has it (#235: once, in the shell profile)."""

    line: str
    """The line, with ``{variable}`` and ``{value}`` to fill in."""
    profile: str
    """The profile the note names."""

    def allow_line(self, variable: str, value: str) -> str:
        return self.line.format(variable=variable, value=value)


POSIX = Shell("export {variable}={value}", "~/.zshrc or ~/.bashrc")
POWERSHELL = Shell('$env:{variable} = "{value}"', "your PowerShell profile ($PROFILE)")
SHELL = POWERSHELL if sys.platform == "win32" else POSIX
"""The shell the printed steps are phrased for: one choice, so the line and its note agree."""


def _step_lines(step: dict[str, Any]) -> list[str]:
    """The commands one step asks for, ready to copy."""
    kind = step["kind"]
    if kind == "commit":
        return [
            shlex.join(["git", "add", *step["paths"]]),
            shlex.join(["git", "commit", "-m", COMMIT_MESSAGE]),
        ]
    if kind == "allow-local-stage":
        return [SHELL.allow_line(step["variable"], step["value"])]
    return [shlex.join(["troupe", "perform", step["name"], "--direction", step["direction"]])]


def _option(entries: list[dict[str, Any]], actor: str, name: str) -> object:
    """The value the audition's change set for ``actors.<actor>.options.<name>``, or None."""
    for entry in entries:
        if entry.get("path") == ["actors", actor, "options", name]:
            return entry.get("after")
    return None


def _value(entries: list[dict[str, Any]], actor: str, name: str) -> object:
    """The value the audition's change set for ``actors.<actor>.<name>``, or None."""
    for entry in entries:
        if entry.get("path") == ["actors", actor, name]:
            return entry.get("after")
    return None


def _key_note(runtime: object) -> str:
    """What to set for a built-in runtime's key: the variable it's read from, the person's
    ``TROUPE_RUNTIME_<NAME>_CREDENTIAL_ENV`` when it's set, else the built-in's; empty when it has
    none. An override that isn't a variable's name is named but never shown, since it may hold the
    key itself. A fresh theatre's config names none of its own."""
    if isinstance(runtime, str):
        override = env_name(runtime, "credential_env")
        chosen = os.environ.get(override)
        if chosen and not VARIABLE_PATTERN.match(chosen):
            return (
                f"{override} isn't the name of a variable, so a run will be refused: set it to the "
                "name of the variable that holds your key, not the key, or unset it. "
            )
        if chosen:
            return f"Set {chosen} to your API key for the {runtime} runtime. "
    variable = _key_variable(runtime)
    return f"Set {variable} to your API key for the {runtime} runtime. " if variable else ""


def _key_variable(runtime: object) -> str | None:
    """The variable a built-in runtime's key is read from, or None when it has none."""
    built_in = RUNTIMES.get(runtime) if isinstance(runtime, str) else None
    credential = None if built_in is None else built_in.get("credential")
    env = credential.get("env") if isinstance(credential, dict) else None
    return env if isinstance(env, str) else None


def _step_notes(
    step: dict[str, Any], entries: list[dict[str, Any]], result: dict[str, Any]
) -> list[str]:
    """What a person should know about one step, after its commands. ``entries`` are the audition's
    config changes, which say what its actors run with: they share one runner's values, so the
    first actor's are read (audition-flow design D5)."""
    kind = step["kind"]
    if kind == "commit":
        return ["A run works from your latest commit, so commit the theatre first."]
    if kind == "allow-local-stage":
        return [
            "troupe runs an actor on your machine only when policy allows it. Run this line now, "
            f"and add it once to {SHELL.profile}: it then applies to every theatre you run."
        ]
    actors = [actor["name"] for actor in result.get("actors") or []]
    actor = actors[0] if actors else step["name"]
    notes = []
    if step["runner"] == "claude-code":
        notes.append("Claude Code must be installed and logged in.")
    if step["runner"] == "ollama":
        model = _value(entries, actor, "model")
        notes.append(
            f"Ollama must be running, with its model pulled: ollama pull {model}"
            if isinstance(model, str)
            else "Ollama must be running, with the actor's model pulled."
        )
    if step["runner"] == "mistralrs":
        notes.append(
            "Set TROUPE_RUNTIME_MISTRALRS_MODEL to the absolute path of a GGUF model file that "
            "can call tools, such as Qwen3-0.6B's. The model runs inside the runner, on this "
            "machine. On macOS, install troupe on a uv-managed Python (uv tool install "
            "--managed-python ...)."
        )
    if step["runner"] in ("anthropic", "openai"):
        runtime = _value(entries, actor, "runtime")
        tokens = _option(entries, actor, "maxTotalTokens")
        notes.append(
            _key_note(runtime)
            + "A run costs money"
            + (
                f", and each run stops once it has used its actor's budget of {tokens:,} tokens."
                if isinstance(tokens, int)
                else "."
            )
        )
    if step.get("extra"):
        notes.append(
            f"The {step['runner']} runner comes with troupe-run[{step['extra']}]: whoever runs "
            f"this theatre elsewhere installs it with the command at {INSTALL_PAGE}."
        )
    notes.extend(_flow_notes(result.get("flow"), step["name"]))
    return notes


def _flow_notes(flow: dict[str, Any] | None, name: str) -> list[str]:
    """What performing the flow does, step by step, and how to perform its first actor alone."""
    if flow is None or flow["name"] != name:
        return [
            "The run works in its own worktree, and waits at its gate for you: see what it did "
            "with troupe diff, then keep it with troupe approve, or throw it away with troupe "
            "reject."
        ]
    steps = flow["steps"]
    actors = [step["performer"] for step in steps]
    runs = (
        f"The flow {name} runs {', then '.join(actors)}, each in its own worktree on the work "
        "before it."
        if len(actors) > 1
        else f"The flow {name} runs {actors[0]}, in its own worktree."
    )
    # Each gate as the result's approvers say: troupe first lets clean work through; a person's
    # role first waits for them (spec: gates). Nothing is assumed about a step the result doesn't
    # describe.
    passed = [step["performer"] for step in steps if step["approvers"][0] == TROUPE]
    waiting = [step for step in steps if step["approvers"][0] != TROUPE]
    gates = []
    if passed:
        gates.append(f"troupe passes {' and '.join(passed)}'s work on when it applies cleanly")
    gates.extend(
        f"{step['performer']}'s work waits for {_role(step['approvers'][0])}" for step in waiting
    )
    if waiting and waiting[0] is not steps[-1]:
        # A gate before the last: approving it lets the flow go on (flow-steps-map design D7).
        answer = (
            ": troupe approve lets the flow go on from a step's gate, and at the last keeps the "
            "flow's work. See it with troupe diff, or throw it away with troupe reject."
        )
    elif waiting:
        answer = (
            ": see the flow's work with troupe diff, then keep it with troupe approve, or throw it "
            "away with troupe reject."
        )
    else:
        answer = ". troupe diff shows the flow's work."
    return [
        f"{runs} At its gates, {', and '.join(gates)}{answer}",
        f"troupe perform {actors[0]} runs {actors[0]} alone.",
    ]


def _role(role: str) -> str:
    """Who a gate waits for: you, since with no people configured whoever runs troupe holds
    director (spec: people, "An identity holds a role when it maps to a person who lists the
    role")."""
    return "you" if role == DIRECTOR else role


def render_init(result: dict[str, Any], directory: Path, stdout: TextIO) -> None:
    rehearsed = result["rehearsed"]
    would = "Would make" if rehearsed else "Made"
    print(f"{would} a theatre in {directory}: {THEATRE_DIR}/", file=stdout)
    for file in result["files"]:
        print(f"  {'would write' if rehearsed else 'wrote'} {file['path']}", file=stdout)
    actors = result.get("actors")
    if not actors:
        if not rehearsed:
            print(
                f"Next: commit {THEATRE_DIR}/, and define an actor with troupe config set, or run "
                f"{COMMAND} --audition in a new repository for a working example.",
                file=stdout,
            )
        return
    names = " and ".join(actor["name"] for actor in actors)
    defined = f"{'Would define' if rehearsed else 'Defined'} the actors {names}, with the "
    defined += f"{actors[0]['runner']} runner"
    flow = result.get("flow")
    if flow is not None:
        steps = ", then ".join(step["performer"] for step in flow["steps"])
        defined += f", and the flow {flow['name']}: {steps}"
    print(f"{defined}.", file=stdout)
    characters = [f"{THEATRE_DIR}/actors/{actor['name']}.md" for actor in actors]
    written = [path for path in characters if any(f["path"] == path for f in result["files"])]
    if written:
        # Hand edits are read back (hand-edit-sweep, #119): the next command records the edit.
        print(
            f"Their characters, the prompts they run with, are {' and '.join(written)}. To "
            "change one, edit its file: troupe records your edit with the next command.",
            file=stdout,
        )
    if rehearsed:
        print("Rehearsal: nothing was made, written or recorded.", file=stdout)
        return
    print("\nNext:", file=stdout)
    for number, step in enumerate(result["steps"], start=1):
        lines = _step_lines(step)
        print(f"{number}. {lines[0]}", file=stdout)
        for line in lines[1:]:
            print(f"   {line}", file=stdout)
        for note in _step_notes(step, result["entries"], result):
            # A comment in sh and PowerShell alike, so the whole block can be copied as it is.
            print(f"   # {note}", file=stdout)


def run(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    if arguments.runner is not None and not arguments.audition:
        raise _missing_audition()
    params: dict[str, Any] = {}
    if arguments.audition:
        params["audition"] = {} if arguments.runner is None else {"runner": arguments.runner}
    if arguments.rehearse:
        params["rehearse"] = True
    directory = Path.cwd()
    session = Session(theatre=directory, env=dict(os.environ), cancel=CancelSignal())
    result = _call("init", params, session, lambda u: _show_notice(u, stderr), _ignore_cancel)
    _notices(result, stderr)
    render_init(result, directory, stdout)
    return ExitCode.WOULD_CHANGE if arguments.rehearse else ExitCode.OK
