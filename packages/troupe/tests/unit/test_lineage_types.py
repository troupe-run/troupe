"""Lineage types agree with protocol/schemas/lineage.schema.json (spec: lineage, "Lineage is defined
once, language-neutrally"; design D8)."""

import copy
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from event_schemas import ENFORCED, LINEAGE, ULID, UNENFORCED_LOCAL, is_valid, lineage, without
from troupe.core.events.lineage import (
    VIA,
    Actor,
    Allowance,
    Approval,
    Cause,
    CommandCause,
    EventCause,
    ExitApproval,
    Lineage,
    Source,
    StageLineage,
    System,
    Unknown,
    VcsState,
    actor_data,
    lineage_problem,
    timestamp,
)
from troupe.core.identity import Identity, PersonMatch
from troupe.core.ulid import new_ulid

HUMAN = {"kind": "human", "id": "ada@example.com", "source": "vcs"}

HASH = "sha256:" + "ab" * 32
ACTORS: list[Actor] = [
    Identity(kind="human", id="ada@example.com", source="vcs"),
    Identity(kind="human", id="Ada@Example.com", source="vcs", person=PersonMatch("ada")),
    Identity(kind="human", id="bob@example.com", source="env", person=PersonMatch(None)),
    Identity(kind="agent", id="tester", source="troupe"),
    System(id="core@build-01"),
    Unknown(),
]
SOURCES = [
    None,
    Source(path="actors/tester.yaml", before=HASH, after=HASH),
    Source(path="new.yaml", before=None, after=HASH),
    Source(path="gone.yaml", before=HASH, after=None),
]

STAGES = [
    None,
    StageLineage(
        name="local",
        effects="unenforced",
        allowed_by=Allowance(setting="allow_unenforced_local_stage", source="env"),
    ),
    StageLineage(name="docker", effects="enforced", allowed_by=None),
]


def build(
    actor: Actor,
    via: str,
    cause: Cause,
    source: Source | None,
    change: str,
    stage: StageLineage | None = None,
) -> Lineage:
    return Lineage(
        actor=actor,
        via=via,  # type: ignore[arg-type]
        at=timestamp(datetime(2026, 10, 12, 3, 4, 5, 678901, tzinfo=UTC)),
        reason=None,
        change=change,
        cause=cause,
        vcs=VcsState(adapter="git", branch="main", head="a" * 40, source=source),
        stage=stage,
    )


@pytest.mark.parametrize(
    "actor", ACTORS, ids=["human", "human-person", "human-none", "agent", "system", "unknown"]
)
@pytest.mark.parametrize("via", VIA)
@pytest.mark.parametrize("cause_kind", ["command", "event"])
@pytest.mark.parametrize("source", SOURCES, ids=["no file", "edited", "created", "deleted"])
@pytest.mark.parametrize("stage", STAGES, ids=["no stage", "unenforced", "enforced"])
def test_every_lineage_troupe_builds_validates_against_the_schema(
    actor: Actor, via: str, cause_kind: str, source: Source | None, stage: StageLineage | None
) -> None:
    change = new_ulid()
    cause: Cause = CommandCause(change) if cause_kind == "command" else EventCause(HASH)
    data = build(actor, via, cause, source, change, stage).to_data()
    assert is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is None


def test_lineage_with_an_approval_and_a_reason_validates() -> None:
    change = new_ulid()
    built = build(ACTORS[0], "cli", CommandCause(change), None, change)
    data = Lineage(
        actor=built.actor,
        via=built.via,
        at=built.at,
        reason="tidy up",
        change=change,
        cause=built.cause,
        vcs=built.vcs,
        approvals=(
            ExitApproval(
                step="review", visit=1, exit="done", actor=actor_data(ACTORS[0]), at=built.at
            ),
        ),
    ).to_data()
    assert is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is None


# Where an exit was chosen: an approval names it, so the cases below that break another rule
# are refused for that rule, not for a gate's shape (remove-gates design D6).
AT_EXIT = {"step": "write", "visit": 1, "exit": "done"}

