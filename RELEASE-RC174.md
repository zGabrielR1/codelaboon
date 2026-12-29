# 1.0.0-rc.174

The first run of a real Codex (0.169.0) on Codelaboon's models found two bugs.

- With auto-approve on, every message failed: the approval option was passed to
  Codex twice.
- On models that are not OpenAI's own, Codex never saw the agent tools or your
  MCP servers: Codex groups them in a way the translation layer dropped. Its own
  sub-agent tools are passed through too.

Without auto-approve, Codex refuses to call these tools, and outside a Git
folder it refuses to start. Both are Codex's own rules.
