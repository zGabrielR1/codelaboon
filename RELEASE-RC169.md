# 1.0.0-rc.169

Kilo now uses the model you choose. `codelaboon-kilo` with a model, from `codelaboon agent send` or the web chat, ran on the free route with its 32,768-token window instead.

Compaction was run against a local stand-in model:

| Engine | Model reports its size | Model only refuses when full |
|---|---|---|
| OpenCode 2.6.7 | compacts first | compacts and retries |
| Claude Code | not run | recovers |
| Kilo | compacts first | compacts; the turn that hit the limit reports the error |

Jcode could not be tested this way, because `codelaboon-jcode` starts a new session for each message. The other engines were not run.
