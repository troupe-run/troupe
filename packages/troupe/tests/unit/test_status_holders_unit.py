"""How status, question and perform say who holds a waiting role, and the pieces core uses to
decide it (spec: status-and-logs, "Status names the holders of each waiting item's role", "Status
lists what's yours first, and marks it", "Status --mine lists only what's yours", "Troupe question
names the holders of the role it's for"; status-holders design D2, D4 to D6)."""

import asyncio
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from cli_core_stand_in import StandIn, stand_in
from client_messages_shared import ENDED_SUMMARY
from client_schemas import check, is_valid
from troupe.cli import commands
from troupe.cli.commands import _holders_of, _waiting_lines
from troupe.cli.questions import _for_line
from troupe.cli.render import holding_said, is_marked, role_held
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode
from troupe.core.identity import Identity
from troupe.core.runs import holding
from troupe.core.runs.holding import Reader, carried_with_waits, listed, reader
from troupe_plugin_sdk.messages import ProtocolError

CONFIG = {
    "people": {
        "sam": {"emails": ["sam@example.com"], "roles": ["qa"]},
        "ada": {"emails": ["ada@example.com"], "roles": ["director", "qa"]},
    }
}


# holding_said and the mark (design D5)


@pytest.mark.parametrize(
    ("holders", "yours", "you", "said"),
    [
        (["sam"], False, None, "(held by sam)"),
        (["ada", "sam"], False, "lee", "(held by ada, sam)"),
        (["sam"], True, "sam", "(held by you)"),
        (["ada", "sam"], True, "sam", "(held by you, ada)"),
        (["ada", "sam"], True, "ada", "(held by you, sam)"),
        ([], False, None, "(nobody holds qa)"),
        ([], False, "sam", "(nobody holds qa)"),
        ([], True, None, ""),
    ],
)
def test_holding_said_names_you_first_then_the_others_or_says_nobody_holds_it(
    holders: list[str], yours: bool, you: str | None, said: str
) -> None:
    assert holding_said("qa", holders, yours=yours, you=you) == said


def test_a_role_is_followed_by_its_holders_or_stands_alone_when_its_yours_with_no_people() -> None:
    assert role_held("qa", {"holders": ["sam"], "yours": False}, None) == "qa (held by sam)"
    assert role_held("director", {"holders": [], "yours": True}, None) == "director"


@pytest.mark.parametrize(
    ("holders", "yours", "marked"),
    [(["sam"], True, True), (["sam"], False, False), ([], True, False), ([], False, False)],
)
def test_an_item_is_marked_only_when_you_hold_it_as_a_listed_person(
    holders: list[str], yours: bool, marked: bool
) -> None:
    assert is_marked({"holders": holders, "yours": yours}) is marked


def _question(performance: str, to: str, holders: list[str], *, yours: bool) -> dict[str, Any]:
    return {
        "performance": performance,
        "run": performance,
        "performed": {"kind": "flow", "name": "review"},
        "step": "confirm",
        "seq": 1,
        "steps": 2,
        "to": to,
        "holders": holders,
        "yours": yours,
        "headline": "Ship it?",
        "askedAt": "2026-12-20T09:00:00.000Z",
    }


def _cue(run: str, role: str, holders: list[str], *, yours: bool) -> dict[str, Any]:
    return {
        "run": run,
        "actor": "writer",
        "role": role,
        "holders": holders,
        "yours": yours,
        "raisedAt": "2026-12-20T09:00:00.000Z",
    }


A = "aaaaaaaa-0000-7000-8000-000000000000"
B = "bbbbbbbb-0000-7000-8000-000000000000"
C = "cccccccc-0000-7000-8000-000000000000"


def test_waiting_lines_put_your_questions_then_your_cues_then_the_others() -> None:
    result = {
        "questions": [
            _question(A, "qa", ["sam"], yours=True),
            _question(B, "director", ["ada"], yours=False),
        ],
        "cues": [_cue(C, "qa", ["sam"], yours=True)],
        "you": "sam",
    }
    assert _waiting_lines(result) == [
        '→ aaaaaaaa  review  step confirm asks qa (held by you): "Ship it?"',
        "→ waiting: run cccccccc of writer for qa (held by you), since 2026-12-20T09:00:00.000Z: "
        "troupe approve cccccccc keeps the work, or troupe reject cccccccc",
        '  bbbbbbbb  review  step confirm asks director (held by ada): "Ship it?"',
    ]


