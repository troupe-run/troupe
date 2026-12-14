"""Claude Code's session, kept in troupe's conversation file at a pause and restored on resume
(spec: claude-code-pausing, "The session is kept only in troupe's store" and "A resumed run carries
Claude Code's session on"; claude-code-resume design D5).

The conversation's ``data`` is the session file's lines, as text, byte for byte (never parsed and
rewritten), with what the runner needs to carry the run on::

    {"sessionId": ..., "claudeCodeVersion": ..., "costUsd": ..., "pause": {...}, "session": [...]}

A first part's session is in the person's Claude Code config directory while it runs, and is
removed from there once the part ends, whether it paused or not. A resumed part's session is in the
runner's private directory, which is removed with it.
"""

import os
import shutil
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from troupe_plugin_sdk import conversation
from troupe_plugin_sdk.conversation import ConversationError
from troupe_runner_claude_code import NAME

_KEYS = {"sessionId", "claudeCodeVersion", "costUsd", "pause", "session"}


@dataclass(frozen=True)
class Carried:
    """What a paused part keeps, to carry the run on."""

    session_id: str
    claude_code_version: str | None
    """The Claude Code that wrote the session, as its init said: None when it said none."""
    cost_usd: float
    """Claude Code's total cost at the pause, every part so far included (design D7)."""
    pause: Mapping[str, object]
    """The paused call: ``callId``, ``tool`` (troupe's name) and ``input`` as written."""
    session: list[str]
    """The session file's lines, each without its line ending."""

    def to_data(self) -> dict[str, object]:
        return {
            "sessionId": self.session_id,
            "claudeCodeVersion": self.claude_code_version,
            "costUsd": self.cost_usd,
            "pause": dict(self.pause),
            "session": list(self.session),
        }

    @property
    def paused_input(self) -> Mapping[str, object]:
        given = self.pause["input"]
        return given if isinstance(given, dict) else {}


def write_carried(path: Path | str, carried: Carried) -> None:
    """Write ``carried`` as the runner's conversation, whole or not at all."""
    conversation.write(path, NAME, carried.to_data())


def read_carried(path: Path | str) -> Carried:
    """The conversation a paused part wrote, or a ``ConversationError`` saying what's wrong: another
    runner's, another format's, or one whose data isn't this runner's shape."""
    data = conversation.read(path, NAME)

    def bad(problem: str) -> ConversationError:
        return ConversationError(f"The conversation {path} {problem}.")

    if not isinstance(data, dict) or set(data) != _KEYS:
        raise bad(f"doesn't hold a Claude Code session: its data needs exactly {sorted(_KEYS)}")
    session_id, version = data["sessionId"], data["claudeCodeVersion"]
    cost, pause, lines = data["costUsd"], data["pause"], data["session"]
    if not isinstance(session_id, str) or not _is_uuid(session_id):
        raise bad("has a sessionId that isn't a UUID")
    if version is not None and not isinstance(version, str):
        raise bad("has a claudeCodeVersion that isn't text")
    if isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0:
        raise bad("has a costUsd that isn't a number of dollars")
    if (
        not isinstance(pause, dict)
        or set(pause) != {"callId", "tool", "input"}
        or not isinstance(pause["callId"], str)
        or not isinstance(pause["tool"], str)
        or not isinstance(pause["input"], dict)
    ):
        raise bad("has a pause that isn't a call's callId, tool and input")
    if not isinstance(lines, list) or not lines or not all(isinstance(x, str) for x in lines):
        raise bad("has no session lines")
    return Carried(session_id, version, float(cost), pause, lines)


def _is_uuid(text: str) -> bool:
    try:
        return str(uuid.UUID(text)) == text
    except ValueError:
        return False


def session_lines(path: Path) -> list[str]:
    """The lines of the session file at ``path``, as text, each without its line ending."""
    text = path.read_bytes().decode("utf-8")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def restore(directory: Path, carried: Carried) -> Path:
    """Write the carried session to ``directory/<session id>.jsonl``, which a resumed part's
    ``--resume`` names, and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{carried.session_id}.jsonl"
    path.write_bytes("".join(f"{line}\n" for line in carried.session).encode("utf-8"))
    return path


def config_directory(env: Mapping[str, str]) -> Path:
    """Claude Code's config directory: ``CLAUDE_CONFIG_DIR``, or ``~/.claude``."""
    configured = env.get("CLAUDE_CONFIG_DIR")
    return Path(configured) if configured else Path.home() / ".claude"


def remove_session(env: Mapping[str, str], session_id: str) -> list[Path]:
    """Remove the session ``session_id`` from Claude Code's config directory: its file in any
    project directory, and a directory of the same name beside it if Claude Code made one. The
    session id is a UUID the runner chose for this run, so nothing else has that name. Returns
    what was removed."""
    projects = config_directory(env) / "projects"
    removed: list[Path] = []
    if not _is_uuid(session_id):
        return removed
    try:
        found = list(projects.glob(f"*/{session_id}.jsonl")) + list(
            projects.glob(f"*/{session_id}")
        )
    except OSError:
        return removed
    for path in found:
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                os.unlink(path)
        except OSError:
            continue
        removed.append(path)
    return removed


__all__ = [
    "Carried",
    "ConversationError",
    "config_directory",
    "read_carried",
    "remove_session",
    "restore",
    "session_lines",
    "write_carried",
]
