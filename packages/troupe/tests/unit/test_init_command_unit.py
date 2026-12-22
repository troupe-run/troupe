"""troupe init in the core, in this process: over a theatre with the files version control,
opened by name as troupe opens git, and a stand-in for the runner's warm-up, so nothing starts
(spec: init, config, client-protocol; init-and-audition design D1-D3, D8; in-process-runner
design D4).

The same command against a git theatre, through the CLI, is in integration/test_init.py; the
auditions' config is checked in test_init_unit.py."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from storetesting import ADA, files_service
from troupe.core import defaults
from troupe.core import init as init_module
from troupe.core.audition import DIRECTION, REVIEWER_DIRECTION
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.config.commands import record_change
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.policy import ALLOW_UNENFORCED_LOCAL_STAGE, env_name
from troupe.core.runners.warm_up import warming
from troupe.core.theatre import refuse_existing
from troupe.core.vcs import Vcs, load_vcs
from troupe_plugin_sdk.messages import Message

BEA = {"TROUPE_ACTOR": "human:bea@example.com"}
GIT_FILES = [
    m.FileAction(path=".troupe/.gitignore", action="write", reason="made by troupe init"),
    m.FileAction(path=".troupe/.gitattributes", action="write", reason="made by troupe init"),
]
ALLOWED = {env_name(ALLOW_UNENFORCED_LOCAL_STAGE): "true"}
WARMED = Notice(
    "runner.warmed-up",
    problem="The engine is ready.",
    fix="Nothing to do.",
    details={"runner": "mistralrs", "seconds": 1.5},
)


class WarmUp:
    """A stand-in for troupe.core.runners.warm_up.warm_up: records each call, starts nothing."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Path, dict[str, str]]] = []
        self.notices: list[Notice] = []

    def __call__(self, runner: str, cwd: Path, env: dict[str, str]) -> list[Notice]:
        self.calls.append((runner, cwd, dict(env)))
        return list(self.notices)


class Checked:
    """The version controls init loads, and whether each checked its repository."""

    def __init__(self) -> None:
        self.loaded: list[tuple[str, Path]] = []
        self.checked = 0


@pytest.fixture
def warm(monkeypatch: pytest.MonkeyPatch) -> WarmUp:
    stand_in = WarmUp()
    monkeypatch.setattr(init_module, "warm_up", stand_in)
    return stand_in


@pytest.fixture
def checked(monkeypatch: pytest.MonkeyPatch) -> Checked:
    """The files version control by name, as troupe opens git (design D1), each load recorded."""
    monkeypatch.setattr(defaults, "VCS", "files")
    seen = Checked()
    real = load_vcs

    def load(name: str, theatre: Path) -> Vcs:
        seen.loaded.append((name, Path(theatre)))
        vcs = real(name, theatre)
        check = vcs.check_repository

        def check_repository() -> None:
            seen.checked += 1
            check()

        vcs.check_repository = check_repository  # type: ignore[method-assign]
        return vcs

    monkeypatch.setattr(init_module, "load_vcs", load)
    return seen


@pytest.fixture
def repo(tmp_path: Path, checked: Checked, warm: WarmUp) -> Path:
    del checked, warm
    made = tmp_path / "repo"
    made.mkdir()
    return made


def _init(
    theatre: Path,
    runner: str | None = None,
    *,
    audition: bool = True,
    rehearse: bool | None = None,
    env: dict[str, str] | None = None,
    sent: list[Message] | None = None,
    handler: Callable[..., Any] = init_module.init,
) -> m.InitResult:
    request = m.InitRequest(
        audition=m.InitAudition(runner=runner) if audition else None, rehearse=rehearse
    )
    session = Session(theatre=theatre, env=dict(env or ADA))
    result = asyncio.run(handler(request, session, (sent if sent is not None else []).append))
    assert isinstance(result, m.InitResult)
    return result


def _made(theatre: Path) -> list[str]:
    return sorted(p.relative_to(theatre).as_posix() for p in theatre.rglob("*"))


