# RC85: OpenCode DeepSeek browser chat and Connections smoke fix

This RC makes the OpenCode default engine work with the DeepSeek browser model
the same way it works under the Claude engine, and fixes the browser-chat GitHub
smoke regression.

The headless browser prompt-echo guard now compares whitespace-normalized text,
so a DeepSeek/OpenCode prompt rendered back with newlines collapsed to spaces is
still rejected as the user's own message instead of being returned as the model
reply. OpenCode's generated config also marks every text-only browser model
(`claude_browser/`, `kimi/`, `deepseek/`, `glm/`) as not supporting tool calls,
matching the gateway and browser chat contract.

The Connections page JavaScript `renderBrowser()` function had a stray closing
brace that made the entire script fail to parse (`Unexpected token '}'`), so
browser connection rows never rendered and the portable browser-chat smoke job
failed. Removing it restores the page and the smoke test.

RC84/RC83/RC82/RC81/RC80 browser and installation fixes remain in place.
