# Codelaboon 1.0.0rc92

## Add your own chat websites
    codelaboon sites add "My Chat" --url https://chat.example.com/
    codelaboon sites login web_my_chat
    codelaboon sites test web_my_chat

Or use Connections in the web workspace. Page selectors are optional. Giving a built-in site's name with `--selector` overrides only its selectors.

## Encrypted export and import
    codelaboon vault export backup.cbx --cookies
    codelaboon vault import backup.cbx

Providers, API keys, account sessions and, with `--cookies`, website sign-ins. scrypt and AES-256-GCM. Anyone with the file and passphrase gets your accounts.

## Desktop operator
    codelaboon operator --model PROVIDER/VISION_MODEL "Add PROVIDER to Codelaboon"

A vision or omni model that accepts images over Chat Completions works on your screen and signed-in browser. Needs `codelaboon[native-desktop]`.

- Approval modes: `each`, `sensitive` (default) and `auto`. Saving a key asks in every mode.
- The key is read from the clipboard on this computer and is not typed or written to the run log. The screenshot that shows it does go to the vision model.
- "Sensitive" relies on the model's own flag and on keywords, which text on screen can manipulate. Use `each` on accounts that matter.
- It stops for passwords, one-time codes and CAPTCHAs.
- Foreground desktop tasks get `operate` and `operate_status` tools. Set `CODELABOON_DESKTOP_VISION_MODEL`.

## Desktop apps and extensions
    codelaboon desktop-apps install codex
    codelaboon desktop-apps launch codex --model free
    codelaboon desktop-apps restore codex

Like the engines: `launch` points Codex or Claude desktop at Codelaboon's free or configured models, opens the app and runs the gateway; `restore` puts the previous settings back. The Codex IDE extension and CLI share the same file, so they change too. The Desktop page has the same buttons.

VS Code extensions with an OpenAI-compatible option: `desktop-apps connect vscode`. Antigravity has no custom endpoint setting.

## Web interface
- Desktop page: operator with screenshot and approvals; app connection settings.
- Connections: add websites; export and import.
- Chat renders Markdown.

## Planned
Android virtual machine control: `docs/android-control.md`.

## Not verified
- No live website provider, sign-in export or desktop operator run on a real screen: these need Chrome or Edge, a vision model and your approval.
- Neither desktop app was launched against the gateway. OpenAI's docs do not state that the Codex desktop app reads `~/.codex/config.toml`, and the layout of Claude's `configLibrary/_meta.json` is not documented.

## Fixed

- On short or narrow windows the task page no longer clips the message box and Send button, and the conversation stays readable.
