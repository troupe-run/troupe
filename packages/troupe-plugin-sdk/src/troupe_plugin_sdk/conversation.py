"""A runner's conversation, written when its run pauses and read back when troupe carries the run on
(spec: plugin-sdk, "The SDK writes and reads a runner's conversation file"; runner-resume design
D5, D6).

The file is JSON: ``{"runner": <name>, "format": 1, "data": <the runner's own>}``. troupe stores
it unread and hands it back, so only the runner that wrote it reads ``data``. The envelope lets a
runner refuse a file it didn't write, or one in a format it no longer reads, rather than misread
it::

    conversation.write(params.pausing.conversation, "ollama", {"messages": ...})
    # on resume:
    data = conversation.read(params.resume.conversation, "ollama")

``write`` leaves the whole file or none: it writes a temporary file beside the target, then
replaces it.
"""

import json
import os
import tempfile
from pathlib import Path

from troupe_plugin_sdk.messages import ProtocolError
from troupe_plugin_sdk.runner import loads_strict

FORMAT = 1
"""The envelope's format version. A file of another version is refused."""

_FIX = (
    "Discard the performance (troupe discard <performance>): this conversation can't be carried "
    "on by this runner."
)


class ConversationError(ValueError):
    """A conversation file that can't be read back: missing, not JSON, not an envelope, another
    runner's, or another format's. ``problem`` names what was found; a runner answers ``run/start``
    with it, as ``runner.invalid-params``."""

    def __init__(self, problem: str, fix: str = _FIX) -> None:
        super().__init__(problem)
        self.problem = problem
        self.fix = fix


def write(path: Path | str, runner: str, data: object) -> None:
    """Write ``data`` as ``runner``'s conversation to ``path``, whole or not at all. ``data`` is any
    JSON value; a value JSON can't hold (NaN, a set) is a ``ValueError`` or ``TypeError``, and
    nothing is written."""
    target = Path(path)
    text = json.dumps(
        {"runner": runner, "format": FORMAT, "data": data},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".troupe-conversation-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def read(path: Path | str, runner: str) -> object:
    """The data ``runner`` wrote to ``path``, or a ``ConversationError`` naming what's there
    instead."""
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as error:
        raise ConversationError(
            f"The conversation {target} can't be read: {error.strerror or error}."
        ) from error
    try:
        envelope = loads_strict(raw)
    except ProtocolError as error:
        raise ConversationError(f"The conversation {target} isn't JSON: {error}.") from error
    if not isinstance(envelope, dict) or set(envelope) != {"runner", "format", "data"}:
        raise ConversationError(
            f"The conversation {target} isn't a runner's conversation file: it needs exactly "
            "runner, format and data."
        )
    written_by = envelope["runner"]
    if written_by != runner:
        raise ConversationError(
            f"The conversation {target} was written by the {written_by!r} runner, not "
            f"{runner!r}: a run is carried on by the runner it paused on."
        )
    version = envelope["format"]
    if version != FORMAT or isinstance(version, bool):
        raise ConversationError(
            f"The conversation {target} is in format {version!r}, and this {runner} runner reads "
            f"format {FORMAT}."
        )
    return envelope["data"]
