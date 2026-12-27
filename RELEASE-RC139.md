# Codelaboon 1.0.0-rc.139

This release makes non-stop missions dependable when both the worker and the
orchestrator use a chat website, with no API key involved.

## No browser left in the way

If Codelaboon was stopped while a chat website was answering, its hidden browser
could keep running. The next request to that website then failed, and in a mission
so did the assignment.

- On Windows, the hidden browser now ends together with Codelaboon, even if
  Codelaboon is killed.
- A browser left behind by an earlier run is closed before the next request.
- Your sign-in window is never closed for you. If it is still open, Codelaboon on
  Windows says so at once instead of after 45 seconds.
- A request whose engine has already stopped waiting is dropped.

## Fewer messages on your website account

- **One chat for the orchestrator.** It used to open a new chat, with the whole
  mission typed in again, at every step. It now stays in one chat and is told only
  what is new. When the mission changes model, the new one gets the full state.
- **A chat for each assignment.** Two workers given the same instruction no longer
  end up in the same chat.
- **No messages for titles.** Engines ask the model to name each conversation.
  Codelaboon now answers that itself.

## Long tasks

OpenCode summarises a long conversation to make room, and accepts the summary only
with the headings it asked for. Codelaboon lost the heading marks when reading a
website's reply, so OpenCode gave up on the task. Headings are now kept, in every
reply.

## Faster change of model

When a website or provider reported a used-up limit, OpenCode kept repeating the
request for over a minute. It now stops at once and the mission moves on to the next
model.

## What was tested

Complete missions with OpenCode and Claude Code were run on a mock chat website in
a real Firefox, including one that hit a usage limit and one that filled its chat
several times. No signed-in account was used, and Chrome and Edge were not tried.