INVALID: list[dict[str, Any]] = [
    lineage(actor=None),
    without(LINEAGE, "actor"),
    lineage(actor={"kind": "unknown", "id": "ada"}),
    lineage(actor={"kind": "human", "id": "", "source": "env"}),
    lineage(actor={"kind": "human", "id": "ada"}),
    # A person, by lineage-person design D1 and D2.
    lineage(
        actor={"kind": "agent", "id": "tester", "source": "troupe", "person": {"kind": "none"}}
    ),
    lineage(actor={"kind": "system", "id": "core@build-01", "person": {"kind": "none"}}),
    lineage(actor={"kind": "unknown", "person": {"kind": "none"}}),
    lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": None}),
    lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": "ada"}),
    lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": {}}),
    lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "who"}}),
    lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "person"}}),
    lineage(
        actor={
            "kind": "human",
            "id": "a@b.c",
            "source": "vcs",
            "person": {"kind": "none", "handle": "ada"},
        }
    ),
    lineage(
        actor={
            "kind": "human",
            "id": "a@b.c",
            "source": "vcs",
            "person": {"kind": "person", "handle": "Ada_L"},
        }
    ),
    lineage(
        actor={
            "kind": "human",
            "id": "a@b.c",
            "source": "vcs",
            "person": {"kind": "person", "handle": "a" * 65},
        }
    ),
    lineage(
        actor={
            "kind": "human",
            "id": "a@b.c",
            "source": "vcs",
            "person": {"kind": "person", "handle": "ada", "email": "a@b.c"},
        }
    ),
    lineage(
        approvals=[
            AT_EXIT
            | {
                "actor": {
                    "kind": "agent",
                    "id": "tester",
                    "source": "troupe",
                    "person": {"kind": "person", "handle": "ada"},
                },
                "role": "director",
                "holder": True,
                "at": "2026-10-12T03:04:05.678Z",
            }
        ]
    ),
    lineage(actor={"kind": "system", "id": "core@build-01", "source": "troupe"}),
    lineage(actor={"kind": "system", "id": "build-01"}),
    lineage(colour="blue"),
    lineage(via="email"),
    lineage(at="2026-10-12T03:04:05+10:00"),
    lineage(at=float("nan")),
    lineage(reason=None),
    lineage(reason=""),
    lineage(cause=None),
    without(LINEAGE, "cause"),
    lineage(cause={"kind": "timer", "id": new_ulid()}),
    lineage(cause={"kind": "event", "id": new_ulid()}),
    lineage(cause={"kind": "command", "id": HASH}),
    lineage(change="not-a-ulid"),
    lineage(
        approvals=[
            AT_EXIT
            | {"actor": {"kind": "unknown"}, "role": "", "holder": True, "at": LINEAGE["at"]}
        ]
    ),
    # An approval says whether its actor held the role, as true or false (role-holders D5).
    lineage(approvals=[AT_EXIT | {"actor": HUMAN, "role": "qa", "at": LINEAGE["at"]}]),
    lineage(
        approvals=[AT_EXIT | {"actor": HUMAN, "role": "qa", "holder": None, "at": LINEAGE["at"]}]
    ),
    lineage(
        approvals=[AT_EXIT | {"actor": HUMAN, "role": "qa", "holder": "no", "at": LINEAGE["at"]}]
    ),
    lineage(vcs={"adapter": "git", "branch": ""}),
    lineage(vcs={"adapter": "git", "branch": None}),
    lineage(vcs={"adapter": "git", "head": None}),
    lineage(vcs={"adapter": "git", "source": None}),
    lineage(vcs={"branch": "main"}),
    lineage(vcs={"adapter": "git", "source": {"path": "x.yaml", "before": None, "after": HASH}}),
    lineage(vcs={"adapter": "git", "source": {"path": "x.yaml", "before": HASH, "after": None}}),
    lineage(vcs={"adapter": "git", "source": {"before": HASH}}),
    lineage(
        vcs={
            "adapter": "git",
            "branch": "main",
            "source": {"path": "/abs/x.yaml", "after": HASH},
        }
    ),
    lineage(
        vcs={
            "adapter": "git",
            "branch": "main",
            "source": {"path": "a\\b.yaml", "after": HASH},
        }
    ),
    lineage(
        vcs={
            "adapter": "git",
            "branch": "main",
            "source": {"path": "../x.yaml", "after": HASH},
        }
    ),
    lineage(
        vcs={
            "adapter": "git",
            "branch": "main",
            "source": {"path": "C:x.yaml", "after": HASH},
        }
    ),
    lineage(
        vcs={
            "adapter": "git",
            "branch": "main",
            "source": {"path": "x.yaml", "before": "md5:abc", "after": HASH},
        }
    ),
]


