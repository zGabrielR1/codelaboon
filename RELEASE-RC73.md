# RC73 makes Gemini sign-in work without a Google Cloud Console OAuth client

`codelaboon login gemini` now uses a built-in public OAuth client with PKCE — no client secret to create or download, and no visit to Google Cloud Console. Sign in with a normal Google account and the free Code Assist tier is onboarded automatically, exactly as before.

If you already use your own Desktop OAuth client, it still takes precedence (environment variables or the imported `gemini-oauth.json`); a client ID without a secret is now accepted for PKCE-only clients too. Existing sessions keep refreshing with the client that issued them.
