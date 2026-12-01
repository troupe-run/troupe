"""Helpers for flows' tests: actors that work in worktrees, a flow of them in config, performing
it in process, and reading back what it recorded (spec: flows; actor-sequences)."""

import asyncio
import json
from typing import Any
from uuid import UUID

from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, script
from storetesting import git_service
from troupe.core.artifacts import load_store
from troupe.core.client import messages as m
from troupe.core.config.changes import change
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.config.stream import record as record_config
from troupe.core.runs.perform import perform

EVERYWHERE = {"write": ["**"]}
FAIL = {"event": {"type": "result", "status": "error", "reason": "other", "message": "no"}}
ADA = {"TROUPE_ACTOR": "human:ada@example.com"}


def actor(
    made: Harness,
    name: str,
    *steps: dict[str, Any],
    **fields: Any,  # noqa: ANN401
) -> None:
    """Define a worktree actor that may write anything and runs ``steps``."""
    made.configure(
        {
            "actor": name,
            "runner": "scripted",
            "options": script(*steps),
            "effectCheck": {"kind": "none"},
            "effects": EVERYWHERE,
            "workspace": "worktree",
            **fields,
        }
    )


def flow(made: Harness, name: str, steps: list[dict[str, Any]]) -> None:
    """Define the flow ``name`` and commit config, so the theatre's HEAD holds it."""
    store = git_service(made.repo, env={**ADA, **made.env})
    merged = read_config(store)
    entries = change(merged.config, [(["flows", name], {"steps": steps})])
    record_config(store.command(via="cli"), merged, entries, [])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def run_flow(made: Harness, name: str, direction: str | None = None) -> m.RunSummary:
    asked: dict[str, Any] = {"actor": name}
    if direction is not None:
        asked["direction"] = direction
    parsed = m.PerformRequest.from_data(asked)
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.run is not None
    return result.run


def events(made: Harness, stream: str) -> list[tuple[str, dict[str, Any]]]:
    store = made.backends().event_store(made.session())
    return [
        (event.topic.split(":")[1], {**json.loads(event.state), "_lineage": event.lineage})
        for event in store.history(UUID(stream))
    ]


def runs_of(made: Harness, performance: str) -> list[str]:
    """The performance's runs, in the order their starts were sent."""
    return [
        u["runId"]
        for u in made.updates
        if u.get("kind") == "started" and u["performanceId"] == performance
    ]


def direction_of(made: Harness, run_id: str) -> str:
    [(_, started), *_] = events(made, run_id)
    artifacts = load_store("local", made.repo.path / ".troupe" / "local" / "artifacts")
    return artifacts.read(started["direction"]).decode("utf-8")


def three_steps(made: Harness) -> None:
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "from the reviewer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"actor": "reviewer", "direction": "Review what the writer changed."},
            {"actor": "tester"},
        ],
    )


def settle(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    """Settle through ``handler`` (accept, discard, reject), as the CLI does."""
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))
