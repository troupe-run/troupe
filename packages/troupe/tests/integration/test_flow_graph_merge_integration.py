"""A merge whose sides each keep a flow whole, but together leave a step nothing reaches, is a
conflict, recorded on real git branches (spec: flows, "Every step is reached from start, and no
step reaches itself", "A merge that leaves a step unreached"; flow-steps-map design D11)."""

from pathlib import Path

from configtesting import TESTER, branched, merged_feature, on
from gitrepo import make_repo
from troupe.core.config.changes import UNSET
from troupe.core.config.kinds import problems

POST = ["flows", "post"]
STEPS = [*POST, "steps"]
WRITE_NEXT = [*STEPS, "write", "next"]


def test_a_merge_that_leaves_a_step_unreached_is_a_conflict_naming_the_next(
    tmp_path: Path,
) -> None:
    """spec: flows, "A merge that leaves a step unreached". The base runs write then edit. One side
    removes write's next, and edit with it, so write is the flow; the other puts review in edit's
    place, reached only by write's next. Each side's flow is whole; together they leave review
    unreached, so the merge conflicts on write's next."""
    repo = make_repo(tmp_path)
    base = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "edit"},
            "edit": {"performer": "reviewer"},
        },
    }
    branched(
        repo,
        [(["actors", "writer"], TESTER), (["actors", "reviewer"], TESTER), (POST, base)],
    )
    on(repo, "feature", [(WRITE_NEXT, UNSET), ([*STEPS, "edit"], UNSET)])
    on(
        repo,
        "main",
        [
            ([*STEPS, "edit"], UNSET),
            ([*STEPS, "review"], {"performer": "reviewer"}),
            (WRITE_NEXT, "review"),
        ],
    )
    merged = merged_feature(repo)
    [conflict] = merged.conflicts
    assert conflict.paths == (tuple(WRITE_NEXT),)
    assert len(conflict.changes) == 2
    assert conflict.describe().startswith("flows.post.steps.write.next: ")
    # The merged config holds review, which nothing reaches until the conflict is resolved.
    assert "review" in merged.config["flows"]["post"]["steps"]
    assert any(
        p.path == (*STEPS, "review") and p.rule.startswith("nothing reaches step review")
        for p in problems(merged.config)
    )