def test_waiting_lines_carry_no_mark_when_nothing_is_marked() -> None:
    result = {
        "questions": [_question(A, "director", [], yours=True)],
        "cues": [_cue(C, "qa", [], yours=False)],
    }
    assert _waiting_lines(result) == [
        'aaaaaaaa  review  step confirm asks director: "Ship it?"',
        "waiting: run cccccccc of writer for qa (nobody holds qa), since "
        "2026-12-20T09:00:00.000Z: troupe approve cccccccc keeps the work, "
        "or troupe reject cccccccc",
    ]


# troupe status --mine, through the CLI


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _empty() -> m.StatusResult:
    return m.StatusResult(runs=[], questions=[], cues=[], notices=[], performances=[])


def test_status_mine_asks_core_for_mine_and_says_when_nothing_waits_for_you(
    core: StandIn,
) -> None:
    core.reply("status", _empty())
    ran = core.run("status", "--mine")
    assert core.requests == [("status", {"mine": True})]
    assert ran.out == ["Nothing waits for you."]
    assert ran.code == 0


def test_status_mine_lists_yours_alone(core: StandIn) -> None:
    question = _question(A, "qa", ["sam"], yours=True)
    core.reply(
        "status",
        m.StatusResult.from_data({**_empty().to_data(), "questions": [question], "you": "sam"}),
    )
    ran = core.run("status", "--mine")
    assert ran.out == ['→ aaaaaaaa  review  step confirm asks qa (held by you): "Ship it?"']


# troupe question's For line


def _asked(to: str, source: str, holders: list[str], **extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"question": {"to": to, "toSource": source}, "holders": holders, **extra}


def test_the_for_line_names_the_holders_after_where_the_role_came_from() -> None:
    assert _for_line(_asked("qa", "step", ["ada", "sam"], yours=True, you="sam")) == (
        "For: qa (the step's with.to); held by you, ada"
    )
    assert _for_line(_asked("qa", "actor", [], yours=False)) == (
        "For: qa (the actor's questions.to); nobody holds qa"
    )
    assert _for_line(_asked("director", "default", [], yours=True)) == "For: director (default)"


# perform's stop (design D6)


def test_a_stop_names_holders_only_for_the_role_its_result_waits_for() -> None:
    held = _holders_of({"waits": {"role": "qa", "holders": ["sam"], "yours": False}})
    assert held("qa") == "qa (held by sam)"
    assert held("director") == "director"
    assert _holders_of({})("qa") == "qa"


# Reader and listed (design D2, D4)


def test_a_reader_holds_what_their_person_holds_and_knows_their_handle() -> None:
    sam = Reader(CONFIG, "Sam@Example.com")
    assert sam.you == "sam"
    assert sam.holding("qa") == holding.Holding(["ada", "sam"], True)
    assert sam.holding("director") == holding.Holding(["ada"], False)


def test_a_reader_nobody_can_identify_holds_nothing_once_people_are_configured() -> None:
    nobody = Reader(CONFIG, None)
    assert nobody.you is None
    assert nobody.holding("qa") == holding.Holding(["ada", "sam"], False)
    assert nobody.holding("director") == holding.Holding(["ada"], False)


def test_with_no_people_director_is_yours_even_when_nobody_can_be_identified() -> None:
    nobody = Reader({}, None)
    assert nobody.you is None
    assert nobody.holding("director") == holding.Holding([], True)
    assert nobody.holding("qa") == holding.Holding([], False)


def test_with_no_people_any_reader_holds_director_and_maps_to_nobody() -> None:
    assert Reader({}, "ada@example.com").holding("director") == holding.Holding([], True)
    assert Reader({}, "ada@example.com").you is None


@dataclass(frozen=True)
class _Item:
    name: str
    yours: bool


