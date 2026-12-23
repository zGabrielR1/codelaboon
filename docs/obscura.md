# Obscura: abandoned

**Decision (2026-12-23):** Obscura does not work for Codelaboon browser chat. No future release should depend on it. Use Chrome, Edge or another Chromium-family browser instead.

**Current state:** not yet removed. As of commit `171aeda`, Obscura is still tried first. To skip it, set `CODELABOON_BROWSER_ENGINE=chromium` (PowerShell: `$env:CODELABOON_BROWSER_ENGINE="chromium"`).

## What failed

Observed on Windows with DeepSeek browser chat:

- `CDP connection failed: [WinError 10053]` (the connection was aborted).
- Timeouts, and a `deepseek-browser test` run that printed nothing until it was interrupted with Ctrl+C.
- The longer startup and page-load timeouts in RC89/RC90 did not fix it.

Reproduced on Linux with Obscura 0.2.9 and a local mock chat page (not DeepSeek):

- A page timer task that ran for 6 seconds or more was terminated, so the chat box never rendered. Runs of up to 4 seconds worked.
- Raising `OBSCURA_SCRIPT_DEADLINE_MS` did not help.

The cause of the WinError 10053 drop was not identified, and it is not proven that DeepSeek hits the script cutoff.

## What works

On Windows, `deepseek-browser test` got a reply with `CODELABOON_BROWSER_ENGINE=chromium` and a `localStorage` export saved to `~/.config/codelaboon/browser-cookies/deepseek-storage.json`. That file grants access to the account: never commit or share it.

Known issue: DeepSeek's "thought for N seconds" label is captured as part of the reply.

## Follow-up for removal

- Make Chromium-family browsers the only built-in engine.
- Remove the Obscura download, install and launch code and its tests.
- Update the README and setup messages.
