# Codelaboon 1.0.0-rc.144

A security release for the web workspace (`codelaboon web`). Updating is recommended,
above all on a computer that other people or untrusted programs also use.

## The problem

While the workspace was running, anything on the same computer that could connect to
`127.0.0.1` could ask for its access token, with no password. With it, it could run
commands as you, use your providers and read your tasks. That includes other user
accounts and sandboxed programs with network access. Web pages could not: the browser
keeps them from reading the answer.

All earlier versions with the web workspace are affected.

## What changes for you

`codelaboon web` now prints a link with a private key. Open it once in each browser; the
key is then kept in a cookie and removed from the address bar, and bookmarks keep working.
Without it, the page asks you to open the printed link.

- The browser that Codelaboon opens itself gets a key that works once, because other
  accounts can see a program's command line.
- The lasting key is in `web-key` in the configuration folder. Delete it and restart to
  replace it.
- Scripts that read `/api/session` must now send the cookie.

## Limit

Browsers send a cookie for `127.0.0.1` to every port there. A web server run by someone
else on this computer would receive the key if you opened its page in the same browser.

## What was tested

The unit tests, and the sign-in in the built-in browser of a desktop app on Windows. The
Playwright browser checks were updated but not run here.
