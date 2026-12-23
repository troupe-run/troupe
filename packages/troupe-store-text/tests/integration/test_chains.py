"""Each performance's events form one chain (spec: event-store; owner, 2026-11-30, "B: exact chain";
#553): every event that names a performance in its lineage names, as ``after``, the events recorded
for it just before, under the write lock, and that is in its id. A performance is split exactly when
its chain forks: two branches each recorded something for it, after a common point, that the other
didn't record identically. Carrying events forward (a fast-forward, a cherry-pick, a rebase) or
making the same decision on both branches never forks it.
"""

import json
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

import pytest

from gitrepo import Repo, make_repo
from recorded_limits import DEFAULT_LIMITS
from storetesting import Counter, git_service
from troupe.core.errors import TroupeError
from troupe.core.runs.performance import Performance

PERFORMANCE = str(uuid4())
EXITS = {"done": {"lands": True}, "failed": {"ends": "failed"}, "timeout": {"ends": "failed"}}
"""A one-step performance's exits, as its start records them (flow-steps-map design D5)."""


def _performance(performance_id: str | None = None) -> Performance:
    """A stream whose events name ``PERFORMANCE`` in their lineage, as a run's or the
    performance's own do; ``performance_id`` ``PERFORMANCE`` for the performance's own, which
    starts its chain."""
    return Performance(
        performance_id=performance_id or str(uuid4()),
        performed={"kind": "actor", "name": "a"},
        steps={
            "a": {"performer": "a", "exits": EXITS, "visits": {"limit": 10, "source": "default"}}
        },
        start="a",
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        inputs={},
    )


def _record(repo: Repo, aggregate: Performance) -> None:
    command = git_service(repo).command(via="cli").in_performance(PERFORMANCE)
    command.record(aggregate.collect_events())


def _end(repo: Repo, stream: UUID, outcome: Literal["completed", "rejected"]) -> None:
    loaded = git_service(repo).load(stream)
    assert isinstance(loaded, Performance)
    loaded.end(outcome)
    _record(repo, loaded)


def _lines(repo: Repo) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for path in sorted((repo.path / ".troupe" / "events").glob("*.jsonl"))
        for line in path.read_text().splitlines()
        if '"id"' in line
    ]


def _started(tmp_path: Path) -> tuple[Repo, UUID]:
    repo = make_repo(tmp_path)
    started = _performance(PERFORMANCE)
    _record(repo, started)
    repo.commit_all("started")
    return repo, started.id


def test_each_event_of_a_performance_chains_after_the_one_before(tmp_path: Path) -> None:
    repo, stream = _started(tmp_path)
    _record(repo, _performance())  # another stream, the same performance
    _end(repo, stream, "completed")
    lines = _lines(repo)
    assert lines[0]["after"] == []
    assert [line["after"] for line in lines[1:]] == [[lines[0]["id"]], [lines[1]["id"]]]
    assert git_service(repo).splits() == frozenset()


def test_an_event_naming_no_performance_chains_after_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    for value in (1, 2):
        git_service(repo).command(via="cli").record(Counter(value=value).collect_events())
    assert [line["after"] for line in _lines(repo)] == [[], []]


Outcome = Literal["completed", "rejected"]


def _branches(repo: Repo, stream: UUID, here: Outcome, there: Outcome) -> None:
    repo.git("switch", "-q", "-c", "feature")
    _end(repo, stream, there)
    repo.commit_all("on feature")
    repo.git("switch", "-q", "main")
    _end(repo, stream, here)
    repo.commit_all("on main")


def test_two_branches_recording_differently_split_the_performance(tmp_path: Path) -> None:
    repo, stream = _started(tmp_path)
    _branches(repo, stream, "completed", "rejected")
    repo.git("merge", "-q", "--no-edit", "feature")
    assert git_service(repo).splits() == frozenset({PERFORMANCE})


