# Codelaboon 1.0.0-rc.160

Fixes to the tools agents use to work together. This release also carries
everything in rc.159, whose release build failed on a test that needed OpenCode to
be installed, so no rc.159 download was published.

- An agent waiting on one call can now use the others, and several agents can be
  handed work at once. Before, each call waited for the one ahead of it.
- A finished task could in rare cases still look like it was running. Its state is
  now saved in order, and Windows file locks are retried.
- In web chat, a call to another agent shows which agent and what it was asked.

Claude Code, added with the command from `codelaboon agent connect`, handed work to
a second Claude Code in another folder in a test with mock models.
