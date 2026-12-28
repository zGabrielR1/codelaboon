# Codelaboon 1.0.0-rc.155

This release makes a failed chat request in the web workspace say why.

It showed "Provider request failed. Check credentials, model availability, and
connection, then retry." for every failure. When the provider answers with an error, it
now shows the HTTP status and the provider's reason, for example a paid model or one
that is offline. Keys are removed from that text.

For OpenAI-compatible endpoints the model list also says what was last seen for each
model, such as "works", "needs credits" or "not answering", and lists working models
first. `codelaboon models check` fills that in; before, one paid model made it skip
every model after it.
