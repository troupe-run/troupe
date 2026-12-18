"""What a merge makes of a broken rule's path: a problem with no path is no kind's, so it never
raises (#842, the review of #850)."""

import pytest

from troupe.core.config import merge
from troupe.core.config.kinds import Problem


def test_a_problem_with_an_empty_path_doesnt_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(merge, "problems", lambda config: [Problem((), "a rule", "a fix")])
    ancestors = {"a": frozenset[str](), "b": frozenset[str]()}
    assert merge._invalid({}, [], ancestors, {}, ["a", "b"], []) == []
