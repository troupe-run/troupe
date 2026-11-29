"""Helpers that the config commands' unit tests share: a theatre with the files version control,
opened by name as troupe opens git, and each command called as the client protocol calls it."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from storetesting import ADA, files_service
from troupe.core import defaults
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.errors import TroupeError
from troupe_plugin_sdk.messages import Message

TESTER_PATH = ["actors", "tester"]
YAML = "actors/tester.yaml"
MD = "actors/tester.md"


class Theatre:
    """A theatre whose store troupe opens by name, and the updates each command sent."""

    def __init__(self, path: Path) -> None:
        self.path = path
        (path / ".troupe").mkdir(parents=True)
        self.sent: list[Message] = []
        self.env = dict(ADA)

    def call(self, command: Callable[..., Any], request: Message) -> Any:  # noqa: ANN401
        session = Session(theatre=self.path, env=self.env)
        return asyncio.run(command(request, session, self.sent.append))

    def refused(self, command: Callable[..., Any], request: Message) -> TroupeError:
        with pytest.raises(TroupeError) as caught:
            self.call(command, request)
        return caught.value

    def file(self, path: str = YAML) -> Path:
        return self.path / ".troupe" / path

    def replace(self, old: str, new: str, path: str = YAML) -> None:
        text = self.file(path).read_text("utf-8")
        assert old in text
        self.file(path).write_text(text.replace(old, new), encoding="utf-8")

    def events(self) -> list[Any]:
        return files_service(self.path).history(aggregate.STREAM)

    def changes(self) -> list[str]:
        return [str((e.lineage or {})["change"]) for e in self.events()]

    def segments(self) -> list[str]:
        events = self.path / ".troupe" / "events"
        return sorted(p.relative_to(self.path).as_posix() for p in events.glob("*.jsonl"))

    def notices(self) -> list[str]:
        return [u.notice.code for u in self.sent if isinstance(u, m.NoticeUpdate)]


def files_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """The files version control by name, where troupe names git (unit-tests design D1)."""
    monkeypatch.setattr(defaults, "VCS", "files")


def operation(path: list[str], value: object) -> m.ConfigOperation:
    return m.ConfigOperation(path=path, value=value)


def set_tester(reason: str | None = "the tester") -> m.ConfigSetRequest:
    return m.ConfigSetRequest(operations=[operation(TESTER_PATH, TESTER)], reason=reason)
