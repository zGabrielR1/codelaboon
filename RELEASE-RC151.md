# Codelaboon 1.0.0-rc.151

This release fixes OpenCode subcommands run through Codelaboon.

`codelaboon tui --engine opencode -- mcp list` failed, because Codelaboon passed every
subcommand except `run`, `session`, `import` and `export` as a folder to open. `mcp`,
`models`, `auth`, `debug`, `stats` and the rest are now passed as subcommands.

Tried with OpenCode 2.6.7. The bundled OpenCode 1.x path was not run.

With OpenCode 2, `mcp list` can print "No MCP servers configured" although servers are
set up: its private server has only just started. `codelaboon mcp list` shows what you added.
