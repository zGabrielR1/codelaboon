# RC90: real Obscura browser-chat timeout fix

This RC fixes RC89's bad fallback and makes the Obscura headless path more
reliable for DeepSeek/Kimi/GLM/Claude.

- Reverts the RC89 behavior that fell back to the extension bridge on headless
  chat errors/timeouts (fallback is not a fix; the headless path must work).
- Increases Obscura startup timeout to 45s.
- Increases the sign-in/page-ready wait for heavy SPAs to up to 75s (while
  preserving reply budget), so slow DeepSeek/Claude loads are not mis-detected
  as "not signed in" at 20s.

RC88 desktop-app routing plan remains unchanged.
