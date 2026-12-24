"""troupe perform on the command line, run in-process against a stand-in core: the request it
sends, the updates it shows while the run goes, what it prints at the end and its exit code, and
what Ctrl-C does (spec: cli; perform-status-logs design D10, D14; worktree-stage design D6;
unit-tests-cli-commands-config-init design D1-D3).

Each result and update is the protocol's own message, in the shapes the core returned for a
scripted actor's run in a git theatre (its startedBy made anonymous). The lines the CLI takes from
troupe.cli.render are built with it here; that module's tests pin their text. Its tests that start
a process, open a socket or use a git theatre are in integration/."""

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from cli_core_stand_in import StandIn, stand_in
from protocol_schemas import check_error
from runtesting import STAGE
from troupe.cli import commands
from troupe.cli.render import render_event
from troupe.core.client.messages import (
    LoggedEvent,
    NoticeUpdate,
    PerformanceStarted,
    PerformResult,
    Started,
)
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode

RUN_ID = "57468ead-167b-4c35-887e-1af08e16144c"
SHORT = "57468ead"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
BASE = "06e610bf0077235089a2da29b9fbc7fafd000c2a"
WORKTREE = f".troupe/local/worktrees/{RUN_ID}"
EMPTY = "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
DIFF = "sha256:2f743dfc4438f26e732e5e3af0a9c8b6d90289a70ea6983bd659db36e6bfef35"
PENDING = {
    "state": "pending",
    "diff": DIFF,
    "added": 1,
    "modified": 0,
    "deleted": 0,
    "leftOut": 0,
    "worktree": WORKTREE,
}
RUN: dict[str, Any] = {
    "runId": RUN_ID,
    "performanceId": PERFORMANCE,
    "step": "lead",
    "seq": 1,
    "actor": "lead",
    "startedBy": {"kind": "human", "id": "ada@example.com", "source": "vcs"},
    "runner": {"requested": "scripted", "reported": {"name": "scripted", "version": "0.2.0"}},
    "stage": STAGE,
    "effectCheck": {"kind": "files", "paths": ["AUDITION.md"]},
    "workspace": {
        "kind": "worktree",
        "path": WORKTREE,
        "base": BASE,
        "dirty": False,
        "clones": ["clonefile"],
    },
    "state": "ended",
    "outcome": "succeeded",
    "audit": {"outside": []},
    "events": 2,
    "startedAt": "2026-11-26T06:56:23.444Z",
    "endedAt": "2026-11-26T06:56:24.216Z",
    "transcript": EMPTY,
    "transcriptFormat": "native",
    "stderr": EMPTY,
    "changes": PENDING,
}
EVENTS: list[dict[str, Any]] = [
    {
        "kind": "event",
        "runId": RUN_ID,
        "seq": 0,
        "at": "2026-11-26T06:56:23.949Z",
        "event": {
            "type": "init",
            "runId": RUN_ID,
            "seq": 0,
            "runner": {"name": "scripted", "version": "0.2.0"},
            "tools": ["Write"],
            "effects": "checked",
        },
    },
    {
        "kind": "event",
        "runId": RUN_ID,
        "seq": 1,
        "at": "2026-11-26T06:56:23.951Z",
        "event": {
            "type": "result",
            "runId": RUN_ID,
            "seq": 1,
            "status": "ok",
            "message": "wrote AUDITION.md",
        },
    },
]
UNSEEN = {
    "code": "workspace.uncommitted-unseen",
    "problem": "1 path(s) differ from HEAD (06e610bf0077), and the run won't see them: it works "
    "in its own worktree, made from HEAD. Accepting its changes may conflict with yours.",
    "fix": "Commit or stash your changes first if the run needs them. Otherwise, nothing to do.",
    "details": {"count": 1, "paths": ["AUDITION.md"], "base": BASE},
}
REHEARSAL: dict[str, Any] = {
    "actor": "lead",
    "runner": "scripted",
    "stage": STAGE,
    "effectCheck": {"kind": "files", "paths": ["AUDITION.md", "NOTES.md"]},
    "effects": {"write": ["AUDITION.md"], "delete": ["old/**"], "move": []},
    "config": [
        "sha256:c09e93145426ec0623c07e0ac8105d659ed857780d145469161d82e501eb7f7d",
        "sha256:" + "1" * 64,
    ],
    "direction": {
        "hash": "sha256:4cd0e21a9a0795a14ec9aa5f0e7d1abff0492565770e43eafdf1e3e8afed1f33",
        "length": 2,
    },
    "workspace": {"kind": "worktree", "base": BASE},
}
WOULD = [
    "would perform lead",
    "  runner: scripted",
    "  stage: local, effects unenforced",
    "  effect check: AUDITION.md, NOTES.md",
    "  effects: write AUDITION.md; delete old/**",
    "  character: none",
    "  direction: 2 characters, "
    "sha256:4cd0e21a9a0795a14ec9aa5f0e7d1abff0492565770e43eafdf1e3e8afed1f33",
    "  config: sha256:c09e93145426ec0623c07e0ac8105d659ed857780d145469161d82e501eb7f7d, "
    f"sha256:{'1' * 64}",
    f"  workspace: its own worktree, made at {BASE}",
    "Rehearsal: nothing was started or recorded.",
]
ENDS = {"ends": "failed"}


