# Codelaboon 1.0.0rc95

## Browser replies

- Muse replies now reach Codelaboon. When a page's markup matches no selector, the text that appears after your own message is taken as the reply.
- Codelaboon waits for a chat's history to finish loading before sending.
- `<site>-browser test` says it is waiting. If no reply is found, the page structure (without its text) is saved and the error names the file.

Muse keeps one running conversation, so requests from Codelaboon are added to it.

## Not verified

- Muse was tried with the short test message only, not with tool calls or long tasks.
