"""Claude Code's command line, standard input and private files for one run (design D3, D4).

The command line holds only fixed flags, numbers, the checked model and the paths of the runner's
own private files. The direction goes on standard input; the character and the tool rules go in
files. So nothing from troupe or config is parsed by a shell on any platform (an npm ``claude.cmd``
runs through ``cmd.exe``), shows in a process listing, or meets Windows' command-line limit.
"""

import json
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from troupe_plugin_sdk import runner as p
from troupe_runner_claude_code.defaults import DEFAULT_MAX_BUDGET_USD
from troupe_runner_claude_code.options import MCP_SERVER, Options
from troupe_runner_claude_code.pause_hook import PREFIX, PauseConfig, write_config
from troupe_runner_claude_code.permissions import Rules

ENGINE_ENVIRONMENT = {
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
"""Set for every run, so a run neither updates Claude Code nor sends its telemetry. Neither touches
the login."""

PRIVATE_PREFIX = "troupe-claude-code-"
COMPACTION_OFF = "DISABLE_AUTO_COMPACT"
"""Claude Code's variable that turns automatic compaction off, overriding the settings file."""


@dataclass(frozen=True)
class Launch:
    """Everything needed to start Claude Code for one run."""

    argv: list[str]
    stdin: bytes
    env: dict[str, str]
    overridden: tuple[str, ...] = ()
    """Variables of the runner's environment that the run's own onContextFull overrode, so Claude
    Code doesn't get them: the runner says so in a warning (compaction-opt-in D8, D9)."""


@dataclass(frozen=True)
class Pausable:
    """A part of a run that can pause: run/start carried ``pausing`` (claude-code-resume D1, D5).

    The first part starts a session with ``session_id``; a resumed part carries on the session
    whose lines the runner wrote to ``resumed``, and the hook lets ``resumed_call_id`` run."""

    pausing: p.Pausing
    session_id: str
    python: str
    """The interpreter that runs the hook: the runner's own, as for its MCP server."""
    resumed: Path | None = None
    resumed_call_id: str | None = None


HOOK_CONFIG = "pause.json"
"""The hook's config, in the private directory: the hook's one argument."""

PAUSE_FILE = "paused.json"
"""Where the hook records the call it deferred, in the private directory."""


def pause_matcher(pausing: p.Pausing) -> str:
    """The PreToolUse matcher for exactly the offered pausing tools. A tool's name matches the
    SDK's ``NAME_PATTERN`` (lower-case letters, digits and ``-``), none of them special in a
    regular expression outside a character class, so none needs escaping."""
    names = [tool.name for tool in pausing.tools]
    for name in names:
        if not p.NAME_PATTERN.match(name):  # run/start's parsing refused it already
            raise ValueError(f"a pausing tool's name {name!r} doesn't match {p.NAME_PATTERN}")
    return f"^{PREFIX}({'|'.join(names)})$"


class PrivateDirectoryError(Exception):
    """The private directory couldn't be made outside the workspace."""

    def __init__(self, where: str, problem: str) -> None:
        super().__init__(problem)
        self.where = where
        self.problem = problem


def make_private_directory(workspace: Path) -> Path:
    """A new directory for the run's private files, readable only by this user on POSIX, and
    never inside the workspace, where the effect check and the run's diff would see it."""
    try:
        private = Path(tempfile.mkdtemp(prefix=PRIVATE_PREFIX))
    except OSError as error:
        raise PrivateDirectoryError(
            tempfile.gettempdir(), f"The runner couldn't make its private directory: {error}"
        ) from error
    if private.resolve().is_relative_to(workspace.resolve()):
        private.rmdir()
        raise PrivateDirectoryError(
            str(private),
            "The temporary directory is inside the workspace, so the run's private files would "
            "be part of its work.",
        )
    return private


_VERSION = re.compile(r"\A(\d+)\.(\d+)\.(\d+)(?: \(Claude Code\))?\Z")


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    """The version ``claude --version`` printed, as ``(major, minor, patch)``, or None when it
    isn't ``<major>.<minor>.<patch>``, optionally followed by `` (Claude Code)`` (D8)."""
    found = _VERSION.match(text or "")
    if found is None:
        return None
    return int(found[1]), int(found[2]), int(found[3])


def budget_text(value: float) -> str:
    """``value`` as Claude Code reads it: the shortest text that round-trips, without ``.0``."""
    text = repr(float(value))
    return text.removesuffix(".0")


def build(
    claude: Path,
    options: Options,
    direction: str,
    character: str | None,
    private: Path,
    env: Mapping[str, str],
    rules: Rules,
    mcp_server: Sequence[str] | None = None,
    *,
    compact: bool = False,
    pausable: Pausable | None = None,
) -> Launch:
    """The launch for one run, writing its private files into ``private``: the rules translated
    from the actor's effects, and, when ``rules`` offers troupe's tools, the MCP config that
    starts ``mcp_server`` (its command line) for them. ``compact`` is run/start's onContextFull
    being compact: Claude Code may then compact its conversation.

    Without ``pausable`` no session is kept (claude-code-resume S1). With it, the part keeps its
    session and the runner's pause hook defers a pausing call (D1, D5)."""
    if pausable is None:
        session = ["--no-session-persistence"]
    elif pausable.resumed is None:
        session = ["--session-id", pausable.session_id]
    else:
        session = ["--resume", str(pausable.resumed)]
    argv = [
        str(claude),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        *session,
        "--setting-sources",
        ",".join(options.setting_sources),
        "--strict-mcp-config",
        "--max-budget-usd",
        budget_text(
            options.max_budget_usd if options.max_budget_usd is not None else DEFAULT_MAX_BUDGET_USD
        ),
    ]
    if options.model is not None:
        argv += ["--model", options.model]
    argv += ["--permission-mode", rules.mode]
    for directory in rules.add_dirs:
        argv += ["--add-dir", directory]
    if character is not None:
        path = private / "character.md"
        path.write_bytes(character.encode("utf-8"))
        argv += ["--append-system-prompt-file", str(path)]
    allow = list(rules.allow)
    if pausable is not None:
        # A call the hook doesn't defer (the resumed one, a malformed one) runs without a prompt,
        # as Delete's does (D1).
        allow += [f"{PREFIX}{tool.name}" for tool in pausable.pausing.tools]
    settings: dict[str, object] = {
        "permissions": {"allow": allow, "deny": list(rules.deny)},
        # A sandbox turned on by a loaded setting source must not allow shell commands by itself.
        "sandbox": {"autoAllowBashIfSandboxed": False},
        # Compaction loses content (Decision #279, point 3): unless the run says compact, a run
        # whose context fills ends with an error instead. A setting, not DISABLE_AUTO_COMPACT,
        # which a loaded setting source's env can replace; --settings ranks above every source the
        # actor can load (compaction-off design D1; compaction-opt-in D8).
        "autoCompactEnabled": compact,
    }
    if pausable is not None:
        hook_config = private / HOOK_CONFIG
        write_config(
            hook_config,
            PauseConfig(pausable.pausing, private / PAUSE_FILE, pausable.resumed_call_id),
        )
        # In exec form, so no shell parses it on any platform; --settings ranks above every source
        # the actor can load, so a loaded setting can't turn hooks off (D1).
        hook = {
            "type": "command",
            "command": pausable.python,
            "args": ["-m", "troupe_runner_claude_code.pause_hook", str(hook_config)],
        }
        settings["hooks"] = {
            "PreToolUse": [{"matcher": pause_matcher(pausable.pausing), "hooks": [hook]}]
        }
        settings["disableAllHooks"] = False
    path = private / "settings.json"
    path.write_bytes(json.dumps(settings, ensure_ascii=False).encode())
    argv += ["--settings", str(path)]
    if mcp_server is not None and (rules.mcp_tools or pausable is not None):
        command, *args = mcp_server
        config = {"mcpServers": {MCP_SERVER: {"type": "stdio", "command": command, "args": args}}}
        mcp = private / "mcp.json"
        mcp.write_bytes(json.dumps(config, ensure_ascii=False).encode())
        argv += ["--mcp-config", str(mcp)]
    launched = {**env, **rules.env, **ENGINE_ENVIRONMENT}
    overridden: tuple[str, ...] = ()
    if compact and COMPACTION_OFF in launched:
        # The run's own value beats the environment (compaction-opt-in D9): the person's
        # variable would turn compaction off despite the actor's choice, and silently.
        del launched[COMPACTION_OFF]
        overridden = (COMPACTION_OFF,)
    # A resumed part's direction is already in its session: Claude Code carries on from the
    # deferred call with nothing on standard input (D5).
    stdin = b"" if pausable is not None and pausable.resumed is not None else direction.encode()
    return Launch(argv=argv, stdin=stdin, env=launched, overridden=overridden)


__all__ = [
    "COMPACTION_OFF",
    "ENGINE_ENVIRONMENT",
    "HOOK_CONFIG",
    "PAUSE_FILE",
    "Launch",
    "Pausable",
    "PrivateDirectoryError",
    "budget_text",
    "build",
    "make_private_directory",
    "parse_version",
    "pause_matcher",
]
