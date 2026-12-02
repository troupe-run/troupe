"""Merge sides asked for several directories together, against real repositories (spec: vcs, "The
git adapter looks up a merge once for directories asked together"; git-once-per-command design D1).

Each case is checked differentially: asked together, the adapter reports exactly the union of what
it reports for each directory asked alone, which is what main reported."""

from collections.abc import Callable
from pathlib import Path

import pytest

from gitrepo import Repo, make_repo
from merge_sides_shared import CHARACTER, FIRST_EDITED, THIRD_EDITED, branches, git_may_fail, write
from troupe.core.vcs import MergeSides
from troupe_vcs_git import GitAdapter

DIRECTORIES = (".troupe/actors", ".troupe/runtimes", ".troupe/flows")
ACTOR_YAML = ".troupe/actors/tester.yaml"
ACTOR_MD = ".troupe/actors/tester.md"
RUNTIME = ".troupe/runtimes/local.md"
FLOW = ".troupe/flows/f.yaml"


def _conflicted_and_clean_in_progress(repo: Repo) -> None:
    branches(
        repo,
        {ACTOR_YAML: b"runner: a\n", RUNTIME: CHARACTER, FLOW: b"steps: []\n"},
        feature={ACTOR_YAML: b"runner: b\n", RUNTIME: FIRST_EDITED},
        main={ACTOR_YAML: b"runner: c\n", RUNTIME: THIRD_EDITED},
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0


def _committed_clean_in_two(repo: Repo) -> None:
    branches(
        repo,
        {ACTOR_MD: CHARACTER, RUNTIME: CHARACTER, "notes.txt": CHARACTER},
        feature={ACTOR_MD: FIRST_EDITED, RUNTIME: FIRST_EDITED, "notes.txt": FIRST_EDITED},
        main={ACTOR_MD: THIRD_EDITED, RUNTIME: THIRD_EDITED, "notes.txt": THIRD_EDITED},
    )
    repo.git("merge", "-q", "--no-edit", "feature")


def _conflicts_in_every_directory(repo: Repo) -> None:
    branches(
        repo,
        {ACTOR_YAML: b"a\n", RUNTIME: b"a\n", FLOW: b"a\n"},
        feature={ACTOR_YAML: b"b\n", RUNTIME: None, FLOW: b"b\n"},
        main={ACTOR_YAML: b"c\n", RUNTIME: b"c\n", FLOW: b"c\n"},
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0


def _octopus(repo: Repo) -> None:
    branches(
        repo,
        {ACTOR_MD: CHARACTER, RUNTIME: CHARACTER},
        one={ACTOR_MD: FIRST_EDITED},
        two={RUNTIME: FIRST_EDITED},
        main={ACTOR_MD: THIRD_EDITED},
    )
    repo.git("merge", "-q", "--no-edit", "one", "two")


def _no_merge(repo: Repo) -> None:
    branches(repo, {ACTOR_MD: CHARACTER, RUNTIME: CHARACTER}, main={ACTOR_MD: THIRD_EDITED})


def _unborn(repo: Repo) -> None:
    write(repo, ACTOR_MD, CHARACTER)


def _merge_edited_by_hand(repo: Repo) -> None:
    branches(
        repo,
        {ACTOR_MD: CHARACTER, RUNTIME: CHARACTER},
        feature={ACTOR_MD: FIRST_EDITED, RUNTIME: FIRST_EDITED},
        main={ACTOR_MD: THIRD_EDITED, RUNTIME: THIRD_EDITED},
    )
    repo.git("merge", "-q", "--no-commit", "--no-ff", "feature")
    write(repo, ACTOR_MD, b"Rewritten by hand.\n")
    repo.commit_all("merge")


CASES: dict[str, Callable[[Repo], None]] = {
    "conflicted and clean, in progress": _conflicted_and_clean_in_progress,
    "committed clean in two directories": _committed_clean_in_two,
    "conflicts in every directory": _conflicts_in_every_directory,
    "octopus": _octopus,
    "no merge": _no_merge,
    "before the first commit": _unborn,
    "one path edited by hand in the merge": _merge_edited_by_hand,
}


class _Counting(GitAdapter):
    """The git adapter, counting how often it looks up the merge in progress."""

    lookups = 0

    def git(self, *args: str, allow: tuple[int, ...] | list[int] = (0,)) -> object:  # type: ignore[override]
        if args[:3] == ("rev-parse", "--git-path", "MERGE_HEAD"):
            self.lookups += 1
        return super().git(*args, allow=allow)


def _alone(repo: Repo) -> dict[str, MergeSides]:
    found: dict[str, MergeSides] = {}
    for directory in DIRECTORIES:
        found.update(GitAdapter(repo.path, source=repo.env).merge_sides_under(directory))
    return found


@pytest.mark.parametrize("case", list(CASES))
def test_asked_together_it_reports_what_each_directory_reports_alone(
    tmp_path: Path, case: str
) -> None:
    repo = make_repo(tmp_path)
    CASES[case](repo)
    adapter = _Counting(repo.path, source=repo.env)
    together = dict(adapter.merge_sides_under(*DIRECTORIES))
    assert together == _alone(repo)
    assert adapter.lookups <= 1


def test_the_cases_cover_both_kinds_and_none(tmp_path: Path) -> None:
    # The differential test proves nothing if every case reports nothing: each kind appears.
    kinds: set[str] = set()
    for index, build in enumerate(CASES.values()):
        repo = make_repo(tmp_path / str(index))
        build(repo)
        kinds |= {sides.kind for sides in _alone(repo).values()}
    assert kinds == {"conflicted", "clean"}


def test_a_merge_with_paths_in_two_directories_is_looked_up_once(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    _conflicted_and_clean_in_progress(repo)
    adapter = _Counting(repo.path, source=repo.env)
    together = adapter.merge_sides_under(*DIRECTORIES)
    assert together[ACTOR_YAML].kind == "conflicted"
    assert together[RUNTIME].kind == "clean"
    assert adapter.lookups == 1
