"""A recorded value as a person reads it, on every surface that shows one: a typed value as its
value, and an ask's shaped inputs by their shape, never as ``None`` (spec: tools, "A tool step's
inputs read as given wherever they're shown"; ask-inputs-text design D1-D5; #767)."""

import json
from types import MappingProxyType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe_plugin_sdk.value_text import duration_text, value_text

VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/"
QUESTION = "https://troupe.run/protocol/question.schema.json#/$defs/"


def _main_value_text(data: object) -> str:
    """``value_text`` as main had it before #767, for the differential test of what must not
    change: a typed value, a shaped typed value and a shaped string read as they did."""
    if not isinstance(data, dict):
        return str(data)
    if "shape" in data and "data" in data:
        return _main_value_text(data["data"])
    value = data.get("value")
    if data.get("type") == "choice":
        if "other" in data:
            return f'other: "{data["other"]}"'
        if isinstance(value, list):
            return ", ".join(str(label) for label in value)
    if data.get("type") == "duration" and isinstance(value, int):
        return duration_text(value)
    if data.get("type") == "time" and isinstance(data.get("zone"), str):
        return f"{value} {data['zone']}"
    return str(value)


_labels = st.lists(st.text(min_size=1, max_size=8), min_size=1, max_size=4, unique=True)
_typed = st.one_of(
    st.builds(lambda v: {"type": "text", "value": v}, st.text(min_size=1)),
    st.builds(lambda v: {"type": "number", "value": v}, st.integers() | st.floats(allow_nan=False)),
    st.builds(lambda v: {"type": "duration", "value": v}, st.integers(min_value=0)),
    st.builds(lambda v: {"type": "date", "value": v}, st.dates().map(str)),
    st.builds(
        lambda v, z: {"type": "time", "value": v, "zone": z},
        st.times().map(lambda t: t.strftime("%H:%M:%S")),
        st.sampled_from(["Australia/Sydney", "Europe/London", "UTC"]),
    ),
    st.builds(lambda v: {"type": "datetime", "value": v}, st.datetimes().map(str)),
    st.builds(lambda v: {"type": "zone", "value": v}, st.sampled_from(["UTC", "Europe/London"])),
    st.builds(lambda v: {"type": "yes-no", "value": v}, st.sampled_from(["yes", "no"])),
    st.builds(lambda v: {"type": "choice", "value": v}, _labels),
    st.builds(lambda v: {"type": "choice", "other": v}, st.text(min_size=1)),
)
_unchanged = st.one_of(
    _typed,
    st.builds(lambda v: {"value": v}, st.text() | st.integers()),
    st.builds(lambda v: {"shape": VALUE + "value", "data": v}, _typed),
    st.builds(lambda v: {"shape": QUESTION + "headline", "data": v}, st.text()),
    st.text(),
    st.integers(),
)


@given(_unchanged)
def test_a_typed_value_a_shaped_typed_value_and_a_shaped_string_read_as_main_read_them(
    data: object,
) -> None:
    assert value_text(data) == _main_value_text(data)


def _declared(declaration: dict[str, Any]) -> dict[str, Any]:
    return {"shape": VALUE + "declaration", "data": declaration}


@pytest.mark.parametrize(
    ("declaration", "shown"),
    [
        ({"type": "text"}, "text"),
        ({"type": "number", "precision": 0, "min": 1, "unit": "files"}, "number"),
        ({"type": "duration", "max": "1h"}, "duration"),
        ({"type": "date"}, "date"),
        ({"type": "time"}, "time"),
        ({"type": "datetime", "offset": "required"}, "datetime"),
        ({"type": "zone"}, "zone"),
        ({"type": "yes-no", "consequences": {"yes": {"description": "ships"}}}, "yes-no"),
        (
            {"type": "choice", "options": [{"label": "ship"}, {"label": "hold"}]},
            "choice: ship, hold",
        ),
        (
            {
                "type": "choice",
                "options": [{"label": "a"}, {"label": "b"}, {"label": "c"}],
                "several": True,
                "other": "allowed",
            },
            "choice: a, b, c",
        ),
    ],
)
def test_an_answer_declaration_reads_as_its_type_and_a_choices_labels(
    declaration: dict[str, Any], shown: str
) -> None:
    assert value_text(_declared(declaration)) == shown


def _recommended(answer: object, rationale: str = "it's one line") -> dict[str, Any]:
    return {
        "shape": QUESTION + "recommendation",
        "data": {"answer": answer, "rationale": rationale},
    }


@pytest.mark.parametrize(
    ("answer", "shown"),
    [
        ("ship", "ship (it's one line)"),
        ("yes", "yes (it's one line)"),
        ("10m", "10m (it's one line)"),
        (3, "3 (it's one line)"),
        (2.5, "2.5 (it's one line)"),
        (["a", "b"], "a, b (it's one line)"),
        ({"other": "later"}, 'other: "later" (it\'s one line)'),
    ],
)
def test_a_recommendation_reads_as_its_answer_as_given_then_its_rationale(
    answer: object, shown: str
) -> None:
    assert value_text(_recommended(answer)) == shown


def test_a_recommendation_recorded_typed_reads_as_that_value() -> None:
    typed = {"type": "choice", "value": ["ship"]}
    assert value_text(_recommended(typed, "green")) == "ship (green)"


@pytest.mark.parametrize(
    ("items", "shown"),
    [(["one"], "1 item"), (["one", {"url": "https://x.test"}], "2 items")],
)
def test_a_questions_detail_reads_as_its_count(items: list[object], shown: str) -> None:
    assert value_text({"shape": QUESTION + "detail", "data": items}) == shown


