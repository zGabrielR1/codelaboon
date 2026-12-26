# Codelaboon 1.0.0rc124

## Waiting for a task that is not there

A mistyped `--depends-on` ID was accepted, and the new task then waited forever
without saying why. `work add`, `swarm` and the web interface now refuse an ID
that no task has. A finished task still counts.
