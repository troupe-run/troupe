"""Merges built in real repositories, which the merge-sides tests share (spec: vcs)."""

import subprocess

from gitrepo import AUTHOR, Repo


def write(repo: Repo, relative: str, data: bytes) -> None:
    path = repo.path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)  # these bytes exactly, on Windows too


def git_may_fail(repo: Repo, *args: str) -> int:
    """Run git where a non-zero exit (a merge that stops on a conflict) is expected."""
    completed = subprocess.run(
        ["git", *args],  # noqa: S607 - git from the test environment's PATH
        cwd=repo.path,
        env={**repo.env, **AUTHOR},
        capture_output=True,
        check=False,
    )
    return completed.returncode


def branches(
    repo: Repo, base: dict[str, bytes | None], **branches: dict[str, bytes | None]
) -> None:
    """Commit ``base`` on main, then each branch's files on its own branch from it, ending on
    main. A value of None removes the file."""
    for relative, data in base.items():
        if data is not None:
            write(repo, relative, data)
    repo.commit_all("base")
    for name, files in branches.items():
        if name != "main":
            repo.git("switch", "-q", "-c", name, "main")
        else:
            repo.git("switch", "-q", "main")
        for relative, data in files.items():
            if data is None:
                (repo.path / relative).unlink()
            else:
                write(repo, relative, data)
        repo.commit_all(name)
    repo.git("switch", "-q", "main")


CHARACTER = b"First paragraph.\n\nSecond paragraph.\n\nThird paragraph.\n"
FIRST_EDITED = CHARACTER.replace(b"First", b"Edited first")
THIRD_EDITED = CHARACTER.replace(b"Third", b"Edited third")
BOTH_EDITED = FIRST_EDITED.replace(b"Third", b"Edited third")
