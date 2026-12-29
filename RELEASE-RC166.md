# Codelaboon 1.0.0-rc.166

**Long conversations compact automatically.**

- **Web chat:** past about 60,000 characters, the chat's model summarises the older
  messages once, and gets the summary plus the recent messages. The chat on screen
  keeps everything. Signed-in websites already do this in their own chat.
- **Chat handed to an agent:** long ones are summarised instead of cut off, when the
  agent runs on Codelaboon's models.
- **Agent sessions:** each engine compacts its own, using the settings below, which
  Codelaboon already wrote before this release.

| Engine | How compaction is set |
|---|---|
| OpenCode, Kilo | Turned on, with a 32k window per model (8k local) |
| Codex | Compacts at 24k tokens |
| Claude Code | Told a 128k window; `CODELABOON_CLAUDE_CONTEXT_TOKENS` changes it |
| OMP, Crush, Jcode | Their own, with a 32k window |
| Grok | Its own, told a 128k window |
| Hermes, Antigravity, Devin, your own ACP agents | Left to the engine |

Settings of agents you run with your own setup are not changed. The engine rows were
read from the settings Codelaboon writes; long sessions were not run to the limit.
