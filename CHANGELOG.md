## 1.0.0rc187

- Codelaboon's Antigravity can continue a conversation.

## 1.0.0rc186

- Grok can continue a session.

## 1.0.0rc185

- Codelaboon's Crush can continue a session.

## 1.0.0rc184

- Auto-approve now reaches Antigravity on Codelaboon's providers.

## 1.0.0rc183

- Fixed `codelaboon antigravity` failing to start on Codelaboon's providers.

## 1.0.0rc182

- MCP servers you add are passed to Hermes too.

## 1.0.0rc181

- MCP servers you add are passed to OMP and Grok too.

## 1.0.0rc180

- MCP servers you add are passed to Crush too.

## 1.0.0rc179

- MCP servers you add now reach Jcode too.

## 1.0.0rc178

- The README covers agent sessions from web chats, compaction and finding retests.

## 1.0.0rc177

- Chats left half-converted by rc.173 to rc.175 can be turned into agent sessions again.

## 1.0.0rc176

- A chat that fails to turn into an agent session is left untouched and can be tried again.

## 1.0.0rc175

- Codex's refusal to run outside a Git folder now says what to do.

## 1.0.0rc174

- Codex on Codelaboon's models gets the agent tools and your MCP servers again.
- Fixes every auto-approved message to Codex on Codelaboon's models failing.

## 1.0.0rc173

- Turning all chats into agent sessions carries on past one that fails.

## 1.0.0rc172

- A Kilo turn that compacted and answered is no longer reported as failed.

## 1.0.0rc171

- The web chat says when an update needs `codelaboon web` to be restarted.

## 1.0.0rc170

- Jcode with Codelaboon's models now continues its session instead of starting over.

## 1.0.0rc169

- Kilo with Codelaboon's models now uses the model you choose.

## 1.0.0rc168

- A conversation that is too long for a model is compacted and sent again.

## 1.0.0rc167

- Compaction follows each model's real context size when its provider reports one.

## 1.0.0rc166

- Long web chats are compacted automatically, including when handed to an agent.

## 1.0.0rc165

- Turn one saved web chat, or all of them, into agent sessions from Conversation actions.

## 1.0.0rc164

- Ticking Agent in web chat keeps the conversation and hands it to the agent.
- `codelaboon agent check` shows which agents are installed and tries the ones you name.

## 1.0.0rc163

- Every engine can be called, with your account or on Codelaboon's providers, and launched engines get the agent tools. Several are untested against the real program.

## 1.0.0rc162

- Web agent mode lists tasks running elsewhere (other agents, tabs, the command line), with View and Stop.

## 1.0.0rc161

- Fix the release build: the source package leaves out tests and release notes, which had pushed it over 1 MiB.

## 1.0.0rc160

- Agent tools: a long call no longer holds up the others, run state is saved reliably, and a call to another agent shows who was asked to do what.

## 1.0.0rc159

- Agents can see, read, call and stop one another across projects, from inside or outside Codelaboon (`codelaboon agent mcp`, `connect`, `activity`).

## 1.0.0rc158

- Agent mode and `codelaboon agent` work with Kilo, Antigravity and any agent that speaks the Agent Client Protocol.

## 1.0.0rc157

- Web chat has an Agent mode: a coding agent works in your project folder and shows the tools it ran.
- Continue your own OpenCode or Claude Code session by its ID, from the web or with `codelaboon agent`.
- Website models work in a browser window you can watch; a new setting turns that off.
- Web workspace: a waiting indicator in chat, the message box clears on send, suggestions fit the window, and Tasks filters line up.

## 1.0.0rc156

- Browser chat opens a window only when a site wants a person, then minimizes it.

## 1.0.0rc155

- Web chat shows the provider's HTTP status and reason when a request fails.
- Endpoint model lists show which models work, need credits or are not answering.
- A paid model no longer stops `models check` from checking the rest.

## 1.0.0rc154

- Web Connections page: add and remove MCP servers, jump to a section, and aligned checkboxes.

## 1.0.0rc153

- Web chat links to an OpenAI-compatible endpoint's settings, to change its URL or API key.

## 1.0.0rc152

- Browser chat no longer returns a thinking label such as "PensandoPensando" as the reply.

## 1.0.0rc151

- OpenCode subcommands such as `mcp list` and `models` now work through `codelaboon tui`.

## 1.0.0rc150

- `codelaboon mcp add|list|remove` gives remote MCP servers to OpenCode, Kilo, Claude Code and Codex.

## 1.0.0rc149

- Security reports escape only what would change the rendering, so they read well as text.
- `security retest` records the retest of a hand-written finding.
- The checks no longer use the Intel macOS runner, which was never assigned a machine.

## 1.0.0rc148

- Security assessments say which checks did not run, so an untested target no longer looks clean.
- A scope warns when its request budget cannot cover its checks.

## 1.0.0rc147

- Grok Build accepts the security profile for one-off prompts and queued tasks.
- Releases are also checked on an Intel macOS runner, as Apple silicon runners were often unavailable.

## 1.0.0rc146

- The security profile now reaches Antigravity, Hermes and Devin, which ran without its instructions before.
- New `codelaboon security finding` records your own findings, and `report --notes` includes them.

## 1.0.0rc145

- The security profile now tells agents about the built-in assessment commands and when to ask for approval.
- New `codelaboon security report` writes a readable Markdown report from a result.
- Assessments note certificates expiring within 30 days and headers that name a software version.
- Security: a project's own Git settings can no longer run programs when Codelaboon reads its changes.

## 1.0.0rc144

- Security: the web workspace only lets in a browser that opened the link it printed. Before, any account or program on the same computer could take control of it.

## 1.0.0rc143

- The terminal task screen no longer lists a task twice, or fails when closed during a refresh.
- `scripts/verify.sh` now finishes on Windows.

## 1.0.0rc142

- Models under a website's "More models" menu are listed and can be chosen.

## 1.0.0rc141

- A chat website that keeps its old model is reported instead of answering with the wrong one.
- A model greyed out because its limit is used up counts as a usage limit, so a mission rests it.
- Part of a model's name is accepted only when it fits a single model.
- You can now choose the model on Kimi, GLM and Grok.
- When a website's models cannot be listed, the command says why and saves the page's structure.

## 1.0.0rc140

- Signing in to a chat website is only recorded when its window really opened and stayed open.
- If that website is busy or its window is already open, the sign-in command says so at once.

## 1.0.0rc139

- A browser that an interrupted run left open no longer blocks that chat website, and none is left running.
- On Windows, an open sign-in window is reported at once instead of after 45 seconds.
- A mission's orchestrator keeps one chat on a chat website instead of opening a new one every step.
- Engines no longer spend website messages on naming conversations.
- Replies read from chat websites keep their headings, which OpenCode needs to continue a long task.
- OpenCode stops at once on a used-up model, so a mission moves to the next one without a long wait.

## 1.0.0rc138

- A mission whose models are all resting no longer holds up the background worker while it crawls the web.
- Repaired garbled characters in status messages and in the Kimi, GLM and DeepSeek model names.
- Running the tests directly no longer writes to your own Codelaboon settings.

## 1.0.0rc137

- Added Grok's website (grok.com) as a browser provider: `codelaboon grok-browser login`.

## 1.0.0rc136

- The web task form offers your own Grok Build or Antigravity account, and missions can run on one.

## 1.0.0rc135

- A team of own accounts no longer gets the mission's model blamed for its failures.

## 1.0.0rc134

- A non-stop mission waits, instead of spinning, when every account in its team is used up.

## 1.0.0rc133

- A team skips an engine whose own account reached its usage limit, for an hour.

## 1.0.0rc132

- Added the Grok Build engine (formerly Cursor): `codelaboon grok` or `codelaboon cursor`.

## 1.0.0rc131

- The web Engines page lists every model resting on a usage limit, not only those a mission has used.

## 1.0.0rc130

- A chat website's usage-limit banner is reported as a rate limit instead of ending in a timeout.

## 1.0.0rc129

- A damaged task queue state file is named in the error instead of a JSON position or traceback.
- The web desktop endpoint answers an absurdly nested request instead of dropping the connection.

## 1.0.0rc128

- `codelaboon runtime repair` repairs the OpenCode binary that launches, not the unused source copy.

## 1.0.0rc127

- The installer creates the login shell's startup file when it is missing, so `codelaboon` ends up on PATH.
- Installing again no longer says PATH could not be updated.

