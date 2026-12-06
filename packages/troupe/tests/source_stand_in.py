"""A test-only signal source, chosen by its argument: one that keeps the contract, and ones that
break it on purpose (spec: source-protocol).

Usage: python source_stand_in.py <mode>. Not collected by pytest.

- ``conforming`` serves the contract with the SDK: every transition, ``merged`` reached for pull
  request 1 and not yet for any other, a subject by ``remote`` resolved to ``stand-in/repo``.
- ``merged-only`` is ``conforming`` with ``merged`` its only transition.
- ``silent-check`` answers the handshake and never answers a check after it.
- ``no-state`` answers a check with a result that has no ``state``.
- ``not-found`` refuses every check with ``source.subject-not-found``.
- ``echo-credential`` refuses every check with a problem holding its credential.
- ``exit-early`` writes to its standard error and exits without answering the handshake.
- ``never-exits`` answers shutdown and keeps running.
- ``notifies`` sends a notification before answering the handshake.
- ``wrong-transition`` answers a check about ``merged`` with a ``closed`` event.
- ``merged-twice`` names ``merged`` twice in its handshake.
- ``record-environment`` refuses every check with a problem listing its environment's names.
- ``chatty-stderr`` is ``conforming`` after writing more to its standard error than a pipe holds.
- ``bad-details`` refuses every check with an error whose details its code doesn't allow.
- ``long-line`` answers every check with a line longer than troupe reads.
- ``split-credential-in-stderr`` writes its credential to its standard error so that the tail
  troupe keeps starts partway through one copy, and exits.

Any other mode answers every ``initialize`` with a handshake, a second one included, and every
check as ``conforming`` does; tests name it ``second-handshake``.
"""

import json
import os
import sys
import time
from typing import Any

from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.runner import Named

NOW = "2026-12-05T00:00:00Z"
STAND_IN = Named("stand-in", "1")


def check(params: s.CheckParams, connection: s.Connection, credential: str | None) -> s.CheckResult:
    subject = s.ResolvedSubject(
        number=params.subject.number, repo=params.subject.repo or "stand-in/repo"
    )
    if params.subject.number == 1 and params.transition == "merged":
        return s.reached(
            subject,
            s.State(status="merged", observed_at=NOW),
            s.Event(transition="merged", at=NOW, by=s.Actor(name="octocat")),
        )
    return s.not_yet(subject, s.State(status="open", observed_at=NOW))


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def handshake(id_: object, transitions: list[str] | None = None) -> None:
    send(
        {
            "jsonrpc": "2.0",
            "id": id_,
            "result": {
                "protocolVersion": 0,
                "source": STAND_IN.to_data(),
                "transitions": transitions or list(s.TRANSITIONS),
            },
        }
    )


def refuse(id_: object, problem: str) -> None:
    send(
        s.SourceError(s.SUBJECT_NOT_FOUND, problem, "Ask about one that exists.").response(id_)  # type: ignore[arg-type]
    )


STDERR_TAIL_BYTES = 2048  # troupe.core.sources.host's, which this stand-in can't import


def split_credential_in_stderr() -> None:
    """Write standard error so troupe's kept tail starts 10 characters before the end of one
    copy of the credential, with three whole copies after it, and exit. Masked, the copies are
    shorter, so a tail cut from the masked text would reach back into the split one."""
    copy = os.environ[s.CREDENTIAL_VARIABLE] + " "  # adjacent copies mask as one
    secret_length = len(copy) - 1
    filler = STDERR_TAIL_BYTES + secret_length - (10 + 1 + 3 * len(copy))
    sys.stderr.write("p" * 4096 + copy * 4 + "f" * filler)
    sys.stderr.flush()
    sys.exit(3)


def main(mode: str) -> None:
    if mode == "chatty-stderr":
        # More than a pipe holds, before anything else: a host that doesn't read it hangs.
        sys.stderr.write("noise " * 200_000)
        sys.stderr.flush()
    if mode in ("conforming", "merged-only", "chatty-stderr"):
        s.serve(
            STAND_IN,
            ("merged",) if mode == "merged-only" else s.TRANSITIONS,
            check,
            stdin=sys.stdin.buffer,
            stdout=sys.stdout.buffer,
            environ=os.environ,
        )
        return
    if mode == "split-credential-in-stderr":
        split_credential_in_stderr()
    if mode == "exit-early":
        sys.stderr.write("stand-in: something went wrong before the handshake\n")
        sys.stderr.flush()
        sys.exit(3)
    initialized = False
    for line in sys.stdin:
        message = json.loads(line)
        id_, method = message.get("id"), message.get("method")
        if method == "initialize":
            initialized = True
            if mode == "notifies":
                send({"jsonrpc": "2.0", "method": "source/progress", "params": {}})
            handshake(id_, ["merged", "merged"] if mode == "merged-twice" else None)
        elif method == "source/check":
            params = s.CheckParams.from_data(message["params"])
            if mode == "silent-check" and initialized:
                continue
            if mode == "no-state":
                result = check(params, None, None).to_data()  # type: ignore[arg-type]
                del result["state"]
                send({"jsonrpc": "2.0", "id": id_, "result": result})
            elif mode == "bad-details":
                error = s.SourceError(s.SUBJECT_NOT_FOUND, "No such pull request.", "Ask again.")
                answer = error.response(id_)
                answer["error"]["data"]["details"] = {"surprise": 1}
                send(answer)
            elif mode == "long-line":
                send({"jsonrpc": "2.0", "id": id_, "result": {"padding": "x" * 20_000}})
            elif mode == "not-found":
                refuse(id_, f"There's no pull request {params.subject.number}.")
            elif mode == "echo-credential":
                refuse(id_, f"The token {os.environ.get(s.CREDENTIAL_VARIABLE)} can't see it.")
            elif mode == "record-environment":
                refuse(id_, "environment: " + " ".join(sorted(os.environ)))
            elif mode == "wrong-transition":
                result = check(params, None, None).to_data()  # type: ignore[arg-type]
                result["event"] = {"transition": "closed", "at": NOW}
                send({"jsonrpc": "2.0", "id": id_, "result": result})
            else:
                send({"jsonrpc": "2.0", "id": id_, "result": check(params, None, None).to_data()})  # type: ignore[arg-type]
        elif method == "shutdown":
            send({"jsonrpc": "2.0", "id": id_, "result": {}})
            if mode == "never-exits":
                while True:
                    time.sleep(60)
            return
        else:
            send(
                s.SourceError(s.UNKNOWN_METHOD, f"No method {method!r}.", "Send one.").response(id_)
            )


if __name__ == "__main__":
    main(sys.argv[1])