def _refusal(theatre: Path, **kwargs: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        _init(theatre, **kwargs)
    return caught.value


# A bare theatre


def test_init_with_no_audition_makes_only_the_git_files(repo: Path, warm: WarmUp) -> None:
    result = _init(repo, audition=False)
    assert result == m.InitResult(
        rehearsed=False, files=GIT_FILES, entries=[], steps=[], notices=[]
    )
    assert result.actors is None
    assert result.flow is None
    assert result.change is None
    assert _made(repo) == [".troupe", ".troupe/.gitattributes", ".troupe/.gitignore"]
    assert b"local/" in (repo / ".troupe" / ".gitignore").read_bytes()
    assert warm.calls == []


def test_a_rehearsed_init_with_no_audition_makes_nothing(repo: Path) -> None:
    result = _init(repo, audition=False, rehearse=True)
    assert result == m.InitResult(rehearsed=True, files=GIT_FILES, entries=[], steps=[], notices=[])
    assert _made(repo) == []


def test_init_checks_the_repository_with_the_default_version_control(
    repo: Path, checked: Checked
) -> None:
    _init(repo, audition=False)
    assert checked.loaded == [("files", repo)]
    assert checked.checked == 1


def test_init_makes_the_theatre_at_the_sessions_directory_made_absolute(
    repo: Path, checked: Checked, warm: WarmUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo.parent)
    _init(Path("repo"), "scripted", env=ADA | ALLOWED)
    assert checked.loaded == [("files", repo)]
    assert [call[1] for call in warm.calls] == [repo]
    assert (repo / ".troupe" / "actors" / "lead.yaml").is_file()


# Refused before anything is made


def test_init_is_refused_where_a_theatre_already_is(repo: Path, checked: Checked) -> None:
    (repo / ".troupe").mkdir()
    refused = _refusal(repo, runner="scripted")
    assert refused.code == "theatre.exists"
    assert checked.loaded == []
    assert _made(repo) == [".troupe"]


def test_init_is_refused_below_a_theatre(repo: Path) -> None:
    (repo / ".troupe").mkdir()
    below = repo / "sub"
    below.mkdir()
    assert _refusal(below, audition=False).code == "theatre.exists"
    assert _made(below) == []


def test_a_theatre_made_while_init_checks_is_refused_as_one_already_there(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = refuse_existing
    calls: list[Path] = []

    def refuse_then_race(directory: Path) -> None:
        calls.append(directory)
        real(directory)
        if len(calls) == 1:
            (directory / ".troupe").mkdir()  # another init, between the check and the mkdir

    monkeypatch.setattr(init_module, "refuse_existing", refuse_then_race)
    refused = _refusal(repo, runner="scripted")
    assert refused.code == "theatre.exists"
    assert calls == [repo, repo]
    assert _made(repo) == [".troupe"]


def test_an_unknown_runner_is_refused_before_anything_is_made(repo: Path) -> None:
    assert _refusal(repo, runner="nobody").code == "runner.unknown"
    assert _made(repo) == []


def test_a_bare_theatre_needs_nobody_identified(repo: Path) -> None:
    result = _init(repo, audition=False, env={"TROUPE_ACTOR": "not an actor"})
    assert result.files == GIT_FILES


def test_nobody_identified_is_refused_before_anything_is_made(repo: Path) -> None:
    refused = _refusal(repo, runner="scripted", env={"TROUPE_ACTOR": "not an actor"})
    assert refused.code.startswith("identity.")
    assert _made(repo) == []


# An audition


SCRIPTED_ACTORS = [
    m.InitActor(name="lead", runner="scripted"),
    m.InitActor(name="reviewer", runner="scripted"),
]
FLOW = m.InitFlow(
    name="review",
    start="lead",
    steps=[
        m.InitFlowStep(step="lead", exits={"done": "reviewer"}, performer="lead"),
        m.InitFlowStep(step="reviewer", exits={"done": "approve"}, performer="reviewer"),
        m.InitFlowStep(step="approve", exits={"keep": "land", "throw-away": "discard"}, tool="ask"),
    ],
)


def _written(reason: str) -> list[m.FileAction]:
    return [
        m.FileAction(path=f".troupe/{path}", action="write", reason=reason)
        for path in ("actors/lead.yaml", "actors/reviewer.yaml", "flows/review.yaml")
    ]


def test_an_audition_records_its_actors_and_flow_as_config_set_would(
    repo: Path, warm: WarmUp
) -> None:
    result = _init(repo, "scripted", env=BEA)
    assert result.rehearsed is False
    assert result.actors == SCRIPTED_ACTORS
    assert result.flow == FLOW
    assert result.files == [*GIT_FILES, *_written("for this change")]
    paths = [
        ["effects", "write"],
        ["expect"],
        ["options", "script", "steps"],
        ["runner"],
    ]
    assert [e["path"] for e in result.entries] == [
        *(["actors", "lead", *path] for path in paths),
        *(["actors", "reviewer", *path] for path in paths),
        ["flows", "review", "start"],
        *(
            ["flows", "review", "steps", "approve", *path]
            for path in (
                ["next", "keep"],
                ["next", "throw-away"],
                ["tool"],
                ["with", "answer", "options"],
                ["with", "answer", "type"],
                ["with", "detail"],
                ["with", "headline"],
                ["with", "synopsis"],
                ["with", "to"],
            )
        ),
        ["flows", "review", "steps", "lead", "next"],
        ["flows", "review", "steps", "lead", "performer"],
        ["flows", "review", "steps", "reviewer", "direction"],
        ["flows", "review", "steps", "reviewer", "next"],
        ["flows", "review", "steps", "reviewer", "performer"],
    ]
    assert result.entries[3]["after"] == "scripted"
    assert result.entries[7]["after"] == "scripted"
    # Each step its own group, by id (flow-steps-map design D7, D10).
    paths_of = [(cast("list[str]", e["path"]), e["after"]) for e in result.entries]
    flow = {tuple(path[2:]): after for path, after in paths_of if path[0] == "flows"}
    assert flow == {
        ("start",): "lead",
        ("steps", "lead", "next"): "reviewer",
        ("steps", "lead", "performer"): "lead",
        ("steps", "reviewer", "direction"): REVIEWER_DIRECTION,
        ("steps", "reviewer", "next"): "approve",
        ("steps", "reviewer", "performer"): "reviewer",
        ("steps", "approve", "tool"): "ask",
        ("steps", "approve", "next", "keep"): "land",
        ("steps", "approve", "next", "throw-away"): "discard",
        ("steps", "approve", "with", "to"): "director",
        ("steps", "approve", "with", "headline"): "Keep the flow's work?",
        ("steps", "approve", "with", "synopsis"): (
            "lead and reviewer changed your files in their worktrees."
        ),
        ("steps", "approve", "with", "detail"): [{"ref": "diff"}],
        ("steps", "approve", "with", "answer", "type"): "choice",
        ("steps", "approve", "with", "answer", "options"): [
            {"label": "keep", "consequence": "applied to your files, unstaged"},
            {"label": "throw-away", "consequence": "worktrees removed, your files unchanged"},
        ],
    }
    assert result.notices == []
    events = files_service(repo).history(aggregate.STREAM)
    assert result.change is not None
    assert {(e.lineage or {})["change"] for e in events} == {result.change}
    assert {(e.lineage or {})["actor"]["id"] for e in events} == {"bea@example.com"}
    assert warm.calls == [("scripted", repo, BEA)]


def test_an_audition_says_what_to_do_next(repo: Path) -> None:
    result = _init(repo, "scripted")
    assert result.steps == [
        m.CommitStep(paths=[".troupe"]),
        m.AllowLocalStageStep(variable="TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE", value="true"),
        m.PerformStep(name="review", runner="scripted", direction=DIRECTION, extra=None),
    ]


def test_no_local_stage_step_when_the_policy_already_allows_it(repo: Path) -> None:
    result = _init(repo, "scripted", env=ADA | ALLOWED)
    assert [type(s) for s in result.steps] == [m.CommitStep, m.PerformStep]


def test_a_malformed_local_stage_policy_fails_init_before_anything_is_made(repo: Path) -> None:
    env = ADA | {env_name(ALLOW_UNENFORCED_LOCAL_STAGE): "perhaps"}
    assert _refusal(repo, runner="scripted", env=env).code == "policy.invalid-value"
    assert _made(repo) == []


def test_a_runner_in_an_extra_names_its_extra_in_the_perform_step(repo: Path) -> None:
    result = _init(repo, "anthropic", rehearse=True)
    perform = result.steps[-1]
    assert perform == m.PerformStep(
        name="review", runner="anthropic", direction=DIRECTION, extra="anthropic"
    )


def test_no_runner_named_auditions_claude_code(repo: Path, warm: WarmUp) -> None:
    result = _init(repo, None)
    assert [actor.runner for actor in result.actors or []] == ["claude-code", "claude-code"]
    assert [call[0] for call in warm.calls] == ["claude-code"]


def test_a_rehearsed_audition_reports_what_it_would_write_and_makes_nothing(
    repo: Path, warm: WarmUp
) -> None:
    sent: list[Message] = []
    result = _init(repo, "scripted", rehearse=True, sent=sent)
    assert result.rehearsed is True
    assert result.files == [*GIT_FILES, *_written("made by troupe init")]
    assert result.actors == SCRIPTED_ACTORS
    assert result.flow == FLOW
    assert result.change is None
    assert result.notices == []
    assert len(result.entries) == 23
    assert [type(s) for s in result.steps] == [m.CommitStep, m.AllowLocalStageStep, m.PerformStep]
    assert _made(repo) == []
    assert sent == []
    assert warm.calls == []


def test_a_rehearsal_reports_every_file_the_audition_would_write_sorted(repo: Path) -> None:
    result = _init(repo, "claude-code", rehearse=True)
    written = [f.path for f in result.files[len(GIT_FILES) :]]
    assert written == sorted(written)
    assert written[0].startswith(".troupe/actors/lead.")
    assert all(f.reason == "made by troupe init" and f.action == "write" for f in result.files)


# The warm-up (in-process-runner design D4)


def test_a_runner_with_a_warm_up_is_announced_and_its_notices_reported(
    repo: Path, warm: WarmUp
) -> None:
    warm.notices = [WARMED]
    sent: list[Message] = []
    result = _init(repo, "mistralrs", sent=sent, env=ADA | ALLOWED)
    assert sent == [m.NoticeUpdate(notice=m.NoticeData.of(warming("mistralrs")))]
    assert warm.calls == [("mistralrs", repo, ADA | ALLOWED)]
    assert result.notices == [m.NoticeData.of(WARMED)]


def test_a_runner_without_a_warm_up_is_not_announced(repo: Path, warm: WarmUp) -> None:
    sent: list[Message] = []
    _init(repo, "scripted", sent=sent)
    assert sent == []
    assert len(warm.calls) == 1


def test_the_warm_ups_notices_follow_the_recorded_changes(
    repo: Path, warm: WarmUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = warming("another")
    real = record_change

    def record(*args: Any, **kwargs: Any) -> m.ConfigSetResult:  # noqa: ANN401
        result = real(*args, **kwargs)
        return m.ConfigSetResult(
            change=result.change,
            entries=result.entries,
            files=result.files,
            notices=[m.NoticeData.of(recorded)],
        )

    monkeypatch.setattr(init_module, "record_change", record)
    warm.notices = [WARMED]
    result = _init(repo, "scripted")
    assert result.notices == [m.NoticeData.of(recorded), m.NoticeData.of(WARMED)]


# A failed init (design D2)


class RecordingError(Exception):
    pass


def _failing(
    monkeypatch: pytest.MonkeyPatch, before: Callable[[Path], None] = lambda _: None
) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def record(session: Session, *args: Any, **kwargs: Any) -> m.ConfigSetResult:  # noqa: ANN401
        calls.append({"args": args, **kwargs})
        before(session.theatre / ".troupe")
        raise RecordingError

    monkeypatch.setattr(init_module, "record_change", record)
    return calls


def test_init_removes_its_theatre_when_recording_fails_before_anything_is_recorded(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failing(monkeypatch)
    with pytest.raises(RecordingError):
        _init(repo, "scripted")
    assert _made(repo) == []


def test_init_removes_its_theatre_when_the_events_directory_is_still_empty(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failing(monkeypatch, lambda troupe: (troupe / "events").mkdir())
    with pytest.raises(RecordingError):
        _init(repo, "scripted")
    assert _made(repo) == []


def test_init_keeps_its_theatre_once_a_change_is_recorded(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def recorded(troupe: Path) -> None:
        (troupe / "events").mkdir()
        (troupe / "events" / "segment.jsonl").write_text("{}\n", encoding="utf-8")

    _failing(monkeypatch, recorded)
    with pytest.raises(RecordingError):
        _init(repo, "scripted")
    assert ".troupe/events/segment.jsonl" in _made(repo)


def test_init_removes_its_theatre_when_writing_the_git_files_fails(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ensure(troupe: Path) -> None:
        (troupe / ".gitignore").write_text("half\n", encoding="utf-8")
        raise RecordingError

    monkeypatch.setattr(init_module, "ensure_git_files", ensure)
    with pytest.raises(RecordingError):
        _init(repo, audition=False)
    assert _made(repo) == []


def test_init_records_the_audition_as_the_actor_it_identified_first(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _failing(monkeypatch)
    sent: list[Message] = []
    with pytest.raises(RecordingError):
        _init(repo, "scripted", env=BEA, sent=sent)
    (call,) = calls
    sent_before = len(sent)
    update = m.NoticeUpdate(notice=m.NoticeData.of(warming("scripted")))
    call["send"](update)
    assert sent[sent_before:] == [update]
    assert call["reason"] is None
    assert call["actor"] is not None
    assert call["actor"].id == "bea@example.com"
    assert {tuple(op[0][:2]) for op in call["args"][1]} == {
        ("actors", "lead"),
        ("actors", "reviewer"),
        ("flows", "review"),
    }


# The client protocol


def test_init_is_the_one_method_init_offers(repo: Path) -> None:
    methods = init_module.methods()
    assert list(methods) == ["init"]
    assert methods["init"].request is m.InitRequest
    sent: list[Message] = []
    result = _init(repo, "mistralrs", handler=methods["init"].handler, sent=sent)
    assert result.actors == [
        m.InitActor(name="lead", runner="mistralrs"),
        m.InitActor(name="reviewer", runner="mistralrs"),
    ]
    assert sent == [m.NoticeUpdate(notice=m.NoticeData.of(warming("mistralrs")))]
