"""The command table: every command's name, help and arguments (spec: cli; cli-starts-fast design
D2).

Reading a command line needs only this, so it imports nothing heavy. A command's work lives in
its family's module (troupe.cli.commands, troupe.cli.config, troupe.cli.init), which ``run``
imports when that command runs: ``troupe --help`` or a usage error never loads schema checking,
YAML, the async runtime or the core's handlers. tests/integration/test_cli_startup.py keeps it that
way.
"""

import argparse
from collections.abc import Callable
from typing import TextIO

from troupe.cli.parser import Command
from troupe.core.exit_codes import ExitCode

# init


def _configure_init(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--audition",
        action="store_true",
        help="also define working example actors, lead and reviewer, and a flow, review (Claude "
        "Code unless --runner says)",
    )
    parser.add_argument(
        "--runner", help="the example actors' runner, such as scripted (only with --audition)"
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="run every check and make nothing: show what would be made",
    )


def _run_init(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import init  # loaded when the command runs (design D2)

    return init.run(arguments, stdout, stderr)


INIT_COMMANDS: tuple[Command, ...] = (
    Command(
        "init",
        "Make a theatre here, and with --audition, a working example flow.",
        _configure_init,
        _run_init,
    ),
)

# perform


def _configure_perform(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("actor", help="an actor's or a flow's name, as config defines it")
    parser.add_argument("--direction", help="what the actor is asked to do in this run")
    parser.add_argument(
        "--timeout",
        metavar="duration",
        help="how long each actor run may go on, such as 3h or 1h30m, whatever config or "
        "TROUPE_SETTING_RUN_TIMEOUT says",
    )
    parser.add_argument(
        "--input",
        action="append",
        metavar="name=value",
        dest="inputs",
        help="one of a flow's inputs, parsed by its type; once for each input, and once for each "
        "label of a choice that takes several",
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="run every check and start nothing: show what would run",
    )


def _run_perform(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_perform(arguments, stdout, stderr)


# status and logs

RUN_HELP = "a run's id, or its performance's, or at least the first 8 characters of either"
"""Every command that takes a run takes its performance's id too (spec: performances)."""


def _configure_status(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", nargs="?", help=RUN_HELP)
    parser.add_argument("--limit", type=int, help="how many performances to list, newest first")
    parser.add_argument(
        "--mine", action="store_true", help="list only what waits for roles you hold, and no runs"
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _run_status(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_status(arguments, stdout, stderr)


def _configure_logs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help=RUN_HELP)
    parser.add_argument(
        "--follow", action="store_true", help="wait for new events and notices until the run ends"
    )
    parser.add_argument("--json", action="store_true", help="print updates and the result as JSON")


def _run_logs(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_logs(arguments, stdout, stderr)


# diff, accept and discard


def _configure_diff(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help=RUN_HELP)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _run_diff(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_diff(arguments, stdout, stderr)


def _configure_settle(parser: argparse.ArgumentParser, rehearse: str) -> None:
    parser.add_argument("run", help=RUN_HELP)
    parser.add_argument("--reason", help="why, recorded in the lineage")
    parser.add_argument("--rehearse", action="store_true", help=rehearse)


def _configure_accept(parser: argparse.ArgumentParser) -> None:
    _configure_settle(
        parser, "check that the changes apply cleanly and name the files, changing nothing"
    )


def _run_accept(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_accept(arguments, stdout, stderr)


def _configure_discard(parser: argparse.ArgumentParser) -> None:
    _configure_settle(
        parser,
        "name the worktree that would be removed, and whether a person's step's branch would be "
        "deleted or kept, and why, removing nothing",
    )


DISCARD_HELP = (
    "Remove a worktree run's worktree, keeping nothing it wrote. It removes files, not git state: "
    "branches, tags, stashes, config, hooks or pushes the run made in git stay. A person's step's "
    "own branch, troupe/<performance>/<step>-<visit>, is troupe's: it's deleted with the worktree "
    "when that's safe."
)


def _run_discard(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_discard(arguments, stdout, stderr)


OVERRIDE_HELP = (
    "answer for the role though you don't hold it: anyone may, and it's recorded as an override"
)
"""The help for --override on answer (role-holders design D7)."""


def _configure_override(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--override", action="store_true", help=OVERRIDE_HELP)


def _configure_resume(parser: argparse.ArgumentParser) -> None:
    _configure_settle(
        parser, "check it may go on, and show the steps that would run, recording nothing"
    )
    parser.add_argument(
        "--now",
        action="store_true",
        help="carry it on before its cue is due, cutting the wait short (needs --reason); a "
        "question isn't cut short: answer it, and nor is a wait-for: resume checks it",
    )


def _run_resume(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import commands  # loaded when the command runs (design D2)

    return commands.run_resume(arguments, stdout, stderr)


RESUME_HELP = (
    "Carry on a performance paused at a tool step, or by its agent mid-step, once its cue is due, "
    "or now with a reason, running the rest of its run and its remaining steps. A question is "
    "carried on once its time limit has passed, taking its recommendation or failing the step, as "
    "the limit says. A wait-for asks its source once, and carries on only if troupe sees the pull "
    "request's transition; otherwise resume is refused, saying what it saw. A person's step is "
    "carried on once its deadline has passed, taking its timeout exit; until then only troupe "
    "done ends it."
)


def _configure_question(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the performance, or one of its runs, by id or unique prefix")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _run_question(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import questions  # loaded when the command runs (design D2)

    return questions.run_question(arguments, stdout, stderr)


QUESTION_HELP = (
    "Show the question a performance asks, whole: what it's about, what an answer is, the "
    "recommendation, who it's for, who asked (a flow's ask step, or an agent mid-step) and how "
    "to answer it."
)


def _configure_answer_question(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the performance, or one of its runs, by id or unique prefix")
    parser.add_argument(
        "value", nargs="?", help="the answer as typed, such as yes, 12.5 or 2026-12-12"
    )
    parser.add_argument(
        "--choice",
        action="append",
        metavar="LABEL",
        help="an option of a choice, by its label; repeat it for several, when the question allows",
    )
    parser.add_argument(
        "--other", metavar="TEXT", help="your own answer to a choice, when the question allows it"
    )
    parser.add_argument(
        "--recommended",
        action="store_true",
        help="take the question's recommendation as the answer",
    )
    parser.add_argument(
        "--reason", required=True, metavar="TEXT", help="why, recorded with the answer"
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="check the answer, and show the steps that would run, recording nothing",
    )
    _configure_override(parser)


def _run_answer(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import questions  # loaded when the command runs (design D2)

    return questions.run_answer(arguments, stdout, stderr)


ANSWER_HELP = (
    "Answer the question a performance asks, with a reason, and carry it on: a flow's ask step "
    "ends and the next step is told the answer, or the agent that asked mid-step carries on with "
    "it; then its remaining steps run."
)


def _not_blank(value: str) -> str:
    """A text argument that says something: one of only spaces is refused as a usage error."""
    if not value.strip():
        raise argparse.ArgumentTypeError("blank")
    return value


def _configure_done(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the performance, or one of its runs, by id or unique prefix")
    parser.add_argument(
        "--commit",
        metavar="COMMIT",
        help="the commit holding the step's work: a commit, or a branch such as the step's own; "
        "it must build on the step's branch. Leave it out when the step changed nothing",
    )
    parser.add_argument(
        "--exit",
        metavar="EXIT",
        help="the exit the step takes, one of those troupe status shows; needed when it has more "
        "than one",
    )
    parser.add_argument(
        "--message",
        required=True,
        metavar="TEXT",
        type=_not_blank,
        help="what you did, recorded as the reason; it can't be blank",
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="check it all, the branch included, and show the steps that would run, recording "
        "nothing",
    )
    parser.add_argument(
        "--override",
        action="store_true",
        help="do the step though you don't hold its role: anyone may, and it's recorded as an "
        "override",
    )


def _run_done(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import done  # loaded when the command runs (design D2)

    return done.run_done(arguments, stdout, stderr)


DONE_HELP = (
    "Finish the step a performance waits for you to do, for a role you hold: name the commit "
    "holding your work (or none, when the step changed nothing), the exit it takes and what you "
    "did; then its remaining steps run."
)


RUN_COMMANDS: tuple[Command, ...] = (
    Command(
        "perform",
        "Run an actor, or a flow's steps in order, and record it as a new performance.",
        _configure_perform,
        _run_perform,
    ),
    Command(
        "status", "Show the most recent performances, or one run.", _configure_status, _run_status
    ),
    Command("logs", "Show a run's events and notices in order.", _configure_logs, _run_logs),
    Command("diff", "Show the changes a worktree run captured.", _configure_diff, _run_diff),
    Command(
        "accept",
        "Apply a worktree run's changes to your files, unstaged, all or nothing.",
        _configure_accept,
        _run_accept,
    ),
    Command("discard", DISCARD_HELP, _configure_discard, _run_discard),
    Command("resume", RESUME_HELP, _configure_resume, _run_resume),
    Command("question", QUESTION_HELP, _configure_question, _run_question),
    Command("answer", ANSWER_HELP, _configure_answer_question, _run_answer),
    Command("done", DONE_HELP, _configure_done, _run_done),
)

# config set and config unset


def _configure_set(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "assignments",
        nargs="+",
        metavar="path=value",
        help="a value to set, such as actors.tester.runner=scripted; path=@file reads it "
        "from a file. A key that holds a dot goes in brackets: prices[gpt-4.1]",
    )
    parser.add_argument("--reason", help="why, recorded with the change")
    parser.add_argument(
        "--json", action="store_true", help="read every value as JSON, whatever its schema says"
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="change nothing: show what would be recorded and written",
    )


def _run_set(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_set(arguments, stdout, stderr)


def _configure_unset(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "paths",
        nargs="+",
        metavar="path",
        help="a value or a group to remove, such as actors.tester. A key that holds a dot goes "
        "in brackets: prices[gpt-4.1]",
    )
    parser.add_argument("--reason", help="why, recorded with the change")
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="change nothing: show what would be recorded and written",
    )


def _run_unset(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_unset(arguments, stdout, stderr)


def _configure_mv(parser: argparse.ArgumentParser) -> None:
    old = "the actor, runtime, flow, role or person, such as actors.tester"
    # A positional's metavar defaults to its name, so dropping metavar="old" changes nothing.
    parser.add_argument("old", metavar="old", help=old)  # pragma: no mutate
    parser.add_argument("new", metavar="new", help="its new name, such as actors.qa")
    parser.add_argument("--reason", help="why, recorded with the change")
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="change nothing: show what would be recorded and written",
    )


def _run_mv(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_mv(arguments, stdout, stderr)


# config get


def _configure_get(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "path",
        nargs="?",
        metavar="path",
        help="a value or group, such as actors.tester. A key that holds a dot goes in brackets: "
        "prices[gpt-4.1]",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument(
        "--resolved",
        action="store_true",
        help="show runtimes as troupe resolves them, from its built-in ones, config and your "
        "environment, each value with where it came from",
    )


def _run_get(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_get(arguments, stdout, stderr)


# config drop and config keep (abandoned-edits design D8)


def _configure_answer(what: str) -> Callable[[argparse.ArgumentParser], None]:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "change",
            help="the change id the notice about the abandoned edit names",
        )
        parser.add_argument(
            "--rehearse",
            action="store_true",
            help=f"change nothing: show what would be {what}",
        )

    return configure


def _run_drop(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_drop(arguments, stdout, stderr)


def _run_keep(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_keep(arguments, stdout, stderr)


# sync


def _configure_sync(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace files troupe can't read as config, keeping a copy of each",
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="change nothing: show the hand edits it would record and the files it would write",
    )


def _run_sync(arguments: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> ExitCode:
    from troupe.cli import config  # loaded when the command runs (design D2)

    return config.run_sync(arguments, stdout, stderr)


CONFIG_COMMANDS: tuple[Command, ...] = (
    Command("config set", "Set config values, as one change.", _configure_set, _run_set),
    Command(
        "config unset",
        "Remove config values or groups, as one change.",
        _configure_unset,
        _run_unset,
    ),
    Command(
        "config mv",
        "Rename an actor, runtime, flow, role or person, as one change, keeping its history.",
        _configure_mv,
        _run_mv,
    ),
    Command(
        "config get", "Show config, or the value or group at a path.", _configure_get, _run_get
    ),
    Command(
        "config drop",
        "Drop an abandoned edit: remove the changes a file going back left behind.",
        _configure_answer("dropped"),
        _run_drop,
    ),
    Command(
        "config keep",
        "Keep an abandoned edit's changes, and stop troupe asking about them.",
        _configure_answer("kept"),
        _run_keep,
    ),
    Command(
        "sync",
        "Record hand edits to the config files, and make every file say what config says.",
        _configure_sync,
        _run_sync,
    ),
)

COMMANDS: tuple[Command, ...] = (*INIT_COMMANDS, *RUN_COMMANDS, *CONFIG_COMMANDS)
"""The subcommands troupe offers, in the order their help lists them."""