INVALID += [
    lineage(stage=None),
    lineage(stage={**ENFORCED, "allowedBy": None}),
    lineage(stage={**UNENFORCED_LOCAL, "allowedBy": None}),
    lineage(stage=without(UNENFORCED_LOCAL, "allowedBy")),
    lineage(stage={**ENFORCED, "allowedBy": UNENFORCED_LOCAL["allowedBy"]}),
    lineage(stage={**ENFORCED, "effects": "partly"}),
    lineage(stage={**ENFORCED, "name": "Local Stage"}),
    lineage(stage={**UNENFORCED_LOCAL, "allowedBy": {"setting": "x"}}),
    lineage(stage={**UNENFORCED_LOCAL, "allowedBy": {"setting": "Allow", "source": "env"}}),
    lineage(stage={**UNENFORCED_LOCAL, "allowedBy": {"setting": "x", "source": ""}}),
    lineage(stage="local"),
    lineage(performance=None),
    lineage(performance=""),
    lineage(performance="1A2B3C4D-0000-4000-8000-000000000000"),
    lineage(performance="1a2b3c4d00004000800000000000000"),
    lineage(performance=ULID),
]


@pytest.mark.parametrize("data", INVALID)
def test_the_hand_written_check_refuses_exactly_what_the_schema_refuses(
    data: dict[str, Any],
) -> None:
    assert not is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is not None


@pytest.mark.parametrize(
    ("data", "field"),
    [
        pytest.param(lineage(reason=None), "reason", id="reason"),
        pytest.param(lineage(stage=None), "stage", id="stage"),
        pytest.param(lineage(performance=None), "performance", id="performance"),
        pytest.param(
            lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": None}),
            "actor.person",
            id="person",
        ),
        pytest.param(lineage(stage={**ENFORCED, "allowedBy": None}), "stage", id="allowedBy"),
        pytest.param(lineage(vcs={"adapter": "git", "branch": None}), "vcs.branch", id="branch"),
        pytest.param(lineage(vcs={"adapter": "git", "head": None}), "vcs.head", id="head"),
        pytest.param(lineage(vcs={"adapter": "git", "source": None}), "vcs.source", id="source"),
        pytest.param(
            lineage(vcs={"adapter": "git", "source": {"path": "x", "before": None}}),
            "vcs.source.before",
            id="before",
        ),
        pytest.param(
            lineage(vcs={"adapter": "git", "source": {"path": "x", "after": None}}),
            "vcs.source.after",
            id="after",
        ),
    ],
)
def test_a_null_where_a_field_should_be_left_out_is_refused_naming_the_field(
    data: dict[str, Any], field: str
) -> None:
    assert not is_valid(data, "lineage.schema.json")
    assert field in (lineage_problem(data) or "")


@pytest.mark.parametrize("holder", [None, "no", 1])
def test_an_exit_approvals_holder_that_isnt_true_or_false_is_refused_naming_it(
    holder: object,
) -> None:
    approval = _exit_approval(role="qa", holder=holder)
    problem = lineage_problem(lineage(approvals=[approval]))
    assert problem == "approvals[0].holder must be true or false"


@pytest.mark.parametrize("holder", [True, False])
def test_a_gates_approval_is_refused_by_the_check_and_the_schema(*, holder: bool) -> None:
    # Approvals come only from exits and the landing check (remove-gates design D6).
    data = lineage(
        approvals=[{"actor": HUMAN, "role": "qa", "holder": holder, "at": LINEAGE["at"]}]
    )
    assert (lineage_problem(data) or "").startswith("approvals[0] must be an exit's")
    assert not is_valid(data, "lineage.schema.json")


# The exit approvals a landing lists before troupe's landing entry (step-exits design D12)

AGENT = {"kind": "agent", "id": "writer", "source": "troupe"}


def _exit_approval(**fields: object) -> dict[str, Any]:
    return {
        "step": "write",
        "visit": 1,
        "exit": "done",
        "actor": AGENT,
        "at": LINEAGE["at"],
    } | fields


def _landing_entry() -> dict[str, Any]:
    return {
        "actor": {"kind": "system", "id": "core@build-01"},
        "role": "troupe",
        "landing": {"outcome": "clean"},
        "at": LINEAGE["at"],
    }


@pytest.mark.parametrize(
    "approvals",
    [
        pytest.param([_landing_entry()], id="landing"),
        pytest.param([_exit_approval(), _landing_entry()], id="exit-then-landing"),
        pytest.param([_exit_approval(role="editor", holder=False)], id="exit-as-a-role"),
    ],
)
def test_each_approval_shape_is_taken_by_the_check_and_the_schema(
    approvals: list[dict[str, Any]],
) -> None:
    data = lineage(approvals=approvals)
    assert lineage_problem(data) is None
    assert is_valid(data, "lineage.schema.json")