## 1.0.0rc126

- Update checks and both installers choose the highest release version, not the first one GitHub lists.

## 1.0.0rc125

- `codelaboon swarm --autonomous` rejects `--cycles` instead of ignoring it.
- The web review screen no longer shows a cycle limit for a non-stop mission.

## 1.0.0rc124

- A task can no longer be queued to wait for a task ID that does not exist.

## 1.0.0rc123

- `codelaboon swarm` rejects `--schedule-at`, `--depends-on` and other continuous-only options without `--continuous`.
- `swarm`, `work add` and `team` warn about a check program that cannot be found.

## 1.0.0rc122

- `web`, `desktop-apps` and `ourfree` reject a port outside 1-65535.
- `storage` reports a wrong folder as a message instead of a traceback.

## 1.0.0rc121

- A damaged `providers.toml`, `settings.json` or website list is no longer overwritten on the next save.
- `work` and `tasks --open` report a bad `work.json` or port instead of a traceback.

## 1.0.0rc120

- `codelaboon configure` rejects an unknown provider instead of asking for its key.
- A prompt that gets no input, or is cancelled with Ctrl-C, ends without a traceback.
- Usage and error messages name the subcommand they belong to.

## 1.0.0rc119

- `codelaboon claude --model` rejects an unknown provider instead of answering with another model.
- `vault import` and `compatible add` check their input before asking for a secret.

## 1.0.0rc118

- `codelaboon work` reports a setup problem as a message instead of a traceback.

## 1.0.0rc117

- On phone-width screens, the chat model and folder controls wrap instead of scrolling off screen.

## 1.0.0rc116

- Queuing a team from the command line warns about an engine that is not installed.

## 1.0.0rc115

- A non-stop mission no longer blames a brief rate limit for checks that failed.

## 1.0.0rc114

- Windows: `--check` commands keep the backslashes in paths, and `team` no longer passes quotes through.

## 1.0.0rc113

- `codelaboon swarm --member` queues a team of engines, also for non-stop missions.

## 1.0.0rc112

- A website's usage-limit notice is no longer returned as an answer, and rests that browser model for an hour.

## 1.0.0rc111

- A rate limit now makes a non-stop mission switch models, instead of the engine retrying until the cycle times out.

## 1.0.0rc110

- A non-stop mission can use a team of engines.

## 1.0.0rc109

- Scout: never fetches from or probes this machine or its network, and names providers after their domain.
- Free (Auto) skips models whose limits are nearly spent.
- An installed OpenCode or OMP counts as installed, and a team no longer needs the single engine selected above it.
- The daily health check fails only for a broken route, not a rate limit.

## 1.0.0rc108

- CI: GitHub actions updated off the deprecated Node 20, and a failing Kilo interface test now shows its output.

## 1.0.0rc107

- Web: queue a task for a team of engines that take turns and check each other's work.
- Fix an intermittent gateway test.

## 1.0.0rc106

- Scout: an API whose catalogue starts with speech or embedding models is no longer taken to need a key.

## 1.0.0rc105

- Web: find free API addresses on the News page and connect the ones you approve.

## 1.0.0rc104

- Release builds work again: the verification script still required a file RC101 removed.

## 1.0.0rc103

- News: Bing sources return articles about the search again, linked to their publisher.

## 1.0.0rc102

- `codelaboon scout`: find free API offers in the news, GitHub lists and Hacker News and connect the ones you approve.
- A model whose replies show its limit is nearly spent is rested until the limit resets.
- Non-stop missions without a model list pick up newly connected providers.

## 1.0.0rc101

- `codelaboon team`: several coding engines take turns on one task and check each other's work.
- Antigravity now runs with its own Google sign-in and models unless a Codelaboon model is named.
- Codelaboon's own Google sign-in is removed. The Gemini provider takes an API key.

## 1.0.0rc100

- The model named with --model is used even when the startup model list has not reached it.
- Claude Code no longer compacts after every step (its context was set to 32,768 tokens).
- Gemini's own error message is reported as an error, not returned as the reply.

## 1.0.0rc99

- Browser chat: tool requests are shortened to fit the site's message limit (Gemini: 32,000 characters), and a cut-off message is reported instead of sent.
- Browser chat: a closing reminder and a plain-text call block make models use tools more often.
- Gemini replies no longer include your own message, hidden text or code-block labels.
- Engines closing their connection no longer print a traceback; the Claude Code banner names the chosen model.

## 1.0.0rc98

- Chat websites: verification puzzles, blocked pages and sign-in boxes are reported at once instead of waiting or returning their text.
- A page that navigates after the first message no longer fails the request.
- A reply that quotes your message is no longer lost on sites read without their own selectors.

## 1.0.0rc97

- Running from a source checkout no longer starts a background self-update.
- Non-stop missions: a model per worker type from the task form and `swarm --role-model`.
- Tests pass on Windows.
- A per-role model you set wins over the orchestrator's; roomier running-task view.

## 1.0.0rc96

- New `gemini-browser` provider for Gemini's website.
- Browser chat checks that a message was really typed and sent.
- Folder buttons open the system folder chooser to pick the project folder.
- Refreshed web UI.

## 1.0.0rc95

- Browser chat reads replies on pages its selectors do not know, such as Muse.

## 1.0.0rc94

- Browser chat and sign-in work with Firefox when no Chrome-family browser is installed.

## 1.0.0rc93

- Muse (muse.ai) browser provider.
- Desktop apps: background gateway, model test, port check before settings change.
- News: readable text, real announcements, search, sort, New markers and source errors.

## 1.0.0rc92

See [RELEASE-RC92.md](RELEASE-RC92.md): website providers you add yourself, encrypted export and import, a vision desktop operator with approvals, desktop app connection settings.

## 1.0.0rc91

- Remove Obscura. Browser chat now uses an installed Chrome, Edge, Chromium, or Brave (see docs/obscura.md).
- Add `codelaboon <site>-browser login` to sign in once in Codelaboon's own browser profile.
- Recognise `/sign_in` as a login page.

See [RELEASE-RC91.md](RELEASE-RC91.md): ChatGPT browser provider, tool calling and retained chats for browser models, non-stop missions with model failover, rebuilt web interface.

## 1.0.0rc90

- Fix browser chat Obscura timeouts (DeepSeek/Kimi/GLM/Claude): keep headless as the real path (no extension fallback on chat errors), but give heavy SPAs more time to load/sign in (up to 75s sign-in window, 45s Obscura startup) so the page is ready before sending.

## 1.0.0rc89

- Fix browser chat (DeepSeek/Kimi/GLM/Claude) timeouts under Obscura: fall back to the extension bridge on headless chat errors/timeouts, increase sign-in/startup waits, and cap headless timeout before fallback.

## 1.0.0rc88

- Plan desktop-app model routing (Claude desktop/extension, Codex, Antigravity IDE) as phased network/API-level routing into Codelaboon models, without desktop-app recompilation. See docs/desktop-app-routing.md.

## 1.0.0rc87

- Tasks: model picker is engine-aware, accepts `?engine=...`, includes provider model names and OpenCode CLI models (including `opencode/iceman-free`), and the Tasks UI reloads models on engine change.
- Tasks: cap prompt growth to reduce small-context startup overflows (bounded notepad injection, smaller conversation/reply injection, final prompt cap via `CODELABOON_TASK_PROMPT_MAX_CHARS` in watch/cloud worker).
- Tasks: logs API returns 64 KiB tail plus attempt metadata and extra log names; Tasks UI shows status/phase/engine/failure metadata.

## 1.0.0rc85

- Fix OpenCode default-engine DeepSeek browser chat: the browser reply guard rejects prompt echoes whose whitespace was normalized (for example newlines collapsed to spaces), and OpenCode no longer advertises tool calling for text-only browser models.
- Fix the Connections page browser section JavaScript syntax error (stray closing brace in `renderBrowser()`) that prevented browser connection rows from rendering and broke the GitHub browser-chat smoke job.

## 1.0.0rc84

- Harden browser-chat echo guard for rendered prompt differences: detect long prompt echoes when a distinctive prompt chunk appears near the start of the captured response (fixes OpenCode/DeepSeek prompt echo with minor leading-character differences).

## 1.0.0rc83

- Harden browser-chat echo guard: reject response candidates that begin by echoing a long sent prompt (transcript/user-message capture), fixing Claude browser replies that returned the full prompt/system text.

