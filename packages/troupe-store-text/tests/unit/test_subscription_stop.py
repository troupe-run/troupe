"""Stopping a subscription (spec: event-store, "A stopped subscription leaves the store alone";
stopped-event-store design D1 to D4, #97)."""

import threading
import time
from contextlib import AbstractContextManager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from protocol_schemas import check_error
from storetesting import WITHIN, event, fresh_store, snapshot
from troupe.core.errors import TroupeError
from troupe.core.vcs import load_vcs
from troupe_store_text import store as store_module
from troupe_store_text.local import OrderLog
from troupe_store_text.store import TextStore, _Subscription


def _store(theatre: Path) -> TextStore:
    # The poll and the check are far longer than any test here, so neither runs on its own.
    return TextStore(theatre, load_vcs("files", theatre), poll_seconds=60, check_seconds=60)


def test_a_subscription_stopped_before_its_first_delivery_has_ended_and_wrote_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    store.insert([event(uuid4(), 1)])
    threads: list[threading.Thread] = []
    run = _Subscription._run

    def late(self: _Subscription) -> None:
        threads.append(threading.current_thread())
        self._stopped.wait(timeout=WITHIN)  # its first delivery comes after the stop, as in #97
        run(self)

    monkeypatch.setattr(_Subscription, "_run", late)
    listener = threading.Event()
    store.listen(listener)
    # Another writer's event, which this store hasn't ordered: the first delivery would order it.
    fresh_store(tmp_path).insert([event(uuid4(), 1)])
    before = snapshot(tmp_path)
    try:
        store.unlisten(listener)
        (thread,) = threads
        assert not thread.is_alive(), "the subscription's thread was still running after the stop"
        time.sleep(1.0)
        assert snapshot(tmp_path) == before
        assert not listener.is_set()
    finally:
        for thread in threads:
            thread.join(timeout=WITHIN)


class _LockSpy:
    """The store's lock, telling when the stopping thread first asks for it."""

    def __init__(self, inner: AbstractContextManager[bool], asked: threading.Event) -> None:
        self._inner, self._asked = inner, asked

    def __enter__(self) -> bool:
        if threading.current_thread().name == "stopping":
            self._asked.set()
        return self._inner.__enter__()

    def __exit__(self, *exc: object) -> None:
        self._inner.__exit__(*exc)  # type: ignore[arg-type]


def test_a_stop_during_a_delivery_returns_only_once_the_delivery_and_the_thread_have_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The delivery is held until the stop is seen asking for the store's lock, rather than for a
    pause, and what had ended when the stop returned is recorded rather than timed. Every wait is
    the allowance, and so is the stop's own bound, so a stall can't end the delivery or the stop
    early (#888 row 14)."""
    vcs = load_vcs("files", tmp_path)
    store = TextStore(tmp_path, vcs, poll_seconds=60, check_seconds=60, stop_timeout=WITHIN)
    store.insert([event(uuid4(), 1)])
    entered, proceed, asked = threading.Event(), threading.Event(), threading.Event()
    threads: list[threading.Thread] = []
    ended: list[str] = []
    alive_at_return: list[bool] = []
    failed: list[BaseException] = []
    read = TextStore.ensure_ordered

    def held(self: TextStore) -> OrderLog:
        if threading.current_thread().name != "troupe-subscription":
            return read(self)
        threads.append(threading.current_thread())
        entered.set()
        assert proceed.wait(timeout=WITHIN), "the test never let the delivery go on"
        order = read(self)
        ended.append("delivery")
        return order

    def stop() -> None:
        try:
            store.unlisten(listener)
        except BaseException as error:  # reported by the test's own thread
            failed.append(error)
        alive_at_return.extend(thread.is_alive() for thread in threads)
        ended.append("stop")

    monkeypatch.setattr(TextStore, "ensure_ordered", held)
    monkeypatch.setattr(store, "_lock", _LockSpy(store._lock, asked))
    listener = threading.Event()
    store.listen(listener)  # the thread's start-up delivery reads the order, and is held there
    try:
        assert entered.wait(timeout=WITHIN), "the subscription never started its first delivery"
        stopping = threading.Thread(target=stop, name="stopping", daemon=True)
        stopping.start()
        assert asked.wait(timeout=WITHIN), "the stop never began"
        assert ended == [], "the stop returned while a delivery was still in progress"
        proceed.set()
        stopping.join(timeout=WITHIN)
        assert not stopping.is_alive(), "the stop didn't return once the delivery had ended"
        assert failed == []
        assert ended == ["delivery", "stop"]
        assert alive_at_return == [False], "the stop returned before the thread had ended"
    finally:
        proceed.set()


def test_a_thread_that_does_not_end_is_announced_once_then_fails_the_stop_at_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    def stuck(self: _Subscription) -> None:
        release.wait(timeout=WITHIN)

    monkeypatch.setattr(_Subscription, "_run", stuck)
    waits: list[tuple[Path, float]] = []
    store = TextStore(
        tmp_path,
        load_vcs("files", tmp_path),
        poll_seconds=60,
        check_seconds=60,
        stop_timeout=0.5,
        lock_announce_after=0.1,
        on_wait=lambda path, waited: waits.append((path, waited)),
    )
    listener = threading.Event()
    store.listen(listener)
    try:
        started = time.monotonic()
        with pytest.raises(TroupeError) as raised:
            store.unlisten(listener)
        elapsed = time.monotonic() - started
    finally:
        release.set()
    error = raised.value
    assert error.code == "events.subscription-not-stopped"
    # A stall can only make the stop later, never silent: it's announced once however late the
    # first look came (load-bound-flakes-sweep design D7), and fails within the allowance.
    assert 0.5 <= elapsed < 0.5 + WITHIN
    assert [path for path, _ in waits] == [store.events_dir]
    assert 0.1 <= waits[0][1] <= elapsed
    assert error.path == str(store.events_dir.absolute())
    assert error.details["limitSeconds"] == 0.5
    check_error(error.to_data())


def test_a_first_look_after_the_bound_is_announced_before_the_stop_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stopping thread stalled past the bound before its first look still announces the wait,
    then fails (spec: event-store, "The first look comes after the bound"). The store's clock is
    replaced, so the late look is the same every time: the first reading starts the wait, the
    next is past the bound."""
    release = threading.Event()

    def stuck(self: _Subscription) -> None:
        release.wait(timeout=WITHIN)

    monkeypatch.setattr(_Subscription, "_run", stuck)
    waits: list[tuple[Path, float]] = []
    store = TextStore(
        tmp_path,
        load_vcs("files", tmp_path),
        poll_seconds=60,
        check_seconds=60,
        stop_timeout=0.5,
        lock_announce_after=0.1,
        on_wait=lambda path, waited: waits.append((path, waited)),
    )
    listener = threading.Event()
    store.listen(listener)
    readings = iter([100.0, 100.6])
    monkeypatch.setattr(store_module, "time", SimpleNamespace(monotonic=lambda: next(readings)))
    try:
        with pytest.raises(TroupeError) as raised:
            store.unlisten(listener)
    finally:
        release.set()
    assert raised.value.code == "events.subscription-not-stopped"
    [(path, waited)] = waits
    assert path == store.events_dir
    assert waited == pytest.approx(0.6)