def _exits(done: dict[str, Any]) -> dict[str, Any]:
    """A rehearsed step's exits: ``done`` going where it says, failed ending the performance
    failed and timeout ending it timed-out, as a start records them (step-exits design D11)."""
    return {"done": done, "failed": ENDS, "timeout": {"ends": "timed-out"}}


STARTING = (
    f"troupe: run {RUN_ID} starting; follow it from another terminal with "
    f"`troupe logs {SHORT} --follow`"
)
IN_WORKTREE = (
    f"troupe: run {SHORT} works in its own worktree, {WORKTREE}; your files change only when "
    "the flow's work lands."
)


def _in_theatre(**fields: Any) -> PerformResult:  # noqa: ANN401
    return _run(workspace={"kind": "theatre"}, changes=None, **fields)


def _run(**fields: Any) -> PerformResult:  # noqa: ANN401
    run = {**copy.deepcopy(RUN), **fields}
    for name in [name for name, value in fields.items() if value is None]:
        del run[name]
    return PerformResult.from_data({"run": run})


def _started(*, worktree: bool = True, steps: int = 1, visit: int = 1) -> Started:
    data = {
        "kind": "started",
        "runId": RUN_ID,
        "performanceId": PERFORMANCE,
        "step": "lead",
        "seq": visit,
        "visit": visit,
        "steps": steps,
        "actor": "lead",
    }
    return Started.from_data({**data, "worktree": WORKTREE} if worktree else data)


def _events() -> list[LoggedEvent]:
    return [LoggedEvent.from_data(event) for event in EVENTS]


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def test_perform_sends_the_actor_and_direction(core: StandIn) -> None:
    core.reply("perform", _run())
    core.run("perform", "lead", "--direction", "go")
    assert core.requests == [("perform", {"actor": "lead", "direction": "go"})]


def test_perform_sends_its_timeout_as_given_for_the_core_to_check(core: StandIn) -> None:
    # spec: run-limits, "Perform's timeout is a parameter of the command"; run-limits design D4
    core.reply("perform", _run())
    core.run("perform", "lead", "--timeout", "3hours")
    assert core.requests == [("perform", {"actor": "lead", "timeout": "3hours"})]


def test_perform_without_a_direction_sends_none(core: StandIn) -> None:
    core.reply("perform", _run())
    core.run("perform", "lead")
    assert core.requests == [("perform", {"actor": "lead"})]


# spec: step-references, "Perform takes a flow's inputs by name"; step-references design D4


def test_perform_sends_a_flows_inputs_as_given_split_at_the_first_equals(core: StandIn) -> None:
    core.reply("perform", _run())
    core.run("perform", "release", "--input", "pr=12", "--input", "note=a=b")
    assert core.requests == [
        ("perform", {"actor": "release", "inputs": {"pr": "12", "note": "a=b"}})
    ]


def test_perform_sends_a_name_given_more_than_once_as_its_values_in_order(core: StandIn) -> None:
    core.reply("perform", _run())
    core.run("perform", "release", "--input", "areas=docs", "--input", "areas=cli")
    assert core.requests == [
        ("perform", {"actor": "release", "inputs": {"areas": ["docs", "cli"]}})
    ]


