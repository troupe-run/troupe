"""Task 7.1: running the check turns the git hooks on by default.

Its tests that stay in their own process are in unit/test_check_activation_unit.py."""

from collections.abc import Callable

from conftest import Repo, git

import check
import guard


def hooks_path(repo: Repo) -> str:
    return git(repo.path, "config", "--get", "core.hooksPath", check=False).stdout.strip()


def test_the_check_turns_the_hooks_on_in_a_fresh_clone_and_says_so(
    make_repo: Callable[[], Repo],
) -> None:
    repo = make_repo()
    before = hooks_path(repo)
    assert before == ""
    notice = check.activate_git_hooks(repo.path)
    assert hooks_path(repo) == guard.HOOKS_PATH
    assert notice is not None
    assert guard.hooks_activated(before) in notice


def test_a_second_run_changes_nothing_and_says_nothing(make_repo: Callable[[], Repo]) -> None:
    repo = make_repo()
    check.activate_git_hooks(repo.path)
    assert check.activate_git_hooks(repo.path) is None
    assert hooks_path(repo) == guard.HOOKS_PATH
