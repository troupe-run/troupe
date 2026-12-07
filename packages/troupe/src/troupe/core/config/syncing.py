"""Syncing config with its files: the sweep, a command's own change, and the write, as one step
every command that uses config takes, decided by the config decider (spec: commands,
config-hand-edits, config-files; hand-edit-sweep design D1, D7, D8, D10, D11; config-decider
design D1 to D7).

This module is the handler. Holding the config files' lock around the whole command (the
``Handler``'s guard, rehearsals included), it:

1. reads the config stream, folded, and what only this clone can see: git's merges and the
   runners installed here;
2. sweeps the files (``troupe.core.config.sweep``): each meaningful hand edit, file by file,
   worked out against the config a rename of files already moved by hand leaves when there is
   one (``deciding.own_change``);
3. decides (``troupe.core.config.deciding``): the one batch, ``Settled`` when the stream has
   forked, the sweep's edits and the command's own change, or a refusal;
4. checks the files plan, which only this clone can make and which can only refuse: a file it
   can't replace, or one git merged that this command may not rewrite;
5. runs the decision's effects around its record: the store's own check of the batch first, then
   each new file staged (``before``), every file still what the sweep read (``at-record``), the
   record, then the files moved into place and marked resolved (``after``, a failure becoming a
   notice).

Each recorded hand edit is reported as ``config.hand-edit-recorded``, and each conflicting value a
hand edit resolved as ``config.conflict-resolved``, so nothing is resolved without the person
seeing it (owner, 2026-11-21). A sweep that puts a file back is reported as
``config.edit-abandoned``, and troupe sync asks again while the round trip can be dropped
(``troupe.core.config.abandoned``; abandoned-edits design D5).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from troupe.core import interim
from troupe.core.config import abandoned, aggregate, deciding
from troupe.core.config.deciding import ConfigState, Outcome
from troupe.core.config.kinds import staged_name, staged_target
from troupe.core.config.merge import Merged
from troupe.core.config.moves import already_moved, renames
from troupe.core.config.projection import (
    Action,
    Flushed,
    Plan,
    Resolved,
    execute,
    file_hash,
    locked,
    mark_resolved,
    merge_notices,
    merges,
    plan,
    refuse,
    stage,
    still,
)
from troupe.core.config.stream import read
from troupe.core.config.sweep import Edit, Swept, remember_present, sweep
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore, Unknown
from troupe.core.events.decider import Allowed, Decision, Effect, Handler, LineageRole, run_effects
from troupe.core.events.lineage import Actor
from troupe.core.events.port import BatchPlan
from troupe.core.notices import Notice
from troupe.core.settings import OFF, Marking
from troupe.core.theatre import THEATRE_DIR
from troupe.core.vcs import MergeSides
from troupe.platform.files import WaitCallback

Operation = tuple[Sequence[str], object]


@dataclass(frozen=True)
class Synced:
    """What a sync did, or in a rehearsal would do."""

    merged: Merged
    """Config as the sync leaves it (in a rehearsal, as it would)."""
    edits: tuple[Edit, ...] = ()
    """The hand edits recorded (in a rehearsal, that would be)."""
    sweep_change: str | None = None
    """The change id the recorded hand edits share."""
    change: str | None = None
    """The command's own change id, when it recorded one."""
    entries: list[dict[str, Any]] = field(default_factory=list)
    """The command's own change's entries."""
    actions: tuple[Action, ...] = ()
    own: frozenset[str] = frozenset()
    """The files the command's own change wrote or removed."""
    kept: dict[str, str] = field(default_factory=dict)
    resolved: Resolved = field(default_factory=lambda: Resolved({}))
    notices: list[Notice] = field(default_factory=list)


@dataclass(frozen=True)
class Request:
    """How a command syncs: its own change (``operations``), and what it may do."""

    operations: Sequence[Operation] = ()
    reason: str | None = None
    actor: Actor | None = None
    force: bool = False
    rehearse: bool = False
    query: bool = False
    """``config get``: sweeps and records, but writes no file and records nothing short of
    resolving every conflict."""
    resolve_all: bool = False
    """``troupe sync``: may rewrite every file git merged from troupe's versions (design D7 of
    config-projection-conflicts)."""
    marking: Marking | None = None
    on_wait: WaitCallback | None = None
    runs_now: bool = False
    """``perform``: the run it starts names config's new heads, so a round trip its sweep closes
    can't be dropped (abandoned-edits design D5)."""


