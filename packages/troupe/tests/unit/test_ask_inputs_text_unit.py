"""An ask's shaped inputs read by the shapes ask.json declares for them: if a shape were renamed,
``value_text`` would no longer know it and these would read as JSON (ask-inputs-text design D1,
"Risks"; #767)."""

import json
from pathlib import Path
from typing import Any

import pytest

import troupe.core.tools
from troupe.core.value_text import value_text

ASK: dict[str, Any] = json.loads(
    (Path(troupe.core.tools.__file__).parent / "ask.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    ("name", "data", "shown"),
    [
        ("answer", {"type": "choice", "options": [{"label": "a"}, {"label": "b"}]}, "choice: a, b"),
        ("recommendation", {"answer": "a", "rationale": "it's green"}, "a (it's green)"),
        ("detail", ["one", {"url": "https://x.test"}], "2 items"),
    ],
)
def test_each_shaped_input_ask_declares_reads_by_its_shape(
    name: str, data: object, shown: str
) -> None:
    for declared in (ASK["inputs"], ASK["midStep"]["inputs"]):
        assert value_text({"shape": declared[name]["shape"], "data": data}) == shown