def test_two_branches_recording_on_different_streams_split_it_too(tmp_path: Path) -> None:
    # No stream forks: each branch touched a stream of its own (#553 review r7: both branches
    # approving, then each running its own next step).
    repo, _ = _started(tmp_path)
    repo.git("switch", "-q", "-c", "feature")
    _record(repo, _performance())
    repo.commit_all("a stream on feature")
    repo.git("switch", "-q", "main")
    _record(repo, _performance())
    repo.commit_all("a stream on main")
    repo.git("merge", "-q", "--no-edit", "feature")
    service = git_service(repo)
    assert service.forks() == []
    assert service.splits() == frozenset({PERFORMANCE})


def test_the_same_decision_on_both_branches_is_one_event_and_one_line(tmp_path: Path) -> None:
    repo, stream = _started(tmp_path)
    _branches(repo, stream, "rejected", "rejected")
    repo.git("merge", "-q", "--no-edit", "feature")
    service = git_service(repo)
    assert service.splits() == frozenset()
    assert len({line["id"] for line in _lines(repo)}) == 2


def test_a_fast_forward_never_splits(tmp_path: Path) -> None:
    repo, stream = _started(tmp_path)
    repo.git("switch", "-q", "-c", "feature")
    _end(repo, stream, "completed")
    _record(repo, _performance())
    repo.commit_all("on feature")
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--ff-only", "feature")
    assert git_service(repo).splits() == frozenset()


def test_a_cherry_pick_or_rebase_never_splits(
    tmp_path: Path,
) -> None:
    repo, stream = _started(tmp_path)
    repo.git("switch", "-q", "-c", "feature")
    _end(repo, stream, "completed")
    repo.commit_all("on feature")
    picked = repo.git("rev-parse", "HEAD").strip()
    repo.git("switch", "-q", "main")
    repo.git("cherry-pick", picked)
    assert git_service(repo).splits() == frozenset()
    repo.git("switch", "-q", "feature")
    repo.git("rebase", "-q", "main")
    assert git_service(repo).splits() == frozenset()


def test_an_event_after_a_split_joins_every_head_and_the_split_stays(tmp_path: Path) -> None:
    repo, stream = _started(tmp_path)
    _branches(repo, stream, "completed", "rejected")
    repo.git("merge", "-q", "--no-edit", "feature")
    heads = git_service(repo).recorder.chains().tips(PERFORMANCE)
    assert len(heads) == 2
    _record(repo, _performance())
    assert sorted(_lines(repo)[-1]["after"]) == sorted(heads)
    # "Ever forked" is a fact: a later event that joins the heads doesn't make it one line.
    assert git_service(repo).splits() == frozenset({PERFORMANCE})


def test_dropping_an_event_another_chains_after_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    _record(repo, _performance(PERFORMANCE))
    _record(repo, _performance())
    service = git_service(repo)
    [line] = [line for line in _lines(repo) if line["after"] == []]
    with pytest.raises(TroupeError) as refused:
        service.recorder.drop([str(line["id"])], lambda: None)
    assert refused.value.code == "events.not-droppable"


def test_continuing_a_chain_whose_events_are_on_another_branch_is_refused(
    tmp_path: Path,
) -> None:
    # #553 review r8, R8-2: switched to a new branch with the performance's segment uncommitted
    # on main, a perform's next batch would start a second history and read split for good.
    repo = make_repo(tmp_path)
    (repo.path / "README").write_text("a theatre\n")
    repo.commit_all("a first commit")
    _record(repo, _performance(PERFORMANCE))  # uncommitted on main
    repo.git("switch", "-q", "-c", "feature")
    with pytest.raises(TroupeError) as refused:
        _record(repo, _performance())
    assert refused.value.code == "events.history-not-here"
    assert refused.value.details["branch"] == "main"
    assert "Commit .troupe/events/" in refused.value.fix
    repo.git("switch", "-q", "main")
    _record(repo, _performance())  # back on its branch, it carries on
    assert git_service(repo).splits() == frozenset()


