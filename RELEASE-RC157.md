# Codelaboon 1.0.0-rc.157

**Agent mode in web chat.** Tick **Agent** and a coding agent works in your project
folder, with its own tools and permissions, and the chat shows each tool it ran.
It can be your own OpenCode, your own Claude Code, or OpenCode with the models
configured in Codelaboon.

**Your existing sessions.** Paste a session ID (or `opencode -s ses_...`) to read it
and carry on. Engines and scripts can do the same:

    codelaboon agent show ses_...
    codelaboon agent send --session ses_... "message"

Agents follow their own permission settings. **Auto-approve** (`--auto`) runs
whatever those settings do not deny. **Stop** ends the command Codelaboon started;
work handed to OpenCode's background service may continue there. Codex is not
connected yet. Checked with mock models, not a real provider.

**Watch website models work.** A chat with a website model now opens a browser window
you can follow, and it closes once the reply is read. Turn off **Show the browser
window** in the web workspace settings to get the previous behaviour: hidden, with a
window only when a site wants to check you, minimized afterwards. Model lists still
load without a window.

**Web workspace.**

- Chat shows that a reply is on its way, with the time waited.
- The message box clears when you send, and gets your text back if sending fails.
- The starting suggestions fit the window instead of hiding behind the controls.
- The Tasks filters line up with the search box.
