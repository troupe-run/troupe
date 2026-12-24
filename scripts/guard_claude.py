# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Every rule on a Bash command together, the grants (guard-grants-gh design D2), the edit rule
for Claude Code's file tools, and the overrides a person grants.

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import os
import re
import shlex
import tempfile
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from guard_commits import _delivered_refusal, delivered_paths, read_working_tree
from guard_facts import (
    ALLOW,
    GUARD_DIR,
    OVERRIDABLE_RULES,
    TAMPER_RULE,
    Decision,
    current_branch,
    git,
    matching_change,
)
from guard_gh import GH_GRANTED, TAMPER, gh_decision, gh_help_request, guard_tamper
from guard_gh_words import read_gh
from guard_pr import pr_closes_issue
from guard_push import force_push, judge_force_push
from guard_shell import (
    _plain_shell_text,
    git_unread_option,
    read_shell,
    skip_hooks,
    strip_heredocs,
)


def grantable_push(command: str, cwd: Path) -> bool:
    """True if the hook may grant this Bash command: exactly one plain git push in the one allowed
    force-push shape, refused by no rule (design D5). The throwaway exemption isn't granted."""
    if not _plain_shell_text(command):
        return False
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        return False
    if not words or words[0] != "git":
        return False
    if any(decision.refused for decision in shell_decisions(command, cwd)):
        return False
    return judge_force_push(words, cwd) == (ALLOW, True)


def shell_decisions(command: str, cwd: Path, tool: str = "Bash") -> list[Decision]:
    """Every rule's decision on every git and gh command a shell command would run, nested ones
    included (read-nested-commands design D1)."""
    text = strip_heredocs(command)
    try:
        reading = read_shell(command, tool)
    except ValueError as error:
        if GUARD_DIR in text.lower() or re.search(r"guard\.py\S*\s+override\b", text.lower()):
            return [TAMPER]
        # The whole command, heredoc bodies included: a shell may run one as its script.
        if not re.search(r"\b(git|gh)\b", command):
            return [ALLOW]
        return [
            Decision(
                "command-unparseable",
                f"this git or gh command couldn't be parsed ({error}), so the guardrails can't "
                "check it.",
                "Simplify the command: one git or gh step at a time, with balanced quotes.",
            )
        ]
    decisions: list[Decision] = []
    for words in reading.commands:
        tamper = guard_tamper(words)
        if tamper.refused:
            return [tamper]
        decisions.append(skip_hooks(words))
        decisions.append(git_unread_option(words))
        if gh_help_request(words):
            continue  # it only prints help, whatever the command would be refused for
        decisions.append(pr_closes_issue(words, cwd))
        decisions.append(gh_decision(words, cwd))
        decisions.append(force_push(words, cwd))
    if reading.unreadable and re.search(r"\b(git|gh)\b", command):
        decisions.append(
            Decision(
                "command-unparseable",
                "this command runs git or gh where the guardrails can't read it "
                f"({reading.unreadable[0]}).",
                "Run the git or gh command on its own, as a separate Bash command, not through "
                "another program, a variable or a pipe into a shell.",
            )
        )
    return decisions or [ALLOW]


# The flags of granted commands that read a local file and send its contents to GitHub. When gh
# is updated, look for new ones: a StringVarP whose help names a `file`, or attachments.AddFlag
# (refuse-substituted-pr-body design D6).
GH_FILE_FLAGS = ("--body-file", "-F", "--input", "--attach")


def granted_key(words: Sequence[str]) -> tuple[str, str] | None:
    """The group and subcommand of a plain gh command on the granted list, read as gh reads them,
    -R before the group included (read-command-flag-values design D4); None otherwise."""
    if not words or words[0] != "gh":
        return None
    read = read_gh(words[1:])
    if read.unread is not None or read.group is None or read.sub is None:
        return None
    key = (read.group, read.sub)
    return key if key in GH_GRANTED else None


def _files_read(words: Sequence[str]) -> list[str] | None:
    """The local files a gh command's file flags name; None if one can't be known."""
    files: list[str] = []
    for index, word in enumerate(words):
        name, equals, inline = word.partition("=")
        if name not in GH_FILE_FLAGS:
            continue
        value = inline if equals else (words[index + 1] if index + 1 < len(words) else "")
        if value in ("", "-"):
            return None
        files.extend(_attachment_readings(value) if name == "--attach" else [value])
    return files


