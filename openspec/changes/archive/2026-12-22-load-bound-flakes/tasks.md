# Tasks

## 1. #830: the Ollama differential test (design D1, D2)

- [x] 1.1 `Case` gains `idle` (default `ANSWERED_WITHIN`, 30 s, with a docstring saying why). The three silence cases
  set `IDLE`, and `_call` uses the case's idle for `version` and `show`. Verify: the module's tests pass
- [x] 1.2 The test waits, within `ANSWERED_WITHIN`, for the fake to record the requests the case expects. It retries a
  silence attempt whose error was caused by an `httpx2.ConnectTimeout`, with a fresh fake and client, within the same
  bound, and its docstring names the retry and why. Its `timing_sensitive` marker goes. Verify: the module passes.
  With a scratch patch that holds the fake's handler 1 s before it reads a request, the old test fails on
  `[status 504]` and `[a stream that goes silent]`, and the new one passes
- [x] 1.3 Verify the retry: with a scratch patch that makes the first connect of a silence case raise
  `httpx2.ConnectTimeout`, the case passes on the second attempt. When every attempt does, it fails saying no attempt
  connected, within `ANSWERED_WITHIN`

## 2. #805 and #808: following (design D3, D5)

- [x] 2.1 #805's test wraps `queries.run_state`, kills once a lease check has returned `running`, sets the store to
  `WATCH_ONLY`, and asserts that the first check started after the kill returned found the run not running. Its
  marker loses `issue=805`, and keeps `timing_sensitive` only if its result can still turn on load. Update the runs
  scenario (specs/runs). Verify: it passes. With a scratch patch that makes `_follow_run` skip its lease check, it
  fails within `WITHIN`. With a 4 s sleep planted after the check that finds perform gone, the old test fails its 4 s
  bound and the new one passes
- [x] 2.2 #808's test wraps `queries._woken`, asserts it was never called, and drops the 6 s bound and the marker.
  Verify: it passes. With a scratch patch that waits one lease interval before the first state check, it fails. With
  a 6 s sleep planted before the follower starts, it passes

## 3. #806: the polled-delivery helper (design D4)

- [x] 3.1 `Writer` reads stdout on its own thread, and `appended_at` takes a timeout (`WITHIN`), failing naming the
  writer. `polled()` waits for the writer's report, then for the delivery within `WITHIN`, and measures the delay to
  `Heard.at`. The file's other fixed waits on a delivery a check or poll makes become `WITHIN`. The refused-watch
  test's marker loses `issue=806`. Verify: `test_processes.py` passes. With a scratch patch that holds the writer 12 s
  before its append, the old test fails at `heard.wait(10)` and the new one passes

## 4. The sweep (design D6)

- [x] 4.1 Report the read-only sweep's findings to the coordinator, and apply only the ones it agrees to, each with
  the same kind of proof as above. Verify: the coordinator's answer is recorded in design D6, and the PR body lists
  every test changed and every test checked and left
- [x] 4.2 The three taken in (design D7): only the first, silent attempt gets the 0.3 s timeout. Verify: their modules
  pass. With a 1 s delay planted before each fake's second answer, the old tests fail and the new ones pass. The 22
  left are filed as troupe#888 (a Task, on the board)
- [x] 4.3 A flake hunt under the slot, `scripts/flake_hunt.py --load 2` over the changed modules, passes every round.
  Verify: the hunt's summary is in the PR body

## Workflow follow-up

- Open the draft PR closing #830, #805, #806 and #808. Act on the review, archive into the last commit, then mark it
  ready.
- After the merge, check each issue closed and its card says Done.
