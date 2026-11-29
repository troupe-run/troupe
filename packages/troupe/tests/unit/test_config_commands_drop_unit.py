"""config-drop and config-keep behind the client protocol, in this process: over a theatre with the
files version control, opened by name as troupe opens git (spec: config-hand-edits, "A person drops
or keeps an abandoned edit"; abandoned-edits design D6, D7).

The files version control counts every file as committed, which makes every round trip one that
can't be dropped; where a test drops one, the adapter says nothing is committed, as git says of
new event segments. The same commands against a git theatre are in
integration/test_config_drop.py."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from config_commands_shared import Theatre, files_by_name, set_tester
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config import abandoned, commands
from troupe.core.config.abandoned import KEPT, Blocked
from troupe.core.errors import TroupeError
from troupe.platform.files import WaitCallback
from troupe_vcs_files import FilesAdapter

UNKNOWN = "01" + "A" * 24


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    files_by_name(monkeypatch)
    return Theatre(tmp_path / "theatre")


@pytest.fixture
def uncommitted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FilesAdapter, "committed_under", lambda self, directory: frozenset())


def _abandon(theatre: Theatre) -> str:
    """The tester's file edited by hand, synced, put back and synced: the closing change id."""
    theatre.call(commands.config_set, set_tester())
    theatre.replace("out/hello.txt", "out/a.txt")
    theatre.call(commands.sync_files_method, m.SyncRequest())
    theatre.replace("out/a.txt", "out/hello.txt")
    change = theatre.call(commands.sync_files_method, m.SyncRequest()).edits[0].change
    assert isinstance(change, str)
    return change


def _kept(theatre: Theatre) -> bytes:
    return (theatre.path / ".troupe" / KEPT).read_bytes()


# config-drop


@pytest.mark.usefixtures("uncommitted")
def test_dropping_removes_the_round_trips_segments_and_events(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    first = theatre.segments()
    events = [e.id for e in theatre.events()]
    closing = _abandon_after_tester(theatre)
    added = sorted(set(theatre.segments()) - set(first))
    result = theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert result.change == closing
    assert len(result.changes) == 2
    assert result.changes[-1] == closing
    assert sorted(result.segments) == added
    assert result.rehearsed is False
    # The store's notice that the dropped events left the local order.
    assert [n.code for n in result.notices] == ["events.order-rebuilt"]
    assert theatre.segments() == first
    assert [e.id for e in theatre.events()] == events


def _abandon_after_tester(theatre: Theatre) -> str:
    theatre.replace("out/hello.txt", "out/a.txt")
    theatre.call(commands.sync_files_method, m.SyncRequest())
    theatre.replace("out/a.txt", "out/hello.txt")
    change = theatre.call(commands.sync_files_method, m.SyncRequest()).edits[0].change
    assert isinstance(change, str)
    return change


@pytest.mark.usefixtures("uncommitted")
def test_a_rehearsed_drop_names_its_segments_and_removes_nothing(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    before = theatre.segments()
    events = theatre.events()
    result = theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing, rehearse=True))
    assert result.rehearsed is True
    assert len(result.segments) == 2
    assert result.segments == sorted(result.segments)
    assert set(result.segments) <= set(before)
    assert theatre.segments() == before
    assert theatre.events() == events


@pytest.mark.usefixtures("uncommitted")
def test_a_drop_names_its_segments_from_the_theatre_however_the_session_reached_it(
    theatre: Theatre, tmp_path: Path
) -> None:
    closing = _abandon(theatre)
    link = tmp_path / "link"
    try:
        link.symlink_to(theatre.path, target_is_directory=True)
    except OSError:  # Windows without Developer Mode or the privilege
        pytest.skip("this platform account can't make symbolic links")
    linked = Theatre.__new__(Theatre)
    linked.path, linked.sent, linked.env = link, [], theatre.env
    for rehearse in (True, False):
        result = linked.call(
            commands.config_drop, m.ConfigDropRequest(change=closing, rehearse=rehearse)
        )
        assert all(s.startswith(".troupe/events/") for s in result.segments)


