"""A run's scratch directory: made for each run outside its workspace, removed when it ends, and
kept, named in the outcome, while it's paused (spec: effects, "Every run gets scratch space outside
its declaration"; declared-effects design D6; runner-resume design D7, D10). Split from
``troupe.core.runners.host``, which makes and removes one around each run.
"""

import os
import shutil
import tempfile
from pathlib import Path

from troupe.core import defaults
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice


def refuse_scratch_in_theatre(root: Path, theatre: Path) -> Path:
    """``root``, where runs' scratch directories are made, unless it's inside the theatre, which
    is refused before anything is recorded (spec: effects, "Every run gets scratch space outside
    its declaration")."""
    resolved, inside = root.resolve(), theatre.resolve()
    # A theatre inside the root is fine: each run's directory is a new one made in the root.
    if resolved.is_relative_to(inside):
        raise TroupeError(
            "run.scratch-in-theatre",
            problem=f"Runs' scratch directories would be made in {root}, which is inside the "
            f"theatre {theatre}, so what a run writes there would be among your files.",
            fix="Set RUN_SCRATCH_ROOT to a directory outside the theatre, or leave it unset to "
            "use the platform's temporary directory.",
            details={"scratchRoot": str(root)},
        )
    return resolved


def make_scratch(root: Path | None = None) -> Path:
    """A new, empty scratch directory for one run, under ``root`` or the platform's temporary
    directory (spec: effects; declared-effects design D6). 0700 on POSIX."""
    base = root if root is not None else defaults.run_scratch_root()
    return Path(tempfile.mkdtemp(prefix=defaults.RUN_SCRATCH_PREFIX, dir=base))


def remove_scratch(scratch: Path) -> Notice | None:
    """Remove a run's scratch directory and all it holds. A failure is a notice naming it, never a
    failed run: nothing in it was ever the theatre's."""
    try:
        shutil.rmtree(scratch)
    except FileNotFoundError:
        return None
    except OSError as error:
        return Notice(
            "run.scratch-not-removed",
            problem=f"The run's scratch directory {scratch} couldn't be removed: "
            f"{error.strerror or type(error).__name__}.",
            fix=f"Remove {scratch} yourself once nothing is using it; nothing in it is needed.",
            path=str(scratch),
            details={"scratch": str(scratch)},
        )
    return None


def is_scratch(recorded: str) -> bool:
    """Whether ``recorded``, a scratch directory's path as an event holds it, names one troupe
    makes: absolute, with no ``..``, directly in the scratch root (both resolved, so a root
    through a symlink matches), its name starting with the scratch prefix. Anything else isn't
    troupe's to remove or to run an agent in (runner-resume D10, D12; review of 4d7cbb0d)."""
    path = Path(recorded)
    if not path.is_absolute() or ".." in path.parts:
        return False
    root = os.path.normcase(defaults.run_scratch_root().resolve())
    return os.path.normcase(path.parent.resolve()) == root and path.name.startswith(
        defaults.RUN_SCRATCH_PREFIX
    )


def remove_recorded_scratch(recorded: str) -> Notice | None:
    """Remove the scratch directory an event recorded, as ``remove_scratch`` does, only when it
    names one troupe makes; else leave it, with a notice naming it."""
    if not is_scratch(recorded):
        return Notice(
            "run.scratch-not-removed",
            problem=f"The run's recorded scratch directory {recorded} isn't one troupe makes (in "
            f"{defaults.run_scratch_root()}, named {defaults.RUN_SCRATCH_PREFIX}...), so it "
            "was left as it is.",
            fix=f"Look at {recorded} and remove it yourself only if it holds nothing you need.",
            path=recorded,
            details={"scratch": recorded},
        )
    return remove_scratch(Path(recorded))
