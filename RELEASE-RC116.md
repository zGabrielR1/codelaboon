# Codelaboon 1.0.0rc116

## Missing team engines

`codelaboon swarm --member` queued any known engine, installed or not, so a
mission could keep running with a member that never started. It now says which
engine does not look installed. The task is still queued, because some engines
are prepared on first launch.