## 1.0.0rc82

- Fix browser chat returning the sent prompt as the reply: headless reply collection ignores echoed user-message candidates (exact prompt, or prompt plus only small trailing UI chrome), and shared CDP automation excludes common user-message containers from response selection.
- Fix browser chat 400s when an engine request ends with a non-user role but still contains a user text message; validation now requires at least one user text message and reports the last role on failure. Direct chat() calls also accept OpenAI-style text content parts and developer role.

## 1.0.0rc81

- Fix fresh-machine Windows install and the failures around it: the documented `irm ... | iex` one-liner no longer dies on the `[CmdletBinding()]` param header (arguments are parsed manually, identically for iex/-File); the wheel is copied to `.zip` before `Expand-Archive` (PowerShell 5.1 rejects `.whl`); and both installers now bootstrap via the extracted `install.py` by path instead of importing the package first, so a machine without `requests`/PyJWT no longer crashes before pip can install them. The PowerShell installer also refreshes the current terminal's PATH from the user registry and logs the chosen Python, so `codelaboon` works immediately in the same window.
- Tasks actually start on a fresh machine: the worker service no longer exits silently when the optional local-router model/server is missing (it logs and continues with the worker), a service that dies immediately now reports its exit and log tail to the UI instead of leaving tasks queued forever, and worker-start failures surface their real reason.
- Browser extension fallback detection is honest and launches correctly: Connections reports the setup marker, whether Firefox was found and whether it is the default browser, and extension-file presence; the fallback bridge launches Firefox directly when installed (instead of the OS-default browser, which lacks the add-on), waits longer for slow starts, and its errors name the real causes (temporary add-ons unload on browser restart and must be reloaded; not signed in in that profile).

## 1.0.0rc80

- Make browser chat browser-agnostic and headless by default: Claude.ai, Kimi, DeepSeek, and GLM (Z.ai) now run through Obscura over CDP (lazily downloaded, SHA-256 verified, owner-only profile) with fallback to local Chrome/Chromium/Edge/Brave or an external `CODELABOON_BROWSER_CDP_URL` endpoint; no Firefox or add-on is required. Sign in once in any browser and Codelaboon imports only that site's cookies and localStorage from local profiles or explicit JSON/Netscape exports (`CODELABOON_BROWSER_COOKIE_FILE`, `CODELABOON_BROWSER_COOKIES`, `CODELABOON_BROWSER_STORAGE_FILE`, `CODELABOON_BROWSER_STORAGE`); secrets are never printed. `codelaboon <site>-browser test` self-enables and lazily prepares the engine, setup/Connections wording is browser-agnostic, the optional extension fallback gains Chromium manifests and `browser || chrome` compatibility, and the vendored OpenCode TUI keeps live SSE updates when its initial session snapshot arrives late, fixing the RC79 native UI smoke timeout.

## 1.0.0rc79

- Add dedicated DeepSeek browser-chat support in the shared Firefox chat-browser extension (v1.1.0) alongside Claude.ai, Kimi, and GLM (Z.ai): DeepSeek's real composer (`#chat-input` / `.ds-textarea`), send button and stop control are targeted, the final `.ds-markdown` reply is read with `.ds-think-content` reasoning excluded, existing `/a/chat/s/...` conversations open a fresh chat, and generic DOM fallbacks remain when a site changes. Kimi and GLM also get site-specific composer/send/response selectors, and the background relay retries once on transient loopback errors and rejects malformed messages. Browser free lanes now carry curated Free (Auto) labels, and the shared chat-browser extension files are packaged in source distributions as well as wheels.

## 1.0.0rc78

- Compatible endpoints now support per-model free marking and can be reconfigured in place. Each endpoint stores `free_models`: models detected free from live catalog pricing (a $0 price row or a `:free` id), marked manually, or the whole lane when asserted free — an endpoint like Runcomputer with one $0 model no longer needs the whole lane marked free for that model to appear in Free (Auto) and the pickers. `codelaboon configure <endpoint>` (and `codelaboon compatible configure`, plus the Connections page Configure dialog) edits an existing endpoint — name, base URL, key (blank keeps the saved one), free lane on/off, free model IDs (enter them, `auto` to detect from the catalog, or `none` to clear), signup URL, enabled — instead of failing on duplicates; adding the same base URL + key again now points you at reconfigure. Endpoint lookup also matches base-URL host labels (`configure runcomputer` finds `api.runcomputer.id`), and News’ Add-as-endpoint now names endpoints correctly and marks only the specific free models.

## 1.0.0rc77

- News now focuses on actual free offers instead of official-blog noise: every item needs a concrete strong offer signal (free tier/credits/free model, "actually free", "no card"/no top-up, standalone $0 pricing, limited-time free) — generic "free" mentions in customer stories and research posts are filtered out, customer-story URLs are downgraded from official trust, and PR/copy phrases are penalised. The templated `site:openrouter.ai` search flood is replaced by two evergreen catalogues parsed directly: OpenRouter's public models API filtered to $0 pricing (ranked by frontier-model hints and context length) and Runcomputer's $0-priced rows (e.g. DeepSeek V4.1 Flash 1017 at $0/$0, with its OpenAI-compatible base URL). Search queries now target actually-free providers ("no credit card", "no top-up", "just an API key" offers). The X watchlist has no hardcoded accounts — examples are not built in; list accounts you follow in `CODELABOON_NEWS_X_WATCHLIST` to have them read through your signed-in timeline.

## 1.0.0rc76

- News feeds that need login now authenticate with the user's own account via OAuth in the CLI: `codelaboon news login x` (X/Twitter Authorization Code + PKCE; reads recent posts from followed official provider accounts) and `codelaboon news login reddit` (Reddit installed-app PKCE; searches r/LocalLLaMA, r/OpenAI and r/GeminiAI for free offers), plus `news status`/`news logout`. App credentials come from `CODELABOON_X_CLIENT_ID`/`CODELABOON_X_CLIENT_SECRET` or `CODELABOON_REDDIT_CLIENT_ID`/`CODELABOON_REDDIT_CLIENT_SECRET` (or `x-oauth.json`/`reddit-oauth.json` in the config dir); tokens are stored owner-only and refresh automatically. Signed-out sources are reported as skipped in the News page source status. Telegram has no OAuth, so only its public preview pages are crawled.

## 1.0.0rc75

- New News channel (`codelaboon news` and the web **News** page): crawls official provider blogs (OpenAI, Google, Anthropic, GitHub, Cursor), press feeds, Google/Bing News RSS searches and optional public Telegram channels (`CODELABOON_NEWS_TELEGRAM_CHANNELS`) for free models, free API tiers/credits, limited-time offers and new OpenAI-compatible providers; X/Twitter is linked as a search because it requires login. Every item is ranked by source trust (official domains first), free-offer and OpenAI-compatible signals, frontier-model intelligence hints and recency, with scammy/paid-only copy penalised, then cached locally. Items that name a `/v1` base URL can be added as a compatible endpoint in one click from the News page.

## 1.0.0rc74

- Fix Gemini account sign-in (`Error 400: invalid_scope` / "Access blocked"): RC73's built-in OAuth client ID was not a registered Google client (`invalid_client`), and the scope lists asked for first-party scopes (`aicode` for user-supplied clients, `cclog` for the built-in one) that Google rejects for both. Sign-in now uses Google's registered Gemini CLI client from upstream with only the public scopes (cloud-platform, userinfo.email, userinfo.profile) for every client — built-in or a previously saved custom Desktop client — and the upstream loopback redirect. Existing saved custom clients keep working with no reconfiguration; delete `gemini-oauth.json` (and unset `CODELABOON_GEMINI_CLIENT_*`) to go back to the built-in client.

## 1.0.0rc73

- Gemini account sign-in no longer needs a Desktop OAuth client from Google Cloud Console: it uses a built-in public OAuth client with PKCE (no client secret), so `codelaboon login gemini` works out of the box and still onboards the free Code Assist tier. A user-supplied OAuth client (environment or imported JSON, secret optional for PKCE-only clients) remains an optional override, and saved sessions record which client issued their refresh token so refreshes keep working.

## 1.0.0rc72

