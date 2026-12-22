"""A flow's config file end to end through the client protocol: written, swept after a hand edit,
removed, and moved or rewritten by renames (spec: config-files, "Each flow is projected to its own
file"; config-renames, "An actor's rename carries the flows that name it"; flows, "A flow is a
config kind of its own")."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from flowmaps import as_map
from gitrepo import Repo, make_repo
from storetesting import ADA, git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.errors import TroupeError


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    return made


def _call(repo: Repo, method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call(method, params, session, lambda _: None))


def _set(repo: Repo, path: list[str], value: object) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": path, "value": value}]})


def _config(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {})["value"]
    return value if isinstance(value, dict) else {}


def _flow_file(repo: Repo, name: str = "review") -> Path:
    return repo.path / ".troupe" / "flows" / f"{name}.yaml"


def _with_a_flow(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], TESTER)
    _set(repo, ["actors", "reviewer"], TESTER)
    _set(
        repo,
        ["flows", "review"],
        as_map([{"actor": "writer"}, {"actor": "reviewer", "direction": "review it"}]),
    )


def test_setting_a_flow_writes_its_file_with_its_start_and_steps_by_id(repo: Repo) -> None:
    _with_a_flow(repo)
    text = _flow_file(repo).read_text(encoding="utf-8")
    assert "config/flow.schema.json" in text
    assert "start: writer" in text
    writer = text[text.index("  writer:") :]
    assert "next: reviewer" in writer
    assert "performer: writer" in writer
    assert "performer: reviewer" in text
    assert "direction: review it" in text


def test_a_hand_edit_to_a_flow_is_swept_with_an_unknown_actor_and_the_file(repo: Repo) -> None:
    _with_a_flow(repo)
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    edited = text.replace("    performer: reviewer\n", "    next: again\n    performer: reviewer\n")
    assert edited != text
    path.write_text(edited + "  again:\n    performer: writer\n", encoding="utf-8")
    steps = _config(repo)["flows"]["review"]["steps"]
    assert {sid: step["performer"] for sid, step in steps.items()} == {
        "writer": "writer",
        "reviewer": "reviewer",
        "again": "writer",
    }
    assert steps["reviewer"]["next"] == "again"
    swept = git_service(repo).history(aggregate.STREAM)[-1].lineage or {}
    assert swept["actor"] == {"kind": "unknown"}
    assert swept["vcs"]["source"]["path"] == ".troupe/flows/review.yaml"


def test_unsetting_a_flow_removes_its_file(repo: Repo) -> None:
    _with_a_flow(repo)
    _call(repo, "config-set", {"operations": [{"path": ["flows", "review"], "unset": True}]})
    assert not _flow_file(repo).exists()


def test_renaming_a_flow_moves_its_file(repo: Repo) -> None:
    _with_a_flow(repo)
    before = _flow_file(repo).read_bytes()
    _call(
        repo,
        "config-set",
        {"operations": [{"path": ["flows", "check"], "renamedFrom": ["flows", "review"]}]},
    )
    assert not _flow_file(repo).exists()
    assert _flow_file(repo, "check").read_bytes() == before


def test_renaming_an_actor_rewrites_the_flow_that_names_it_in_the_same_change(repo: Repo) -> None:
    _with_a_flow(repo)
    result = _call(
        repo,
        "config-set",
        {"operations": [{"path": ["actors", "author"], "renamedFrom": ["actors", "writer"]}]},
    )
    paths = [entry["path"] for entry in result["entries"]]
    assert ["flows", "review", "steps", "writer", "performer"] in paths
    assert "performer: author" in _flow_file(repo).read_text(encoding="utf-8")
    steps = _config(repo)["flows"]["review"]["steps"]
    assert {sid: step["performer"] for sid, step in steps.items()} == {
        "writer": "author",
        "reviewer": "reviewer",
    }


def test_unsetting_an_actor_a_flow_names_is_refused_naming_the_flow(repo: Repo) -> None:
    _with_a_flow(repo)
    from troupe.core.errors import TroupeError

    with pytest.raises(TroupeError) as caught:
        _call(repo, "config-set", {"operations": [{"path": ["actors", "writer"], "unset": True}]})
    assert caught.value.code == "config.invalid"
    assert caught.value.details["path"] == ["flows", "review", "steps", "writer", "performer"]


def test_a_flow_file_naming_the_wrong_schema_is_refused_naming_the_flow_schema(repo: Repo) -> None:
    from troupe.core.errors import TroupeError

    _with_a_flow(repo)
    path = _flow_file(repo)
    path.write_text(
        path.read_text(encoding="utf-8").replace("config/flow.schema.json", "config/x.schema.json"),
        encoding="utf-8",
    )
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert "must name the flow schema" in caught.value.problem
    assert "flow schema's URL" in caught.value.fix
    assert "runtime" not in caught.value.problem + caught.value.fix


def test_an_empty_flow_file_says_deleting_it_removes_the_flow(repo: Repo) -> None:
    from troupe.core.errors import TroupeError

    _with_a_flow(repo)
    _flow_file(repo).write_text("", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert "remove the flow review" in caught.value.fix


# spec: tools. Requirement: A tool step's inputs are checked when the flow is set or swept


def test_a_hand_edited_tool_step_input_is_refused_by_the_sweep_as_setting_it_is(repo: Repo) -> None:
    _with_a_flow(repo)
    wait = {"tool": "wait", "with": {"for": "10m"}}
    _set(repo, ["flows", "review"], as_map([{"actor": "writer"}, wait]))
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("for: 10m", "for: 10 minutes"), encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert caught.value.details["file"] == ".troupe/flows/review.yaml"
    assert "step wait's with.for isn't a duration" in caught.value.problem
    assert "Nothing was recorded" in caught.value.problem


def test_a_hand_edited_zone_beside_an_offset_is_refused_by_the_sweep(repo: Repo) -> None:
    _with_a_flow(repo)
    until = {"tool": "wait-until", "with": {"until": "2026-12-12T09:00+11:00"}}
    _set(repo, ["flows", "review"], as_map([{"actor": "writer"}, until]))
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    edited = text.replace(
        "until: 2026-12-12T09:00+11:00", "until: 2026-12-12T09:00+11:00\n      zone: UTC"
    )
    assert edited != text
    path.write_text(edited, encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert "step wait-until's with.zone can't be given with an until that has an offset" in (
        caught.value.problem
    )


def test_a_hand_edited_unquoted_timestamp_is_refused_saying_to_quote_it(repo: Repo) -> None:
    _with_a_flow(repo)
    until = {"tool": "wait-until", "with": {"until": "09:00"}}
    _set(repo, ["flows", "review"], as_map([{"actor": "writer"}, until]))
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    # YAML reads a timestamp with seconds as a datetime, not as the text written.
    edited = text.replace("until: 09:00", "until: 2026-12-12T09:00:00Z")
    assert edited != text
    path.write_text(edited, encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert "Quote it" in caught.value.fix


# spec: step-references. Requirement: A flow may declare typed inputs; A reference must name
# something that will be there


def _with_a_release_flow(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], TESTER)
    _set(repo, ["flows", "release"], as_map([{"tool": "wait", "with": {"for": "1m"}}]))


def test_a_flow_input_is_set_leaf_by_leaf_as_a_group(repo: Repo) -> None:
    _with_a_release_flow(repo)
    _set(repo, ["flows", "release", "inputs", "pr", "type"], "number")
    _set(repo, ["flows", "release", "inputs", "pr", "min"], 1)
    assert _config(repo)["flows"]["release"]["inputs"] == {"pr": {"type": "number", "min": 1}}
    assert "pr:" in _flow_file(repo, "release").read_text(encoding="utf-8")


def test_a_hand_edited_input_declaration_is_refused_by_the_sweep_naming_the_input(
    repo: Repo,
) -> None:
    _with_a_release_flow(repo)
    _set(repo, ["flows", "release", "inputs", "wait", "type"], "duration")
    path = _flow_file(repo, "release")
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("type: duration", "type: duration\n    min: 2h\n    max: 1h"), encoding="utf-8"
    )
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert "the input wait's" in caught.value.problem
    assert "Nothing was recorded" in caught.value.problem


def test_a_hand_edited_reference_to_a_missing_input_is_refused_by_the_sweep(repo: Repo) -> None:
    _with_a_release_flow(repo)
    path = _flow_file(repo, "release")
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("for: 1m", "for: {input: delay}"), encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert "the flow has no input delay" in caught.value.problem


def test_unsetting_an_input_a_reference_names_is_refused_naming_the_step(repo: Repo) -> None:
    _with_a_release_flow(repo)
    _set(repo, ["flows", "release", "inputs", "delay", "type"], "duration")
    _set(
        repo,
        ["flows", "release", "steps"],
        as_map([{"tool": "wait", "with": {"for": {"input": "delay"}}}])["steps"],
    )
    with pytest.raises(TroupeError) as caught:
        _call(
            repo,
            "config-set",
            {"operations": [{"path": ["flows", "release", "inputs", "delay"], "unset": True}]},
        )
    assert "step wait's with.for: the flow has no input delay" in caught.value.problem
    assert _config(repo)["flows"]["release"]["inputs"] == {"delay": {"type": "duration"}}


# spec: questions. Requirement: An ask step is checked when the flow is set or swept


def test_a_hand_edit_removing_an_ask_steps_headline_is_refused_by_the_sweep(repo: Repo) -> None:
    _with_a_flow(repo)
    ask = {
        "tool": "ask",
        "with": {"headline": "Ship it?", "synopsis": "see the diff", "answer": {"type": "yes-no"}},
    }
    _set(repo, ["flows", "review"], as_map([ask, {"actor": "writer"}]))
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    assert "headline: Ship it?" in text
    kept = [line for line in text.splitlines(keepends=True) if "headline:" not in line]
    path.write_text("".join(kept), encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert "step ask's with.headline is required" in caught.value.problem
    assert "Nothing was recorded" in caught.value.problem