def test_an_input_with_no_equals_is_refused_by_position_without_repeating_it(
    core: StandIn,
) -> None:
    ran = core.run("perform", "release", "--input", "pr=12", "--input", "sk-secret")
    assert ran.code == ExitCode.USAGE
    assert core.requests == []
    shown = "\n".join(ran.err)
    assert "--input 2 gives no value" in shown
    assert "sk-secret" not in shown


def test_an_input_with_no_equals_is_a_usage_error_whose_details_hold_no_value() -> None:
    with pytest.raises(TroupeError) as caught:
        commands._inputs(["pr=12", "sk-secret"])
    data = caught.value.to_data()
    check_error(data)
    assert data["code"] == "usage.invalid-value"
    assert data["details"] == {"command": "perform", "argument": "--input 2"}
    assert "sk-secret" not in json.dumps(data)


def test_a_succeeded_worktree_run_shows_its_updates_then_how_to_settle_it(core: StandIn) -> None:
    core.reply("perform", _run(), _started(), *_events())
    ran = core.run("perform", "lead", "--direction", "go")
    assert ran.code == ExitCode.OK
    assert ran.out == [f"performance {PERFORMANCE}: run {RUN_ID} succeeded"]
    assert ran.err == [
        STARTING,
        IN_WORKTREE,
        render_event(EVENTS[0]),
        render_event(EVENTS[1]),
        f"troupe: run {SHORT}'s changes are in its worktree, {WORKTREE}, not yet in your files. "
        f"See them with `troupe diff {SHORT}`, then `troupe accept {SHORT}` or "
        f"`troupe discard {SHORT}`.",
    ]


def test_a_run_in_the_theatre_names_no_worktree_and_no_next_step(core: StandIn) -> None:
    core.reply("perform", _in_theatre(), _started(worktree=False))
    ran = core.run("perform", "lead")
    assert ran.err == [STARTING]
    assert ran.out == [f"performance {PERFORMANCE}: run {RUN_ID} succeeded"]


def test_a_notice_sent_while_the_run_goes_is_shown_on_standard_error(core: StandIn) -> None:
    notice = NoticeUpdate.from_data({"kind": "notice", "notice": UNSEEN})
    core.reply("perform", _run(), notice, _started())
    ran = core.run("perform", "lead")
    assert ran.err[:3] == [f"troupe: {UNSEEN['problem']}", f"  fix: {UNSEEN['fix']}", STARTING]


def test_a_steps_second_visit_is_named_in_its_progress_line(core: StandIn) -> None:
    # spec: flows, "Progress round a loop" (step-loops design D6)
    core.reply("perform", _in_theatre(), _started(worktree=False, steps=2, visit=2))
    ran = core.run("perform", "lead")
    assert ran.err[0] == (
        f"troupe: step lead (visit 2): run {RUN_ID} starting; follow it from another terminal "
        f"with `troupe logs {SHORT} --follow`"
    )


def test_a_one_step_flows_second_visit_is_named_too(core: StandIn) -> None:
    # A one-step flow round its own loop names its step and visit from its second run (#931).
    core.reply("perform", _in_theatre(), _started(worktree=False, steps=1, visit=2))
    ran = core.run("perform", "lead")
    assert ran.err[0].startswith(f"troupe: step lead (visit 2): run {RUN_ID} starting")


def test_a_first_visit_names_no_visit(core: StandIn) -> None:
    core.reply("perform", _in_theatre(), _started(worktree=False, steps=2))
    ran = core.run("perform", "lead")
    assert ran.err[0].startswith(f"troupe: step lead: run {RUN_ID} starting")


def test_a_visit_limit_stop_is_said_on_standard_error(core: StandIn) -> None:
    # spec: step-visits, "Said on standard error" (step-loops design D2)
    from troupe.core.runs.visit_limits import VisitLimit, VisitStop

    stop = VisitStop("write", 11, VisitLimit(10, "env"), "amend").notice(
        "review", "post", PERFORMANCE
    )
    notice = NoticeUpdate.from_data({"kind": "notice", "notice": stop.to_data()})
    core.reply("perform", _in_theatre(), notice)
    ran = core.run("perform", "lead")
    assert ran.err[:2] == [
        "troupe: Step review chose its exit amend, which goes to step write, but write has already "
        "run 10 times in this performance, its visit limit (set by TROUPE_SETTING_STEP_VISITS). "
        "So write doesn't run again, and review takes its failed exit instead (reason "
        "visit-limit).",
        "  fix: To let write run more times, raise TROUPE_SETTING_STEP_VISITS, the most times any "
        "step may run in one performance, where you run troupe perform: for example, export "
        "TROUPE_SETTING_STEP_VISITS=20. To send the work somewhere else when the limit stops the "
        "loop, route review's failed exit: troupe config set flows.post.steps.review.next.failed "
        f"<step, discard or stop>. troupe status {PERFORMANCE[:8]} shows where the performance "
        "is now.",
    ]