@pytest.mark.parametrize(
    ("approval", "said"),
    [
        pytest.param(_exit_approval(visit=0), "approvals[0].visit", id="visit-0"),
        pytest.param(_exit_approval(visit=True), "approvals[0].visit", id="visit-bool"),
        pytest.param(_exit_approval(exit="Done"), "approvals[0].exit", id="exit-name"),
        pytest.param(_exit_approval(step=""), "approvals[0].step", id="step"),
        pytest.param(_exit_approval(role="editor"), "approvals[0]", id="role-alone"),
        pytest.param(_exit_approval(holder=True), "approvals[0]", id="holder-alone"),
        pytest.param(_exit_approval(role="", holder=True), "approvals[0].role", id="role-blank"),
        pytest.param(_exit_approval(at="yesterday"), "approvals[0].at", id="at"),
        pytest.param(_exit_approval(reason="x"), "approvals[0]", id="unknown-field"),
        pytest.param(
            {k: v for k, v in _exit_approval().items() if k != "actor"},
            "approvals[0]",
            id="no-actor",
        ),
    ],
)
def test_a_malformed_exit_approval_is_refused_by_the_check_and_the_schema(
    approval: dict[str, Any], said: str
) -> None:
    data = lineage(approvals=[approval])
    assert said in (lineage_problem(data) or "")
    assert not is_valid(data, "lineage.schema.json")


@pytest.mark.parametrize("field", ["step", "exit"])
def test_an_exit_approval_naming_a_step_or_exit_with_a_trailing_newline_is_refused(
    field: str,
) -> None:
    """The check anchors the name at its very end, as ``HANDLE`` does (#909 review)."""
    data = lineage(approvals=[_exit_approval(**{field: "done\n"})])
    assert f"approvals[0].{field}" in (lineage_problem(data) or "")


def test_an_exit_approval_records_its_role_and_holder_only_together() -> None:
    plain = ExitApproval(step="write", visit=1, exit="done", actor=AGENT, at=LINEAGE["at"])
    assert plain.to_data() == _exit_approval()
    as_role = ExitApproval(
        step="write", visit=1, exit="done", actor=AGENT, at=LINEAGE["at"], role="qa", holder=True
    )
    assert as_role.to_data() == _exit_approval(role="qa", holder=True)
    with pytest.raises(ValueError, match="come together"):
        ExitApproval(step="write", visit=1, exit="done", actor=AGENT, at=LINEAGE["at"], role="qa")


def test_a_lineage_with_nothing_optional_to_say_leaves_those_fields_out() -> None:
    change = new_ulid()
    data = Lineage(
        actor=ACTORS[0],
        via="file",
        at=timestamp(datetime(2026, 10, 12, tzinfo=UTC)),
        reason=None,
        change=change,
        cause=CommandCause(change),
        vcs=VcsState(adapter="files", branch=None, head=None),
    ).to_data()
    assert "reason" not in data
    assert "stage" not in data
    assert "performance" not in data
    assert data["vcs"] == {"adapter": "files"}
    assert is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is None


@pytest.mark.parametrize(
    ("vcs", "expected"),
    [
        pytest.param(
            VcsState(adapter="git", branch=None, head="a" * 40),
            {"adapter": "git", "head": "a" * 40},
            id="detached HEAD",
        ),
        pytest.param(
            VcsState(adapter="git", branch="main", head=None),
            {"adapter": "git", "branch": "main"},
            id="no commit yet",
        ),
        pytest.param(
            VcsState(adapter="git", branch="main", head="a" * 40, source=SOURCES[2]),
            {
                "adapter": "git",
                "branch": "main",
                "head": "a" * 40,
                "source": {"path": "new.yaml", "after": HASH},
            },
            id="new file",
        ),
        pytest.param(
            VcsState(adapter="git", branch="main", head="a" * 40, source=SOURCES[3]),
            {
                "adapter": "git",
                "branch": "main",
                "head": "a" * 40,
                "source": {"path": "gone.yaml", "before": HASH},
            },
            id="deleted file",
        ),
    ],
)
def test_version_control_state_leaves_out_what_there_isnt(
    vcs: VcsState, expected: dict[str, Any]
) -> None:
    assert vcs.to_data() == expected


def test_an_enforced_stage_has_no_allowance_field() -> None:
    data = StageLineage(name="docker", effects="enforced", allowed_by=None).to_data()
    assert data == {"name": "docker", "effects": "enforced"}


def test_the_hand_written_check_names_the_field_at_fault() -> None:
    assert "actor" in (lineage_problem(lineage(actor=None)) or "")
    assert "cause" in (lineage_problem(copy.deepcopy(lineage(cause=None))) or "")
    assert "via" in (lineage_problem(lineage(via="email")) or "")


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 10, 12, 13, 4, 5, 678901, tzinfo=timezone(timedelta(hours=10))),
        datetime(2026, 10, 12, 3, 4, 5, 678901, tzinfo=UTC),
    ],
)
def test_times_are_written_in_utc_with_milliseconds_and_z(moment: datetime) -> None:
    assert timestamp(moment) == "2026-10-12T03:04:05.678Z"