def _attachment_readings(value: str) -> list[str]:
    """Every file gh might read for `--attach <value>`: the whole value, or the part before any
    '#' but a leading one, whichever exists when gh runs (gh 2.102.0, internal/attachments)."""
    return [value, *(value[:index] for index, char in enumerate(value) if char == "#" and index)]


def _within(path: Path, *roots: Path) -> bool:
    resolved = path.resolve()
    return any(resolved.is_relative_to(root.resolve()) for root in roots)


def grantable(command: str, cwd: Path, root: Path) -> bool:
    """True if the hook may grant this Bash command: exactly one plain gh command in GH_GRANTED,
    refused by no rule, reading files only inside the repository or the temp directory (design D2).
    Anything unusual is no grant, and Claude Code decides as it would without the guard."""
    if not _plain_shell_text(command):
        return False
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        return False
    key = granted_key(words)
    if key is None:
        return False
    if any(decision.refused for decision in shell_decisions(command, cwd)):
        return False
    files = _files_read(read_gh(words[1:]).rest)
    if files is None:
        return False
    temp = Path(tempfile.gettempdir())
    return all(_within(Path(f) if Path(f).is_absolute() else cwd / f, root, temp) for f in files)


def _relative_on_disk(path: Path, directory: Path) -> Path | None:
    """``path`` relative to ``directory``, or None if it isn't inside it. A path that names it in
    another case on a case-insensitive volume (macOS's default) is inside it too: the ancestors are
    compared as files, not as text (override-worktree-check-limit-535 design D7)."""
    if path.is_relative_to(directory):
        return path.relative_to(directory)
    for ancestor in path.parents:
        try:
            if os.path.samefile(ancestor, directory):
                return path.relative_to(ancestor)
        except OSError:
            continue  # an ancestor that doesn't exist can't be the directory
    return None


def _in_another_working_tree(root: Path, path: Path) -> bool:
    """True if ``path`` is in the working tree of another of the repository's worktrees, and not in
    its ``.git``: in a bare repository, the worktrees often lie inside its git directory."""
    listing = git(root, "worktree", "list", "--porcelain", check=False)
    for entry in listing.split("\n\n"):
        lines = entry.splitlines()
        if not lines or not lines[0].startswith("worktree ") or "bare" in lines[1:]:
            continue
        inside = _relative_on_disk(path, Path(lines[0].removeprefix("worktree ")).resolve())
        if inside is not None and not any(part.lower() == ".git" for part in inside.parts):
            return True
    return False


def _common_git_dir(root: Path) -> Path | None:
    common = git(root, "rev-parse", "--git-common-dir", check=False)
    if not common:
        return None
    path = Path(common)
    return (path if path.is_absolute() else root / path).resolve()


def edit_decision(root: Path, file_path: str, branch: str | None) -> Decision:
    target = Path(file_path)
    target = target if target.is_absolute() else root / target
    resolved = target.resolve()
    in_tree = _relative_on_disk(resolved, root.resolve())
    # The shared git directory holds every worktree's own git directory, wherever it lies (D7).
    # A working tree inside it (a bare repository's worktrees) is still edited as a working tree.
    common = _common_git_dir(root)
    in_git_dir = common is not None and _relative_on_disk(resolved, common) is not None
    if in_git_dir and in_tree is None and _in_another_working_tree(root, resolved):
        return ALLOW  # a sibling worktree inside a bare repository: outside this one, as before
    if (in_git_dir and in_tree is None) or (
        in_tree is not None and any(part.lower() == ".git" for part in in_tree.parts)
    ):
        return Decision(
            TAMPER_RULE,
            "files under .git/ aren't edited directly; it holds the override files.",
            "Use git commands for repository state. Ask the owner for an override.",
        )
    if in_tree is None:
        return ALLOW
    relative = in_tree.as_posix()
    if relative in delivered_paths(read_working_tree(root)):
        return _delivered_refusal([relative], "this file is delivered")
    if matching_change(root, branch) is None:
        where = "main" if branch == "main" else f"branch '{branch}'"
        return Decision(
            "edit-branch-change",
            f"edits need an OpenSpec change matching the branch, and {where} has none.",
            "Create or switch to the branch named after the change (git switch -c <change-name> "
            "after /openspec-propose <change-name>).",
        )
    return ALLOW


