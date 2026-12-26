# Codelaboon 1.0.0-rc.137

## Grok's website as a provider

`grok_browser/web-default` chats through grok.com, like the ChatGPT and Gemini websites.

```
codelaboon grok-browser login
codelaboon grok-browser test
```

It is separate from the Grok Build engine (`codelaboon grok`), which is a coding agent. It is listed on
the web Connections page and, once set up, free (Auto) can use it.

Signed out, grok.com answered two of our four test messages and showed a sign-up card for the rest, so sign in.
A sign-up card in place of a reply is now reported as "not signed in" after 15 seconds instead of a
timeout; this applies to every chat website.

Replies from sites where Codelaboon leaves out parts such as reasoning keep their line breaks.

## Not yet tested

A signed-in Grok account, long conversations, and Grok's own usage-limit wording.
