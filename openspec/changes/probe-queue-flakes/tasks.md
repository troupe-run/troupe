# Tasks

## 1. Probe

- [x] 1.1 Add the Windows probe. Verify: it skips off Windows locally, and the ready PR's Windows legs print its PROBE
  lines
- [x] 1.2 Add #780's test, repeated, naming the lock that refused. Verify: its body passes 500 of 500 on macOS under
  `flake_hunt.py --load 2`, and it skips off Windows locally
- [x] 1.3 Round 2 (coordinator, 2026-12-14): #779's old body 600 times, recording which branch the claim's own check
  takes and the image holding the pid then; #777 160 and #780 240 times; the answered reuse and boot probes removed.
  Verify: the recorder decides as `queries._holder_has_ended` does for an ended pid, a live one and a malformed file
