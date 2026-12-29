# Codelaboon 1.0.0-rc.164

**Chat and Agent mode are one conversation.** Ticking **Agent** stays in your chat,
keeps the model you were using, and gives the agent the conversation with your next
message (the last 24,000 characters). Unticking it carries on with the chat model,
which sees what the agent replied.

**Find out which agent connections work.** Several were written without the real
program to try them against.

- `codelaboon agent check` lists what is installed. It sends nothing.
- `codelaboon agent check claude codex` sends each a one-word prompt in an empty
  folder and shows the reply, or the error to report.

Each prompt uses a little of that agent's quota or your credits.
