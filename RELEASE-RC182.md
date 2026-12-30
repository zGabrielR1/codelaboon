# 1.0.0-rc.182

MCP servers added with `codelaboon mcp add` are now passed to Hermes, as its
documentation describes. The token stays in your environment variable. This has
not been run against Hermes itself. If Hermes' settings already list their own
`mcp_servers`, Codelaboon leaves them as they are. Antigravity does not get
your servers.