def test_a_run_that_changed_nothing_says_discarding_removes_its_worktree(core: StandIn) -> None:
    changes = {"state": "none", "worktree": WORKTREE}
    core.reply("perform", _run(changes=changes))
    ran = core.run("perform", "lead")
    assert ran.err == [
        f"troupe: run {SHORT} changed nothing. `troupe discard {SHORT}` removes its worktree, "
        f"{WORKTREE}."
    ]


def test_a_run_whose_changes_werent_captured_says_where_to_look(core: StandIn) -> None:
    changes = {"state": "uncaptured", "worktree": WORKTREE}
    core.reply("perform", _run(changes=changes))
    ran = core.run("perform", "lead")
    assert ran.err == [
        f"troupe: run {SHORT}'s changes weren't captured. Look at what it wrote in {WORKTREE}, "
        f"then `troupe discard {SHORT}`."
    ]


def test_a_cancelled_run_says_so_and_exits_cancelled(core: StandIn) -> None:
    core.reply("perform", _in_theatre(outcome="cancelled"))
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.CANCELLED
    assert ran.out == []
    assert ran.err == [f"troupe: run {RUN_ID} was cancelled."]


@pytest.mark.parametrize(
    ("outcome", "error"),
    [
        ("failed", {"code": "run.authentication", "problem": "It stopped.", "fix": "Log in."}),
        (
            "timed-out",
            {
                "code": "run.timeout",
                "problem": "It stopped.",
                "fix": "Log in.",
                "details": {"limitSeconds": 600, "source": "default"},
            },
        ),
    ],
)
def test_a_run_that_didnt_succeed_shows_its_error_and_outcome_and_fails(
    core: StandIn, outcome: str, error: dict[str, Any]
) -> None:
    core.reply("perform", _in_theatre(outcome=outcome, error=error))
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.FAILURE
    assert ran.out == []
    assert ran.err == [
        "troupe: It stopped.",
        "  fix: Log in.",
        f"  run: {RUN_ID} ({outcome})",
    ]


def test_a_rehearsal_says_what_would_run_and_would_change(core: StandIn) -> None:
    core.reply("perform", PerformResult.from_data({"rehearsal": REHEARSAL}))
    ran = core.run("perform", "lead", "--direction", "go", "--rehearse")
    assert core.requests == [("perform", {"actor": "lead", "direction": "go", "rehearse": True})]
    assert ran.code == ExitCode.WOULD_CHANGE
    assert ran.out == WOULD
    assert ran.stderr == ""


def test_a_flows_rehearsal_shows_every_step_as_its_run_would_start(core: StandIn) -> None:
    first = {
        **REHEARSAL,
        "step": "lead",
        "next": "reviewer",
        "exits": _exits({"step": "reviewer"}),
        "visits": {"limit": 3, "source": "step"},
    }
    second = {
        **REHEARSAL,
        "step": "reviewer",
        "exits": _exits({"lands": True}),
        "visits": {"limit": 5, "source": "env"},
        "actor": "reviewer",
    }
    rehearsal = {**first, "flow": "review", "start": "lead", "steps": [first, second]}
    core.reply("perform", PerformResult.from_data({"rehearsal": rehearsal}))
    ran = core.run("perform", "review", "--rehearse")
    assert ran.code == ExitCode.WOULD_CHANGE
    block = WOULD[1:-1]
    assert ran.out == [
        "would perform the flow review, 2 steps",
        "start: lead",
        "step lead: would perform lead",
        *["  " + line for line in block],
        "  exits: done → reviewer, failed → ends failed, timeout → ends timed-out",
        "  visits: at most 3 runs in one performance (set by the step's visits)",
        "step reviewer: would perform reviewer",
        *["  " + line for line in block],
        "  exits: done → land, failed → ends failed, timeout → ends timed-out",
        "  visits: at most 5 runs in one performance (set by TROUPE_SETTING_STEP_VISITS)",
        "Rehearsal: nothing was started or recorded.",
    ]


