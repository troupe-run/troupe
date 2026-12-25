# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The guard's facts: the rule ids, Decision, the constants several rules share, and what
the guard reads from git (the repository, the branch, the OpenSpec change it's named for, and what a
commit would change).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Rule ids, as named in refusals, overrides and the rules doc (design D7).
OVERRIDABLE_RULES = (
    "commit-on-main",
    "commit-branch-change",
    "commit-message",
    "schema-commit-type",
    "commit-checks",
    "archive-incomplete",
    "edit-branch-change",
    "pr-closes-issue",
    "skip-hooks",
    "command-unparseable",
    "delivered-file",
    "owner-only",
    "gh-allow-list",
    "force-push",
    "delivered-wording",
)
DELIVERED_WORDING_RULE = "delivered-wording"
"""Flags a test, in a repository that receives the guard, that copies a delivered script's wording
(delivered-wording design D3). It refuses while scripts/guard_wording.py's WORDING_REFUSES is
True."""
TAMPER_RULE = "guard-tamper"
"""Refuses an agent's attempt to grant itself an override. Never overridable."""
OPENSPEC_RULE = "openspec-strict"
"""Fails the GitHub check when a spec or active change in scope fails OpenSpec's strict validation.
Checked only on GitHub, where no override is consumed, so it isn't overridable
(guard-strict-openspec design D5, D7)."""
CAPABILITY_RULE = "capability-label"
"""Fails the GitHub check when a troupe spec in scope names no capability label, a malformed
Capability: line, or a label troupe-run/infrastructure doesn't declare on main. Checked only on
GitHub, so it isn't overridable (guard-capability-label-at-proposal design D1, D4)."""
BLOCKED_RULE = "blocked-by"
"""Fails the GitHub check while an issue a pull request closes is blocked by an issue that's still
open, in any repository (#275; auto-merge design D7). Checked only on GitHub, where no override is
consumed, so it isn't overridable."""
SKILL_LINKS_RULE = "skill-links"
"""Fails the GitHub check when a skill in .agents/skills/ has no symlink to it from .claude/skills/,
so Claude can't find it. Checked only on GitHub, so it isn't overridable (openspec-2-4-1 design
D9)."""
SKILLS_SCOPE_RULE = "skills-scope"
"""Fails the GitHub check when an OpenSpec repository's openspec/config.yaml doesn't set the
top-level skillsScope exactly once, to project, so OpenSpec would ask where its skills go. Checked
only on GitHub, so it isn't overridable (skill-links-strict design D2)."""
RULES = (
    *OVERRIDABLE_RULES,
    TAMPER_RULE,
    OPENSPEC_RULE,
    CAPABILITY_RULE,
    BLOCKED_RULE,
    SKILL_LINKS_RULE,
    SKILLS_SCOPE_RULE,
)

HOOKS_PATH = ".githooks"
SOURCE_REPOSITORY = "troupe-run/infrastructure"
"""Where the guard's files are maintained and delivered from (spec: guard-delivery)."""
GUARD_MODULES = tuple(
    f"scripts/{name}.py"
    for name in (
        "guard_facts",
        "guard_commits",
        "guard_shell",
        "guard_gh_words",
        "guard_pr",
        "guard_gh",
        "guard_push",
        "guard_claude",
        "guard_range",
        "guard_github",
        "guard_wording",
    )
)
"""The modules scripts/guard.py imports, beside it (split-guard-modules design D4). Each is
delivered with it (tofu/guard_delivery.tf), compared with origin/main before a grant, and, like
guard.py, makes a change validate every spec. A test checks this list against guard.py's imports."""
DEPENDABOT_BRANCH_PREFIX = "dependabot/"
CAPABILITY_LABELS_PATH = "tofu/labels/troupe.json"
"""troupe's capability labels, declared in SOURCE_REPOSITORY and read from its main (design D3)."""
GUARD_DIR = "troupe-guard"
COMMIT_TYPES = (
    "feat", "fix", "docs", "build", "ci", "test", "refactor", "perf", "style", "chore", "revert",
)  # fmt: skip
COMMIT_PATTERN = re.compile(rf"^({'|'.join(COMMIT_TYPES)})(\([a-z0-9][a-z0-9-]*\))?!?: \S")
RELEASING_TYPES = ("feat", "fix", "perf", "revert")
"""The types release-please releases for, besides a breaking change of any type: the visible
sections of DEFAULT_CHANGELOG_SECTIONS in its src/util/filter-commits.ts, which troupe doesn't
override (protocol-schema-commit-types design D2)."""
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+"
    r"(?:#\d+|[\w.-]+/[\w.-]+#\d+|https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)",
    re.IGNORECASE,
)
SHELL_EXPANSION = re.compile(r"\$[A-Za-z_{(]|`")
"""A $NAME, ${...}, $(...) or backtick: text the shell replaces before gh sees it."""
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash", "PowerShell")


