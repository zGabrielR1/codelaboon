# Codelaboon 1.0.0rc130

## Usage-limit banners

Some chat websites announce a used-up limit in a banner, with no reply in the
chat. Codelaboon waited for the reply until it timed out. If nothing has arrived
after 15 seconds and the page shows such a notice, or the message cannot be sent
because of it, that is now reported as a rate limit, so the browser model rests
and a non-stop mission moves to another one.

The wording is matched against common phrases. It has been tried on a test page,
not against a real account at its limit.
