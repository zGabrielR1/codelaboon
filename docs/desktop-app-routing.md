# Desktop App Model Routing (phased plan)

Objective: make desktop AI apps/extensions usable as Codelaboon model sources,
the same way engines are selectable, by routing their traffic through Codelaboon
at the network/API layer instead of recompiling or patching the desktop apps.

## Constraints

- No desktop-app recompilation or binary patching.
- Prefer supported app configuration first (custom base URL / API endpoint /
  proxy settings). Fall back to local network interception only when the app has
  no supported override.
- Treat routed app traffic as sensitive: local-only by default, explicit opt-in,
  no credential exfiltration, clear logs/redaction.
- Keep engine routing (`codelaboon <engine> ...`) working unchanged.

## Target surfaces (initial)

1. Claude desktop app + Claude browser/IDE extension (Anthropic API / Claude web
   surfaces as applicable).
2. Codex desktop/app surfaces (OpenAI/Codex API-compatible endpoints).
3. Antigravity IDE desktop app (its configured model/provider endpoints).

## Phase 0 — Inventory and contract (RC88, this plan)

- Document each target app's supported knobs: custom API base URL, proxy env/
  system proxy support, auth model, model naming, streaming format.
- Define the Codelaboon contract:
  - Inbound: OpenAI-compatible `/v1/chat/completions` + `/v1/responses` where
    needed, Anthropic-compatible `/v1/messages` where needed, and a small app
    profile registry (`desktop_apps/<app>.json` or config entries).
  - Outbound: map requested model IDs to Codelaboon provider routes (`free`,
    configured providers, engine/browser providers) with explicit allowlists.
- Add a discovery command/spec: `codelaboon desktop-apps detect` (reports which
  apps are installed and which routing mode is possible: `api-base-url`,
  `system-proxy`, `manual`).

Deliverable: this plan + config/schema stub; no behavior change.

## Phase 1 — Local router profiles (safe, supported mode)

- Implement per-app "connection profile" generation, not global OS mutation:
  - print/copy the exact base URL and env/settings to set in the app.
  - example: `ANTHROPIC_BASE_URL=http://127.0.0.1:<port>/app/claude` or app-
    specific base URL fields when supported.
- Add app-specific gateway adapters:
  - Claude: Anthropic Messages API shim -> Codelaboon route.
  - Codex/OpenAI apps: Responses/Chat Completions shim -> Codelaboon route.
  - Antigravity: detect its endpoint shape and provide matching shim.
- Add model namespace: `desktop/<app>/<model>` (or mapped aliases) visible in
  `/api/models` and selectable like engine models.
- Verification: loopback integration tests per shim; no real desktop app needed.

Deliverable: apps that support custom base URL can be pointed at Codelaboon.

## Phase 2 — Managed local proxy mode (opt-in)

- Add an explicit `codelaboon desktop-proxy start --app <name>` mode that runs a
  local proxy and only routes allowlisted hosts for the selected app profile.
- Prefer system/app proxy configuration the user can undo; never install root
  certs silently. If TLS interception is required, require an explicit user
  action and document trust/removal.
- Capture routing metadata (app, host, model, latency, status) but redact
  prompts/keys by default.
- Verification: proxy tests with local TLS/mocked endpoints; rollback command.

Deliverable: apps without custom base URL can be routed via controlled proxy.

## Phase 3 — Desktop UX and policy

- Connections/UI: "Desktop Apps" section showing detected apps, routing mode,
  status, and one-click copy of config.
- Policy: per-app allow/deny, allowed model routes, budget/rate limits, and
  "local only" bind enforcement.
- Fallback: if app route fails, return a clear app-facing error; no silent route
  to paid providers unless configured.

## Phase 4 — Hardening

- Golden tests for each app profile wire format/streaming.
- Smoke test matrix (Windows/macOS/Linux where app exists).
- Security review: DNS rebinding/SSRF protections remain enforced, no proxying
  arbitrary hosts, secrets never logged.
- Docs: per-app setup, undo, troubleshooting.

## Risks / decisions to confirm during Phase 0

- Which exact Claude/Codex/Antigravity desktop builds expose base URL/proxy
  settings.
- Whether any target requires TLS MITM for routing (avoid if possible).
- How to represent app-routed models in the existing picker without confusing
  provider IDs vs engine IDs.
- Whether to reuse `native_gateway` routes or add a dedicated desktop-app router.
