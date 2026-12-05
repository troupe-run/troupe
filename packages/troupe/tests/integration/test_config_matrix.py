"""The follow-the-suggestion matrix for config (spec: commands, "Every config state's fixes are
followed by a test" and "A refusal names only commands its state allows"; config-decider design
D8, D9).

Each of config's states is built on a real git theatre. Every command is asked of it: config set,
unset and mv, troupe sync, sync --force and config get. A command that can be rehearsed is
rehearsed first, and the rehearsal must agree with the real command: both go through, or both are
refused with the same code. Then every command a refusal's fix names is followed, each
alternative the fix offers on the state built again, and must go through. A fix that names
`git checkout --ours` or `--theirs` is followed as it says, before the troupe command after it.
"Resolve each with one troupe config set (or unset) that sets every value named above" is followed
as a set of each conflicting path to one side's value. An allowed command's notice that names
`troupe config drop` or `keep` is followed too.
"""

import asyncio
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from cli_config_merges_shared import BASE, STEPS, YAML, _merge, ok
from gitrepo import AUTHOR, Repo
from runtesting import ADA, ALLOW, theatre
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError

MD = ".troupe/actors/tester.md"
TESTER = ["actors", "tester"]


def _call(method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=Path.cwd(), env=dict(os.environ))
    return asyncio.run(call(method, params, session, lambda _: None))


# The commands asked of every state, as the client protocol takes them.

COMMANDS: dict[str, tuple[str, dict[str, Any]]] = {
    "config set": (
        "config-set",
        {"operations": [{"path": [*TESTER, "workspace"], "value": "worktree"}]},
    ),
    "config unset": (
        "config-set",
        {"operations": [{"path": [*TESTER, "character"], "unset": True}]},
    ),
    "config mv": (
        "config-set",
        {"operations": [{"path": ["actors", "qa"], "renamedFrom": TESTER}]},
    ),
    "sync": ("sync", {}),
    "sync --force": ("sync", {"force": True}),
    "config get": ("config-get", {}),
}
REHEARSED = {"config set", "config unset", "config mv", "sync", "sync --force"}


@dataclass(frozen=True)
class Outcome:
    """What a command did: its result, or the refusal it was refused with."""

    result: Any = None
    refusal: TroupeError | None = None


def _ask(method: str, params: dict[str, Any]) -> Outcome:
    try:
        return Outcome(result=_call(method, params))
    except TroupeError as error:
        return Outcome(refusal=error)


def _git(repo: Repo, *argv: str) -> None:
    subprocess.run(
        ["git", *argv],  # noqa: S607 - git from the test's PATH
        cwd=repo.path,
        env={**repo.env, **AUTHOR},
        capture_output=True,
        check=True,
    )


# Building the states


def _base(repo: Repo, *extra: str) -> None:
    ok("config", "set", *BASE, "actors.tester.character=First.", *extra)
    repo.commit_all("base")


def _branches(repo: Repo, feature: list[str], main: list[str]) -> None:
    _base(repo)
    repo.git("switch", "-q", "-c", "feature")
    ok("config", "set", *feature)
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    ok("config", "set", *main)
    repo.commit_all("main")


def clean(repo: Repo) -> None:
    _base(repo)


def forked(repo: Repo) -> None:
    """Two branches changed different values, merged cleanly: two heads, no conflict."""
    _branches(repo, ["actors.tester.character=Feature."], ['actors.tester.expect=["out/a.txt"]'])
    assert _merge(repo) == 0


def conflicting(repo: Repo) -> None:
    """Two branches set the character differently: a config conflict, and git conflicts the
    character's file from versions troupe wrote."""
    _branches(repo, ["actors.tester.character=Feature."], ["actors.tester.character=Main."])
    assert _merge(repo) != 0


def hand_edited(repo: Repo) -> None:
    _base(repo)
    (repo.path / MD).write_text("Hand.", encoding="utf-8")


