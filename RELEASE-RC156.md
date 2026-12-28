# Codelaboon 1.0.0-rc.156

This release makes browser chat easier when a website wants to check that you are there.

It used to stop with an error asking you to set `CODELABOON_BROWSER_HEADLESS=0` and
retry. Now a browser window opens, you complete the check, and the window minimizes
itself while the reply is read. For the next 12 hours that site starts minimized and
comes up only if it asks again. Codelaboon does not answer checks itself.

`CODELABOON_BROWSER_HEADLESS=1` never opens a window; `=0` always uses one.
`CODELABOON_BROWSER_MINIMIZE=0` leaves windows open. Firefox windows are not minimized.

Checked with Chrome on Windows against a mock check page, not against a real website's
check.
