"""The question checker refuses exactly what it refused before mid-step-ask moved it into the SDK,
in the same words and order, but for how a role that can't be asked is worded (mid-step-ask design,
"What must stay the same", item 1; D2; learned--differential-test-rewrites; questions-to-roles
design D1). ``question_shape_oracle`` is main's checker, as it was."""

import zoneinfo
from datetime import UTC, datetime
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

import question_shape_oracle as oracle
from troupe.core.questions import shape
from troupe_plugin_sdk import values

_RECORDINGS = st.sampled_from(
    [
        values.Recording(datetime(2026, 12, 11, 9, 0, tzinfo=UTC), zoneinfo.ZoneInfo("UTC")),
        values.Recording(
            datetime(2026, 12, 10, 13, 30, tzinfo=UTC), zoneinfo.ZoneInfo("Australia/Sydney")
        ),
    ]
)

_JUNK = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-3, max_value=20),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.text(max_size=6),
    st.lists(st.integers(), max_size=2),
    st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
)
_TEXT = st.one_of(
    st.text(max_size=10),
    st.sampled_from(["   ", "a\nb", " lead", "trail ", "ok", "x\x07y", "x" * 120, "x" * 121]),
    _JUNK,
)
_ITEM = st.one_of(
    st.fixed_dictionaries({"text": _TEXT}),
    st.fixed_dictionaries(
        {"url": st.sampled_from(["https://e.com/x", "http://e.com", "ftp://e.com", "e", ""])}
    ),
    st.fixed_dictionaries(
        {"path": st.sampled_from(["src/a.py", "../x", "a/../b", "/abs", "a//b", "", "C:\\x"])}
    ),
    st.fixed_dictionaries({"ref": st.sampled_from(["diff", "performance", "run", ""])}),
    st.fixed_dictionaries({"text": st.just("t"), "url": st.just("https://e.com")}),
    _JUNK,
)
_DECLARATIONS = st.sampled_from(
    [
        {"type": "yes-no"},
        {"type": "text"},
        {"type": "number", "max": 10},
        {"type": "number", "min": 1, "precision": 0},
        {"type": "date", "min": "today"},
        {"type": "duration"},
        {
            "type": "choice",
            "options": [{"label": "keep"}, {"label": "drop", "consequence": "gone"}],
        },
        {
            "type": "choice",
            "several": True,
            "other": "allowed",
            "options": [{"label": "Linux"}, {"label": "macOS"}],
        },
        {"type": "bool"},
        {"type": "choice", "options": [{"label": "only"}]},
        {},
        "yes-no",
    ]
)
_GIVEN = st.one_of(
    st.sampled_from(
        ["yes", "no", "keep", "drop", "Maybe", "12", 12, 5, 2.5, "2026-12-11", "2026-12-01", "1h"]
    ),
    st.sampled_from([["Linux"], ["Linux", "macOS"], [], ["Windows"], {"other": "later"}]),
    _JUNK,
)
_RECOMMENDATION = st.one_of(
    st.fixed_dictionaries({"answer": _GIVEN, "rationale": _TEXT}),
    st.fixed_dictionaries({"answer": _GIVEN}),
    st.fixed_dictionaries({"answer": _GIVEN, "rationale": st.just("r"), "extra": st.just(1)}),
    _JUNK,
)
_QUESTIONS = st.fixed_dictionaries(
    {},
    optional={
        "headline": st.one_of(_TEXT, st.just("Keep the v1 flag or drop it?")),
        "synopsis": _TEXT,
        "detail": st.one_of(st.lists(_ITEM, max_size=3), _JUNK),
        "answer": st.one_of(_DECLARATIONS, _JUNK),
        "recommendation": _RECOMMENDATION,
        "to": st.one_of(st.sampled_from(["director", "reviewer"]), _JUNK),
        "timeout": st.just("1h"),
        "Not A Name": st.just(1),
    },
)


def _seen(found: list[Any], prefix: str) -> list[tuple[str, str, str]]:
    """Each problem's field and words, but only the field of ``to``'s: since questions-to-roles,
    ``to`` is refused as "isn't a declared role", naming the roles it's given (design D1)."""
    return [
        (p.field, "", "") if p.field == f"{prefix}to" else (p.field, p.problem, p.valid)
        for p in found
    ]


@settings(max_examples=600, deadline=None)
@given(_QUESTIONS, _RECORDINGS, st.sampled_from(["with.", ""]))
def test_the_checker_refuses_exactly_what_mains_did_in_the_same_words(
    question: dict[str, Any], recording: values.Recording, prefix: str
) -> None:
    # Given director alone, the roles main's checker knew, it refuses exactly what main's did.
    expected = _seen(oracle.problems(question, recording=recording, prefix=prefix), prefix)
    found = shape.problems(question, recording=recording, roles=oracle.ROLES, prefix=prefix)
    assert _seen(found, prefix) == expected