def conflict_resolved_by_hand(repo: Repo) -> None:
    conflicting(repo)
    (repo.path / MD).write_text("Hand.", encoding="utf-8")


def conflict_left_by_hand(repo: Repo) -> None:
    conflicting(repo)
    yaml = repo.path / YAML
    yaml.write_bytes(yaml.read_bytes() + b"workspace: theatre\n")


def merged_cleanly(repo: Repo) -> None:
    """git merged the actor's YAML cleanly from versions troupe wrote, in HEAD's merge commit."""
    _branches(
        repo, [STEPS % 1], ["actors.tester.runner=scripted", "actors.tester.workspace=theatre"]
    )
    # Lines far enough apart for git's merge: a change in that fails here rather than skipping.
    assert _merge(repo) == 0


def merge_conflicted(repo: Repo) -> None:
    """git left the YAML conflicted from versions troupe wrote; config has no conflict."""
    _branches(repo, [STEPS % 1], ['actors.tester.expect=["out/other.txt"]'])
    assert _merge(repo) != 0


def merge_conflicted_by_hand(repo: Repo) -> None:
    """git left the YAML conflicted, and the feature's side holds a hand edit troupe never read."""
    _base(repo)
    repo.git("switch", "-q", "-c", "feature")
    yaml = repo.path / YAML
    yaml.write_bytes(yaml.read_bytes().replace(b"exit: 0", b"exit: 7"))
    repo.commit_all("feature, by hand")
    repo.git("switch", "-q", "main")
    ok("config", "set", STEPS % 1)
    repo.commit_all("main")
    assert _merge(repo) != 0


def unreadable(repo: Repo) -> None:
    _base(repo)
    (repo.path / YAML).write_text("runner: [unclosed\n", encoding="utf-8")


def unknown_file(repo: Repo) -> None:
    _base(repo)
    (repo.path / ".troupe/actors/notes.txt").write_text("notes", encoding="utf-8")


def moved_by_hand(repo: Repo) -> None:
    _base(repo)
    _git(repo, "mv", YAML, ".troupe/actors/mover.yaml")
    _git(repo, "mv", MD, ".troupe/actors/mover.md")


def abandoned(repo: Repo) -> None:
    """A hand edit recorded, then the file put back by hand: the next sweep closes a round trip
    that can be dropped."""
    _base(repo)
    yaml = repo.path / YAML
    before = yaml.read_bytes()
    yaml.write_bytes(before + b"workspace: theatre\n")
    ok("sync")
    yaml.write_bytes(before)


STATES: dict[str, Callable[[Repo], None]] = {
    "clean": clean,
    "forked": forked,
    "conflicting": conflicting,
    "hand-edited": hand_edited,
    "conflict resolved by hand": conflict_resolved_by_hand,
    "conflict left by hand": conflict_left_by_hand,
    "merged cleanly": merged_cleanly,
    "merge conflicted": merge_conflicted,
    "merge conflicted by hand": merge_conflicted_by_hand,
    "unreadable": unreadable,
    "unknown file": unknown_file,
    "moved by hand": moved_by_hand,
    "abandoned": abandoned,
}


@dataclass
class Theatres:
    """Each state built again, in a theatre of its own, which the commands then run in."""

    root: Path
    monkeypatch: pytest.MonkeyPatch
    made: int = 0

    def fresh(self, state: str) -> Repo:
        self.made += 1
        repo = theatre(self.root, f"theatre-{self.made}")
        for name, value in {**repo.env, **ADA, **ALLOW}.items():
            self.monkeypatch.setenv(name, value)
        self.monkeypatch.chdir(repo.path)
        STATES[state](repo)
        return repo


# Following a fix


def _alternatives(fix: str) -> list[str]:
    """The alternatives a fix offers, each a sequence of steps."""
    return [
        part for part in re.split(r"(?i),? or (?=run |take |troupe )|\. Or |; or ", fix) if part
    ]