def test_a_round_trip_already_committed_is_kept(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    before = theatre.segments()
    refused = theatre.refused(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert refused.code == "config.round-trip-kept"
    assert refused.details["change"] == closing
    assert refused.details["reason"] == "committed"
    assert refused.problem.startswith(f"The changes of {closing} can't be dropped: ")
    assert refused.fix == (
        f"Nothing to do: they stay in history. troupe config keep {closing} stops troupe "
        "asking about them."
    )
    assert theatre.segments() == before


def test_a_refusal_names_its_blocker_only_when_there_is_one() -> None:
    with_one = commands._kept_error(UNKNOWN, Blocked("built-on", "01" + "B" * 24))
    assert with_one.details == {"change": UNKNOWN, "reason": "built-on", "blocker": "01" + "B" * 24}
    assert with_one.problem == (
        f"The changes of {UNKNOWN} can't be dropped: change {'01' + 'B' * 24} was recorded on "
        "top of them."
    )
    without = commands._kept_error(UNKNOWN, Blocked("run"))
    assert without.details == {"change": UNKNOWN, "reason": "run"}
    assert without.code == "config.round-trip-kept"


@pytest.mark.usefixtures("uncommitted")
def test_a_drop_no_longer_safe_once_the_store_is_locked_is_refused(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    closing = _abandon(theatre)
    before = theatre.segments()
    calls: list[int] = []

    def referred(store: object, trip: object) -> Blocked | None:
        calls.append(1)
        return Blocked("run", "a-run")

    monkeypatch.setattr(abandoned, "referred", referred)
    refused = theatre.refused(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert refused.code == "config.round-trip-kept"
    assert refused.details == {"change": closing, "reason": "run", "blocker": "a-run"}
    assert calls == [1]
    assert theatre.segments() == before


@pytest.mark.parametrize("command", [commands.config_drop, commands.config_keep])
def test_a_change_that_closed_no_round_trip_is_refused(theatre: Theatre, command: object) -> None:
    theatre.call(commands.config_set, set_tester())
    change = theatre.changes()[0]
    request = (
        m.ConfigDropRequest(change=change)
        if command is commands.config_drop
        else m.ConfigKeepRequest(change=change)
    )
    refused = theatre.refused(command, request)  # type: ignore[arg-type]
    assert refused.code == "config.no-round-trip"
    assert refused.details == {"change": change}
    assert refused.problem == (
        f"Change {change} put no config file back to what it was, so there's nothing to drop "
        "or keep."
    )
    assert refused.fix == (
        "Use the change id the notice about the abandoned edit names; troupe sync repeats it "
        "while the edit can be dropped."
    )
    assert not (theatre.path / ".troupe" / KEPT).exists()


@pytest.mark.usefixtures("uncommitted")
def test_dropping_a_kept_round_trip_forgets_the_keep(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing))
    theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert _kept(theatre) == b"[]\n"


@pytest.mark.usefixtures("uncommitted")
def test_a_rehearsed_drop_of_a_kept_round_trip_leaves_the_keep(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing))
    theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing, rehearse=True))
    assert _kept(theatre) == f'["{closing}"]\n'.encode()


