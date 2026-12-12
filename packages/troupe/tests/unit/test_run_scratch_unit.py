"""A run's scratch directory: refused inside the theatre, made where it's told, and removed, or
named in a notice when it can't be (spec: effects, "Every run gets scratch space outside its
declaration"; declared-effects design D6; runner-resume design D10). What a recorded path must be
to be removed is in test_recorded_scratch_unit.py; these cover the rest of ``scratch``
(run-limits-runtime-tests design D1)."""

import errno
import shutil
from pathlib import Path

import pytest

from troupe.core import defaults
from troupe.core.errors import TroupeError
from troupe.core.runners.scratch import (
    is_scratch,
    make_scratch,
    refuse_scratch_in_theatre,
    remove_recorded_scratch,
    remove_scratch,
)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    made = tmp_path / "scratch-root"
    made.mkdir()
    monkeypatch.setattr(defaults, "RUN_SCRATCH_ROOT", str(made))
    return made


def test_a_scratch_root_inside_the_theatre_is_refused_naming_both_and_how_to_move_it(
    tmp_path: Path,
) -> None:
    theatre = tmp_path / "theatre"
    inside = theatre / "scratch"
    inside.mkdir(parents=True)
    with pytest.raises(TroupeError) as caught:
        refuse_scratch_in_theatre(inside, theatre)
    refused = caught.value
    assert refused.code == "run.scratch-in-theatre"
    assert refused.problem == (
        f"Runs' scratch directories would be made in {inside}, which is inside the theatre "
        f"{theatre}, so what a run writes there would be among your files."
    )
    assert refused.fix == (
        "Set RUN_SCRATCH_ROOT to a directory outside the theatre, or leave it unset to use the "
        "platform's temporary directory."
    )
    assert refused.details == {"scratchRoot": str(inside)}


def test_a_theatre_inside_the_scratch_root_is_allowed_and_the_root_comes_back_resolved(
    tmp_path: Path,
) -> None:
    outer = tmp_path / "outer"
    theatre = outer / "theatre"
    theatre.mkdir(parents=True)
    assert refuse_scratch_in_theatre(outer / "." / "theatre" / "..", theatre) == outer.resolve()


def test_a_scratch_directory_is_made_in_the_root_it_is_given_not_the_default(
    tmp_path: Path, root: Path
) -> None:
    given = tmp_path / "given"
    given.mkdir()
    made = make_scratch(given)
    assert made.parent == given
    assert made.name.startswith(defaults.RUN_SCRATCH_PREFIX)
    assert list(root.iterdir()) == []


def _failing_rmtree(error: OSError) -> object:
    def rmtree(path: object, *_: object, **__: object) -> None:
        raise error

    return rmtree


def test_a_scratch_directory_that_cant_be_removed_is_a_notice_naming_it_and_the_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch = tmp_path / "troupe-scratch-held"
    error = PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(shutil, "rmtree", _failing_rmtree(error))
    notice = remove_scratch(scratch)
    assert notice is not None
    assert notice.code == "run.scratch-not-removed"
    assert notice.problem == (
        f"The run's scratch directory {scratch} couldn't be removed: Permission denied."
    )
    assert notice.fix == (
        f"Remove {scratch} yourself once nothing is using it; nothing in it is needed."
    )
    assert notice.path == str(scratch)
    assert notice.details == {"scratch": str(scratch)}


def test_a_removal_error_with_no_reason_is_named_by_its_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch = tmp_path / "troupe-scratch-held"
    monkeypatch.setattr(shutil, "rmtree", _failing_rmtree(IsADirectoryError()))
    notice = remove_scratch(scratch)
    assert notice is not None
    assert notice.problem.endswith("couldn't be removed: IsADirectoryError.")


def test_a_scratch_directory_already_gone_is_no_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "rmtree", _failing_rmtree(FileNotFoundError()))
    assert remove_scratch(tmp_path / "troupe-scratch-gone") is None


def test_an_absolute_path_climbing_back_into_the_root_with_dotdot_isnt_scratch(root: Path) -> None:
    """Its parent resolves to the root and its name has the prefix, so only the ``..`` refuses
    it."""
    (root / f"{defaults.RUN_SCRATCH_PREFIX}a").mkdir()
    recorded = root / f"{defaults.RUN_SCRATCH_PREFIX}a" / ".." / f"{defaults.RUN_SCRATCH_PREFIX}b"
    (root / f"{defaults.RUN_SCRATCH_PREFIX}b").mkdir()
    assert not is_scratch(str(recorded))


def test_a_relative_name_read_from_inside_the_root_isnt_scratch(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its parent, ``.``, resolves to the root from there, so only being relative refuses it."""
    monkeypatch.chdir(root)
    (root / f"{defaults.RUN_SCRATCH_PREFIX}rel").mkdir()
    assert not is_scratch(f"{defaults.RUN_SCRATCH_PREFIX}rel")


def test_a_recorded_path_troupe_didnt_make_is_the_notice_s_path_and_said_to_be_left(
    root: Path,
) -> None:
    recorded = str(root.parent / "precious")
    notice = remove_recorded_scratch(recorded)
    assert notice is not None
    assert notice.path == recorded
    assert notice.problem == (
        f"The run's recorded scratch directory {recorded} isn't one troupe makes (in {root}, "
        f"named {defaults.RUN_SCRATCH_PREFIX}...), so it was left as it is."
    )
    assert notice.fix == (
        f"Look at {recorded} and remove it yourself only if it holds nothing you need."
    )
