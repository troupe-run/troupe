"""A scratch directory's path read from an event is removed, or run in again, only when it names
one troupe makes: absolute, directly in the scratch root, named with the scratch prefix. Any other
path is left as it is, with a notice (runner-resume D10, D12; review of 4d7cbb0d)."""

from pathlib import Path

import pytest

from troupe.core import defaults
from troupe.core.notices import Notice
from troupe.core.runners.scratch import is_scratch, make_scratch, remove_recorded_scratch
from troupe.core.runs.reentry import _scratch


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    made = tmp_path / "scratch-root"
    made.mkdir()
    monkeypatch.setattr(defaults, "RUN_SCRATCH_ROOT", str(made))
    return made


def _hostile(root: Path) -> dict[str, Path | str]:
    """Paths an edited event could name, each holding something that must survive."""
    outside = root.parent / "precious"
    unprefixed = root / "precious"
    deeper = root / f"{defaults.RUN_SCRATCH_PREFIX}a" / f"{defaults.RUN_SCRATCH_PREFIX}b"
    for each in (outside, unprefixed, deeper):
        each.mkdir(parents=True)
        (each / "keep.txt").write_text("keep\n", encoding="utf-8")
    return {
        "outside the root": outside,
        "without the prefix": unprefixed,
        "below a scratch directory": deeper,
        "climbing out with ..": str(
            root / f"{defaults.RUN_SCRATCH_PREFIX}x" / ".." / ".." / "precious"
        ),
        "relative": f"{defaults.RUN_SCRATCH_PREFIX}rel",
        "the root itself": root,
    }


CASES = [
    "outside the root",
    "without the prefix",
    "below a scratch directory",
    "climbing out with ..",
    "relative",
    "the root itself",
]


@pytest.mark.parametrize("case", CASES)
def test_a_recorded_path_troupe_didn_t_make_is_left_with_a_notice(root: Path, case: str) -> None:
    recorded = str(_hostile(root)[case])
    assert not is_scratch(recorded)
    notice = remove_recorded_scratch(recorded)
    assert notice is not None
    assert (notice.code, notice.details) == ("run.scratch-not-removed", {"scratch": recorded})
    assert "isn't one troupe makes" in notice.problem
    deeper = root / f"{defaults.RUN_SCRATCH_PREFIX}a" / f"{defaults.RUN_SCRATCH_PREFIX}b"
    for kept in (root.parent / "precious", root / "precious", deeper):
        assert (kept / "keep.txt").read_text(encoding="utf-8") == "keep\n"
    assert root.is_dir()


def test_a_scratch_directory_troupe_made_is_removed(root: Path) -> None:
    made = make_scratch()
    (made / "notes.txt").write_text("x", encoding="utf-8")
    assert is_scratch(str(made))
    assert remove_recorded_scratch(str(made)) is None
    assert not made.exists()


@pytest.mark.parametrize("case", CASES)
def test_carrying_on_from_a_recorded_path_troupe_didn_t_make_runs_in_a_new_one(
    root: Path, case: str
) -> None:
    recorded = str(_hostile(root)[case])
    said: list[Notice] = []
    scratch = _scratch(recorded, said.append)
    assert scratch.parent == root
    assert scratch.name.startswith(defaults.RUN_SCRATCH_PREFIX)
    assert list(scratch.iterdir()) == []
    [notice] = said
    assert (notice.code, notice.details) == ("run.scratch-lost", {"scratch": str(scratch)})
    assert f"{recorded}, isn't one troupe makes" in notice.problem


def _can_symlink(directory: Path) -> bool:
    try:
        (directory / "probe-link").symlink_to("probe-target")
    except OSError:
        return False  # Windows without Developer Mode or the privilege
    (directory / "probe-link").unlink()
    return True


@pytest.mark.parametrize("root_set_as", ["the link", "the real directory"])
@pytest.mark.parametrize("recorded_as", ["the link", "the real directory"])
def test_a_scratch_directory_in_a_root_reached_through_a_symlink_is_troupe_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root_set_as: str, recorded_as: str
) -> None:
    """``perform`` makes scratch directories in the resolved root, so the path a pause records
    may name the root differently from RUN_SCRATCH_ROOT (review of 38ac787e)."""
    if not _can_symlink(tmp_path):
        pytest.skip("this platform account can't make symbolic links")
    real = tmp_path / "real-root"
    real.mkdir()
    link = tmp_path / "linked-root"
    link.symlink_to(real, target_is_directory=True)
    named = {"the link": link, "the real directory": real}
    monkeypatch.setattr(defaults, "RUN_SCRATCH_ROOT", str(named[root_set_as]))
    made = real / f"{defaults.RUN_SCRATCH_PREFIX}kept"
    made.mkdir()
    (made / "notes.txt").write_text("x", encoding="utf-8")
    recorded = str(named[recorded_as] / made.name)
    assert is_scratch(recorded)
    said: list[Notice] = []
    assert _scratch(recorded, said.append) == Path(recorded)
    assert said == []
    assert (made / "notes.txt").exists()
    assert remove_recorded_scratch(recorded) is None
    assert not made.exists()
    assert real.is_dir()


def test_carrying_on_from_its_own_kept_scratch_directory_runs_there_silently(root: Path) -> None:
    made = make_scratch()
    (made / "notes.txt").write_text("x", encoding="utf-8")
    said: list[Notice] = []
    assert _scratch(str(made), said.append) == made
    assert said == []
    assert (made / "notes.txt").exists()