- Per-chat Open folder: every web chat (regular and task conversations) remembers its own project folder and its Open-folder button opens exactly that folder in the OS file explorer (Windows Explorer, macOS Finder, or xdg-open/gio/kde-open on Linux). A chat with no folder typed yet opens the configured default project folder or workspace; paths support `~` and environment variables, and the launcher token is fetched lazily so the button works on any chat.

## 1.0.0rc71

- Fix default-engine streaming: the gateway now answers streaming chat requests with HTTP/1.1 chunked SSE, synthesizes the finish chunk/`[DONE]` upstreams omit, and translates JSON-only upstream replies into SSE, so OpenCode/AI SDK clients stream text token-by-token without truncated-stream errors. Detected free models are now selectable in engine and web pickers before verification (verified rows first, detected rows marked unverified).
- Web workspace: conversations and tasks carry a project folder (prefilled from the URL, workspace settings, or the workspace root) with Open-folder actions; task creation keeps its full-permissions acknowledgement, and a new Settings dialog persists routing preset, model checks, routing metrics, default full permissions, update checks, and default project folder (environment variables still override).
- Add Kimi, DeepSeek, and GLM (Z.ai) browser-chat providers through the signed-in Firefox session, like Claude.ai browser chat: setup/test commands, a shared chat-browser extension, Connections setup sections, and Free (Auto) routing when enabled (never auto-probed). Live site automation for the new sites is best-effort and unverified against live accounts.

## 1.0.0rc70

- Add any number of OpenAI-compatible endpoints (`codelaboon compatible add/list/check/remove/sources`, `configure compatible`, and the Connections page), each with its own base URL and key and loaded as `<endpoint>/<model>`. `compatible check` probes whether each base URL still answers and lists its models and explicitly free models without printing keys; endpoints marked as a free lane join Free (Auto), paid endpoints stay explicit-only, and `compatible sources` suggests known signup endpoints to add.
- Stream default-engine replies token-by-token: the loopback gateway, routing-metrics wrapper, and Anthropic/Responses bridges now read upstream SSE incrementally instead of buffering to EOF, with `Cache-Control: no-cache` downstream, then replay the peeked free-route prelude without loss.

## 1.0.0rc65

- Add Hermes Agent itself as an opt-in task/launch engine in an isolated profile (read-only auth seeding, explicit model selection, `hermes -z` headless protocol), keeping the Codelaboon supervisor as the default worker.

## 1.0.0rc64

- Add the Hermes (Nous Portal) provider with device-code sign-in and read-only reuse of a Hermes Agent login, live model discovery, and `hermes/<model>` routing.
- Continuous tasks gain Hermes-style coordination: dependencies, blocked/scheduled parking, a per-cycle review gate (approve / request-changes), a durable per-task notepad injected into worker prompts, and stale-heartbeat attempt reclaim. Fix the native UI smoke flake by making the fixture hermetic against launch-time update checks.

## 1.0.0rc63

- Detect newer releases at engine launch (daily-throttled, cached) and auto-update in a detached background process; `CODELABOON_UPDATE_CHECK=0` / `CODELABOON_NO_AUTO_UPDATE=1` opt out, and `codelaboon update --check` reports manually.

## 1.0.0rc62

- Rewrite the curl/PowerShell installers to fetch the checksum-verified release wheel by default (latest release or pinned `--version`), with `--source` retaining the git-checkout flow; stage both installers as release assets.

## 1.0.0rc61

- Add distinct engine operations: `runtime disable`/`enable` hide or restore an engine without touching its files, while `runtime remove` deletes Codelaboon-managed installs (optional `--delete-system` for the system binary file) and leaves the engine enabled to reinstall lazily.
- Ship the engine-aware harness-framework skill in the package and install it into every enabled engine's skills directory (on install and refreshed at launch), with a generated ENGINES.md catalog; `runtime status --json` gains enabled/launch/task/session capability fields.

## 1.0.0rc60

- Add one-step session handoff (`sessions open`, `resume --from`, positional import/convert, native-source export, default output names) and read/write OpenCode v1 and v2 session formats according to the installed binary.
- Reuse existing OpenCode/OMP installations with a launch-time Codelaboon overlay, fall back to a managed checksum-verified OpenCode 2.4.5 binary, then to the vendored source runtime. `codelaboon update` and `codelaboon runtime update` refresh every installed engine; `runtime status` shows the resolved version per engine.
- Add Antigravity CLI (`agy`) as a gateway-lane engine with managed download and native conversation resume.

## 1.0.0rc59

- Make scope, file allowlists and verification commands optional for standard coding swarms. Add read-only, objective-related and entire-project scope presets, optional reviewer timing and configured model suggestions.
- Count successful runs without independent checks while recording verification as skipped. Keep explicit scope and checks for security and elevated tasks.
- Enforce the cycle timeout even when no verification time is reserved. Record missing, empty or unreadable separate-planner output as an attempt failure without dispatching workers.

## 1.0.0rc58

- Keep the task queue running when a supervision interruption record is missing or damaged. Show the failure in task history and conversation.

## 1.0.0rc57

- Regenerate missing, unreadable, or blank saved task plans before dispatching build workers.

## 1.0.0rc56

- Mark attempts interrupted during worker execution or verification as finished and show the reason in task history and conversation.
- Keep interrupted tasks eligible after restart without applying a harness cooldown or counting a completed cycle.
- Keep continuous task prompts usable when the prior attempt receipt contains an unexpected JSON value.

## 1.0.0rc55

- Resolve updater wheel filenames from the normalized version, including alternate release candidate tag spellings.
- Report malformed release asset metadata before attempting any asset download.

## 1.0.0rc54

- Report the engine and field when a native task returns malformed final JSON or event data.
- Invalidate stale screen observations and release the foreground desktop after a failed capture.

## 1.0.0rc53

- Activate a fresh verified copy when reinstalling a managed native engine, even when its version is already installed.
- Continue runtime maintenance after an engine fails and record each engine's outcome.
- Keep Desktop agent controls available when a session record is malformed or disappears.
- Restart disconnected Chromium on navigation, and distinguish a completed browser action from a failed page snapshot.

## 1.0.0rc52

- Preserve Python virtual environments whose directory names match top-level build artifacts, caches, or source directories during cleanup.

## 1.0.0rc51

- Preserve Python virtual environments with custom directory names during build cleanup.

## 1.0.0rc50

- Use the same task record for scheduling, router demand, status, and controls when task IDs collide.
- Give configured tasks priority over inbox records with the same ID.
- Add cross-platform build cleanup with a dry run, and keep vendor checkouts out of source distributions.

## 1.0.0rc49

- Keep the local router idle when the only queued tasks point to unavailable project directories.
- Keep those tasks visible and controllable while waiting for their project directories to return.

## 1.0.0rc48

- Share inbox record validation between the task supervisor, router, and task controls.
- Ignore malformed task records without interrupting valid tasks, and log rejected records in the supervisor.

## 1.0.0rc47

- Keep swarm controls and privilege-case lookup available when an unrelated inbox file is malformed.
- Evaluate router demand from readable queue records so a damaged file alone cannot start the router.
- Select release notes from the candidate version in release CI.
- Keep terminal task refreshes working while Textual removes task labels.

## 1.0.0rc46

- Start fresh Web Chat sessions on Free (Auto).
- Keep account and key setup under Connections and terminal and browser controls under Desktop.
- Trim repeated Chat controls and introductory copy, and make the Tasks toolbar fit narrow screens.
- Put setup and launch instructions first in the README.
- Keep worker status and task controls available when an inbox record is malformed.

## 1.0.0rc45

- Show the latest attempt’s failure reason in the terminal task heading and worker monitor.

## 1.0.0rc43

- Show why a task failed in the browser and attempt history using recorded provider, engine, planning and verification evidence.

## 1.0.0rc42

- Compare local security audits to track new, persisting, and no-longer-observed findings.
- Leave findings inconclusive when the retest sample is truncated and require equivalent file and permission coverage.
- Add `security compare --fail-on-new` for baseline-based CI checks.

## 1.0.0rc41

- Detect likely GitHub and Stripe live credentials in explicitly named local files without retaining matched values.
- Add a severity threshold to local audits for CI, and apply it to this project's release configuration.
- Open local audit inputs through no-follow directory handles where supported.

## 1.0.0rc40

- Sort the web task queue by recent attempt activity.
- Reduce idle web polling and skip periodic requests from hidden tabs.
- Scan attempt receipts once per monitor snapshot and skip corrupt receipts.
- Bound conversation event memory and open selected historical logs without scanning other attempts.

