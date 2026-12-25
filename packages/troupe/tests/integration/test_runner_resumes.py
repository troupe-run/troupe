"""interim.RUNNERS says which runners accept ``resume`` as each runner's own handshake says it
(spec: actor-runners; runner-resume design D1). Perform and rehearsal decide from the table
(runs/plan.py), so a runner's answer is the oracle, as its runtime check is for RuntimeFit."""

import json
import subprocess

import pytest

from core_allowance import WITHIN
from troupe.core import interim
from troupe.core.runners.host import OFFERED_CAPABILITIES
from troupe_plugin_sdk import runner as p


def _accepted(name: str) -> list[str]:
    """The capabilities the runner named ``name`` accepts when offered all of troupe's."""
    params = p.InitializeParams(
        [p.PROTOCOL_VERSION], p.Named("troupe-test", "0"), list(OFFERED_CAPABILITIES)
    )
    line = json.dumps(p.request(1, "initialize", params)) + "\n"
    # Its input ends after initialize, so it answers, then exits at end of input.
    ran = subprocess.run(
        list(interim.runner_command(name)),
        input=line.encode(),
        capture_output=True,
        timeout=2 * WITHIN,
        check=False,
    )
    answer = p.parse_line(ran.stdout.splitlines()[0])
    assert answer.error is None, ran.stderr.decode(errors="replace")
    return list(p.InitializeResult.from_data(answer.result).capabilities)


@pytest.mark.parametrize("name", sorted(interim.RUNNERS))
def test_the_table_says_a_runner_resumes_exactly_when_its_handshake_accepts_resume(
    name: str,
) -> None:
    if not interim.installed(name):
        pytest.skip(f"the {name} runner isn't installed here")
    assert ("resume" in _accepted(name)) is interim.RUNNERS[name].resumes