def test_continuing_a_stream_whose_events_were_stashed_is_refused(tmp_path: Path) -> None:
    # #553 review r8, R8-2: a perform holds its run in memory; its earlier events stashed away
    # (git stash -u), its next batch would start the stream again.
    repo, _ = _started(tmp_path)
    held = _performance()
    _record(repo, held)  # uncommitted
    repo.git("stash", "push", "-q", "-u", "-m", "chains-test")
    held.end("completed")
    with pytest.raises(TroupeError) as refused:
        _record(repo, held)
    assert refused.value.code == "events.history-not-here"
    assert refused.value.details["what"] == "stream"
    assert "git stash pop" in refused.value.fix
    repo.git("stash", "pop", "-q")


def test_each_branchs_line_is_what_it_recorded_from_before_any_join(tmp_path: Path) -> None:
    # #553 review r8: the events each head reached before a join, one line per branch.
    repo, stream = _started(tmp_path)
    _branches(repo, stream, "completed", "rejected")
    repo.git("merge", "-q", "--no-edit", "feature")
    service = git_service(repo)
    before = service.chain_lines(PERFORMANCE)
    assert len(before) == 2
    _record(repo, _performance())  # joins both heads
    after = git_service(repo).chain_lines(PERFORMANCE)
    assert after == before
    started = next(line["id"] for line in _lines(repo) if line["after"] == [])
    assert all(started in line for line in after)


# Never past history this branch can't see (#553 review r10): a held aggregate (perform's run)
# that spans a branch switch, a stash, or history committed elsewhere, and a chain-only gap.


