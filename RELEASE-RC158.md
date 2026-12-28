# Codelaboon 1.0.0-rc.158

**More outside agents.** Agent mode in web chat and `codelaboon agent` now also work
with **Kilo** and **Antigravity** when installed, and with any agent that speaks the
Agent Client Protocol (ACP):

    codelaboon agent add mine -- some-agent acp
    codelaboon agent list
    codelaboon agent send --agent mine "message"

When one of these agents asks permission, it is refused and the chat says so, unless
you turn on Auto-approve (`--auto`). Actions the agent's own settings already allow
run without asking. Adding an agent is only possible from the command line.

Kilo and an added agent were checked with a mock model. Antigravity answered the
protocol handshake but has not been given a real prompt.