def test_a_rehearsed_tool_step_shows_a_step_output_reference_as_what_it_names(
    core: StandIn,
) -> None:
    # spec: step-references, "A reference is resolved when its step starts" (design D7)
    first = {
        "step": "first",
        "next": "wait",
        "exits": _exits({"step": "wait"}),
        "visits": {"limit": 10, "source": "default"},
        "tool": {"name": "wait", "inputs": {"for": {"type": "duration", "value": 600}}},
    }
    second = {
        "step": "wait",
        "exits": _exits({"lands": True}),
        "visits": {"limit": 10, "source": "default"},
        "tool": {"name": "wait", "inputs": {}},
        "references": {"for": {"step": "first", "output": "for"}},
    }
    rehearsal = {**first, "flow": "release", "start": "first", "steps": [first, second]}
    core.reply("perform", PerformResult.from_data({"rehearsal": rehearsal}))
    ran = core.run("perform", "release", "--rehearse")
    assert ran.code == ExitCode.WOULD_CHANGE
    assert ran.out == [
        "would perform the flow release, 2 steps",
        "start: first",
        "step first: would run the tool wait (for 10m)",
        "  exits: done → wait, failed → ends failed, timeout → ends timed-out",
        "  visits: at most 10 runs in one performance (troupe's default)",
        "step wait: would run the tool wait (for from step first's for)",
        "  exits: done → land, failed → ends failed, timeout → ends timed-out",
        "  visits: at most 10 runs in one performance (troupe's default)",
        "Rehearsal: nothing was started or recorded.",
    ]


@pytest.mark.parametrize(
    ("label", "rehearsal"),
    [
        (
            "references on an actor's rehearsal",
            {**REHEARSAL, "references": {"for": {"step": "first", "output": "for"}}},
        ),
        ("no references", {"tool": {"name": "wait", "inputs": {}}, "references": {}}),
        (
            "a reference naming no step",
            {"tool": {"name": "wait", "inputs": {}}, "references": {"for": {"output": "for"}}},
        ),
    ],
)
def test_a_rehearsals_references_breaking_their_form_are_refused(
    label: str, rehearsal: dict[str, Any]
) -> None:
    del label
    with pytest.raises(ValueError, match=r"references|step"):
        PerformResult.from_data({"rehearsal": rehearsal})


def test_a_rehearsal_in_the_theatre_with_no_check_or_effects_and_a_runtime(
    core: StandIn,
) -> None:
    rehearsal = {
        **REHEARSAL,
        "effectCheck": {"kind": "none"},
        "effects": {"write": [], "delete": [], "move": []},
        "character": {"hash": EMPTY, "length": 120},
        "workspace": {"kind": "theatre"},
        "runtime": {"name": "ollama", "endpoint": {"value": "http://x", "source": "default"}},
    }
    del rehearsal["direction"]
    core.reply("perform", PerformResult.from_data({"rehearsal": rehearsal}))
    ran = core.run("perform", "lead", "--rehearse")
    assert ran.out[3:9] == [
        "  effect check: no effect check",
        "  effects: none declared, so the actor is read-only",
        f"  character: 120 characters, {EMPTY}",
        "  direction: none",
        WOULD[7],
        "  workspace: the theatre",
    ]
    assert ran.out[9].startswith("  runtime ollama")
    assert ran.out[-1] == "Rehearsal: nothing was started or recorded."


def test_effects_are_listed_write_delete_then_move() -> None:
    from troupe.cli.commands import _effects

    effects = {"move": ["c"], "delete": ["b", "d"], "write": ["a"]}
    assert _effects(effects) == "write a; delete b, d; move c"


