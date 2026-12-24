# Codelaboon 1.0.0rc93

## Muse

    codelaboon muse-browser setup
    codelaboon muse-browser login
    codelaboon muse-browser test

`muse/web-default` chats with your signed-in Muse agent. It is never picked by Free (Auto) routing.

Muse can act on the apps you connected to it, so anything a task feeds it (files, web pages) could try to steer it. Keep connections to a minimum. Muse's terms restrict automated use; your account could be limited.

## Desktop apps

- `desktop-apps launch` runs the gateway in the background, so it keeps working after the terminal or web page closes. `restore` stops it.
- A busy port is detected before any setting changes.
- `desktop-apps test codex --model PROVIDER/MODEL` sends one request the way the app would.

## News

- Feed text is shown without HTML markup, and only web links are clickable.
- More offer wordings are recognised; round-up articles rank lower; the same story from two publishers appears once.
- Paid media models are no longer listed as free.
- The free model catalogue has its own tab. Search, sort, New markers and a list of sources that failed.
- Removed the Anthropic feed address, which no longer exists.

## Not verified

- Muse was not signed in to. Its chat page selectors are guesses.
- Codex and Claude desktop were not launched against the gateway.
