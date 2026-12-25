# Codelaboon 1.0.0rc110

## Teams in non-stop missions

A mission can now be worked by a team. In a new task, fill **Team of engines**
and tick **Keep working**. The orchestrator assigns the next job after every
cycle and the engines take turns on it.

A member without a model of its own follows the orchestrator's choice, including
its switch to another model when one is limited. A member pinned to a model,
such as `opencode=deepseek/web-default`, keeps it.

Restart a running background worker after upgrading.
