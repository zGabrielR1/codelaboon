# Codelaboon 1.0.0rc97

## Models per worker type

- New task form: one `ROLE=PROVIDER/MODEL` per line, under Non-stop mission.
- Command line: `codelaboon swarm "goal" --autonomous --role-model coder=deepseek/web-default`.
- Roles: planner, coder, builder, reviewer, tester.

## Non-stop missions

- Rehearsed with the real queue, supervisor and orchestrator, mock models and a stand-in engine: work was reassigned every cycle and rate-limited models were replaced.
- Your per-role model now wins over the orchestrator's choice while it is usable.
- The running-task view is one scrolling column with a smaller message box.

## Fixes

- A source checkout (including its test suite) no longer updates the installed Codelaboon in the background.
- The daily free-model check now reports why it failed.
- Tests that assumed Linux paths, `HOME`, or installed `textual`/`rich` now work on Windows.

## Not verified

- No mission was run with a real coding engine or a real model.
