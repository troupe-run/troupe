"""Tool declarations as a later or earlier troupe might have them, for the rules that hold for a
tool named but not yet built, or built but not callable mid-step. Every tool troupe names is
available and callable mid-step once wait-for is (wait-for design, task 3.1), so these refusals
are kept, and tested, against declarations read from a folder of the test's own."""

import json
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from troupe.core import tools


def _clear() -> None:
    tools.declaration.cache_clear()
    tools.pausing_tool.cache_clear()


@contextmanager
def declared(
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    without: tuple[str, ...] = (),
    not_mid_step: tuple[str, ...] = (),
) -> Iterator[None]:
    """troupe's declarations, copied to ``folder``, with the tools ``without`` left out (named
    but not built) and ``not_mid_step`` without their ``midStep``; read from there inside."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in tools._HERE.glob("*.json"):
        if path.stem in without:
            continue
        if path.stem in not_mid_step:
            data = json.loads(path.read_text(encoding="utf-8"))
            del data["midStep"]
            (folder / path.name).write_text(json.dumps(data), encoding="utf-8")
        else:
            shutil.copy(path, folder / path.name)
    _clear()
    with monkeypatch.context() as patch:
        patch.setattr(tools, "_HERE", folder)
        try:
            yield
        finally:
            _clear()