GIT_SIDE = re.compile(r"git checkout --(ours|theirs) (\S+?)\)")
TROUPE = re.compile(
    r"troupe sync --force|troupe sync|troupe config get"
    r"|one troupe config set \(or unset\) that sets every value named above"
    r"|troupe config (?:drop|keep) \S+"
)


def _steps(alternative: str) -> list[str]:
    found = [(m.start(), f"git {m.group(1)} {m.group(2)}") for m in GIT_SIDE.finditer(alternative)]
    found += [(m.start(), m.group(0).rstrip(".;,")) for m in TROUPE.finditer(alternative)]
    return [step for _, step in sorted(found)]


def _resolving_set() -> Outcome:
    conflicts = _call("config-get", {})["conflicts"]
    operations = []
    for conflict in conflicts:
        side = conflict["changes"][0]
        for path in conflict["paths"]:
            entry = next(
                (e for e in side["entries"] if e["path"] == path[: len(e["path"])]),
                None,
            )
            if entry is not None and "after" in entry and entry["path"] == path:
                operations.append({"path": path, "value": entry["after"]})
            else:
                operations.append({"path": path, "unset": True})
    return _ask("config-set", {"operations": operations})


def _follow(repo: Repo, step: str) -> Outcome:
    if step.startswith("git "):
        _, side, path = step.split(" ", 2)
        _git(repo, "checkout", f"--{side}", path)
        return Outcome(result={})
    if step == "troupe sync --force":
        return _ask("sync", {"force": True})
    if step == "troupe sync":
        return _ask("sync", {})
    if step == "troupe config get":
        return _ask("config-get", {})
    if step.startswith("one troupe config set"):
        return _resolving_set()
    verb, change = step.removeprefix("troupe config ").split(" ", 1)
    return _ask(f"config-{verb}", {"change": change})


def _named_by_notices(result: Any) -> list[str]:  # noqa: ANN401
    """The drop and keep an allowed command's notices name."""
    if not isinstance(result, dict):
        return []
    found = []
    for notice in result.get("notices") or []:
        if notice.get("code") == "config.edit-abandoned":
            found += [
                step.rstrip(".;,")
                for step in re.findall(r"troupe config (?:drop|keep) \S+", notice.get("fix", ""))
            ]
    return found


# The matrix


@pytest.mark.parametrize("state", list(STATES))
def test_every_command_and_every_fix_it_names_in_each_config_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    theatres = Theatres(tmp_path, monkeypatch)
    unpredicted: list[str] = []
    for name, (method, params) in COMMANDS.items():
        theatres.fresh(state)
        rehearsed = _ask(method, {**params, "rehearse": True}) if name in REHEARSED else None
        real = _ask(method, params)
        if rehearsed is not None:
            said = rehearsed.refusal.code if rehearsed.refusal is not None else "allowed"
            did = real.refusal.code if real.refusal is not None else "allowed"
            if said != did:
                unpredicted.append(f"{state}: {name}: rehearsal {said}, real {did}")
        if real.refusal is None:
            for index in range(len(_named_by_notices(real.result))):
                # Built again, its change ids are new: follow the same step as this run names it.
                repo = theatres.fresh(state)
                step = _named_by_notices(_ask(method, params).result)[index]
                followed = _follow(repo, step)
                if followed.refusal is not None:
                    unpredicted.append(
                        f"{state}: {name}: its notice's {step!r} was refused "
                        f"{followed.refusal.code}: {followed.refusal.problem}"
                    )
            continue
        refusal = real.refusal
        for alternative in _alternatives(refusal.fix):
            steps = _steps(alternative)
            if not steps:
                continue
            repo = theatres.fresh(state)
            _ask(method, params)  # refused again, as before: nothing changed
            for step in steps:
                followed = _follow(repo, step)
                if followed.refusal is not None:
                    unpredicted.append(
                        f"{state}: {name} refused {refusal.code}; its fix's {step!r} was refused "
                        f"{followed.refusal.code}: {followed.refusal.problem}"
                    )
                    break
    assert unpredicted == []