def sync_config(theatre: Path, store: EventStore, request: Request) -> Synced:
    """Sweep, decide, record and write, as ``request`` asks (see the module's docstring)."""
    troupe_dir = theatre / THEATRE_DIR
    run = _Run(troupe_dir, store, request)
    handler: Handler[ConfigState, None, Synced] = Handler(
        read=run.read,
        decide=run.decide,
        execute=run.execute,
        after_decide=[run.check_files],
        guard=lambda: locked(troupe_dir, request.on_wait),
    )
    return handler.handle(rehearse=run.rehearse if request.rehearse else None)


def _outcome(decided: Allowed) -> Outcome:
    outcome = decided.result
    if not isinstance(outcome, Outcome):
        raise TypeError(f"a config decision answers an Outcome, not {outcome!r}")
    return outcome


class _Run:
    """One sync's handler: what it read of the files, and what its effects did."""

    def __init__(self, troupe_dir: Path, store: EventStore, request: Request) -> None:
        self.troupe_dir, self.store, self.request = troupe_dir, store, request
        self.found: dict[str, MergeSides] = {}
        self.swept = Swept()
        self.first: Plan | None = None
        """The files plan the check made, before anything was staged."""
        self.resolve: frozenset[str] = frozenset()
        self.done: Plan | None = None
        """The files plan the write carried out."""
        self.outcome: Outcome | None = None
        self.staged: list[str] = []
        self.after: list[Notice] = []
        """Notices of ``after`` effects that failed: the change stands."""
        self.change: str | None = None
        """The command's own change id, once its commands are made."""
        self.recorded = 0
        """How many events the batch recorded."""

    # Reading and deciding

    def read(self) -> tuple[ConfigState, None]:
        """The config stream, folded, and what this clone sees: git's merges, the runners
        installed, and the sweep of the files (design D1, D4, D6)."""
        state = deciding.fold(self.store.history(aggregate.STREAM), interim.installed_here())
        self.found = dict(merges(self.store.vcs))
        self.swept = self._sweep(state)
        return state, None

    def _sweep(self, state: ConfigState) -> Swept:
        merged, request = state.merged, self.request
        moves = renames(request.operations)
        if any(already_moved(self.troupe_dir, path, source) for path, source in moves):
            # A rename of files already moved by hand: the person's rename first, then the sweep
            # against the config it leaves, so the moved files read as the renamed entity's
            # (config-mv design D5). A refusal here is the decider's own.
            _, after_own = deciding.own_change(state, request.operations)
            swept = sweep(
                self.troupe_dir,
                after_own,
                merged.files,
                self.found,
                force=request.force,
                config_before=merged.config,
            )
            return replace(swept, own_first=True)
        return sweep(self.troupe_dir, merged.config, merged.files, self.found, force=request.force)

    def command(self) -> deciding.ConfigCommand:
        request = self.request
        if request.query:
            return deciding.Get(self.swept)
        if request.operations:
            return deciding.Change(tuple(request.operations), self.swept)
        return deciding.Sync(self.swept, resolve_all=request.resolve_all, force=request.force)

    def decide(self, state: ConfigState) -> Decision:
        return deciding.decide(state, self.command())

    def check_files(self, state: ConfigState, decided: Allowed) -> None:
        """The files plan, which only this clone can make: refused when it would replace a file
        troupe didn't write, or rewrite one git merged that this command may not (design D7 of
        config-projection-conflicts). It can only refuse."""
        outcome = _outcome(decided)
        self.outcome = outcome
        if not outcome.writes:
            return
        own = set(outcome.own)
        self.resolve = (
            frozenset(self.found) if outcome.resolve_merged else frozenset(own & self.found.keys())
        )
        self.first = plan(
            self.troupe_dir,
            outcome.files,
            outcome.vouched,
            force=self.request.force,
            merged=self.found,
            resolve=self.resolve,
        )
        refuse(self.first)

    # Running

    def commands(self, decided: Allowed) -> dict[LineageRole, Command]:
        """The commands the batch records with, one per role it holds: the person's, and the
        files' unknown author's (design D2)."""
        roles = {emit.lineage for emit in decided.emits}
        found: dict[LineageRole, Command] = {}
        if "command" in roles:
            found["command"] = self.store.command(
                via="cli", reason=self.request.reason, actor=self.request.actor
            )
        if "file" in roles:
            found["file"] = self.store.command(via="file", actor=Unknown())
        return found

    def ready(
        self, state: ConfigState, decided: Allowed, commands: Mapping[LineageRole, Command]
    ) -> BatchPlan | None:
        """The store's own check of the batch, before any effect (design D7)."""
        if not decided.emits:
            return None
        checked = deciding.plan_for(state)
        self.store.check_record(checked, [command.lineage() for command in commands.values()])
        return checked

    def execute(self, state: ConfigState, decided: Allowed) -> Synced:
        outcome = _outcome(decided)
        commands = self.commands(decided)
        own_command = commands.get("command")
        self.change = own_command.change if own_command is not None else None
        checked: list[BatchPlan | None] = []
        recorded: list[Any] = []

        def ready() -> None:
            checked.append(self.ready(state, decided, commands))

        def write(results: Mapping[str, Any]) -> None:
            recorded.extend(
                deciding.record(self.store, state, decided.emits, commands, checked=checked[-1])
            )
            self.recorded = len(recorded)

        try:
            results = run_effects(decided, self._do, write, self._notice, ready=ready)
        except BaseException:
            if not recorded:
                for path in self.staged:
                    (self.troupe_dir / staged_name(path)).unlink(missing_ok=True)
            raise
        file = commands.get("file")
        sweep_change = file.change if file is not None else None
        command = commands.get("command")
        if not outcome.writes:
            return self._got(state, outcome, sweep_change)
        trips = abandoned.report(
            self.store, self.troupe_dir, sweep_change, runs_now=self.request.runs_now
        )
        if self.request.resolve_all:
            trips.extend(abandoned.remind(self.store, self.troupe_dir, sweep_change))
        swept = self.swept
        return Synced(
            read(self.store),
            swept.edits,
            sweep_change,
            command.change if command is not None else None,
            list(outcome.entries),
            self.done.changes if self.done is not None else (),
            outcome.own,
            results.get("write", {}),
            results.get("mark", Resolved({})),
            [
                *swept.notices,
                *_edit_notices(swept.edits, sweep_change),
                # rehearse=None would read the same: it's only ever a truth value (#671).
                *_resolved_notices(state.merged, swept, rehearse=False),  # pragma: no mutate
                *trips,
                *self.after,
            ],
        )

    def _got(self, state: ConfigState, outcome: Outcome, sweep_change: str | None) -> Synced:
        """config get's result: the hand edits recorded, and no file written."""
        merged, swept = state.merged, self.swept
        if outcome.unrecorded:
            return Synced(merged, notices=[*swept.notices, *_unrecorded(merged, swept)])
        if not outcome.recorded:
            return Synced(merged, notices=list(swept.notices))
        remember_present(self.troupe_dir)
        trips = abandoned.report(self.store, self.troupe_dir, sweep_change)
        return Synced(
            read(self.store),
            swept.edits,
            sweep_change,
            notices=[
                *swept.notices,
                *_edit_notices(swept.edits, sweep_change),
                # rehearse=None would read the same: it's only ever a truth value (#671).
                *_resolved_notices(merged, swept, rehearse=False),  # pragma: no mutate
                *trips,
            ],
        )

    def rehearse(self, state: ConfigState, decided: Allowed) -> Synced:
        """What the command would do, with every check it would make, the store's included, and
        nothing staged, recorded or written (design D7)."""
        outcome = _outcome(decided)
        self.ready(state, decided, self.commands(decided))
        merged, swept = state.merged, self.swept
        if not outcome.writes and (outcome.unrecorded or not outcome.recorded):
            return self._got(state, outcome, None)
        notices = [
            *swept.notices,
            *_edit_notices(swept.edits, None, rehearse=True),
            *_resolved_notices(merged, swept, rehearse=True),
        ]
        if not outcome.writes:
            return Synced(replace(merged, config=outcome.config), swept.edits, notices=notices)
        first = self.first if self.first is not None else Plan(())
        marks = mark_resolved(
            self.store.vcs, first, self.found, self.request.marking or OFF, rehearse=True
        )
        return Synced(
            replace(merged, config=outcome.config),
            swept.edits,
            entries=list(outcome.entries),
            actions=first.changes,
            own=outcome.own,
            resolved=marks,
            notices=notices,
        )

    # Effects

    def _expect(self) -> dict[str, bytes | None]:
        """The bytes the sweep read for each file a write may replace: a file forced past isn't
        checked."""
        swept, force = self.swept, self.request.force
        return {p: d for p, d in swept.seen.items() if p not in swept.refused or not force}

    def _do(self, effect: Effect) -> Any:  # noqa: ANN401
        if effect.kind == "stage":
            path = str(effect.arguments["path"])
            stage(self.troupe_dir, path, effect.arguments["data"])
            self.staged.append(path)
            return None
        if effect.kind == "still":
            if self.first is not None:
                still(self.troupe_dir, self.first, self._expect())
            return None
        if effect.kind == "write":
            return self._write()
        if effect.kind == "mark":
            if self.done is None:
                return Resolved({})
            return mark_resolved(self.store.vcs, self.done, self.found, self.request.marking or OFF)
        raise TypeError(f"config has no effect {effect.kind!r}")

    def _write(self) -> dict[str, str]:
        """Plan the files again with the command's own files vouched for, and move every file
        into place, checking each is still what the sweep read (design D9, D10)."""
        outcome = self.outcome
        if self.first is None or outcome is None:
            return {}
        vouched = dict(outcome.vouched)
        for path in outcome.own:
            if path in outcome.files:
                hashed = file_hash(outcome.files[path])
                vouched[path] = vouched.get(path, frozenset()) | {hashed}
        done = plan(
            self.troupe_dir,
            outcome.files,
            vouched,
            force=self.request.force,
            merged=self.found,
            resolve=self.resolve,
        )
        refuse(done)
        kept = execute(self.troupe_dir, done, self._expect())
        remember_present(self.troupe_dir)
        self.done = done
        return kept

    def _notice(self, effect: Effect, error: TroupeError) -> None:
        """An ``after`` effect that failed: the change stands, and the write is left for the next
        sync to finish (design D5). Named as what happened, never as the refusal it would have
        been before the record."""
        file = error.details.get("file") if isinstance(error.details.get("file"), str) else None
        details: dict[str, Any] = {"cause": error.code}
        if file is not None:
            details["file"] = file
        if self.change is not None:
            details["change"] = self.change
        recorded = f"the change {self.change}" if self.change is not None else "the hand edits"
        if self.recorded == 0:
            recorded = "nothing new"
        if error.code == "config.file-changing" and file is not None:
            why = f"{file} changed after troupe read it, so troupe left it as it is"
            fix = (
                "Finish saving the file, then run troupe sync: it reads your edit back and "
                "finishes writing the files."
            )
        else:
            why = error.problem.rstrip(".")
            fix = error.fix
        self.after.append(
            Notice(
                "config.write-unfinished",
                problem=f"troupe recorded {recorded}, but didn't finish writing config files: "
                f"{why}.",
                fix=fix,
                path=error.path,
                details=details,
            )
        )