## 1.0.0rc39

- Offer Free (Auto) in Web Chat and show which provider and model answered each turn.
- Reuse routing observations across candidates, rank non-streaming latency, and try another provider promptly after rate limiting.
- Synchronize linked desktop agents with continuous-task pause and stop controls.
- Show OpenCode and OMP runtime health and maintenance results alongside the task queue.

## 1.0.0rc38

- Put desktop controls beside continuous tasks and allow eligible jobs to opt in to desktop access each cycle.
- List desktop agents in Tasks and support pause and resume from the task UI and MCP.

## 1.0.0rc37

- Simplify task workspace labels, worker status, and App verification progress.

## 1.0.0rc36

- Add Linux Build → Launch → Verify jobs with a saved accessibility flow, private display, and independent checks against both builds.
- Show app verification live in the task view with pointer takeover and clean relaunch on return.
- Keep regression repairs in detached worktrees across attempts and include patches, check logs, and screenshots in the handoff.
- Add opt-in native desktop control to continuous Jcode swarms and supported engines, plus configured fallback model routes for regression jobs.

## 1.0.0rc35

- Add shared Windows and Linux desktop actions through the web workspace and local stdio MCP.
- Open terminals, run commands, access the task queue and control a visible Chromium session.
- Add opt-in MCP launch configuration for supported native engines and configuration snippets for other clients.

## 1.0.0rc34

- Set up and test Claude.ai browser chat from Connections, with a direct link from the chat provider picker.
- Show a copyable Firefox add-on manifest path and distinguish a saved setup from a verified connection.
- Preserve provider display names after saving an API key and improve model and Firefox error messages.

## 1.0.0rc33

- Add a Claude.ai browser provider that uses the default model of a signed-in Firefox session through a temporary add-on and an authenticated loopback bridge.
- Expose it as `claude_browser` in the CLI, the web workspace and native engine model pickers; the gateway route is `claude_browser/web-default` and remains text-only.
- Include the add-on assets in the wheel and show provider display names in the web provider list.
- Keep the workspace header within phone widths without horizontal scrolling.

## 1.0.0rc32

- Opening a web task in Oh My Pi on Windows now uses OMP-compatible session paths. Drive colons and path separators are encoded before writing the imported conversation.

## 1.0.0rc31

- Redesigned Chat, Tasks, and Connections with ivory typography, chartreuse accents, and a pointer-reactive welcome screen that respects reduced motion.
- Added Mistral Labs to Connections and Free Auto. An API-enabled Mistral account is required. Discovery is limited to the documented Labs namespace.
- Expanded OpenRouter Free discovery to live text models with zero pricing, including eligible models without the free suffix. Requests retain the zero-price cap.
- Prioritized newly discovered models, rechecked existing models by expiry, and distinguished temporary failures during tool verification from unsupported tool use.

## 1.0.0rc30

- Deduplicate engine launch retries, guard dialogs during in-flight actions, and
  refresh connection state when returning to the browser tab.

- Add task deletion with confirmation, durable scheduler exclusion and retained
  project files and local attempt logs; expose deletion in chat, operations and CLI.
- Open a task in an installed native engine from the web UI using a desktop
  terminal and the existing shared conversation/session route.
- Add a Connections page with browser account sign-in, device-code progress and
  API-key setup. Running engine gateways and the proxy reload saved connections.
- Keep task titles visible on phones, reduce irrelevant controls, preserve
  unchanged chat DOM during polling, and separate activity from assistant replies.
- Show actual failed-check commands, exit codes and bounded redacted output;
  reserve verification time and pause missing verifiers or repeated identical
  failures. Do not penalize model quality for broken verification infrastructure.

## 1.0.0rc29

- Open task conversations in the normal web chat sidebar and composer, with
  shared durable history and automatic updates between worker cycles.
- Import task history into native OpenCode, OMP, Kilo, Jcode, Codex, Claude Code
  and Crush sessions with `codelaboon ENGINE --tasks TASK_ID`. Route human turns
  through the shared orchestrator rather than starting an unrelated chat.
- Stream planning and worker replies in the same native task turn. Preserve
  task pauses, explicit stops, execution scope and independent verification.
- Detect upstream errors inside successful HTTP/SSE responses before forwarding
  a free-provider reply, and cool down Vercel accounts requiring billing setup
  before trying another eligible free provider.

## 1.0.0rc28

- Fix OpenCode/Kilo task launch arguments: variadic `--file` no longer consumes
  the task instruction as a second filename.
- Make task threads durable conversations with real model replies, live partial
  replies, planning/status turns, separate raw logs and follow-up execution after
  completion. Shared engine task views use the same conversation API.
- Include independent-check failures in the next orchestration attempt, rather
  than passing only the previous worker's success claim.
- Default new web tasks to one verified coding cycle and require an existing
  project verification command instead of preselecting a nonexistent script.
- Return retryable 503/Retry-After for exhausted free routes, respect upstream
  retry delays, persist account-scoped provider cooldowns across gateway restarts,
  and distinguish provider capacity from a broken local endpoint.

## 1.0.0rc27

- Add a separate Vercel free Auto lane sourced from live zero pricing. Exclude
  paid, unknown, non-text and variable-price routes; revalidate before requests
  and reject configured fallback IDs when current pricing cannot be established.
  Reuse the Vercel key only on the same endpoint and scope health to its account.

- Add Vercel AI Gateway API-key setup in CLI, terminal and web workspace, using
  `AI_GATEWAY_API_KEY`, live model discovery and an explicit credit lane outside
  free Auto. Preserve configured endpoint/model fallbacks during key rotation.
- Route Vercel Chat, native Messages and Responses through the proxy; retain
  native Messages tool, thinking and cache-control fields.
- Fix query-bearing model discovery and Anthropic pagination metadata; document
  explicit Desktop model lists and seed proxy catalogues without blocking on all
  upstream providers.

## 1.0.0rc26

- Create tasks inside the terminal workspace using New task / Ctrl+N, with an
  installed-engine picker, scope, project, model, independent checks and cycle limit.
  Preserve form input on errors and open the queued conversation after submission.
- Add `codelaboon proxy` for desktop apps and editors, with stable loopback port,
  persistent local credential and explicit Claude built-in model routing.
- Document Claude Desktop for Windows third-party inference setup using the
  official Gateway form; retain existing VS Code launchers and shared wire adapters.
- Add offline terminal and HTTP regression coverage. Claude Desktop UI/live
  inference verification remains pending because the Windows automation helper
  is unavailable in this session.

## 1.0.0rc25

- Improve task conversations with reload-persistent drafts, timestamps, keyboard
  sending/recall and state filters; inspect historical attempt output and results.
- Add checkpoint retry for failed continuous tasks, worker scheduling controls,
  authenticated APIs and shared CLI/terminal controls; preserve explicit worker
  policy across nested portable engine execution.
- Add HowToFix API-key entry/live discovery, Copilot device OAuth/account models,
  and a lazy checksum-verified official Windsurf/Devin native account/task connector.
  Credit/subscription sources are not silently treated as zero-cost Auto routes.
- Add browser/provider/retry/installer regression coverage and browser CI gates.
- See [RC25 task operations and account sources](docs/task-operations-and-accounts.md).

## 1.0.0rc24

- Add revisioned per-task worker models, independent cloud/local planning models and additive system instructions across the shared worker gateway.
- Add browser and terminal settings, CLI updates and atomic initial queue settings; edits apply at checkpoints without mutating active or approved elevated attempts.
- Add read-only Git changes, bounded diffs and observed per-attempt filenames with explicit pre-existing/concurrent-edit labels.
- Add planner failure/budget checks, local-no-cloud-fallback tests, gateway model/prompt tests, API concurrency/auth tests and real-browser settings/changes regression.
- See [RC24 usage](docs/rc24-task-models-and-changes.md).

## 1.0.0rc23

- Fix task clicks to open a dedicated chat route with live output, a visible composer, browser history and mobile navigation.
- Add engine-independent terminal task chats and a visible Tasks option in bare engine launchers. All seven engine aliases accept `--tasks`; `--direct` bypasses the launcher.
- Add a real Chromium task-chat regression to release CI and terminal interaction tests.
- Include the unpublished RC22 recovery, monitoring and task-orchestration work below.