# --- overrides -------------------------------------------------------------------------------
# A pending override lives in the git directory of the worktree it was granted in, and records that
# worktree and its branch; the log of uses is the repository's one shared log
# (override-worktree-check-limit-535 design D1-D4).


def _git_path(root: Path, *args: str) -> Path:
    path = Path(git(root, "rev-parse", *args))
    return (path if path.is_absolute() else root / path).resolve()


def _log_dir(root: Path) -> Path:
    """The shared directory: every worktree's uses are logged here (D4)."""
    return _git_path(root, "--git-common-dir") / GUARD_DIR


def _pending_dir(root: Path) -> Path:
    """This worktree's own git directory, where its pending override is kept (D1)."""
    return _git_path(root, "--absolute-git-dir") / GUARD_DIR


def _worktree(root: Path) -> str:
    return str(_git_path(root, "--show-toplevel"))


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def grant_override(root: Path, rule: str, reason: str) -> Path:
    if rule not in OVERRIDABLE_RULES:
        known = ", ".join(OVERRIDABLE_RULES)
        raise SystemExit(f"guard: '{rule}' isn't an overridable rule. Rules: {known}")
    if not reason.strip():
        raise SystemExit("guard: an override needs a reason.")
    granted_by = git(root, "config", "user.email", check=False)
    if not granted_by:
        raise SystemExit(
            "guard: no git user.email is set, so the override can't say who granted it."
        )
    branch = current_branch(root)
    if branch is None:
        raise SystemExit(
            "guard: HEAD is detached (or its branch has no commits yet), so the override can't say "
            "which branch it's for; check out the branch it's for and grant it there."
        )
    directory = _pending_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    record = {
        "rule": rule,
        "reason": reason.strip(),
        "granted_by": granted_by,
        "granted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "worktree": _worktree(root),
        "branch": branch,
    }
    path = directory / "override.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _use_override(root: Path, decision: Decision, action: str) -> tuple[bool, str]:
    """Use this worktree's pending override for this refusal if it matches the rule, worktree and
    branch. Returns (allowed, note): when a pending override for the rule isn't used, the note
    says why, for the refusal to carry (D3)."""
    if decision.rule not in OVERRIDABLE_RULES:
        return False, ""
    pending = _pending_dir(root) / "override.json"
    if not pending.is_file():
        return False, ""
    unreadable = (
        f"An override is pending in {pending.parent}, but it couldn't be read, so it wasn't "
        "used; grant it again from the worktree it's for."
    )
    try:
        record = json.loads(pending.read_text(encoding="utf-8"))
    except ValueError, OSError:
        return False, unreadable
    if not isinstance(record, dict) or not isinstance(record.get("rule"), str):
        return False, unreadable
    if record["rule"] != decision.rule:
        return False, ""
    worktree, branch = record.get("worktree"), record.get("branch")
    if worktree in (None, "") or branch in (None, ""):
        return False, (
            f"The pending '{decision.rule}' override doesn't say where it applies (one "
            "granted before overrides were scoped to a worktree and branch doesn't), so it wasn't "
            "used; "
            "grant it again from the worktree it's for."
        )
    if not (isinstance(worktree, str) and isinstance(branch, str)):
        return False, unreadable
    here, current = _worktree(root), current_branch(root)
    if not _same_path(worktree, here) or branch != current:
        now = f"branch '{current}'" if current else "a detached HEAD"
        return False, (
            f"The pending '{decision.rule}' override was granted for branch '{branch}' in "
            f"{worktree}, so it wasn't used here ({now} in {here})."
        )
    try:
        pending.unlink()
    except FileNotFoundError:
        return False, ""  # another hook, running at the same moment, used it first
    record["used_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    record["allowed"] = action
    log_dir = _log_dir(root)
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "overrides.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    return True, ""


def consume_override(root: Path, decision: Decision, action: str) -> bool:
    """Use a pending override for this refusal, if there is one. Returns True when allowed."""
    return _use_override(root, decision, action)[0]


def first_refusal(root: Path, decisions: Iterable[Decision], action: str) -> Decision | None:
    for decision in decisions:
        if not decision.refused:
            continue
        allowed, note = _use_override(root, decision, action)
        if not allowed:
            if not note:
                return decision
            return Decision(decision.rule, f"{decision.problem} {note}", decision.fix)
    return None