def _left(merged: Merged, swept: Swept) -> list[list[str]]:
    """The conflicting paths no hand edit sets or unsets."""
    set_by_edits = [tuple(entry["path"]) for entry in swept.entries]
    return [
        list(path)
        for conflict in merged.conflicts
        for path in conflict.paths
        if not any(path[: len(p)] == p or p[: len(path)] == path for p in set_by_edits)
    ]


def _unrecorded(merged: Merged, swept: Swept) -> list[Notice]:
    """config get's notice that hand edits weren't recorded, since they leave conflicts."""
    if not swept.edits:
        return []
    files = [f"{THEATRE_DIR}/{edit.path}" for edit in swept.edits]
    left = _left(merged, swept)
    return [
        Notice(
            "config.hand-edit-unrecorded",
            problem=f"Edits to {', '.join(files)} aren't recorded yet: config has conflicts, and "
            f"they leave {', '.join(shown(p) for p in left) or 'some'} unresolved.",
            fix="Set every conflicting value, in the files or with troupe config set; config get "
            "shows both sides.",
            details={"files": files, "left": left},
        )
    ]


def _resolved_notices(merged: Merged, swept: Swept, rehearse: bool) -> list[Notice]:
    """A config.conflict-resolved notice for each conflicting value a hand edit sets or unsets."""
    found: list[Notice] = []
    for conflict in merged.conflicts:
        for path in conflict.paths:
            for edit in swept.edits:
                entry = next(
                    (e for e in edit.entries if tuple(e["path"]) == path[: len(e["path"])]),
                    None,
                )
                if entry is None:
                    continue
                found.append(_resolved_notice(path, edit, entry, conflict.changes, rehearse))
    return found