def test_ctrl_c_asks_the_run_to_cancel_and_says_how_it_will_stop(core: StandIn) -> None:
    core.reply("perform", _in_theatre(outcome="cancelled"), _started(), presses=1)
    ran = core.run("perform", "lead")
    assert ran.logged == ()  # no error from the Ctrl-C handler
    assert core.calls[0].session.cancel.requested
    assert ran.err == [
        STARTING,
        IN_WORKTREE,
        "troupe: Cancelling the run: the runner has been asked to stop, and will be stopped if it "
        "doesn't within its grace period.",
        "  fix: Wait: troupe records how the run ended before it exits, so the run isn't left "
        "unrecorded.",
        f"troupe: run {RUN_ID} was cancelled.",
    ]
    assert ran.code == ExitCode.CANCELLED


def test_a_second_ctrl_c_says_troupe_is_already_cancelling(core: StandIn) -> None:
    core.reply("perform", _in_theatre(outcome="cancelled"), presses=2)
    ran = core.run("perform", "lead")
    assert ran.logged == ()  # no error from the Ctrl-C handler
    assert ran.err[2] == (
        "troupe: Cancelling the run: the runner has been asked to stop, and will be stopped if it "
        "doesn't within its grace period. troupe is already cancelling it."
    )
    assert ran.err[0] == ran.err[2].removesuffix(" troupe is already cancelling it.")


