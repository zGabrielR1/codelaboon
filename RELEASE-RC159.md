# Codelaboon 1.0.0-rc.159

**Agents that work together.** A new tool server, `codelaboon-agents`, lets one
agent list the others, see who is working in any project, read their sessions, hand
them work in any folder and stop it.

- Engines launched by Codelaboon (OpenCode, Kilo, Claude Code, Codex) get it in the
  coding profile. A setting turns it off.
- For apps Codelaboon did not launch, `codelaboon agent connect` prints the settings
  to add. Nothing in their configuration is changed for you.
- `codelaboon agent activity` and the web chat's Agent mode show busy sessions.

Limits: six handed-out tasks at once, three agents deep. Called agents keep their own
permission settings, which may already allow commands; an agent cannot switch on
auto-approve for another. Work started through the tools ends when the app that
asked for it closes.

Checked with OpenCode handing work to Kilo in another folder, using mock models.