def _held_run(repo: Repo) -> tuple[Any, Any]:
    """A run of ``PERFORMANCE``, started and committed on main, held in memory as perform holds
    it; and the service that recorded it, which keeps writing its own segment."""
    from runtesting import STAGE
    from troupe.core.runs.aggregate import Run

    (repo.path / "README").write_text("a theatre\n")
    repo.commit_all("a first commit")
    run = Run(
        run_id=str(uuid4()),
        actor="a",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace={"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="a",
        seq=1,
    )
    service = git_service(repo)
    started = _performance(PERFORMANCE)
    service.command(via="cli").in_performance(PERFORMANCE).record(
        [*started.collect_events(), *run.collect_events()]
    )
    repo.commit_all("started")
    return run, service


def _record_on(service: Any, run: Any) -> None:  # noqa: ANN401
    service.command(via="cli").in_performance(PERFORMANCE).record(run.collect_events())


def _ended(run: Any) -> None:  # noqa: ANN401
    from runtesting import outcome

    run.end(outcome("succeeded"), None, None)


def test_switching_back_over_a_hidden_continuation_is_refused_naming_it(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _ended(run)
    _record_on(git_service(repo), run)  # uncommitted on feature
    repo.git("switch", "-q", "main")
    run.discard_changes()
    with pytest.raises(TroupeError) as refused:
        _record_on(git_service(repo), run)
    assert refused.value.code == "events.history-not-here"
    assert refused.value.details["branch"] == "feature"
    assert "switch back to feature" in refused.value.fix


def test_a_stash_of_a_tracked_segment_mid_run_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    run, service = _held_run(repo)
    _ended(run)
    _record_on(service, run)  # the same segment, now changed from what's committed
    repo.git("stash", "push", "-q", "-m", "chains-test")
    run.discard_changes()
    with pytest.raises(TroupeError) as refused:
        _record_on(service, run)
    assert refused.value.code == "events.history-not-here"
    # The end recorded Run.Ended then Run.Exited (versions 2 and 3), so the discard is version 4.
    assert (refused.value.details["visibleVersion"], refused.value.details["batchVersion"]) == (
        1,
        4,
    )
    assert "aren't here" in refused.value.problem
    repo.git("stash", "pop", "-q")


def test_history_committed_on_another_branch_is_refused_saying_so(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _ended(run)
    _record_on(git_service(repo), run)
    repo.commit_all("ended on feature")
    repo.git("switch", "-q", "main")  # feature's segment is gone here, not hidden
    run.discard_changes()
    with pytest.raises(TroupeError) as refused:
        _record_on(git_service(repo), run)
    assert refused.value.code == "events.history-not-here"
    assert "committed on another branch" in refused.value.problem
    assert "merge the branch that has them" in refused.value.fix


def test_a_chain_only_gap_is_refused(tmp_path: Path) -> None:
    # The stream's versions are fine; the performance's other stream moved on elsewhere.
    repo = make_repo(tmp_path)
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _record(repo, _performance())  # another stream of the performance, uncommitted on feature
    repo.git("switch", "-q", "main")
    _ended(run)
    with pytest.raises(TroupeError) as refused:
        _record_on(git_service(repo), run)
    assert refused.value.code == "events.history-not-here"
    assert refused.value.details["what"] == "performance"


def test_a_missing_chain_parent_is_refused_as_a_missing_parent(tmp_path: Path) -> None:
    # A partial cherry-pick: an event whose chain parent didn't come with it.
    repo = make_repo(tmp_path)
    _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _record(repo, _performance())
    repo.commit_all("one")
    _record(repo, _performance())
    repo.commit_all("two")
    second = repo.git("rev-parse", "HEAD").strip()
    repo.git("switch", "-q", "main")
    repo.git("cherry-pick", second)
    with pytest.raises(TroupeError) as refused:
        _record(repo, _performance())
    assert refused.value.code == "events.missing-parent"


def _bare(event: str, after: tuple[str, ...]) -> Any:  # noqa: ANN401
    from troupe_store_text.codec import Record

    return Record(event, "s", 1, "t", (), b"{}", after, "b", 0, 1, Path("x.jsonl"), 1)


def test_a_batch_that_skips_a_version_inside_itself_is_a_callers_bug() -> None:
    # #553 review r11, R11-5: not missing history, which would name the wrong start version.
    from eventsourcing.persistence import StoredEvent

    from troupe_store_text.chains import plan_of

    batch = [StoredEvent("s", version, "t", b"{}") for version in (2, 4)]
    with pytest.raises(TypeError, match="skips stream s from version 2 to 4"):
        plan_of(batch)


def test_a_chain_parent_that_arrives_later_is_no_longer_missing() -> None:
    # #553 review r11, R11-3: missing chain parents are kept as events arrive, in any order.
    from troupe_store_text.chains import ChainIndex

    index = ChainIndex()
    index.add(PERFORMANCE, _bare("second", ("first",)))
    assert index.dangling[PERFORMANCE] == {"first": "second"}
    index.add(PERFORMANCE, _bare("first", ()))
    assert index.dangling[PERFORMANCE] == {}


# The store's check of a plan and its insert agree on every refusal's shape (#553 reviews r12,
# r13): both go through one _refuse, which this checks shape by shape; insert adds only its
# uniqueness and tracking checks. That a command's plan covers the batch it records is checked
# at runtime, in insert (``checked``), and tested below.


def _ok(repo: Repo) -> list[Any]:
    run, _ = _held_run(repo)
    _ended(run)
    return list(run.collect_events())


def _hidden_continuation(repo: Repo) -> list[Any]:
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _ended(run)
    _record_on(git_service(repo), run)
    repo.git("switch", "-q", "main")
    run.discard_changes()
    return list(run.collect_events())


def _stashed(repo: Repo) -> list[Any]:
    run, service = _held_run(repo)
    _ended(run)
    _record_on(service, run)
    repo.git("stash", "push", "-q", "-m", "chains-test")
    run.discard_changes()
    return list(run.collect_events())


def _committed_elsewhere(repo: Repo) -> list[Any]:
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _ended(run)
    _record_on(git_service(repo), run)
    repo.commit_all("ended on feature")
    repo.git("switch", "-q", "main")
    run.discard_changes()
    return list(run.collect_events())


def _chain_only(repo: Repo) -> list[Any]:
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _record(repo, _performance())
    repo.git("switch", "-q", "main")
    _ended(run)
    return list(run.collect_events())


def _stale(repo: Repo) -> list[Any]:
    run, service = _held_run(repo)
    again = service.load(run.id)
    _ended(run)
    _record_on(service, run)
    _ended(again)
    return list(again.collect_events())


def _dangling(repo: Repo) -> list[Any]:
    run, _ = _held_run(repo)
    repo.git("switch", "-q", "-c", "feature")
    _record(repo, _performance())
    repo.commit_all("one")
    _record(repo, _performance())
    repo.commit_all("two")
    second = repo.git("rev-parse", "HEAD").strip()
    repo.git("switch", "-q", "main")
    repo.git("cherry-pick", second)
    _ended(run)
    return list(run.collect_events())


def _unstarted(repo: Repo) -> list[Any]:
    (repo.path / "README").write_text("a theatre\n")
    repo.commit_all("a first commit")
    return list(_performance().collect_events())


@pytest.mark.parametrize(
    "shape",
    [
        _ok,
        _hidden_continuation,
        _stashed,
        _committed_elsewhere,
        _chain_only,
        _stale,
        _dangling,
        _unstarted,
    ],
)
def test_the_stores_check_and_insert_agree_on_every_refusals_shape(
    tmp_path: Path,
    shape: Any,  # noqa: ANN401
) -> None:
    from eventsourcing.persistence import IntegrityError

    from troupe_store_text.chains import plan_of

    repo = make_repo(tmp_path)
    events = shape(repo)
    service = git_service(repo)
    lineage = service.command(via="cli").in_performance(PERFORMANCE).lineage().to_data()
    stored = [service._stored(event, lineage) for event in events]

    def outcome(attempt: Any) -> str | None:  # noqa: ANN401
        try:
            attempt()
        except TroupeError as error:
            return error.code
        except IntegrityError:
            return "IntegrityError"
        return None

    checked = outcome(lambda: service.recorder.check(plan_of(stored)))
    inserted = outcome(lambda: service.recorder.insert(stored))
    assert checked == inserted
    assert (inserted is None) is (shape is _ok), inserted


def test_missing_chain_parents_are_kept_whatever_order_events_arrive_in() -> None:
    # #553 review r12's property: ChainIndex.dangling is exactly the chain parents named by the
    # events added so far that haven't arrived, in any order, with some never arriving.
    import random

    from troupe_store_text.chains import ChainIndex

    rng = random.Random(7)  # noqa: S311 (a fixed, reproducible sample)
    for _ in range(3000):
        named: dict[str, tuple[str, tuple[str, ...]]] = {}
        for chain in ("A", "B"):
            ids = [f"{chain}{k}" for k in range(rng.randint(1, 8))]
            for k, event in enumerate(ids):
                after = tuple(sorted(set(rng.sample(ids[:k], min(k, rng.randint(0, 2))))))
                if rng.random() < 0.1:
                    after = (*after, f"{chain}gone{k}")
                named[event] = (chain, after)
        order = [event for event in rng.sample(list(named), len(named)) if rng.random() > 0.15]
        index, added = ChainIndex(), set()
        for event in order:
            chain, after = named[event]
            index.add(chain, _bare(event, after))
            added.add(event)
            for each in ("A", "B"):
                expected = {
                    parent
                    for child in added
                    if named[child][0] == each
                    for parent in named[child][1]
                    if parent not in added
                }
                assert set(index.dangling.get(each, {})) == expected
                for parent, child in index.dangling.get(each, {}).items():
                    assert child in added
                    assert parent in named[child][1]
        assert index.copy().dangling == index.dangling


def test_a_batch_its_checked_plan_doesnt_cover_is_a_callers_bug(tmp_path: Path) -> None:
    # #553 review r13, R13-2: what a command checked before its effects is what it records.
    from troupe.core.events.port import BatchPlan
    from troupe_store_text.chains import plan_of

    repo = make_repo(tmp_path)
    events = _ok(repo)
    service = git_service(repo)
    lineage = service.command(via="cli").in_performance(PERFORMANCE).lineage().to_data()
    stored = [service._stored(event, lineage) for event in events]
    (stream, version, chain) = plan_of(stored).entries[0]
    elsewhere = BatchPlan(((stream, version, "another performance"),))
    with pytest.raises(TypeError, match="isn't the batch checked before its effects"):
        service.recorder.insert(stored, checked=elsewhere)
    service.recorder.insert(stored, checked=BatchPlan(((stream, version, chain),)))
