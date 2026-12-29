# 1.0.0-rc.167

Compaction is sized to the model. rc.166 used fixed sizes, so a small model could overflow before anything was compacted and a large one was compacted early.

- When a provider's model list gives a context size, Codelaboon passes it to OpenCode, Kilo, Codex, OMP, Crush, Jcode, Grok and Claude Code.
- Web chat summarises earlier messages sooner for a small model. It never waits longer than before.
- Claude Code is never given less than 32,000 tokens, because its own prompt takes most of a smaller window.
- Providers that do not report a size behave as before. So does the Free (Auto) route, which can use a different model each time.
