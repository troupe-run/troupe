"""An agent's mid-step input parses as the same value in a flow step's `with` would, apart from
`wait-until`'s `until` needing an offset mid-step (runner-resume design D2, D5; tasks 2.3).

core's declarations give the SDK's tools their pausing tools, as run start would; the SDK checks
the agent's call, and core parses a step's `with` (`tools.inputs`)."""

import tempfile
import zoneinfo
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from troupe.core import tools
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import value_lists
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.tools import PauseStep, Tools
from troupe_plugin_sdk.values import Recording

RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
NOW = datetime(2026, 12, 7, 3, 32, tzinfo=UTC)
SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")


def _pausing_tool(name: str) -> p.PausingTool:
    declared = tools.declaration(name)
    assert declared.mid_step is not None
    return p.PausingTool.from_data(
        {
            "name": name,
            "description": declared.description,
            "inputs": {
                key: {
                    "description": field.description,
                    "required": field.required,
                    "value": (
                        field.value[0].to_data()
                        if len(field.value) == 1
                        else [one.to_data() for one in field.value]
                    ),
                }
                for key, field in declared.mid_step.items()
            },
        }
    )


PAUSING = p.Pausing(
    tools=[_pausing_tool("wait"), _pausing_tool("wait-until")], conversation="/state/c.json"
)


def _agent(tmp_path: Path, name: str, key: str, given: object) -> object | None:
    """The value an agent's call gives, parsed, or None when the SDK refuses the call."""
    step = Tools(tmp_path, pausing=PAUSING, clock=lambda: NOW).call(
        "c1",
        name,
        {key: given},
        EventNumbering(RUN, 65536, next_seq=1, send_context=lambda event: None),
    )
    if not isinstance(step, PauseStep):
        return None
    declared = tools.declaration(name).mid_step
    assert declared is not None
    return value_lists.parse_one_of(
        declared[key].value,
        step.pause.input[key],  # type: ignore[arg-type]
        field=key,
        recording=Recording(now=NOW, zone=zoneinfo.ZoneInfo("UTC")),
    )


def _step(name: str, key: str, given: object) -> object | None:
    """The same value in a flow step's `with`, parsed, or None when it's refused."""
    try:
        return tools.inputs(name, {key: given}, NOW, lambda: SYDNEY)[key]
    except ValueError:
        return None


durations = st.one_of(
    st.integers(0, 10**6).map(lambda n: f"{n}s"),
    st.from_regex(r"\A(?:[0-9]{1,3}d)?(?:[0-9]{1,3}h)?(?:[0-9]{1,3}m)?(?:[0-9]{1,3}s)?\Z"),
    st.text(max_size=12),
    st.integers(-5, 1000),
)
offsets = st.sampled_from(["Z", "+11:00", "-05:00", "+00:00"])
moments = st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2090, 1, 1))
with_offset = st.builds(
    lambda moment, offset, seconds: (
        moment.strftime("%Y-%m-%dT%H:%M:%S" if seconds else "%Y-%m-%dT%H:%M") + offset
    ),
    moments,
    offsets,
    st.booleans(),
)
without_offset = moments.map(lambda moment: moment.strftime("%Y-%m-%dT%H:%M"))


@given(durations)
def test_a_wait_for_parses_alike_mid_step_and_in_a_flow_step(given_value: object) -> None:
    with tempfile.TemporaryDirectory() as directory:
        assert _agent(Path(directory), "wait", "for", given_value) == _step(
            "wait", "for", given_value
        )


@given(with_offset)
def test_a_wait_until_with_an_offset_parses_alike_mid_step_and_in_a_flow_step(
    given_value: str,
) -> None:
    with tempfile.TemporaryDirectory() as directory:
        agent = _agent(Path(directory), "wait-until", "until", given_value)
        assert agent is not None
        assert agent == _step("wait-until", "until", given_value)


@given(st.one_of(without_offset, st.sampled_from(["09:00", "23:59:59"])))
def test_a_wait_until_without_an_offset_is_refused_mid_step_but_read_in_a_flow_step(
    given_value: str,
) -> None:
    with tempfile.TemporaryDirectory() as directory:
        assert _agent(Path(directory), "wait-until", "until", given_value) is None
    assert _step("wait-until", "until", given_value) is not None


def test_the_offset_read_mid_step_is_the_one_written() -> None:
    with tempfile.TemporaryDirectory() as directory:
        agent = _agent(Path(directory), "wait-until", "until", "2026-12-08T09:00+11:00")
    assert getattr(agent, "value", None) == datetime(
        2026, 12, 8, 9, 0, tzinfo=timezone(timedelta(hours=11))
    )
