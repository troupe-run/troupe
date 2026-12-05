"""What a config command checks before it stages anything, and what its rehearsal checks too
(spec: commands, "The store checks a config batch before any file is staged"; config-files,
"Config writes queue"; config-decider design D3, D7).

Each of these fails on the code before the config decider: a rehearsal took no lock, and nothing
asked the store about a config batch before staging its files."""

from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from platform_locks_shared import held_by_another_process
from storetesting import files_service
from troupe.core.config import aggregate
from troupe.core.config.projection import LOCK
from troupe.core.config.syncing import Request, sync_config
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore

TESTER_PATH = ("actors", "tester")
REFUSAL = TroupeError(
    "events.version-conflict",
    problem="Another change was recorded first: stream version 1 is already recorded.",
    fix="Load the latest state and try the command again.",
    details={"reason": "stream version 1 is already recorded"},
)


@pytest.fixture
def theatre(tmp_path: Path) -> Path:
    made = tmp_path / "theatre"
    (made / ".troupe").mkdir(parents=True)
    return made


def _refusing(theatre: Path) -> EventStore:
    """A store whose own check refuses any batch, as one would that another clone beat to it."""
    store = files_service(theatre)

    def check_record(*_: Any) -> None:  # noqa: ANN401
        raise REFUSAL

    store.check_record = check_record  # type: ignore[method-assign,assignment]
    return store


def _staged(theatre: Path) -> list[str]:
    return sorted(p.name for p in (theatre / ".troupe").rglob("*.troupe~"))


def test_a_rehearsal_waits_for_the_config_files_lock_and_says_so(theatre: Path) -> None:
    lock = theatre / ".troupe" / LOCK
    lock.mkdir(parents=True)
    waited: list[float] = []
    with held_by_another_process(lock) as holder:
        assert holder.stdin is not None

        def on_wait(path: Path, seconds: float) -> None:
            waited.append(seconds)
            if holder.poll() is None and holder.stdin is not None and not holder.stdin.closed:
                holder.stdin.close()  # the other command finishes

        synced = sync_config(
            theatre,
            files_service(theatre),
            Request(operations=((TESTER_PATH, TESTER),), rehearse=True, on_wait=on_wait),
        )
    assert waited
    assert synced.change is None
    assert files_service(theatre).history(aggregate.STREAM) == []


def test_a_rehearsal_is_refused_by_the_stores_check_as_the_command_would_be(
    theatre: Path,
) -> None:
    with pytest.raises(TroupeError) as caught:
        sync_config(
            theatre,
            _refusing(theatre),
            Request(operations=((TESTER_PATH, TESTER),), rehearse=True),
        )
    assert caught.value.code == "events.version-conflict"


def test_a_command_the_store_refuses_stages_writes_and_records_nothing(theatre: Path) -> None:
    with pytest.raises(TroupeError) as caught:
        sync_config(theatre, _refusing(theatre), Request(operations=((TESTER_PATH, TESTER),)))
    assert caught.value.code == "events.version-conflict"
    assert _staged(theatre) == []
    assert not (theatre / ".troupe" / "actors").exists()
    assert files_service(theatre).history(aggregate.STREAM) == []
