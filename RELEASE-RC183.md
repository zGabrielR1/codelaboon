# 1.0.0-rc.183

Antigravity on Codelaboon's providers exited with `unknown setting
"mcpServers"` whenever the agent tools were on, which is the default. It starts
again. It no longer gets the agent tools on its own; `codelaboon agent connect`
shows the server to add with `agy mcp add` if you want them.