def _resolved_notice(
    path: tuple[str, ...],
    edit: Edit,
    entry: Mapping[str, Any],
    changes: Sequence[Any],
    rehearse: bool,
) -> Notice:
    file = f"{THEATRE_DIR}/{edit.path}"
    details: dict[str, Any] = {
        "path": list(path),
        "file": file,
        "changes": [c.change for c in changes],
    }
    unset = "after" not in entry or tuple(entry["path"]) != path
    took = "unset it" if unset else f"took {_shown_value(entry['after'])}"
    if unset:
        details["unset"] = True
    else:
        details["value"] = entry["after"]
    if rehearse:
        details["rehearsal"] = True
    verb = "would resolve" if rehearse else "resolved"
    return Notice(
        "config.conflict-resolved",
        problem=f"The edit to {file} {verb} the conflict on {shown(path)}: it {took}, over the "
        f"changes {', '.join(details['changes'])}.",
        fix="Nothing to do if that's what you meant; otherwise set the value again.",
        details=details,
    )


def _shown_value(value: object) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def _edit_notices(
    edits: Sequence[Edit], change_id: str | None, *, rehearse: bool = False
) -> list[Notice]:
    """A config.hand-edit-recorded notice for each hand edit."""
    found: list[Notice] = []
    for edit in edits:
        file = f"{THEATRE_DIR}/{edit.path}"
        moved = next((e for e in edit.entries if "renamedFrom" in e), None)
        if moved is not None:
            found.append(_move_notice(file, moved, change_id, rehearse=rehearse))
            continue
        details: dict[str, Any] = {"file": file, "entries": len(edit.entries)}
        if change_id is not None:
            details["change"] = change_id
        if rehearse:
            details["rehearsal"] = True
        verb = "would record" if rehearse else "recorded"
        values = f"{len(edit.entries)} value{'s' if len(edit.entries) != 1 else ''}"
        what = (
            f"{file} going missing as removing what it held"
            if edit.after is None
            else f"the edit to {file}"
        )
        if edit.after is None:
            details["removed"] = True
        found.append(
            Notice(
                "config.hand-edit-recorded",
                problem=f"troupe {verb} {what}, as a change by an unknown author ({values}).",
                fix="Nothing to do: the file is what config says now.",
                details=details,
            )
        )
    return found


