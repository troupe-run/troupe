"""wait, wait-until and ask flow steps as they were before wait-for (wait-for design, "What must
stay the same", item 1): every event a flow of ``wait 0s``, ``wait 10m`` cut short with ``--now``,
``wait-until`` and an answered ``ask`` records, field by field, with the lineage's roles.
``fixtures/tool-steps-unchanged.json`` was captured on main at 13625393 by ``record()`` below;
never regenerate it to follow a change."""

import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from flowmaps import ids_of, recorded
from instants import in_utc
from resumetesting import QUESTION, Theatre, files_theatre

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tool-steps-unchanged.json"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_SHA = re.compile(r"sha256:[0-9a-f]{64}")
_HOST = re.compile(r"(core)@[^\"]+")
_VOLATILE = {"timestamp", "originator_topic", "lineage"}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


def _lineage(lineage: object) -> dict[str, Any]:
    """What a lineage says that doesn't change from run to run: who, through what, and why."""
    data = json.loads(lineage) if isinstance(lineage, str | bytes) else lineage
    assert isinstance(data, dict)
    return {key: data.get(key) for key in ("actor", "via", "reason", "approvals")}


def _normalised(text: str) -> str:
    """Ids, artifact references and the machine's name as placeholders, numbered in the order
    they first appear, so two runs of the same flow compare equal. The machine's name goes first:
    it can hold a UUID (macOS runners' do), which mustn't take a number."""
    text = _HOST.sub(r"\1@<host>", text)
    seen: dict[str, str] = {}

    def placeholder(kind: str) -> Any:  # noqa: ANN401
        def name(match: re.Match[str]) -> str:
            return seen.setdefault(match.group(0), f"<{kind}{len(seen)}>")

        return name

    text = _UUID.sub(placeholder("id"), text)
    return _SHA.sub(placeholder("sha"), text)


def record(theatre: Theatre) -> dict[str, Any]:
    """Perform the flow, cut its wait short, let its wait-until come, answer its question, and
    return what every stream recorded, normalised."""
    theatre.flow(
        "unchanged",
        [
            {"tool": "wait", "with": {"for": "0s"}},
            {"tool": "wait", "with": {"for": "10m"}},
            {"tool": "wait-until", "with": {"until": "2026-12-11T09:30:00Z"}},
            {"tool": "ask", "with": QUESTION},
        ],
    )
    paused = theatre.perform("unchanged")
    performance = paused.performance_id
    theatre.now += timedelta(minutes=2)
    theatre.resume(performance, now=True, reason="the build is green")
    theatre.now += timedelta(minutes=40)
    theatre.resume(performance)
    theatre.answer(performance, value="yes", reason="looks right")
    streams = [performance, *_runs(theatre, performance)]
    recorded = {
        f"stream{index}": [
            {
                "topic": topic,
                "payload": {k: v for k, v in data.items() if k not in _VOLATILE | {"_lineage"}},
                "lineage": _lineage(data["_lineage"]),
            }
            for topic, data in theatre.events(stream)
        ]
        for index, stream in enumerate(streams)
    }
    result: dict[str, Any] = in_utc(json.loads(_normalised(json.dumps(recorded, sort_keys=True))))
    return result


def _runs(theatre: Theatre, performance: str) -> list[str]:
    """The performance's runs, in the order they started (their seq), as perform and resume sent
    them."""
    runs: list[tuple[int, str]] = []
    for message in theatre.sent:
        run = getattr(message, "run_id", None)
        seq = getattr(message, "seq", None)
        if (
            getattr(message, "performance_id", None) == performance
            and isinstance(run, str)
            and isinstance(seq, int)
            and (seq, run) not in runs
        ):
            runs.append((seq, run))
    return [run for _, run in sorted(runs)]


def _since(captured: dict[str, Any]) -> dict[str, Any]:
    """The fixture with what later changes added on purpose: role-holders records whether the
    person who answered held the question's role (role-holders design D5), and Ada, with no
    people configured, holds director. flow-steps-map (design D4, D5) records the steps as a map
    by id with ``start`` and each step's exits, names each run's step by its id with its ``seq``
    and, after the first, the run it came from and the exit it took, and records ``Run.Exited``
    (``done``) with each ``Run.Ended``, in its lineage. step-exits (design D11) records no
    ``next``, and ends an unrouted timeout ``timed-out``."""
    order: list[str] = []
    for events in captured.values():
        for event in events:
            payload = event["payload"]
            if event["topic"] == "Performance.Started":
                steps = payload.pop("steps")
                order = ids_of(steps)
                payload.update(recorded(steps))
    previous: str | None = None
    for events in captured.values():
        exited: list[tuple[int, dict[str, Any]]] = []
        for at, event in enumerate(events):
            payload = event["payload"]
            if event["topic"] == "Run.Answered":
                payload["holder"] = True
            if event["topic"] == "Run.Started":
                seq = payload.pop("step")
                payload |= {"step": order[seq - 1], "seq": seq}
                if previous is not None:
                    payload["came_from"] = {"run": previous, "exit": "done"}
                previous = payload["run_id"]
            if event["topic"] == "Run.Ended":
                ended = {"topic": "Run.Exited", "payload": {"exit": "done"}}
                exited.append((at + 1, {**ended, "lineage": event["lineage"]}))
        for at, event in reversed(exited):
            events.insert(at, event)
    return captured


def test_wait_wait_until_and_ask_steps_record_what_they_recorded(theatre: Theatre) -> None:
    assert record(theatre) == _since(json.loads(FIXTURE.read_text(encoding="utf-8")))


def test_a_machine_name_with_a_uuid_in_it_takes_no_number() -> None:
    host = "core@mac-0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0.local"
    run = "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
    text = json.dumps({"actor": host, "run_id": run})
    assert json.loads(_normalised(text)) == {"actor": "core@<host>", "run_id": "<id0>"}
