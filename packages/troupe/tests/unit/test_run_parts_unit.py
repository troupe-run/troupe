"""What a paused part's record keeps (spec: pauses, "An actor's outputs come only from its run's
end"; runner-resume design D8, D14): Run.Paused's part leaves out the outputs its result carries,
so only the run's end says what an actor set, and the exit its agent chose with Finish (step-exits
design D3)."""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from troupe.core.runners.effects import AuditFindings
from troupe.core.runners.limit_layers import as_resolved
from troupe.core.runners.outcome import Ending, Outcome, RunOutcome
from troupe.core.runs import parts
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.effects import Effects

RUN = "5e1c2a3b-0000-4000-8000-00000000000c"


def _paused(
    outputs: Mapping[str, object] | None, exit_: Mapping[str, str] | None = None
) -> RunOutcome:
    result = p.ResultEvent.from_data(
        {
            "type": "result",
            "runId": RUN,
            "seq": 2,
            "status": "paused",
            "message": "paused on wait",
            "pause": {"callId": "c7", "tool": "wait", "input": {"for": "15m"}},
            **({"outputs": dict(outputs)} if outputs is not None else {}),
            **({"exit": dict(exit_)} if exit_ is not None else {}),
        }
    )
    return RunOutcome(
        run_id=RUN,
        outcome=Outcome.PAUSED,
        error=None,
        result=result,
        exit_code=0,
        ending=Ending.EXITED,
        transcript=None,
        transcript_format=None,
        stderr="sha256:" + "1" * 64,
        limits=as_resolved(None),
        conversation="sha256:" + "c" * 64,
        scratch="/scratch/troupe-test",
        active_ms=120,
    )


def test_a_paused_part_s_record_leaves_out_the_outputs_its_result_carried() -> None:
    verdict = {"verdict": {"type": "text", "value": "pass"}}
    part = parts.part_data(_paused(verdict), None)
    assert "outputs" not in part["result"]
    assert part["result"]["status"] == "paused"
    assert part["activeMs"] == 120


def test_a_paused_part_s_record_is_the_rest_of_its_result_unchanged() -> None:
    with_outputs = parts.part_data(_paused({"verdict": {"type": "text", "value": "pass"}}), None)
    without = parts.part_data(_paused(None), None)
    assert with_outputs == without


def test_a_paused_part_s_record_leaves_out_the_exit_its_agent_chose() -> None:
    """spec: step-tools, "Chosen before a pause": a choice made before a pause doesn't carry over
    to the part after it (step-exits design D3)."""
    chose = parts.part_data(_paused(None, {"exit": "approve", "reason": "it reads well"}), None)
    assert "exit" not in chose["result"]
    assert chose == parts.part_data(_paused(None), None)


def _outside(*paths: str) -> dict[str, Any]:
    return {"outside": [{"path": path, "change": "added", "needs": "write"} for path in paths]}


ERROR: dict[str, Any] = {
    "error": {"code": "internal.unexpected", "problem": "troupe hit an error.", "fix": "Report it."}
}


def test_a_run_s_audit_merges_every_part_s_changes_outside_once_each_in_path_order() -> None:
    merged = parts.merged_audit([_outside("src/z.txt", "src/a.txt"), _outside("src/a.txt")], None)
    assert merged == _outside("src/a.txt", "src/z.txt")
    last = parts.merged_audit([_outside("src/b.txt")], _outside("src/a.txt", "src/b.txt"))
    assert last == _outside("src/a.txt", "src/b.txt")


def test_a_run_whose_parts_found_nothing_outside_has_an_empty_audit() -> None:
    assert parts.merged_audit([_outside()], _outside()) == _outside()


def test_an_audit_error_in_any_part_stands_for_the_whole_run() -> None:
    for earlier, last in (
        ([ERROR, _outside("src/a.txt")], _outside()),
        ([_outside("src/a.txt")], ERROR),
        ([_outside(), ERROR], None),
    ):
        assert parts.merged_audit(earlier, last) == ERROR


def _ended(outcome: Outcome) -> RunOutcome:
    """A last part that ended ``outcome``, its own audit finding nothing."""
    return replace(
        _paused(None), outcome=outcome, audit=AuditFindings(outside=()), conversation=None
    )


WRITE_SRC = Effects(write=("src/b.txt",), delete=(), move=())


def test_a_run_whose_earlier_part_wrote_outside_its_effects_fails_though_its_last_passed() -> None:
    judged = parts.judged(
        _ended(Outcome.SUCCEEDED), [_outside("src/a.txt")], "writer", WRITE_SRC, in_theatre=True
    )
    assert judged.outcome is Outcome.FAILED
    assert judged.error is not None
    assert judged.error.code == "effects.outside-declared"
    assert [c["path"] for c in judged.error.details["changes"]] == ["src/a.txt"]
    assert "A run in the theatre counts every change" in judged.error.problem


def test_a_run_whose_earlier_part_couldn_t_be_audited_fails_saying_so() -> None:
    judged = parts.judged(_ended(Outcome.SUCCEEDED), [ERROR], "writer", WRITE_SRC, in_theatre=True)
    assert judged.outcome is Outcome.FAILED
    assert judged.error is not None
    assert judged.error.code == "effects.audit-failed"
    assert judged.error.details["error"]["code"] == "internal.unexpected"


def test_a_run_judged_whole_is_unchanged_when_nothing_earlier_says_otherwise() -> None:
    ok = _ended(Outcome.SUCCEEDED)
    assert parts.judged(ok, [], "writer", WRITE_SRC, in_theatre=True) is ok
    assert parts.judged(ok, [_outside()], "writer", WRITE_SRC, in_theatre=True) is ok
    failed = _ended(Outcome.FAILED)
    assert parts.judged(failed, [_outside("src/a.txt")], "w", WRITE_SRC, in_theatre=True) is failed
