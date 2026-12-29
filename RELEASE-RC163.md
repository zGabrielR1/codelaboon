# Codelaboon 1.0.0-rc.163

**Every engine connected, both ways.**

- Call any engine with your own account (`codex`, `crush`, `omp`, `hermes`, `grok`,
  `devin`, `jcode` and the earlier ones) or on Codelaboon's providers
  (`codelaboon-ENGINE`, with `--model PROVIDER/MODEL`).
- Engines Codelaboon launches are given the agent tools.
- Crush, Hermes, OMP and Jcode act without asking when run headless, so they only
  start with auto-approve.

How far each was checked, with mock models:

| Engine | Run for real | Written but not run against the program |
|---|---|---|
| OpenCode, Claude Code | calling and being called | |
| Kilo, Jcode | calling and being called, also on Codelaboon's providers | |
| Antigravity | connection only | a prompt, the tools, Codelaboon's providers |
| Codex, Crush, OMP, Hermes, Grok | | calling and being called |
| Devin | | being called; calling needs `codelaboon agent connect` |

If one of the untested ones fails, the message shown is the engine's own output.
