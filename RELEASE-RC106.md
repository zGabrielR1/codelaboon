# Codelaboon 1.0.0rc106

## Scout: checking for keyless chat

Catalogues often start with speech or embedding models, which refuse a chat
message. The check now skips those, so an API that does chat without a key is
not reported as needing one. It stops after two refusals for want of a key, or
when rate limited.
