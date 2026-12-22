"""Judge CI's check legs for the one required `check` (spec: ci-legs; ci-check-scope D3).

Usage: uv run scripts/check_result.py LEGS CHANGES SCOPE

LEGS is the matrix job's result, CHANGES the `changes` job's result, and SCOPE its `scope` answer
(empty when it gave none). GitHub reports a skipped matrix job under its unexpanded name, so the
legs can't be required themselves: this passes when every leg passed, or when they were all skipped
because `changes` answered that nothing needs checking (only skipped paths changed, or on a push to
main, the merge queue passed the commit: ci-once-per-commit design D1), and fails on anything else,
in the words of the delivered `runner_capacity.py` beside it. That knows every result GitHub
reports, `abandoned` among them, and refuses any other, naming it (check-knows-abandoned-legs D1).

Standard library only: CI runs it with `uv run --no-config --no-project`, which installs nothing.
"""

import sys

import runner_capacity


def judge(legs: str, changes: str, scope: str) -> tuple[bool, str]:
    """Whether `check` passes, and one line saying why."""
    if legs == "success":
        return True, "every leg passed."
    if legs == "skipped":
        if changes == "success" and scope == "none":
            return True, (
                "the legs were skipped: `changes` answered that nothing needs checking (only "
                "skipped paths changed, or the merge queue passed this commit; its log says which)."
            )
        return False, (
            f"the legs were skipped without a reason to skip them (changes: `{changes}`, scope: "
            f"`{scope}`). Only a `changes` job that succeeded and answered `none` may skip them."
        )
    return False, runner_capacity.result_problem("the legs'", legs) + "."


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            f"check_result: expected 3 arguments (LEGS CHANGES SCOPE), got {len(argv)}. "
            "Fix: pass the legs' result, the `changes` job's result and its `scope` output.",
            file=sys.stderr,
        )
        return 1
    passed, reason = judge(*argv)
    print(f"check: {'passed' if passed else 'failed'}, {reason}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