@pytest.mark.parametrize(
    ("effects", "allowed_by"),
    [("unenforced", None), ("enforced", Allowance(setting="x", source="env"))],
)
def test_a_stage_record_names_an_allowance_exactly_when_effects_are_unenforced(
    effects: str, allowed_by: Allowance | None
) -> None:
    with pytest.raises(ValueError, match="names what allowed it"):
        StageLineage(name="local", effects=effects, allowed_by=allowed_by)  # type: ignore[arg-type]


def test_the_hand_written_check_names_the_stage_when_it_is_at_fault() -> None:
    problem = lineage_problem(lineage(stage={**UNENFORCED_LOCAL, "allowedBy": None}))
    assert "stage.allowedBy" in (problem or "")


def test_a_year_before_1000_is_written_with_four_digits_on_every_platform() -> None:
    assert timestamp(datetime(999, 1, 2, 3, 4, 5, 6000, tzinfo=UTC)) == "0999-01-02T03:04:05.006Z"


def test_a_system_actor_id_must_name_a_component_and_a_host() -> None:
    with pytest.raises(ValueError, match="<component>@<host>"):
        System(id="build-01")


def test_lineage_with_troupes_own_approval_validates() -> None:
    change = new_ulid()
    troupe = System(id="core@build-01")
    built = build(troupe, "cli", EventCause(HASH), None, change)
    data = Lineage(
        actor=troupe,
        via="cli",
        at=built.at,
        reason=None,
        change=change,
        cause=built.cause,
        vcs=built.vcs,
        approvals=(
            Approval(actor=troupe, role="troupe", at=built.at, landing={"outcome": "clean"}),
        ),
    ).to_data()
    assert data["actor"] == {"kind": "system", "id": "core@build-01"}
    assert is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is None


PERFORMANCE = "1a2b3c4d-0000-4000-8000-000000000000"


def test_a_lineage_naming_its_performance_writes_it_and_validates() -> None:
    change = new_ulid()
    built = build(ACTORS[1], "runner", CommandCause(change), None, change, STAGES[1])
    data = Lineage(
        actor=built.actor,
        via=built.via,
        at=built.at,
        reason=None,
        change=change,
        cause=built.cause,
        vcs=built.vcs,
        stage=built.stage,
        performance=PERFORMANCE,
    ).to_data()
    assert data["performance"] == PERFORMANCE
    assert is_valid(data, "lineage.schema.json")
    assert lineage_problem(data) is None


def test_the_hand_written_check_names_a_malformed_performance() -> None:
    assert "performance" in (lineage_problem(lineage(performance="not-a-uuid")) or "")


def test_a_person_on_an_agent_is_refused_naming_the_actor() -> None:
    data = lineage(
        actor={"kind": "agent", "id": "tester", "source": "troupe", "person": {"kind": "none"}}
    )
    assert "actor: unexpected person" in (lineage_problem(data) or "")


def test_only_a_human_identity_maps_to_a_person() -> None:
    with pytest.raises(ValueError, match="only a human identity maps to a person"):
        Identity(kind="agent", id="tester", source="troupe", person=PersonMatch(None))


def test_a_handle_with_a_trailing_newline_is_refused() -> None:
    """Python's ``$`` matches before a final newline, so the jsonschema validator here accepts what
    the schema's ECMA pattern refuses: the hand-written check holds to the schema's meaning."""
    person = {"kind": "person", "handle": "ada\n"}
    data = lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": person})
    assert "actor.person.handle" in (lineage_problem(data) or "")


@pytest.mark.parametrize(
    ("person", "said"),
    [
        ({"kind": "person", "handle": "ada", "email": "a@b.c"}, "actor.person: unexpected email"),
        ({"kind": "person"}, "actor.person: missing handle"),
        ({"kind": "person", "handle": "Ada"}, "actor.person.handle must be a person's handle"),
        ({"kind": "none", "handle": "ada"}, "actor.person: none has only a kind"),
        ({"kind": "who"}, "actor.person.kind must be person or none"),
        ("ada", "actor.person must be an object, or left out when no people are configured"),
    ],
)
def test_a_refused_person_names_the_field_and_why(person: object, said: str) -> None:
    data = lineage(actor={"kind": "human", "id": "a@b.c", "source": "vcs", "person": person})
    assert lineage_problem(data) == said
