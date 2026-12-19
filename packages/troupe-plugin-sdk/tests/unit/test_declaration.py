"""A run's declaration, read from run start, and its normalised view (spec: plugin-sdk, "The SDK
reads the declaration from run start" and "Runners plug in their own way of applying the
declaration"; declared-effects design D7)."""

from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Any

import pytest

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import (
    Declaration,
    EffectsTranslation,
    Mode,
    posix_absolute,
)
from troupe_plugin_sdk.effects import Effects
from troupe_plugin_sdk.tools import Tools

RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"


def _start(effects: dict[str, Any]) -> dict[str, Any]:
    return {
        "runId": RUN,
        "direction": "go",
        "workspace": "/w/t",
        "options": {},
        "limits": {"eventMaxBytes": 65536},
        "effects": {"write": [], "delete": [], "move": [], **effects},
        "scratch": "/s/run",
        "onContextFull": "fail",
    }


def test_a_run_start_with_write_declared_allows_writing_only_there() -> None:
    declaration = Declaration.from_run_start(
        p.RunStartParams.from_data(_start({"write": ["out/**"]}))
    )
    assert declaration.effects.allows("write", "out/a.txt")
    assert not declaration.effects.allows("write", "src/a.txt")
    assert not declaration.effects.allows("delete", "out/a.txt")
    assert not declaration.effects.allows("move", "out/a.txt")


def test_a_malformed_pattern_in_run_start_is_a_protocol_error_naming_the_effect() -> None:
    with pytest.raises(p.ProtocolError, match=r"delete: '\.\./x'"):
        p.RunStartParams.from_data(_start({"delete": ["../x"]}))


def test_a_pattern_on_windows_is_rooted_at_the_drive_in_lowercase() -> None:
    declaration = Declaration(
        Effects(write=("out/**",)), PureWindowsPath("C:\\work\\theatre"), PureWindowsPath("D:\\s")
    )
    assert declaration.absolute("write") == ("/c/work/theatre/out/**",)
    assert declaration.scratch_absolute() == "/d/s"


def test_a_pattern_on_posix_is_rooted_at_the_workspace() -> None:
    declaration = Declaration(Effects(delete=("drafts/*",)), PurePosixPath("/w/t"))
    assert declaration.absolute("delete") == ("/w/t/drafts/*",)
    assert declaration.absolute("write") == ()
    assert declaration.scratch_absolute() is None


@pytest.mark.parametrize(
    "path", [PurePosixPath("relative"), PureWindowsPath("\\\\server\\share\\x")]
)
def test_a_path_that_isnt_an_absolute_drive_path_is_refused(path: PurePath) -> None:
    with pytest.raises(ValueError, match=r"absolute|drive"):
        posix_absolute(path)


class _Rules:
    """A translation of the kind a runner plugs in: rules from the normalised view."""

    @property
    def mode(self) -> Mode:
        return "translated"

    def translate(self, declaration: Declaration) -> tuple[str, ...]:
        return tuple(f"allow-write {pattern}" for pattern in declaration.absolute("write"))


def test_two_runners_see_the_same_normalised_declaration(tmp_path: Path) -> None:
    (tmp_path / "w").mkdir()
    (tmp_path / "s").mkdir()
    declaration = Declaration(Effects(write=("out/**",)), tmp_path / "w", tmp_path / "s")
    rules: EffectsTranslation[tuple[str, ...]] = _Rules()
    root = posix_absolute(tmp_path / "w")
    assert rules.translate(declaration) == (f"allow-write {root}/out/**",)
    assert rules.mode == "translated"
    checked: EffectsTranslation[Tools] = Tools.for_declaration(declaration)
    tools = checked.translate(declaration)
    assert checked.mode == "checked"
    assert tools.effects == declaration.effects
    assert tools.workspace.root == (tmp_path / "w").resolve()
    assert tools.scratch == tmp_path / "s"


def _with_outputs(outputs: object, zone: object = "Australia/Sydney") -> p.RunStartParams:
    return p.RunStartParams.from_data({**_start({}), "outputs": outputs, "zone": zone})


def test_run_starts_outputs_and_zone_reach_the_declaration_and_the_tools() -> None:
    params = _with_outputs(
        {"pr": {"type": "number"}, "summary": {"type": "text", "required": False}}
    )
    declaration = Declaration.from_run_start(params)
    assert list(declaration.outputs) == ["pr", "summary"]
    assert declaration.outputs["pr"].required
    assert not declaration.outputs["summary"].required
    assert declaration.zone == "Australia/Sydney"
    assert "Output" in [
        d.name for d in Tools.definitions(outputs=declaration.outputs, step_tools=True)
    ]


def test_a_run_start_without_outputs_declares_none_and_offers_no_output() -> None:
    declaration = Declaration.from_run_start(p.RunStartParams.from_data(_start({})))
    assert declaration.outputs == {}
    assert declaration.zone is None
    assert "Output" not in [
        d.name for d in Tools.definitions(outputs=declaration.outputs, step_tools=True)
    ]


def test_a_malformed_output_in_run_start_is_a_protocol_error_naming_it() -> None:
    with pytest.raises(p.ProtocolError, match=r"outputs\.pr"):
        Declaration.from_run_start(_with_outputs({"pr": {"type": "integer"}}))


def test_a_zone_this_machine_cant_load_is_a_protocol_error() -> None:
    with pytest.raises(p.ProtocolError, match=r"zone"):
        Declaration.from_run_start(_with_outputs({"pr": {"type": "number"}}, "Mars/Olympus"))


@pytest.mark.parametrize("missing", ["outputs", "zone"])
def test_outputs_and_zone_come_together(missing: str) -> None:
    data = {**_start({}), "outputs": {"pr": {"type": "number"}}, "zone": "UTC"}
    del data[missing]
    with pytest.raises(p.ProtocolError):
        p.RunStartParams.from_data(data)


_ASK: dict[str, Any] = {
    "name": "ask",
    "description": "Ask a role a question.",
    "inputs": {
        "headline": {
            "description": "The question.",
            "required": True,
            "shape": "https://troupe.run/protocol/question.schema.json#/$defs/headline",
            "schema": {"type": "string"},
        },
        "to": {
            "description": "The role.",
            "required": False,
            "shape": "https://troupe.run/protocol/question.schema.json#/$defs/role",
            "schema": {"enum": ["director"]},
        },
    },
}
_WAIT: dict[str, Any] = {
    "name": "wait",
    "description": "Wait.",
    "inputs": {
        "for": {"description": "How long.", "required": True, "value": {"type": "duration"}}
    },
}


def _pausing(*tools: dict[str, Any]) -> dict[str, Any]:
    return {"tools": list(tools), "conversation": "/state/c.json"}


def test_a_run_offered_ask_has_a_zone_without_outputs() -> None:
    """mid-step-ask design D4: a recommendation is read in run start's zone."""
    data = {**_start({}), "pausing": _pausing(_ASK), "zone": "Australia/Sydney"}
    assert Declaration.from_run_start(p.RunStartParams.from_data(data)).zone == "Australia/Sydney"


def test_a_run_offered_ask_without_a_zone_is_a_protocol_error() -> None:
    with pytest.raises(p.ProtocolError, match=r"ask is offered with zone"):
        p.RunStartParams.from_data({**_start({}), "pausing": _pausing(_ASK)})


def test_a_zone_with_neither_outputs_nor_ask_is_a_protocol_error() -> None:
    data = {**_start({}), "pausing": _pausing(_WAIT), "zone": "UTC"}
    with pytest.raises(p.ProtocolError, match=r"zone without either"):
        p.RunStartParams.from_data(data)