@pytest.mark.usefixtures("uncommitted")
def test_a_drop_leaves_a_keep_record_it_isnt_in_alone(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    (theatre.path / ".troupe" / KEPT).parent.mkdir(parents=True, exist_ok=True)
    (theatre.path / ".troupe" / KEPT).write_bytes(b'["gone"]\n')
    theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert _kept(theatre) == b'["gone"]\n'


@pytest.mark.usefixtures("uncommitted")
def test_a_drop_names_an_unreadable_keep_record(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    (theatre.path / ".troupe" / KEPT).write_bytes(b"{not json")
    result = theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert [n.code for n in result.notices] == ["config.kept-unreadable", "events.order-rebuilt"]


# The config files' lock


@contextmanager
def _recorded_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[list[tuple[Path, WaitCallback]]]:
    taken: list[tuple[Path, WaitCallback]] = []

    @contextmanager
    def locked(troupe_dir: Path, on_wait: WaitCallback) -> Iterator[None]:
        taken.append((troupe_dir, on_wait))
        yield

    monkeypatch.setattr(commands, "locked", locked)
    yield taken


@pytest.mark.usefixtures("uncommitted")
@pytest.mark.parametrize("which", ["drop", "keep"])
def test_drop_and_keep_hold_the_config_files_lock_unless_rehearsed(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch, which: str
) -> None:
    closing = _abandon(theatre)
    command = commands.config_drop if which == "drop" else commands.config_keep
    request = m.ConfigDropRequest if which == "drop" else m.ConfigKeepRequest
    with _recorded_lock(monkeypatch) as taken:
        theatre.call(command, request(change=closing, rehearse=True))
        assert taken == []
        theatre.call(command, request(change=closing))
        ((troupe_dir, on_wait),) = taken
    assert troupe_dir == theatre.path / ".troupe"
    on_wait(troupe_dir / ".lock", 2.0)
    assert theatre.notices() == ["config.waiting"]


def test_guard_is_no_lock_for_a_rehearsal(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = Session(theatre=theatre.path, env=theatre.env)
    with _recorded_lock(monkeypatch) as taken:
        with commands._guard(session, lambda _: None, True):
            pass
        with commands._guard(session, lambda _: None, False):
            pass
    assert [t[0] for t in taken] == [theatre.path / ".troupe"]


# config-keep


def test_keeping_records_the_change_in_this_clone(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    before = theatre.segments()
    result = theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing))
    assert result == m.ConfigKeepResult(change=closing, rehearsed=False, notices=[])
    assert _kept(theatre) == f'["{closing}"]\n'.encode()
    assert theatre.segments() == before
    again = theatre.call(commands.sync_files_method, m.SyncRequest())
    assert [n for n in again.notices if n.code == "config.edit-abandoned"] == []


def test_a_rehearsed_keep_writes_nothing(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    result = theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing, rehearse=True))
    assert result.rehearsed is True
    assert not (theatre.path / ".troupe" / KEPT).exists()


def test_keeping_adds_to_the_record_and_prunes_changes_no_longer_in_config(
    theatre: Theatre,
) -> None:
    closing = _abandon(theatre)
    first = theatre.changes()[0]
    (theatre.path / ".troupe" / KEPT).write_bytes(f'["{first}", "gone"]\n'.encode())
    theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing))
    assert _kept(theatre) == f'["{min(first, closing)}","{max(first, closing)}"]\n'.encode()


def test_a_keep_names_an_unreadable_record_and_replaces_it(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    (theatre.path / ".troupe" / KEPT).write_bytes(b"{not json")
    result = theatre.call(commands.config_keep, m.ConfigKeepRequest(change=closing))
    assert [n.code for n in result.notices] == ["config.kept-unreadable"]
    assert _kept(theatre) == f'["{closing}"]\n'.encode()


# The client protocol


def test_drop_and_keep_are_offered_as_methods(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    methods = commands.methods()
    kept = theatre.call(methods["config-keep"].handler, m.ConfigKeepRequest(change=closing))
    assert kept.change == closing
    with pytest.raises(TroupeError) as caught:
        theatre.call(methods["config-drop"].handler, m.ConfigDropRequest(change=closing))
    assert caught.value.code == "config.round-trip-kept"


@pytest.mark.usefixtures("uncommitted")
def test_a_drop_keeps_the_other_changes_kept_that_are_still_in_config(theatre: Theatre) -> None:
    closing = _abandon(theatre)
    first = theatre.changes()[0]
    (theatre.path / ".troupe" / KEPT).write_bytes(f'["{first}","{closing}"]\n'.encode())
    theatre.call(commands.config_drop, m.ConfigDropRequest(change=closing))
    assert _kept(theatre) == f'["{first}"]\n'.encode()


@pytest.mark.usefixtures("uncommitted")
@pytest.mark.parametrize("method", ["config-drop", "config-keep"])
def test_drop_and_keeps_handlers_announce_through_the_sessions_send(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    closing = _abandon(theatre)
    request = m.ConfigDropRequest if method == "config-drop" else m.ConfigKeepRequest
    with _recorded_lock(monkeypatch) as taken:
        theatre.call(commands.methods()[method].handler, request(change=closing))
    ((troupe_dir, on_wait),) = taken
    on_wait(troupe_dir / ".lock", 3.0)
    assert theatre.notices()[-1:] == ["config.waiting"]
