# Codelaboon 1.0.0-rc.132

## Grok Build (formerly Cursor)

Cursor was renamed Grok Build on 30 November 2026. It is now an engine, next to Devin.

- `codelaboon grok` (or `codelaboon cursor`) runs it on your own account, with its own sign-in and models.
  Sign in once with `codelaboon grok login`.
- `codelaboon grok --model free` (or any `PROVIDER/MODEL`) runs it on Codelaboon models, in a separate
  settings folder, so your own `~/.grok` is not touched.
- It can be a team member (`--member grok`, or `--member cursor`) and a task engine. Without a model it
  uses your account; with full access off, a task may edit files but not approve everything.
- `codelaboon tui --engine grok --setup` downloads the official binary (about 300 MB) and checks its
  SHA-256 when `grok` is not already installed.

## Not yet tested

The real Grok Build program has not been run with this release: not the download, the settings file,
the headless flags or a sign-in. The security profile is not supported with it.
