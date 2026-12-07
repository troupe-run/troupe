"""A runner's conversation file, and a resumed run's first events (spec: plugin-sdk, "The SDK writes
and reads a runner's conversation file", "The SDK builds a resumed run's first events";
runner-resume design D5)."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from runner_schemas import validate
from sdk_tools import RUN, no_context
from troupe_plugin_sdk import conversation
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import ResumedNumbering

json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-(2**53), 2**53)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(alphabet=st.characters(exclude_categories=["Cs"])),
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(
            st.text(alphabet=st.characters(exclude_categories=["Cs"])), children, max_size=4
        )
    ),
    max_leaves=20,
)


# Requirement: The SDK writes and reads a runner's conversation file


@settings(max_examples=60)
@given(json_values)
def test_what_a_runner_writes_it_reads_back(data: Any) -> None:  # noqa: ANN401 - any JSON
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "conversation.json"
        conversation.write(path, "ollama", data)
        assert conversation.read(path, "ollama") == data


def test_the_file_is_the_envelope_with_the_runners_data(tmp_path: Path) -> None:
    path = tmp_path / "conversation.json"
    conversation.write(str(path), "ollama", {"messages": ["a"]})
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "runner": "ollama",
        "format": 1,
        "data": {"messages": ["a"]},
    }


def test_another_runners_file_is_refused_naming_it(tmp_path: Path) -> None:
    path = tmp_path / "conversation.json"
    conversation.write(path, "ollama", [])
    with pytest.raises(
        conversation.ConversationError, match=r"written by the 'ollama' runner, not 'openai'"
    ):
        conversation.read(path, "openai")


@pytest.mark.parametrize(
    ("text", "says"),
    [
        (
            '{"runner": "ollama", "format": 2, "data": []}',
            "format 2, and this ollama runner reads format 1",
        ),
        ('{"runner": "ollama", "format": true, "data": []}', "format True"),
        ('{"runner": "ollama", "data": []}', "needs exactly runner, format and data"),
        ('{"runner": "ollama", "format": 1, "data": [], "extra": 1}', "needs exactly"),
        ("[]", "needs exactly"),
        ('{"runner": "ollama", "format": 1, "data": [], "data": {}}', "isn't JSON"),
        ("not json", "isn't JSON"),
    ],
)
def test_a_file_that_isnt_this_runners_conversation_is_refused_saying_what_it_is(
    tmp_path: Path, text: str, says: str
) -> None:
    path = tmp_path / "conversation.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(conversation.ConversationError, match=says) as refused:
        conversation.read(path, "ollama")
    assert str(path) in refused.value.problem
    assert "troupe discard" in refused.value.fix


def test_a_missing_file_is_refused_naming_it(tmp_path: Path) -> None:
    path = tmp_path / "gone.json"
    with pytest.raises(conversation.ConversationError, match=r"gone\.json can't be read"):
        conversation.read(path, "ollama")


def test_an_interrupted_write_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "conversation.json"

    def interrupted(source: object, target: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        conversation.write(path, "ollama", {"messages": ["a"]})
    assert list(tmp_path.iterdir()) == []


def test_an_interrupted_write_leaves_the_earlier_file_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "conversation.json"
    conversation.write(path, "ollama", {"turn": 1})

    def interrupted(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(OSError, match="disk full"):
        conversation.write(path, "ollama", {"turn": 2})
    assert list(tmp_path.iterdir()) == [path]
    assert conversation.read(path, "ollama") == {"turn": 1}


@pytest.mark.parametrize("data", [float("nan"), {1, 2}])
def test_data_json_cant_hold_writes_nothing(tmp_path: Path, data: object) -> None:
    with pytest.raises((ValueError, TypeError)):
        conversation.write(tmp_path / "conversation.json", "ollama", data)
    assert list(tmp_path.iterdir()) == []


# Requirement: The SDK builds a resumed run's first events


def _resume(
    seq: int = 12, content: str = '{"due":"2026-12-07T14:47:00+11:00","early":false}'
) -> p.Resume:
    return p.Resume(
        conversation="/state/conversation.json",
        call=p.ResumedCall(call_id="c7", tool="wait"),
        result=p.CallResult(content=content, is_error=False),
        seq=seq,
    )


def test_a_resumed_run_numbers_its_init_from_resume_seq_and_the_paused_calls_result_next() -> None:
    numbering = ResumedNumbering(RUN, 65536, _resume(12), send_context=no_context)
    init = numbering.numbered(
        {
            "type": "init",
            "runner": {"name": "t", "version": "1"},
            "tools": ["wait"],
            "effects": "checked",
        }
    )
    result = numbering.tool_result()
    assert init["seq"] == 12
    assert result.seq == 13
    assert result.call_id == "c7"
    assert result.is_error is False
    assert result.output_summary == _resume().result.content
    assert result.output_bytes == len(_resume().result.content.encode())
    validate(result.to_data(), "run-event.schema.json#/$defs/event", runner=None)


def test_the_paused_calls_result_is_summarised_as_any_calls_output() -> None:
    content = "x" * 5000
    numbering = ResumedNumbering(RUN, 65536, _resume(3, content), send_context=no_context)
    numbering.take()  # init
    result = numbering.tool_result(summary_max_bytes=100)
    assert len(result.output_summary.encode()) <= 100
    assert "bytes left out" in result.output_summary
    assert result.output_bytes == 5000


def test_an_error_result_is_sent_as_an_error() -> None:
    resume = p.Resume(
        conversation="/c",
        call=p.ResumedCall(call_id="c7", tool="wait"),
        result=p.CallResult(content="no answer in time", is_error=True),
        seq=5,
    )
    numbering = ResumedNumbering(RUN, 65536, resume, send_context=no_context)
    numbering.take()
    assert numbering.tool_result().is_error is True
