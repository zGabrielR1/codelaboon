# Codelaboon 1.0.0rc107

## Engine teams in the web interface

In a new task, fill **Team of engines**, for example `claude, opencode=free`.
The task runs through the background worker like any other, with its log, stop
control and verification commands. Members without a model use the task's model.
Restart a running background worker after upgrading.

A team cannot be combined with a non-stop mission or desktop control.