- RC22 candidate: tasks open as conversations with execution updates, captured worker output, durable operator guidance and notes. Guidance is included at the next attempt checkpoint with explicit receipts; active cycles continue. Older workers and elevated approval cases accept notes only.
- Add authenticated browser task queue, installed-engine selection, controls and live monitoring. Add updater runtime-integrity maintenance, force repair, update receipts, terminal resume shortcuts and recovery diagnostics.
- See [RC22 usage and limitations](docs/rc22-updater-and-terminal.md).


- Detect damaged cached source-runtime dependency manifests instead of trusting
  a ready marker alone. Preserve corrupted dependencies, reinstall from a fresh
  cache, and use copyfile installs on Windows. Verify actual startup imports
  before writing an atomic readiness record. See
  [Windows runtime recovery](docs/native-runtime.md#windows-damaged-runtime-dependencies).
- Expand RC21 documentation with a before/after comparison, behavior and
  architecture explanation, installation steps, examples and report interpretation.

## 1.0.0rc21 - 2026-11-16

Published as [v1.0.0-rc.21](https://github.com/zGabrielR1/codelaboon/releases/tag/v1.0.0-rc.21).
See the [RC20-to-RC21 comparison and examples](docs/rc21-security.md#what-changed-from-rc20).

- Expand explicit-scope web assessments with OPTIONS method advertisements,
  cookie attributes, synthetic-origin CORS probes and browser policy analysis.
  Separate observations from demonstrated exploitability and preserve budgets.
- Add bounded, read-only audits of explicitly named local configuration files
  for private-key material and POSIX access permissions; never retain contents.
- Compare equivalent completed assessments for defensive retesting; label absent
  findings as not observed rather than claiming a verified fix.
- Tighten URL/pinned-address/timing validation, recheck scope expiry between
  probes, hash response-header values, and harden bounded nmap XML imports.
- Separate pure checks, local audit and report comparison from network execution;
  strengthen evidence-first security behavior and untrusted-output guidance.
- Fix Windows storage relocation path handling and platform-sensitive test
  assumptions; add RC21 web/IT fixtures to portable CI.

## 1.0.0rc20 - 2026-11-15

- Add per-task native full permissions, active local scope review, redirect/replan,
  file allowlists and durable pause/resume; preserve the original objective.
- Add separate expiring root/admin cases with exact command review, native sudo/UAC,
  single-use receipts and bounded elevated worker cycles; never auto-elevate services.
- Add scoped HTTP/TLS/exposure assessments, evidence/remediation reports, tool
  capability detection and exact-host/port nmap cases/import, with real local labs.
- Learn task-aware routing from private bounded latency/outcome observations;
  expose fast/balanced/deep presets without claiming guaranteed model intelligence.
- Add reproducible local-controller evaluation and offline CLI/VS Code diagnostics.
  Small-model regression score is 11/13; document misses and independent file guards.
- Apply native Jcode security overlays in interactive sessions while preserving
  native base instructions and user preferences. Add Linux/macOS/Windows contracts.

## 1.0.0rc17 - 2026-11-15

- Verify free models with real replies, valid function calls and unpredictable
  tool-result receipts. Store private scoped health and filter verified pickers.
- Follow authoritative live/empty catalogs; capability hints cannot resurrect
  retired IDs. Quarantine failures per model and prioritize proven coding routes.
- Add incremental background verification, Retry-After/backoff, streaming reports
  and a daily public free-provider health workflow. Defer rate-limited/account
  lanes without pretending they passed or permanently removing them.
- Expand dynamic Kilo free discovery, official OpenRouter-key reuse and zero-price
  constraints; add the documented Z.AI Flash lane with live free-pricing guards.
- Add a tiny VS Code connector using the official Claude process-wrapper hook.
  Retain native editor/SDK/tool features on the Codelaboon backend, preserve
  unrelated settings/secrets, and restore owned preferences on disconnect.
- Add native engine integrated-terminal commands and a portable VSIX asset.
  Verify SDK/file tools and actual official VS Code chat submission/reply.

## 1.0.0rc16 - 2026-11-14

- Add continuous durable swarms with local-model routing or native worker
  coordination, verified cycle counts, interval/backoff, optional cycle limits,
  and per-objective pause/resume/stop/status controls.
- Reuse the 24/7 supervisor and independent acceptance checks. Persist due times
  and progress across restarts; share each build's budget with its checks.
  Worker-controlled swarms do not load the local router model.
- Make the Jcode UI a complete optional engine: durable project profiles, native
  session resume, display preferences, owned-server cleanup and no headless UI
  timeout. OpenCode remains the default.
- Run queued acceptance commands consistently and preserve literal command
  arguments. Prevent offline local jobs from starving native coordinator jobs;
  reject continuous queues on an outdated running supervisor before writing them.
- Add native Jcode UI/resume/cleanup and two-cycle swarm restart CI checks.

## 1.0.0rc15 - 2026-11-14

- Keep OpenCode as the default UI; ship a small core with pinned engine metadata.
  Fetch verified OpenCode/OMP assets and engine dependencies on first use, or
  prepare OpenCode at install time with `--prepare-runtime`.
- Move development sources/clones/builds outside project backups. Add preview-first
  `storage audit` and non-destructive `storage compact --apply`, with tracked-file,
  destination and live-process guards plus move journals.
- Add optional verified Jcode v0.99.1 Rust execution and bounded native swarms over
  one Codelaboon gateway. Default background builders use Jcode. Keep acceptance
  checks independent, budgeted and logged.
- Unload the service-owned local router model while idle and reload for queued
  tasks. Preserve external router processes, accounts, queues and legacy history.
- Verify real OpenCode VTE rendering/history, native Rust file tools and a native
  two-worker swarm. Publish engine bundles separately; enforce a 1 MiB core limit.

## 1.0.0rc14 - 2026-11-14

- Add `codelaboon crush`: official Crush v0.101.0 native UI, automatically
  downloaded with SHA-256 verification and configured on Codelaboon free (Auto).
- Keep Crush project sessions, global preferences and caches in a separate
  profile. Expose the free model list, native tools/themes and local/security modes.
- Use a private, short-lived native server for `crush run` so fast completions
  reach stdout reliably; interactive mode stays in-process without a daemon.
- Add Crush UI, prompt recall, saved themes, repeated file-tool loops and actual
  VTE checks, plus installer/isolation/server-lifecycle regression coverage.

## 1.0.0rc13 - 2026-11-14

- Start Claude Code on Codelaboon free (Auto), without Anthropic login or a Claude
  subscription. Prepare an isolated profile and free-only native model picker.
- Bridge Anthropic Messages to free OpenAI-compatible providers, preserving text,
  images, tool schemas/calls/results, streaming, usage and provider failures.
- Retain project trust and native tool permissions. Keep provider credentials in
  the loopback backend; do not reuse personal Claude credentials for this engine.
- Add native Claude UI/model-picker and real file-tool checks without an Anthropic
  account, plus adapter and account-isolation regression tests.

## 1.0.0rc12 - 2026-11-14

- Fix OpenCode's blank screen in Fedora Ptyxis/GNOME Terminal. Fast terminal
  background replies could let the frontend send RPC requests before its backend
  worker registered its listener. Add an explicit worker-readiness handshake and
  a bounded startup wait; remove the dependency on terminal response timing.
- Add an immediate-terminal-response regression that reproduced the RC11 failure.
  Verify the fix against the real Fedora VTE terminal library as well as tmux.

## 1.0.0rc11 - 2026-11-14

- Fix default OpenCode startup: bound provider discovery, cache model metadata,
  avoid launch-time model downloads and duplicate empty plugin installations.
- Use the same packaged runtime cache for setup and installed commands; repair
  incomplete setup automatically. Keep OpenCode as the default without a picker.
- Install production dependencies with shared Bun storage. Download verified Bun
  automatically without requiring Node/npm. Keep Textual in the optional extra.
- Add optional official Kilo and Claude Code native CLIs with verified downloads.
  Kilo uses the provider gateway; Claude Code retains upstream account sign-in.
- Cover normal OpenCode startup in CI, including slow/offline catalogue tests.

## 1.0.0rc10 - 2026-11-13

- Keep OpenCode and OMP as the actual native UI codebases. Add Kilo Code's native
  charcoal/yellow palette and an OMP palette adaptation, with upstream MIT notice
  and revision/hash provenance. Saved native theme choices remain respected;
  `tui --theme NAME` selects an explicit native theme.
- Keep OMP logs, sessions, settings and themes inside the Codelaboon profile,
  including isolated background-worker profiles. Use the native condensed
  changelog and avoid checking for an unrelated OMP binary update by default.
- Add repeatable terminal integration checks at 80/160 columns for both engines:
  welcome, model response, prompt recall, themes and settings; wide OpenCode
  also checks delegated/background sidebar sections. Check OMP session/log paths.
- Gate GitHub publication on both native UIs, their upstream type checks, real
  file-tool round trips, Python tests and source-bundle integrity. Preserve
  terminal evidence as CI artifacts and require the tag/package versions to match.
- Add replay-checked source patch export and packaged source hash verification.

## 1.0.0rc9 - 2026-11-13

- Execute pinned OpenCode and Oh My Pi source runtimes with preserved upstream
  themes, tools, sessions, prompt recall, animations and context compaction.
  Add animated Codelaboon branding and delegated/background work to the native sidebar.
- Package provenance-listed runtime sources and reproducible patches; verify OMP's
  native addon integrity and extract installed sources atomically.
- Preserve chat, Responses, Anthropic and Gemini tool protocols through an
  authenticated loopback gateway. Add Freebuff admission, free-route cooldowns,
  explicit OpenRouter free selection, Groq/Cerebras catalogues and local models.
- Add local-only inference and an authorized security profile. Exclude Gemini API
  keys and Qoder Cloud PATs from automatic free selection. Prefer Qoder HTTP
  whenever a PAT is configured. Add official standalone Our Free Model controls.
- Add user systemd/Scheduled Task/LaunchAgent registration, persistent empty queues,
  worker availability probes and routing health metadata. Native background builders
  use the packaged source runtime without a separately installed OpenCode executable.
- Prepare Bun/runtime dependencies during install/update, respect virtualenvs and
  externally managed Python, fix Fish/bootstrap installers, and stop on failed pulls.

- Make the CLI TUI the default interface: running `codelaboon` with no
  command opens a terminal workspace modelled on Claude Code, OpenCode, Codex
  CLI and Pi. The launch directory is the project root and is shown in the
  header, sidebar, `/project` and saved sessions.
- Add `free (Auto)`, the default TUI model and a synthetic CLI provider. It
  ranks configured free lanes by availability (55%), intelligence (30%) and
  speed (15%), displays the lane it will use, and fails over at send time.
  `chat free free` and `models list free` use the same ranking.
- Fix picker and composer keyboard navigation: Up/Down and PageUp/PageDown move
  the picker highlight and Enter selects; Up/Down in the composer recalls
  previously sent prompts. No mouse is required.
- Rewrite ChatGPT sign-in: persist the issued client id before exchange, send
  the documented request headers, tolerate a missing scope claim, and show the
  provider's real OAuth error instead of a generic failure.
- Add `codelaboon install` and scripted installers. The command installs the
  package for the current user and idempotently adds pip's user script
  directory to PATH on Windows and POSIX. `--editable` and `--no-path` are
  supported.
- Add the keyless `pollinations` provider: live model discovery from
  `text.pollinations.ai/models`, OpenAI-compatible chat, optional bearer
  token, transient-timeout retry, and membership in `free (Auto)`. Verified
  live end-to-end, including `chat free free`.
- Fix config-directory resolution so `CODELABOON_CONFIG_DIR` is honored
  without evaluating `Path.home()` first; this also makes auth tests work in
  environments with no home variable.
- Add ranked/failover and new TUI interaction tests; focused suites pass.

## 1.0.0rc8 - 2026-11-08

- Add WusRouter with public live model discovery, API-key chat, and browser
  signup from the TUI. Ctrl+K or `/key` replaces WusRouter/Qoder credentials.
- Add native Qoder Cloud Agents HTTP transport for PAT users without a local
  CLI. Requires Cloud Agents access, quota and an existing cloud environment;
  live authenticated inference remains unverified.
- Add a responsive whale ASCII welcome screen and Codelaboon wordmark.
- Write provider configuration atomically with private temporary files, fsync,
  replacement and a process-local lock to preserve concurrent account updates.
- Clear stale busy/model state when changing TUI credentials; invalidate older
  chat results before the new account's discovery finishes.
- Validate Qoder catalogs and stream frames, bound event size, decode UTF-8
  explicitly, and wait through documented recoverable server retries.
- Repair Makefile verification's stale path and package workflow files so a
  source archive can run the same structural checks as the checkout. Empty
  archive directories are no longer treated as required release content.

## 1.0.0rc7 - 2026-11-05

- Qoder limitation alert, shown on all three surfaces: the CLI prints it
  for Qoder `login`/`configure`/`models list`/`chat`, the TUI logs and
  notifies it when Qoder is selected, and the web workspace shows a
  banner while Qoder is the selected provider. It states that login
  works natively but chat runs through the official `qodercli` binary,
  because Qoder's gateway only accepts signed official-client requests.
  No Qoder provider logic changed.
- License changed from MIT to Personal Use Only: codelaboon is a
  personal project for the owner's own use, with no redistribution or
  commercial use without permission. Each provider's own terms continue
  to apply.

## 1.0.0rc6 - 2026-11-05

- Fixed the TUI model picker: `ctrl+m` could never open it, because in
  terminals Ctrl+M is carriage return — byte-identical to Enter — so it
  was always consumed as a message submit. The picker now lives on
  `ctrl+o`, and it is unified across providers: one list spans every
  connected provider, picking a model from another provider switches the
  provider too, and unconnected account providers show a Connect row.
- Added `qoder`: a Qoder account on the free plan, signed in with the
  same browser device flow the official Qoder CLI uses (PKCE, token
  polled from the OpenAPI host, automatic refresh). Because Qoder's
  inference gateway only accepts requests signed by the official client,
  chat turns run through the installed `qodercli` binary in tool-free
  print mode; a Personal Access Token from
  https://qoder.com/account/integrations is forwarded to it via
  `QODER_PERSONAL_ACCESS_TOKEN`. Model discovery is live from
  `qodercli --list-models` when present, with the documented tiers as
  the offline fallback. Free-plan data policy applies.
- `codelaboon login` accepts `chatgpt`, `claude`, `gemini`, `freebuff`
  and `qoder`; `configure` offers account sign-in for Qoder when no key
  is entered. TUI login dialog and web action menu cover all five
  account providers.
- Session files (`qoder-session.json`, `qoder-machine.json`) are atomic,
  owner-only and refresh automatically.
- Offline tests pass; live Qoder authorization and inference remain
  unverified without a real account and the `qodercli` binary.

## 1.0.0rc5 - 2026-11-05

- Added `freebuff`: a Freebuff account on the ad-funded free tier, signed in
  with the same device-code login the Freebuff CLI uses (browser sign-in, token
  polled from the web app). No subscription, no credits, no API key. Free
  sessions are admitted per model for an hour; limits, waiting-room and
  withdrawn-model rejections are surfaced in plain language. The provider
  speaks the compiled catalog by plain wire model ids, so no catalog handles
  or device signing are needed; models that exist only in the server-driven
  catalog are not listed. Free-tier data policy applies; use it for throwaway
  work.
- `codelaboon login` accepts `chatgpt`, `claude`, `gemini` and `freebuff`;
  `configure` offers account sign-in for Freebuff when no key is entered. TUI
  login dialog and web action menu cover all four account providers.
- A token from an installed Freebuff CLI (`~/.config/manicode/credentials.json`),
  from `CODEBUFF_API_KEY` / `FREEBUFF_API_KEY`, or from an explicit
  `[freebuff]` token is honored without a new browser sign-in. Account tokens
  are refused for custom `base_url` endpoints.
- 100 offline tests pass; live account authorization and inference remain
  unverified without real accounts.

## 1.0.0rc4 - 2026-11-05

- Added `claude`: Anthropic Messages API with an API key, or a claude.ai account
  signed in through the public Claude Code OAuth PKCE flow. Pro/Max/Ultra/Team/
  Enterprise plan entitlement carries over; free accounts can connect but
  Anthropic does not currently grant inference on the free plan.
- Added `gemini`: Google AI Studio API key, or a Google account signed in with a
  user-supplied Desktop OAuth client. The account lane onboards to the free Code
  Assist tier automatically, with no billing account or API key. The OAuth
  client is stored privately, not embedded in the repository. Free-tier data
  policy applies; use it for throwaway work.
- `codelaboon login` accepts `chatgpt`, `claude` and `gemini`; `configure` offers
  account sign-in for Claude and Gemini when no key is entered.
- TUI login dialog and web action menu cover all three account providers.
- Session files (`claude-session.json`, `gemini-session.json`) are atomic,
  owner-only and refresh automatically. Account tokens are refused for custom
  `base_url` endpoints.
- Added a tag-triggered release workflow: tests, builds the wheel/source
  archive, writes SHA256SUMS and publishes a prerelease with downloadable
  artifacts.
- 86 offline tests pass; live account authorization and inference remain
  unverified without real accounts.

## 1.0.0rc3 ? 2026-11-05

- Latest build includes the taste framework visual rework: navigation rail, conversation library, starter rows, mobile action menu, and matching TUI palette.
- Verified 60 offline tests and browser layouts at 390/768/1440px; taste source lint clean.
- Live provider authorization remains unverified.

## 1.0.0rc2 ? 2026-11-05

- TUI conversations save automatically after completed replies. Ctrl+S opens searchable saved sessions; /export exposes the session JSON path.
- Web conversations support search, rename, archive and restore. Drafts recover after reload and when switching saved sessions.
- Stop waiting restores the draft and controls without accepting a late reply. Provider execution may continue.
- Discovery sequence guards reject stale model catalogues, refresh clears invalid model selections, and busy TUI submissions preserve their prompt.
- Atomic session files isolate malformed records and reject path traversal identifiers.

## 1.0.0rc1 ? 2026-11-05

- Default terminal workspace with searchable provider/model dialogs, right session sidebar, slash commands and integrated ChatGPT sign-in.
- Loopback web workspace with local conversation persistence, model discovery, export, code blocks, responsive layout and theme selection.
- ChatGPT public OSS authorization with PKCE, verified identity tokens, token refresh, live account catalogue and Responses inference.
- Stale chat-result guards, error recovery, request timeouts and localhost origin/token checks.
- Original vector whale/code logo; web assets included in wheel and source distribution.
- Verified offline suite and browser fixture flows. Live ChatGPT authorization, subscription inference and cross-platform CI execution remain unverified.

# Changelog

## 1.0.0rc19

- Share persistent conversations across seven native engines using one library ID.
- Add VS Code Sessions sidebar with Import, Export, Convert and Resume actions.
- Convert independent native sessions without library registration or requiring
  Codelaboon when the destination agent resumes. Preserve original source records.
- Fix native import/export command dispatch and Jcode headless resume profiles.
- Include the explicit `codelaboon opencode` default-engine command.


## 1.0.0rc18

- Add native Codex CLI and official VS Code app-server integration with an isolated
  profile, automatic native setup, free backend and restorable editor connection.
- Bridge Responses requests, native function/custom tools and tool results to
  verified free chat providers. Keep OpenCode the default interactive engine.


All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.6.0] - 2026-11-04

### Added

- `kilo` provider: Kilo AI's public gateway free pool as a keyless model
  catalogue input — no account, no API key, no fingerprint gate.
- Live discovery: `models list kilo` keeps only the listing's `isFree` slice;
  the auto-routers `kilo-auto/free` and `openrouter/free` are the offline
  fallback roster.
- Stream-shaped parsing: chat asks for SSE and folds `data:` deltas by shape,
  skipping `: KILO PROCESSING` keepalives, and accepts a single JSON document
  when the gateway answers non-streamed; error frames surface as API errors.
- `reasoning` levels (`off`, `low`, `medium`, `high`) mapped onto the
  gateway's `reasoning` field (`{"enabled": false}` for off).
- Keyless providers: `BaseProvider.keyless`; `providers list` reports
  "Free (no key needed)" and `configure kilo` offers only a base URL override.

## [0.5.0] - 2026-11-04

### Added

- `codelaboon tui`: an interactive terminal UI built on Textual — provider
  browser with configured status, model catalogue (refreshed live, so the
  `ourfree` roster tracks the gateway), multi-turn chat with context reset on
  provider/model switch, and `ctrl+d` inline diagnostics.
- `tui` optional extra: `pip install 'codelaboon[tui]'`; the core harness
  stays `requests`-only and the command prints install instructions (exit 2)
  when the extra is absent.

### Changed

- CI now installs `textual` so the headless TUI pilot tests run on the
  Python 3.11–3.13 matrix; tests skip cleanly when the extra is missing.

## [0.4.0] - 2026-11-04

### Added

- `ourfree` provider: the dsh-our-free-model local forward gateway is now an
  input to the model catalogue. Its models are all free (DeepSeek V4.1 Flash
  and V4 Flash lead the list, then GLM 5.3 Flash, MiMo, Nemotron, Ling,
  Space Bunny, Union Alpha, Muse Spark and Jev).
- Live model discovery: `models list ourfree` fetches the roster from the
  gateway's `GET /v1/models`, so the catalogue follows the upstream refresh;
  configured models are the offline fallback.
- `base_url` key in `providers.toml` (honored for every provider) to point at
  a forward gateway that moved off its default port.
- `codelaboon configure ourfree` now asks for the gateway base URL, defaulting
  to `http://127.0.0.1:18899/v1` and preserving an existing value.

## [0.3.0] - 2026-11-03

### Added

- Typed decision models: `codelaboon decision <provider> <model> <input>` asks
  `predicate`, `choice` and `score` questions and prints probability-bearing
  answers as text or `--json`.
- Two decision wire protocols:
  - OpenAI `/v1/decisions` (ChatGPT provider)
  - System One `/systemone` (OpenRouter provider)
- Inline question syntax and JSON question files (`--questions`), with
  validation for unique names, choice values and score levels.
- `docs/DECISIONS.md` and `examples/questions.json`.

### Fixed

- `chat` and `decision` now exit non-zero when the provider is missing,
  unsupported, unconfigured or the request fails.

## [0.2.0] - 2026-11-03

### Added

- `codelaboon doctor` diagnoses Python version, dependencies, provider imports,
  configuration path/permissions, tracked credential files and source docs.
- `scripts/test.sh` offline unit and smoke tests, including a doctor check.
- GitHub Actions workflow (`.github/workflows/verify.yml`) running tests and
  structural verification on Python 3.11, 3.12 and 3.13.

### Changed

- Release tracking (`CURRENTTASK`, `docs/PROGRESS.md`) now reflects shipped
  releases through v0.2.0.
- Historical verification report is marked as such.

## [0.1.1] - 2026-11-03

### Added

- Offline unit and smoke tests in `tests/test_codelaboon.py`, plus
  `scripts/test.sh` and a `make test` target.
- `scripts/verify.sh` now checks that the test runner and test file exist.

### Changed

- `CODELABOON_CONFIG_DIR` is now honoured by the CLI as well as the
  configuration module, so tests and alternate setups no longer write to the
  real home configuration directory.
- Updated stale dependency/requirements statements in the summary and
  architecture docs to match the stdlib `tomllib` implementation.

## [0.1.0] - 2026-11-03

### Added

- Initial public source release of the codelaboon CLI harness.
- Provider-agnostic command structure: `providers list`, `models list`, `chat`,
  and interactive `configure`.
- Providers: ChatGPT/OpenAI, NVIDIA, OpenRouter and Luna, built on a shared
  `BaseProvider` contract in `providers/base.py`.
- TOML-based configuration in `~/.config/codelaboon/providers.toml`, created
  with restrictive permissions (`0700` dir / `0600` file) on first run.
- `config/providers.toml.example` as a safe template; real keys are never
  committed.
- `scripts/verify.sh` and Makefile verification targets for structure, syntax,
  and imports.
- Project documentation under `docs/` (architecture, agents, workflow).

### Fixed

- Replaced the unmaintained `toml` dependency with the standard-library
  `tomllib` reader plus a small TOML writer.
- Fixed the `chat` command joining message dicts instead of sending the
  prompt text, and wired the `--system` flag through correctly.
- Fixed the Makefile syntax error that prevented `make check` from parsing,
  including the broken `docs/PROGRESS.md` test and the `test-providers`
  recipe.
- Removed the unused `sys.path` hack in `codelaboon/cli.py` and made imports
  work both from a source checkout and when installed.

### Security

- Configuration directory and file are created with owner-only permissions.
- `config/providers.toml` and `config/api_keys.toml` are gitignored; only the
  example template is tracked.
