# RC74 fixes Gemini sign-in (invalid_scope / Access blocked)

RC73's Gemini sign-in still failed for everyone: its built-in OAuth client ID was not a registered Google client (`invalid_client`), and both scope lists requested first-party scopes Google rejects — `aicode` whenever a custom client was configured (including a `gemini-oauth.json` saved before RC73, when a custom client was mandatory), and `cclog` on the built-in path. Google answered with `Error 400: invalid_scope` ("Access blocked: authorization error") before the consent screen could load.

Sign-in now uses Google's registered Gemini CLI client (copied from upstream `google-gemini/gemini-cli`, with PKCE and its published installed-app secret) and requests only the public scopes — `cloud-platform`, `userinfo.email`, `userinfo.profile` — whichever client is in use, via the upstream `127.0.0.1` loopback redirect. The free Code Assist tier is onboarded automatically, exactly as before.

No migration needed: a previously saved custom Desktop client (environment variables or `gemini-oauth.json`) keeps working and now simply receives the public scopes. To return to the built-in client instead, delete `gemini-oauth.json` and unset `CODELABOON_GEMINI_CLIENT_ID` / `CODELABOON_GEMINI_CLIENT_SECRET`, then run `codelaboon login gemini`. Existing sessions keep refreshing with the client that issued them.
