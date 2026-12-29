# 1.0.0-rc.168

Recovery when a model says the conversation is too long. This covers providers that report no context size.

- Web chat compacts harder and sends the message once more. It remembers the limit for that chat and model.
- On the free route, a model that refuses an over-long conversation no longer counts as a failed provider: the next one is tried.
- If none takes it, engines are told the conversation is too long, so they can compact. Before, they were told no free model answered.
- Engines using a named model already received the provider's own error.
