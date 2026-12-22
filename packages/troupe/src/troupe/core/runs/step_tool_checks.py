"""The checks a step's runner must pass to offer troupe's step tools, made before anything is
recorded: an agent that chooses among several exits with Finish, or sets declared outputs with
Output, needs a runner that offers them (agent-step-tools design D4, D9; step-exits design D3)."""

from troupe.core.client.session import Session
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError
from troupe.core.interim import installed_runner
from troupe.core.runs.plan import _StepPlan, _What
from troupe.core.zones import machine_zone


def check_finishes(what: _What, step: _StepPlan) -> None:
    """For a step of several exits: refused unless its runner offers the step tools, as its agent
    chooses one with Finish (step-exits design D3)."""
    if not installed_runner(what.runner).step_tools:
        listed = ", ".join(step.exits)
        raise TroupeError(
            "performance.runner-lacks-step-tools",
            problem=f"Step {step.step_id} can exit several ways ({listed}), which its agent "
            f"chooses among with the Finish tool, but its actor {what.actor}'s runner, "
            f"{what.runner}, doesn't offer the step tools.",
            fix=f"Run {what.actor} on a runner that offers them (troupe config set "
            f"{shown(('actors', what.actor, 'runner'))}=<runner>), or give step {step.step_id} "
            "a single exit besides failed and timeout.",
            details={"actor": what.actor, "runner": what.runner, "step": step.step_id},
        )


def outputs_zone(session: Session, what: _What) -> str:
    """For an actor that declares outputs: refused unless its runner offers the step tools, and
    the machine's zone, which run/start sends (agent-step-tools design D4, D9)."""
    if not installed_runner(what.runner).step_tools:
        raise TroupeError(
            "performance.runner-lacks-step-tools",
            problem=f"The actor {what.actor} declares outputs, which its agent sets with the "
            f"Output tool, but its runner, {what.runner}, doesn't offer the step tools.",
            fix=f"Run {what.actor} on a runner that offers them (troupe config set "
            f"{shown(('actors', what.actor, 'runner'))}=<runner>), or remove its outputs.",
            details={"actor": what.actor, "runner": what.runner},
        )
    return str(machine_zone(session).key)
