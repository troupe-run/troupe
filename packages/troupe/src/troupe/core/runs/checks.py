"""What a step's run is checked against: its expected files, which must change (its effect
check), and its declared effects, which every change must keep to (its audit) (spec: effects;
declared-effects design D3, D4; runner-resume D10)."""

from collections.abc import Mapping
from pathlib import Path, PurePosixPath

from troupe.core.client import messages as m
from troupe.core.runners.effects import (
    DeclaredEffects,
    EffectCheck,
    ExpectedFiles,
    NoEffectExpected,
)
from troupe.core.runs.plan import _What
from troupe.core.vcs import Vcs
from troupe_plugin_sdk.effects import Effects


def expected_files_for(
    what: _What, workspace: Path, before: Mapping[str, str] | None = None
) -> EffectCheck:
    """The run's expected files, read in its workspace: checked only for an ok result.
    ``before``: their sha256 at the run's start, by configured path, a file it leaves out not
    existing then, as a pause recorded it, for a run carried on in a later process
    (runner-resume D10)."""
    check = what.effect_check
    if isinstance(check, m.NoEffectCheck):
        return NoEffectExpected()
    paths = {path: workspace.joinpath(*PurePosixPath(path).parts) for path in check.paths}
    if before is not None and not before.keys() <= paths.keys():
        raise ValueError("a recorded snapshot names only the run's expected files")
    given = None if before is None else {at: before.get(path) for path, at in paths.items()}
    return ExpectedFiles(list(paths.values()), before=given)


def expected_data(effect: EffectCheck, what: _What, workspace: Path) -> dict[str, str] | None:
    """The expected files' sha256 at the run's start, by configured path, leaving out those that
    didn't exist, as Run.Paused's ``expected`` records it; None when nothing is expected, or it
    isn't taken yet."""
    check = what.effect_check
    if not isinstance(effect, ExpectedFiles) or isinstance(check, m.NoEffectCheck):
        return None
    taken = effect.taken
    if taken is None:
        return None
    found = {
        path: workspace.joinpath(*PurePosixPath(path).parts).absolute() for path in check.paths
    }
    return {path: sha for path, at in found.items() if (sha := taken.get(at)) is not None}


def declared_effects(what: _What) -> Effects:
    """What the run's actor may change, as its audit checks it."""
    declared = what.effects
    return Effects(
        write=tuple(declared.write), delete=tuple(declared.delete), move=tuple(declared.move)
    )


def audit_for(
    what: _What, workspace: Path, vcs: Vcs, baseline: str | None = None
) -> DeclaredEffects:
    """The audit of every change the run makes in its workspace against its declared effects,
    whatever its outcome (spec: effects; declared-effects design D3, D4; failed-run-audit design
    D1). A worktree run's changes are measured from its baseline, a run in the theatre's from the
    theatre as it was when the run started."""
    effects = declared_effects(what)

    # One reader for the start and the end: the workspace is located in its repository once
    # (git-once-per-command design D4).
    states = vcs.file_states_in(workspace)

    def now() -> Mapping[str, str]:
        return states()

    def start() -> Mapping[str, str]:
        return states(baseline) if baseline is not None else now()

    return DeclaredEffects(what.actor, effects, start, now, in_theatre=baseline is None)
