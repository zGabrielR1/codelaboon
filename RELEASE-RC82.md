# RC82: browser chat prompt-echo guard and tolerant message validation

This RC fixes two browser-chat regressions/edge cases seen after RC81.

Browser chat no longer returns the sent prompt as the model "reply" when a
chat site's DOM renders the user's own message in a node that matches response
selectors (the DeepSeek case: the full system+user prompt was echoed back).
Headless reply collection ignores candidates that equal the sent prompt (or the
prompt plus only small trailing UI chrome), and the shared CDP automation
excludes common user-message containers from response selection.

Browser chat message validation is also tolerant of engine request shapes where
the final message role is not `user` but the conversation still contains a user
text message. The previous check rejected those requests with `400 DeepSeek
browser chat requires a final user message`; the error now reports the last role
for diagnosis and only fails when there is no user text message at all. Direct
chat() calls also accept OpenAI-style text-part content and `developer` role.

Other RC81 notes still apply: fresh-Windows install/bootstrap fixes, task-worker
startup failures surfaced to the UI, and honest browser extension fallback
detection on top of RC80 headless browser chat.
