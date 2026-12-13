# Tasks

## 1. Probe

- [x] 1.1 Add the Windows probe. Verify: it skips off Windows locally, and the ready PR's Windows legs print its PROBE
  lines
- [x] 1.2 Add #780's test, repeated, naming the lock that refused. Verify: its body passes 500 of 500 on macOS under
  `flake_hunt.py --load 2`, and it skips off Windows locally
