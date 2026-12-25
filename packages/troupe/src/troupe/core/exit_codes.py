"""Every exit code the CLI can return.

This is the only place they are defined. The exit-code table in docs/prompt-book/cli.md is
generated from these members and their docstrings (scripts/docs_reference.py).
Later changes add codes here and nowhere else.
"""

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    """The command completed."""
    FAILURE = 1
    """The command could not complete, or the performance it ran or carried on ended without
    landing its work: `failed`, `timed-out`, `stopped`, or `rejected` at an exit that goes to
    `discard`. The error, or the performance's last line, says why and what to do."""
    USAGE = 2
    """The command line was not understood: an unknown command or flag, or a malformed value."""
    WOULD_CHANGE = 3
    """A rehearsal (`--rehearse`) found that the command would succeed and change something: record
    a change, write a file, or start a run. A rehearsal with nothing to do exits 0, and one that
    would be refused exits with the refusal's own code, so CI can tell the three apart."""
    WAITING = 4
    """The performance waits: its landing conflicts with your files, so its work waits for
    director (see it with `troupe diff`, then `troupe accept` it once it applies, or `troupe
    discard` it), or a flow paused at a tool step: a `wait` (carry it on with `troupe resume`) or
    an `ask` (answer it with `troupe answer`), or an agent paused its run mid-step with a pausing
    tool (carry it on with `troupe resume`), or a flow reached a person's step (whoever holds its
    role finishes it with `troupe done`). Its changes aren't in your files yet, so a script
    that goes on only once the work is kept can tell."""
    CANCELLED = 130
    """You cancelled the command with Ctrl-C, and it stopped cleanly: `troupe perform` records the
    run as `cancelled`. 130 is the shell's code for an interrupt (128 + SIGINT), and troupe uses it
    on every platform."""
