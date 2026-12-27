# Codelaboon 1.0.0-rc.140

This release fixes sign-ins to chat websites that were recorded without happening,
and is the first checked in real Chrome on Windows since the hidden browser was
reworked in RC139.

## Sign-ins that never happened

If the website's Codelaboon profile was already open, Chrome passed the new window
over to the running browser and ended. Codelaboon took that for a finished sign-in,
said "Saved", and from then on ignored any cookies you had imported for the site.

- If a sign-in window is already open, the command now asks you to use or close it.
- If a hidden browser was left behind, it is closed first.
- If a request is using the website, the command asks you to retry shortly.
- If the window closes within three seconds, no sign-in is recorded.

If a website says you are not signed in although the sign-in command reported success,
run it again.

## What was tested

Chrome for Testing 159 on Windows, with a mock chat website: signing in and reusing
that sign-in, conversations, a long message, tool calls, and closing the hidden
browser after a crash or an interrupted request. Signing in was also checked in
Firefox. No signed-in account was used, and Edge itself was not tried.
