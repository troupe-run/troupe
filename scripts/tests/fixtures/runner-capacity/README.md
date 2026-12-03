# runner-capacity fixtures

GitHub's own payloads for troupe#608's merge-queue run 46865431013, where `check (macos-latest, Python 3.14)` never got
a runner and `check` failed for it with only its exit code. `scripts/tests/unit/test_capacity_legs.py` runs the
command `ci.yml`'s `check` writes against them (capacity-legs design D3).

They're copied unchanged from troupe-run/infrastructure's `scripts/tests/fixtures/runner-capacity/` at
`ec20513a20d7f0788e30272a8da60bc43f06884c`, where they were read from the API on 2026-12-02 (its README gives each
command). Each is cut down to the fields `scripts/runner_capacity.py` reads.

| File | What it holds |
|---|---|
| `troupe-46865431013-run.json` | the run: `merge_group`, attempt 1, branch `gh-readonly-queue/main/pr-608-…` |
| `troupe-46865431013-jobs.json` | its first attempt's jobs |
| `troupe-annotations-143405431483.json` | the macOS leg's annotations: "The job was not acquired by Runner of type hosted even after multiple attempts" |
| `troupe-annotations-143426897481.json` | `check`'s annotations: "Process completed with exit code 1." |
