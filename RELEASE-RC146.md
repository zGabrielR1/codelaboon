# Codelaboon 1.0.0-rc.146

This release continues the security testing harness.

## Every engine gets the instructions, or says it cannot

With `--profile security`, or a queued security task, Antigravity, Hermes and Devin ran
without any of the security instructions, and nothing said so.

- A one-off prompt (and every queued task) now has the instructions put in front of it.
- An interactive Antigravity or Hermes session cannot take them, so it is now refused.
  Use OpenCode, Claude Code, Codex, Kilo, Crush, Jcode or OMP for a session.

## Recording findings

The agent can now record what it establishes itself, not only what the built-in checks
observe:

`codelaboon security finding --notes notes.json --title ... --severity ... --component ...
--observed ... --reproduction ... --fix ...`

`--prerequisites`, `--rationale` and `--regression` are optional.
`codelaboon security report --notes notes.json` includes them, with or without
`--source result.json`. They are marked `analyst_reported`, because Codelaboon did not
verify them. Text that looks like a key or password is redacted; check reports before
sharing them, as this does not catch every secret.

## What was tested

The unit tests, with the engines replaced by stand-ins. No real Antigravity, Hermes or
Devin session was run.
