# Codelaboon 1.0.0rc111

## Rate limits now switch models

Claude Code and OpenCode retry a rate limit silently. In an unattended task they
kept retrying until the cycle ran out of time, so the orchestrator saw only a
failure, and often rested a healthy model too.

The gateway now records each limit. When the provider asks for more than two
minutes, the engine is told at once, the provider is not asked again, and the
mission repeats the assignment on another model.

Restart a running background worker after upgrading.
