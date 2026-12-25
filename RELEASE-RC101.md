# Codelaboon 1.0.0rc101

## Engines working together

```bash
codelaboon team "your task" --member claude=free --member antigravity --rounds 2
```

Members are `ENGINE` or `ENGINE=PROVIDER/MODEL`. They take turns in the current
folder, one writing at a time, each given the task and the earlier reports. The
run ends early when a later engine verifies the work and signs off. `--check`
adds a command that must pass. An engine that fails hands the task to the next.
The report is saved under the data directory in `team/runs`.

Edits follow your worker permission setting, as for any headless task.

## Google accounts belong to Antigravity

- `codelaboon antigravity` starts Antigravity with its own settings, Google
  sign-in and models. It goes through Codelaboon only when you name a
  `PROVIDER/MODEL`. This also applies to Antigravity tasks.
- `codelaboon login gemini` now opens Antigravity. Codelaboon's own Google
  sign-in is gone, including from free (Auto) and Connections.
- The `gemini` provider takes a Google AI Studio API key.
- If you signed in before, delete `gemini-session.json` and `gemini-oauth.json`
  from the config directory.

## Not verified

`team` was run with Claude Code and OpenCode against a mock model. Antigravity
was not installed, so neither its own sign-in nor its turn in a team has been run.