def test_the_run_starts_in_a_session_for_the_theatre_found_from_here(
    core: StandIn, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    below = tmp_path / "src" / "deep"
    below.mkdir(parents=True)
    monkeypatch.chdir(below)
    core.reply("perform", _run())
    core.run("perform", "lead")
    (call,) = core.calls
    assert call.session.theatre == tmp_path.resolve()
    assert dict(call.session.env) == dict(os.environ)
    assert not call.session.cancel.requested


# Requirement: Perform says where a worktree run works and what became of its work (spec: cli)
# Requirement: Perform says a landing conflict waits, and why it exits 4 (spec: cli)
# Requirement: Perform's exit code follows how the performance ended (spec: performances)

AT = "2026-11-26T06:56:25.000Z"
CONFLICTED = {
    **PENDING,
    "state": "conflicted",
    "conflict": {"files": ["src/a.txt"], "role": "director", "at": AT},
}
P8 = PERFORMANCE[:8]


def test_a_run_whose_work_landed_names_the_files_and_exits_0(core: StandIn) -> None:
    kept = {
        **{k: v for k, v in PENDING.items() if k != "worktree"},
        "state": "accepted",
        "settledAt": AT,
        "files": ["AUDITION.md"],
    }
    landing = {"outcome": "clean", "at": AT}
    core.reply("perform", _run(changes=kept, landing=landing), _started())
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.OK
    assert ran.out == [f"performance {PERFORMANCE}: run {RUN_ID} succeeded"]
    assert ran.err[-1] == f"troupe: run {SHORT}'s changes landed, unstaged: AUDITION.md."


def test_a_landing_that_conflicts_names_the_files_both_settles_and_exits_4(
    core: StandIn,
) -> None:
    landing = {"outcome": "conflict", "files": ["src/a.txt"], "at": AT}
    core.reply("perform", _run(changes=CONFLICTED, landing=landing), _started())
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.WAITING
    assert int(ran.code) == 4
    assert ran.out == [f"performance {PERFORMANCE}: run {RUN_ID} succeeded"]
    assert ran.err[-2:] == [
        f"performance {PERFORMANCE}: the landing conflicts in src/a.txt: troupe accept {P8} "
        f"once it applies, or troupe discard {P8}",
        f"troupe: exit 4 means waiting, not failure. The work is in its worktree, {WORKTREE}: "
        f"see it with `troupe diff {P8}`.",
    ]


def test_a_landing_conflict_names_directors_holders_when_people_are_configured(
    core: StandIn,
) -> None:
    # spec: status-and-logs, "Perform names the holders of the role it waits for"
    landing = {"outcome": "conflict", "files": ["src/a.txt"], "at": AT}
    result = _run(changes=CONFLICTED, landing=landing).to_data()
    result["waits"] = {"role": "director", "holders": ["sam"], "yours": False}
    result["you"] = "ada"
    core.reply("perform", PerformResult.from_data(result), _started())
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.WAITING
    assert ran.err[-2].startswith(
        f"performance {PERFORMANCE}: the landing conflicts in src/a.txt, for director (held by "
        "sam): "
    )


@pytest.mark.parametrize(
    ("passing", "shown"),
    [
        pytest.param(
            {
                "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
                "source": "actor",
                "setBy": "actors.lead.env",
                "unset": ["GITHUB_TOKEN"],
                "runner": [],
                "unmasked": [],
            },
            "  env: VIRTUAL_ENV, GITHUB_TOKEN (actors.lead.env); not set here: GITHUB_TOKEN",
            id="a list, one unset",
        ),
        pytest.param(
            {
                "names": ["CI", "GITHUB_TOKEN"],
                "source": "theatre",
                "setBy": "theatre.env",
                "unset": [],
                "runner": [],
                "unmasked": ["CI"],
            },
            "  env: CI, GITHUB_TOKEN (theatre.env); unmasked: CI",
            id="one unmasked",
        ),
        pytest.param(
            {"names": [], "source": "default", "unset": [], "runner": [], "unmasked": []},
            "  env: none passed through",
            id="the default",
        ),
        pytest.param(
            {
                "names": [],
                "source": "actor",
                "setBy": "actors.lead.env",
                "unset": [],
                "runner": [],
                "unmasked": [],
            },
            "  env: none passed through (actors.lead.env)",
            id="an actor's empty list",
        ),
    ],
)
def test_a_rehearsal_shows_the_variables_it_would_pass_through_by_name(
    core: StandIn, passing: dict[str, Any], shown: str
) -> None:
    core.reply(
        "perform", PerformResult.from_data({"rehearsal": {**REHEARSAL, "passthrough": passing}})
    )
    ran = core.run("perform", "lead", "--rehearse")
    assert shown in ran.out


def test_a_performance_is_named_before_its_run_on_standard_error(core: StandIn) -> None:
    started = PerformanceStarted.from_data(
        {
            "kind": "performance-started",
            "performanceId": PERFORMANCE,
            "performed": {"kind": "actor", "name": "lead"},
            "steps": 1,
        }
    )
    core.reply("perform", _in_theatre(), started, _started(worktree=False))
    ran = core.run("perform", "lead")
    assert ran.err == [f"troupe: performance {PERFORMANCE} (lead) starting", STARTING]
    assert ran.out == [f"performance {PERFORMANCE}: run {RUN_ID} succeeded"]


def test_a_flows_performance_names_its_steps_and_each_step_by_its_id(
    core: StandIn,
) -> None:
    started = PerformanceStarted.from_data(
        {
            "kind": "performance-started",
            "performanceId": PERFORMANCE,
            "performed": {"kind": "flow", "name": "review"},
            "steps": 3,
        }
    )
    step = Started.from_data(
        {
            "kind": "started",
            "runId": RUN_ID,
            "performanceId": PERFORMANCE,
            "step": "check",
            "seq": 2,
            "visit": 1,
            "steps": 3,
            "actor": "reviewer",
        }
    )
    core.reply("perform", _in_theatre(), started, step)
    ran = core.run("perform", "review")
    assert ran.err == [
        f"troupe: performance {PERFORMANCE} (review, 3 steps) starting",
        f"troupe: step check: run {RUN_ID} starting; follow it from another terminal "
        f"with `troupe logs {SHORT} --follow`",
    ]


# Requirement: troupe approve and troupe reject say what replaced them (spec: cli)


@pytest.mark.parametrize("command", ["approve", "reject"])
@pytest.mark.parametrize(
    "extra", [[], ["p2"], ["p2", "--reason", "fine", "--rehearse", "--override"]]
)
def test_a_removed_command_is_refused_with_what_replaced_it_sending_nothing(
    core: StandIn, command: str, extra: list[str]
) -> None:
    ran = core.run(command, *extra)
    assert ran.code == ExitCode.USAGE
    assert int(ran.code) == 2
    assert core.requests == []
    assert any(f"troupe {command} went in 0.8.0" in line for line in ran.err)


def test_a_flow_that_stops_says_to_settle_it_through_its_performance(core: StandIn) -> None:
    started = PerformanceStarted.from_data(
        {
            "kind": "performance-started",
            "performanceId": PERFORMANCE,
            "performed": {"kind": "flow", "name": "review"},
            "steps": 2,
        }
    )
    error = {"code": "run.failed", "problem": "It failed.", "fix": "Look at its log."}
    core.reply(
        "perform",
        _run(outcome="failed", error=error, changes=PENDING, performanceId=PERFORMANCE),
        started,
        _started(steps=2),
    )
    ran = core.run("perform", "review")
    assert ran.code == ExitCode.FAILURE
    hint = next(line for line in ran.err if "not yet in your files" in line)
    assert f"`troupe accept {PERFORMANCE[:8]}` or `troupe discard {PERFORMANCE[:8]}`" in hint
    # The flow's work so far is what accept keeps, so diff shows it (#553 deep review, nit).
    assert f"`troupe diff {PERFORMANCE[:8]}`" in hint


# The same requirement, for a performance that failed though its run succeeded (owner, 2026-11-29)


def _failed_performance(steps: int) -> dict[str, Any]:
    return {
        "performanceId": PERFORMANCE,
        "performed": {"kind": "flow" if steps > 1 else "actor", "name": "lead"},
        "steps": steps,
        "state": "ended",
        "outcome": "failed",
        "step": "lead",
        "seq": 1,
        "runs": [RUN_ID],
    }


@pytest.mark.parametrize("steps", [1, 3], ids=["a single run", "a flow's step"])
def test_a_run_that_succeeded_in_a_failed_performance_exits_1_saying_why(
    core: StandIn, steps: int
) -> None:
    uncaptured = {
        "state": "uncaptured",
        "worktree": WORKTREE,
        "error": {"code": "vcs.failed", "problem": "git diff failed.", "fix": "f"},
    }
    run = _run(changes=uncaptured, performanceId=PERFORMANCE).to_data()["run"]
    result = PerformResult.from_data({"run": run, "performance": _failed_performance(steps)})
    core.reply("perform", result, _started())
    ran = core.run("perform", "lead")
    assert ran.code == ExitCode.FAILURE
    assert ran.out == [
        f"performance {PERFORMANCE}: run {RUN_ID} succeeded, but its changes couldn't be "
        "captured: performance failed"
    ]


def test_a_flow_cancelled_between_steps_exits_130_and_says_how_to_settle_it(core: StandIn) -> None:
    performance = {
        **_failed_performance(2),
        "outcome": "cancelled",
        "settle": ["accept", "discard"],  # its work so far waits (core's summary says so)
    }
    run = _in_theatre(performanceId=PERFORMANCE).to_data()["run"]
    core.reply("perform", PerformResult.from_data({"run": run, "performance": performance}))
    ran = core.run("perform", "review")
    assert ran.code == ExitCode.CANCELLED
    assert ran.err[-1] == (
        f"troupe: performance {PERFORMANCE} was cancelled after step lead; its work so far waits "
        f"for `troupe accept {PERFORMANCE[:8]}` or `troupe discard {PERFORMANCE[:8]}`."
    )


# A step's exit that ends the performance: perform names only what settles it, as status does
# (step-exits design D7, D10; #909 review).

_P = "3f2a9c1e-0000-4000-8000-000000000000"


@pytest.mark.parametrize(
    ("outcome", "settle", "said"),
    [
        (
            "timed-out",
            ["accept", "discard"],
            "3f2a9c1e timed out at step wait: its work is held, and troupe accept 3f2a9c1e or "
            "troupe discard 3f2a9c1e settles it",
        ),
        (
            "timed-out",
            ["discard"],
            "3f2a9c1e timed out at step wait: troupe discard 3f2a9c1e settles it",
        ),
        ("timed-out", [], "3f2a9c1e timed out at step wait, with nothing to do"),
        (
            "stopped",
            ["accept", "discard"],
            "3f2a9c1e stopped at step wait (exit hold): troupe accept 3f2a9c1e or troupe discard "
            "3f2a9c1e",
        ),
        ("stopped", [], "3f2a9c1e stopped at step wait (exit hold), with nothing to do"),
    ],
)
def test_an_exit_that_ends_the_performance_names_only_what_settles_it(
    outcome: str, settle: list[str], said: str, capsys: pytest.CaptureFixture[str]
) -> None:

    run = {"performanceId": _P, "step": "wait", "exit": {"exit": "hold"}}
    performance = {"outcome": outcome, "settle": settle}
    assert commands._ended_at(run, performance, sys.stdout)
    assert capsys.readouterr().out == said + "\n"
