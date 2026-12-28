# Codelaboon 1.0.0-rc.142

This release reaches the models a chat website keeps under a further menu, such as
"More models" or "Legacy models". rc.141 could not choose those.

- They are included in the list, for example `codelaboon claude-browser models`.
- `web:MODEL` can name them, in chat and in missions.
- An exact name in the further menu wins over part of a name in the first one.
- The further menu is only opened when the first one does not have the exact name, or to
  list models. Effort levels and tool menus are left alone.

A further menu is recognised by its title, in English, Portuguese, Spanish or Chinese.

## What was tested

A mock chat website with such a menu, in headless Chromium and Firefox: listing, then
choosing models from both menus and getting a reply. It was not tried on any real chat
website, and no signed-in account was used.

## Tests

On Windows, the cookie import tests read the browser profiles of whoever ran them, so they
failed and could print real cookie values. They now use an empty home folder.
