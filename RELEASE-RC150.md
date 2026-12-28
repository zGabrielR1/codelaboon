# Codelaboon 1.0.0-rc.150

This release lets you add your own remote MCP servers.

The engines Codelaboon launches use their own settings folders, so an MCP server set up
in your own OpenCode or Claude Code was not available in them.

```
codelaboon mcp add treg https://treg.to/mcp/ --token-env TREG_TOKEN
```

- OpenCode, Kilo, Claude Code and Codex get the server in the coding profile.
- Only the name of the token's environment variable is stored.
- The security and local profiles do not get these servers.

Checked against a local test server: OpenCode 2.6.7, Kilo 7.8.27 and Claude Code 2.1.352
connected and sent the token. Claude Code was given the same setting directly, not
through `codelaboon`. Codex was not installed, so it was only covered by unit tests.
No real treg session was run.
