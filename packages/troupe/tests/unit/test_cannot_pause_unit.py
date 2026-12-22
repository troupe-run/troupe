"""actor.cannot-pause, as planning raises it: valid against the error schema, with its details
(runner-resume design D3, D12). Its command-line scenarios are in
integration/test_actor_cannot_pause.py."""

import dataclasses

import pytest

from protocol_schemas import check_error
from troupe.core import interim
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import plan


def _what(runner: str, tools: tuple[str, ...]) -> plan._What:
    return plan._What(
        actor="reviewer",
        runner=runner,
        options={},
        effect_check=m.NoEffectCheck(),
        character=None,
        config=(),
        workspace="worktree",
        tools=tools,
    )


@pytest.fixture
def cant_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    """Claude Code as a runner that can't resume: every runner troupe ships can now (#655), so
    the refusal is tested against a table patched to have one that can't."""
    entry = dataclasses.replace(interim.RUNNERS["claude-code"], resumes=False)
    monkeypatch.setitem(interim.RUNNERS, "claude-code", entry)


@pytest.mark.usefixtures("cant_resume")
@pytest.mark.parametrize(
    ("step", "details"),
    [
        (None, {"actor": "reviewer", "runner": "claude-code", "tools": ["wait", "wait-until"]}),
        (
            "review",
            {
                "actor": "reviewer",
                "runner": "claude-code",
                "tools": ["wait", "wait-until"],
                "step": "review",
            },
        ),
    ],
)
def test_an_actor_offered_tools_on_a_runner_that_cant_resume_is_refused_with_its_details(
    step: str | None, details: dict[str, object]
) -> None:
    with pytest.raises(TroupeError) as caught:
        plan._refuse_cannot_pause(_what("claude-code", ("wait", "wait-until")), step, "review")
    check_error(caught.value.to_data())
    assert caught.value.code == "actor.cannot-pause"
    assert caught.value.details == details


@pytest.mark.parametrize(
    ("runner", "tools"),
    [
        ("claude-code", ()),
        ("scripted", ("wait",)),
        ("claude-code", ("wait", "wait-until")),
        ("no-such-runner", ("wait",)),
    ],
    ids=[
        "offered nothing",
        "a runner that can resume",
        "claude code, which can resume",
        "a runner refused elsewhere",
    ],
)
def test_an_actor_that_can_run_as_planned_isnt_refused(runner: str, tools: tuple[str, ...]) -> None:
    plan._refuse_cannot_pause(_what(runner, tools))
