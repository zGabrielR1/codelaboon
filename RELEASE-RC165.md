# Codelaboon 1.0.0-rc.165

**Turn saved chats into agent sessions.** Under **Conversation actions**:

- **Turn into agent session** converts the open chat.
- **Turn all chats into agent sessions** converts every saved chat that is not one yet.
  Archived chats and task conversations are left alone.

Each chat sends one short prompt, with the conversation (its last 24,000 characters),
to the model it was using, so it uses quota or credits. **Stop** ends a run, and it
also stops at the first chat that fails.