def hooks_activated(configured: str | None) -> str:
    """The notice `activate_hooks` gives when it turns the hooks on, `configured` being
    core.hooksPath before (None or empty when unset). A target's test builds its expected notice
    with this (delivered-wording design D2)."""
    return (
        f"Activated the repository's git hooks (core.hooksPath was {configured or 'unset'}; "
        f"now {HOOKS_PATH})."
    )


@dataclass(frozen=True)
class Decision:
    """Allow (rule is None), or refuse with the rule id, the problem and the fix."""

    rule: str | None = None
    problem: str = ""
    fix: str = ""

    @property
    def refused(self) -> bool:
        return self.rule is not None

    def text(self) -> str:
        return f"guard: {self.rule}: {self.problem}\n  fix: {self.fix}"


ALLOW = Decision()


# --- facts ---------------------------------------------------------------------------------


REPOSITORY_LOCATION_VARIABLES = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
    }
)
"""Set by git while a hook runs. They pin git to that repository, so nested git calls (such as
the tests' temporary repositories) must not inherit them. Other GIT_* settings are the user's."""


def _git_env() -> dict[str, str]:
    """The environment without the hook-time repository-location variables."""
    return {k: v for k, v in os.environ.items() if k not in REPOSITORY_LOCATION_VARIABLES}


def _committing_env(root: Path) -> dict[str, str]:
    """`_git_env()` with the index git is committing put back. During `git commit -a` or
    `git commit <path>`, git names it in GIT_INDEX_FILE, sometimes relative to the root. Only
    reads of the commit being made use this (minor-corrections design D1)."""
    env = _git_env()
    index = os.environ.get("GIT_INDEX_FILE")
    if index:
        env["GIT_INDEX_FILE"] = str(root / index)
    return env


def git(root: Path, *args: str, check: bool = True, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env=_git_env() if env is None else env,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def repo_root(start: Path) -> Path | None:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=start,
        capture_output=True,
        text=True,
        check=False,
        env=_git_env(),
    )
    return Path(result.stdout.strip()) if result.returncode == 0 else None


def current_branch(root: Path) -> str | None:
    """The checked-out branch, read from the rebase state while a rebase has HEAD detached."""
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    if branch and branch != "HEAD":
        return branch
    git_dir = Path(git(root, "rev-parse", "--absolute-git-dir"))
    for state in ("rebase-merge", "rebase-apply"):
        head_name = git_dir / state / "head-name"
        if head_name.is_file():
            return head_name.read_text(encoding="utf-8").strip().removeprefix("refs/heads/")
    return None


def matching_change(root: Path, branch: str | None) -> Path | None:
    """The OpenSpec change named like ``branch``: active, or archived on that branch (design D3)."""
    if not branch or branch == "main" or branch == "archive":
        return None
    changes = root / "openspec" / "changes"
    active = changes / branch
    if active.is_dir():
        return active
    archived = re.compile(rf"^\d{{4}}-\d{{2}}-\d{{2}}-{re.escape(branch)}$")
    archive = changes / "archive"
    if archive.is_dir():
        for candidate in sorted(archive.iterdir()):
            if candidate.is_dir() and archived.match(candidate.name):
                return candidate
    return None


def committing_paths(root: Path) -> list[str]:
    """The paths the commit being made changes, read from the index git is committing
    (protocol-schema-commit-types design D4)."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--no-renames"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        env=_committing_env(root),
    )
    return result.stdout.splitlines()