def test_listed_puts_yours_first_keeping_each_part_in_order_and_mine_keeps_yours_alone() -> None:
    newest = [_Item("a", False), _Item("b", True), _Item("c", False), _Item("d", True)]
    assert [i.name for i in listed(newest, None)] == ["b", "d", "a", "c"]
    assert [i.name for i in listed(newest, False)] == ["b", "d", "a", "c"]
    assert [i.name for i in listed(newest, True)] == ["b", "d"]


class _Store:
    """A store whose identity and config are given, or fail as troupe's do."""

    def __init__(self, identity: Identity | None) -> None:
        self.identity = identity

    def identify(self) -> Identity:
        if self.identity is None:
            raise _unresolved()
        return self.identity


def _unresolved() -> TroupeError:
    return TroupeError("identity.unresolved", problem="p", fix="f", details={"tried": []})


def _broken_config(_: object) -> object:
    raise _unresolved()  # any TroupeError reading config


def test_reader_reads_unreadable_config_as_empty_and_an_unresolved_identity_as_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from troupe.core.config import stream

    monkeypatch.setattr(stream, "read", _broken_config)
    store: Any = _Store(None)
    assert reader(store) == Reader({}, None)
    store = _Store(Identity("human", "ada@example.com", "env"))
    assert reader(store) == Reader({}, "ada@example.com")


def test_an_approve_that_kept_the_work_and_a_rehearsal_are_returned_as_they_are(
    tmp_path: Path,
) -> None:
    session = Session(theatre=tmp_path, env={})
    kept = m.ApproveResult.from_data(
        {"run": A, "files": ["a.txt"], "rehearsed": False, "notices": []}
    )
    assert asyncio.run(carried_with_waits(kept, session)) is kept
    status = _empty()
    assert asyncio.run(carried_with_waits(status, session)) is status


# The protocol's refusals (design D3): the schema and the messages refuse the same


def test_a_perform_result_with_you_and_no_waits_is_refused_by_the_schema_and_the_message() -> None:
    data = {"run": ENDED_SUMMARY, "you": "sam"}
    assert not is_valid(data, "perform-result.schema.json")
    with pytest.raises(ProtocolError, match="you comes only with waits"):
        m.PerformResult.from_data(data)
    waits = {"role": "qa", "holders": ["sam"], "yours": True}
    check({**data, "waits": waits}, "perform-result.schema.json")
    assert m.PerformResult.from_data({**data, "waits": waits}).you == "sam"


@pytest.mark.parametrize("mine", [True, False])
@pytest.mark.parametrize("with_", [{"run": "0193b0a2"}, {"limit": 5}])
def test_mine_with_a_run_or_a_limit_is_refused_by_the_schema_and_the_message(
    mine: bool, with_: dict[str, Any]
) -> None:
    data = {"mine": mine, **with_}
    assert not is_valid(data, "status-request.schema.json")
    with pytest.raises(ProtocolError, match="mine lists what waits for you, not runs"):
        m.StatusRequest.from_data(data)


def test_a_perform_results_refusal_of_you_without_waits_says_so_whole() -> None:
    with pytest.raises(ProtocolError) as refused:
        m.PerformResult.from_data({"run": ENDED_SUMMARY, "you": "sam"})
    assert str(refused.value) == "PerformResult: you comes only with waits"


def test_mines_refusal_with_a_limit_says_so_whole() -> None:
    with pytest.raises(ProtocolError) as refused:
        m.StatusRequest.from_data({"mine": True, "limit": 5})
    assert str(refused.value) == (
        "StatusRequest: mine lists what waits for you, not runs: give it alone"
    )


_ASKED = {
    "question": {"headline": "Ship it?", "answer": {"type": "yes-no"}, "to": "qa"},
    "performance": A,
    "run": B,
    "performed": {"kind": "flow", "name": "review"},
    "step": "confirm",
    "seq": 1,
    "steps": 2,
    "yours": False,
    "askedAt": "2026-12-20T09:00:00.000Z",
}


