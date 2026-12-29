# 1.0.0-rc.170

`codelaboon-jcode` now remembers the conversation. Each message used to start a new session in a new folder.

- `codelaboon agent send --session ID` and the web chat continue the same session.
- The reply is read from Jcode's JSON result, so only the answer is shown.

Run against a local stand-in model, a continued session kept its history, and Jcode recovered when the model refused it for being too long.