def _move_notice(
    file: str, entry: dict[str, Any], change_id: str | None, *, rehearse: bool
) -> Notice:
    """A config.hand-move-recorded notice for a hand move (config-mv design D6)."""
    old, new = shown(entry["renamedFrom"]), shown(entry["path"])
    details: dict[str, Any] = {"file": file, "from": old, "to": new}
    if change_id is not None:
        details["change"] = change_id
    if rehearse:
        details["rehearsal"] = True
    verb = "would record" if rehearse else "recorded"
    return Notice(
        "config.hand-move-recorded",
        problem=f"troupe {verb} the files moved to {file} as renaming {old} to {new}, by an "
        "unknown author.",
        fix="Nothing to do: its history and runs follow it to the new name.",
        details=details,
    )


def file_notices(synced: Synced) -> list[Notice]:
    """The notices of the files a sync changed: those its own change didn't write as rewrites, and
    merge notices for all of them."""

    def target(action: Action) -> str:
        return staged_target(action.path) or action.path

    others = tuple(a for a in synced.actions if target(a) not in synced.own)
    own = tuple(a for a in synced.actions if target(a) in synced.own)
    return [
        *Flushed(others, synced.kept, synced.resolved).notices(),
        *merge_notices(own, synced.kept, synced.resolved),
    ]
