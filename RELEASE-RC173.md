# 1.0.0-rc.173

"Turn all chats into agent sessions" no longer stops at the first chat that fails.

- It carries on, then lists the chats that did not convert, with the last reason.
- It stops after three failures in a row, so a provider that is down is not tried for every chat.
- A chat that could not be converted is left as it was, without the added prompt and error.
