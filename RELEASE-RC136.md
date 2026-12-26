# Codelaboon 1.0.0-rc.136

## Your own account, from the web

- Choosing Grok Build or Antigravity in the new task form now selects `default`, which means your own
  account, and says so. For Grok Build you can pick `free` or a `PROVIDER/MODEL` instead.
- Engines are listed by name, such as "Grok Build (formerly Cursor)" and "Devin (formerly Windsurf)".
- Saving a task's settings no longer rejects `default`.

## Missions on one account

A non-stop mission with a single engine on its own account stays on it. Before, `default` was treated as
a missing model, and a Devin mission could be switched to a model Devin refuses. If the account's limit
is used up, the mission waits an hour and repeats the assignment.

No real Grok Build, Antigravity or Devin account has been used to test this.
