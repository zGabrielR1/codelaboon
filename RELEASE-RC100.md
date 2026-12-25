# Codelaboon 1.0.0-rc.100

Fixes from the first run on a signed-in account.

- **The chosen model is used.** `codelaboon claude --model gemini_browser/web-default` could start with `free` instead, when the quick startup model list had not reached that provider.
- **Claude Code no longer compacts after every step.** It was told the context held 32,768 tokens, about what its own prompt takes, so it summarised the session mid-task. It now gets 128,000, or less for website models. `CODELABOON_CLAUDE_CONTEXT_TOKENS` overrides it.
- **Website errors are errors.** Gemini's "I seem to be encountering an error" was returned as the answer.

## Limits

- Why Gemini returned its error is not known.
- Other engines still use a 32,768-token window.
- The fixes were checked with a mock website, not with a signed-in account.
