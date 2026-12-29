# 1.0.0-rc.176

A chat that failed to turn into an agent session kept the added prompt, the
error and the empty session the agent had opened, so "Turn all chats into agent
sessions" skipped it from then on. It is now left as it was and can be tried
again. rc.173 said this already happened; it did not.

The error now shows the provider's message alone.
