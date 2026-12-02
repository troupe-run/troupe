# Measurements

Local, this Mac, the touched tests alone (`uv run pytest --durations=0`), against the audit's costs.tsv
(main @ e3b6e7a4, 6 workers). Load at the time is noted; times under load are high.

## 1. The overclaiming Anthropic test

| test | before (audit) | after |
|---|---|---|
| `test_the_credential_is_only_in_authorization_..._however_it_ends[not json]` | 17.2 s, ends `server` after 5 requests | ~3 s, ends `engine` after 1 request |
| the 9 endings together | 37.1 worker-s | 27.5 worker-s (load ~30) |
