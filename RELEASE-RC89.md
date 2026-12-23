# RC89: faster browser-chat fallback when Obscura is slow

This RC fixes browser chat (DeepSeek/Kimi/GLM/Claude) timing out under the
Obscura headless path.

- `bridge_chat()` now falls back to the pre-Obscura extension bridge on
  `BrowserChatError` as well as `BrowserUnavailableError` (timeouts, slow SPA
  loads, page-unavailable errors).
- Headless browser sign-in wait is larger (up to 75s, leaving reply/fallback
  budget) and Obscura startup timeout is 45s.
- Headless bridge timeout is capped at 120s before extension fallback so slow
  Obscura sessions fail over sooner.

RC88 desktop-app routing plan remains unchanged.