def test_an_unknown_shapes_dict_reads_as_compact_json_in_recorded_order() -> None:
    shaped = {"shape": QUESTION + "somethingNew", "data": {"z": 1, "a": "é"}}
    assert value_text(shaped) == '{"z": 1, "a": "é"}'


def test_an_unknown_shapes_list_reads_as_compact_json() -> None:
    assert value_text({"shape": QUESTION + "somethingNew", "data": ["a", 1]}) == '["a", 1]'


def test_a_bare_value_without_a_type_reads_as_main_read_it() -> None:
    assert value_text({"value": "x"}) == _main_value_text({"value": "x"}) == "x"


def test_a_shape_at_another_host_reads_by_its_schema_file_and_fragment() -> None:
    elsewhere = "https://example.test/v2/protocol/value.schema.json#/$defs/declaration"
    assert value_text({"shape": elsewhere, "data": {"type": "yes-no"}}) == "yes-no"


def test_an_option_without_a_label_is_left_out_not_a_key_error() -> None:
    declared = {"type": "choice", "options": [{"label": "a"}, {"consequence": {}}]}
    assert value_text(_declared(declared)) == "choice: a"


def test_a_choice_with_no_labelled_option_reads_as_choice() -> None:
    assert value_text(_declared({"type": "choice", "options": [{}, {}]})) == "choice"


def test_a_mapping_that_isnt_a_dict_reads_as_compact_json() -> None:
    assert value_text(MappingProxyType({"a": MappingProxyType({"b": 1})})) == '{"a": {"b": 1}}'


def test_a_dict_without_a_value_reads_as_compact_json_never_none() -> None:
    assert value_text({"type": "choice", "options": [{"label": "a"}]}) == (
        '{"type": "choice", "options": [{"label": "a"}]}'
    )


def test_a_shape_named_only_by_its_fragment_in_another_schema_isnt_taken_for_it() -> None:
    # D1: the schema file and the fragment both name it; another schema's `declaration` is
    # something else, read by its data's form.
    other = {"shape": "https://troupe.run/protocol/tool/x.schema.json#/$defs/declaration"}
    assert value_text({**other, "data": {"type": "yes-no"}}) == '{"type": "yes-no"}'


def test_a_shape_named_by_its_schema_file_alone_reads_by_it() -> None:
    bare = {"shape": "value.schema.json#/$defs/declaration", "data": {"type": "yes-no"}}
    assert value_text(bare) == "yes-no"


def test_a_shape_whose_fragment_holds_a_hash_isnt_taken_for_the_shape_after_it() -> None:
    # A URI has one fragment, everything after its first `#`: the schema file is before it.
    odd = "https://troupe.run/x#y/value.schema.json#/$defs/declaration"
    assert value_text({"shape": odd, "data": {"type": "yes-no"}}) == '{"type": "yes-no"}'


@pytest.mark.parametrize(
    ("data", "shown"),
    [("yes-no", "yes-no"), ({}, "{}"), ({"type": 3}, '{"type": 3}')],
)
def test_a_declaration_with_no_type_named_reads_as_its_data(data: object, shown: str) -> None:
    assert value_text({"shape": VALUE + "declaration", "data": data}) == shown


def test_options_on_a_declaration_that_isnt_a_choice_dont_make_it_one() -> None:
    assert value_text(_declared({"type": "text", "options": [{"label": "a"}]})) == "text"


@pytest.mark.parametrize(
    ("data", "shown"),
    [
        ({"answer": "yes"}, '{"answer": "yes"}'),
        ({"rationale": "green"}, '{"rationale": "green"}'),
        (["answer", "rationale"], '["answer", "rationale"]'),
        ("ship", "ship"),
    ],
)
def test_a_recommendation_without_an_answer_and_a_rationale_reads_as_its_data(
    data: object, shown: str
) -> None:
    assert value_text({"shape": QUESTION + "recommendation", "data": data}) == shown


def test_a_detail_that_isnt_a_list_reads_as_its_data() -> None:
    assert value_text({"shape": QUESTION + "detail", "data": "see the PR"}) == "see the PR"


def test_a_value_json_doesnt_take_reads_as_its_text_inside_compact_json() -> None:
    class Odd:
        def __str__(self) -> str:
            return "odd"

    assert value_text([Odd()]) == '["odd"]'


_shaped_inputs = st.one_of(
    st.builds(
        _declared,
        st.one_of(
            st.builds(lambda t: {"type": t}, st.sampled_from(["text", "number", "yes-no", "zone"])),
            st.builds(
                lambda labels: {"type": "choice", "options": [{"label": x} for x in labels]},
                _labels,
            ),
        ),
    ),
    st.builds(
        _recommended,
        st.one_of(
            st.text(min_size=1),
            st.integers(),
            _labels,
            st.builds(lambda t: {"other": t}, st.text(min_size=1)),
        ),
        st.text(min_size=1),
    ),
    st.builds(
        lambda items: {"shape": QUESTION + "detail", "data": items},
        st.lists(st.text(min_size=1), min_size=1),
    ),
)


@given(_shaped_inputs)
def test_no_shaped_input_of_an_ask_reads_as_none_unless_its_own_text_says_none(
    data: dict[str, Any],
) -> None:
    shown = value_text(data)
    assert "None" not in shown or "None" in json.dumps(data["data"], ensure_ascii=False)
