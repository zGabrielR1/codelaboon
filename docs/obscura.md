# Obscura: abandoned

**Decision (2026-12-23):** Obscura does not work for Codelaboon browser chat. No future release should depend on it. Use Chrome, Edge or another Chromium-family browser instead.

**Current state:** removed. Browser chat uses an installed Chrome, Edge, Chromium or Brave.

## What failed

Observed on Windows with DeepSeek browser chat:

- `CDP connection failed: [WinError 10053]` (the connection was aborted).
- Timeouts, and a `deepseek-browser test` run that printed nothing until it was interrupted with Ctrl+C.
- The longer startup and page-load timeouts in RC89/RC90 did not fix it.

Reproduced on Linux with Obscura 0.2.9 and a local mock chat page (not DeepSeek):

- A page timer task that ran for 6 seconds or more was terminated, so the chat box never rendered. Runs of up to 4 seconds worked.
- Raising `OBSCURA_SCRIPT_DEADLINE_MS` did not help.

The cause of the WinError 10053 drop was not identified, and it is not proven that DeepSeek hits the script cutoff.

## Replacement

Run `codelaboon <site>-browser login` once and sign in in the window that opens. Codelaboon reuses that browser profile headlessly, so it needs no cookie decryption or `localStorage` export. Delete the profile folder under `~/.config/codelaboon/browser/profiles/` to sign out.

Old Obscura downloads in `~/.config/codelaboon/browser/obscura` are no longer used and can be deleted.

Known issue: DeepSeek's "thought for N seconds" label is captured as part of the reply.
