# Codelaboon 1.0.0-rc.99

## Coding engines with browser chat models

- Claude Code and OpenCode each created a file through a browser chat model: a local mock website, run with no network model.
- Gemini's chat box keeps only 32,000 characters and dropped the rest without a warning. Tool descriptions and long history are now shortened to fit, keeping the tool list and the latest task.
- On any site, a message the chat box cannot hold is reported and not sent.
- Messages that offer tools end with a short reminder, and ask for calls in a plain-text block because Gemini redraws JSON blocks without quotes.
- Gemini replies no longer contain your own message, hidden text or code-block labels.

## Small fixes

- An engine closing its connection no longer prints a traceback.
- The Claude Code banner names the model you chose.

## Limits

- Signed out, Gemini called the tool in most tries but sometimes answered that it cannot access files. Signed-in accounts were not tested.
- A missing Gemini reply was seen a few times and could not be reproduced; after 45 seconds Codelaboon now reads new page text as a fallback.
- Claude Code and OpenCode were not run against a real website.