@pytest.mark.parametrize(
    ("message", "data"),
    [
        (m.Waits, {"role": "qa", "yours": False}),
        (m.OpenCue, _cue(C, "qa", [], yours=False)),
        (m.OpenQuestion, _question(A, "qa", [], yours=False)),
        (m.QuestionResult, _ASKED),
    ],
    ids=["Waits", "OpenCue", "OpenQuestion", "QuestionResult"],
)
def test_a_holder_that_isnt_a_persons_handle_is_refused_naming_where_it_is(
    message: type[m.Waits], data: dict[str, Any]
) -> None:
    with pytest.raises(ProtocolError) as refused:
        message.from_data({**data, "holders": ["sam", "Bad Handle"]})
    assert str(refused.value) == (
        f"{message.__name__}.holders[1]: must be a person's handle, not 'Bad Handle'"
    )


# What yours decides, and perform's stop as the CLI says it (design D5, D6)


def test_holding_said_names_you_only_when_its_yours() -> None:
    # A reader whose person isn't a holder: `you` alone never puts them first.
    assert holding_said("qa", ["ada", "sam"], yours=False, you="sam") == "(held by ada, sam)"


def test_a_stop_names_you_first_when_the_result_says_its_yours() -> None:
    waits = {"role": "qa", "holders": ["ada", "sam"], "yours": True}
    assert _holders_of({"waits": waits, "you": "sam"})("qa") == "qa (held by you, ada)"


LANDING = "dddddddd-0000-7000-8000-000000000000"
PERFORMANCE = "eeeeeeee-0000-7000-8000-000000000000"
QA_WAITS = {"role": "qa", "holders": ["sam"], "yours": False}
GATED = {"state": "waiting", "worktree": "/w", "cue": {"role": "qa"}}


def _ended(run: str, **extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "runId": run,
        "performanceId": PERFORMANCE,
        "step": "writer",
        "seq": 1,
        "state": "ended",
        "outcome": "succeeded",
        **extra,
    }


def _said(result: dict[str, Any], *, flow: bool = False) -> tuple[ExitCode, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = commands._performed(result, stdout, stderr, flow=flow)
    return code, stderr.getvalue()


def test_a_flow_ended_by_a_tool_with_its_landing_at_qas_gate_names_qas_holders() -> None:
    result = {
        "run": _ended(A, step="wait", seq=2, tool={"name": "wait", "inputs": {}}),
        "performance": {"state": "waiting", "step": "wait", "seq": 2, "steps": 2},
        "landing": _ended(LANDING, changes=GATED),
        "waits": QA_WAITS,
    }
    code, said = _said(result)
    assert code == ExitCode.WAITING
    assert "its work waits at its gate for qa (held by sam):" in said
    assert "`troupe approve eeeeeeee`" in said  # settled through the performance


def test_a_flows_kept_landing_names_its_gates_holders_and_settles_through_the_performance() -> None:
    result = {
        "run": _ended(A, step="reviewer", seq=2),
        "performance": {"state": "ended", "step": "reviewer", "seq": 2, "steps": 2},
        "landing": _ended(LANDING, changes=GATED),
        "waits": QA_WAITS,
    }
    _, said = _said(result)
    assert "run dddddddd succeeded, and its work waits at its gate for qa (held by sam):" in said
    assert "`troupe approve eeeeeeee`" in said


def test_a_run_waiting_at_its_own_gate_names_its_holders() -> None:
    result = {"run": _ended(A, changes=GATED), "waits": QA_WAITS}
    code, said = _said(result)
    assert code == ExitCode.WAITING
    assert "its work waits at its gate for qa (held by sam):" in said
    assert "`troupe approve aaaaaaaa`" in said


def test_a_one_step_runs_hint_settles_it_by_the_run() -> None:
    pending = {"state": "pending", "worktree": "/w"}
    assert "`troupe accept aaaaaaaa`" in str(commands._settle_hint(_ended(A, changes=pending)))


def test_status_mine_puts_each_of_yours_on_its_own_line(core: StandIn) -> None:
    core.reply(
        "status",
        m.StatusResult.from_data(
            {
                **_empty().to_data(),
                "questions": [_question(A, "qa", ["sam"], yours=True)],
                "cues": [_cue(C, "qa", ["sam"], yours=True)],
                "you": "sam",
            }
        ),
    )
    [question, cue] = core.run("status", "--mine").out
    assert question == '→ aaaaaaaa  review  step confirm asks qa (held by you): "Ship it?"'
    assert cue.startswith("→ waiting: run cccccccc of writer for qa (held by you), since ")
