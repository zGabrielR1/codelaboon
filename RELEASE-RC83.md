# RC83: stronger browser-chat echo guard for Claude/DeepSeek

This RC hardens browser chat reply capture after RC82.

The headless browser reply guard now rejects a candidate that begins by echoing
the sent prompt (long-prompt prefix match), not only exact/near-exact matches.
This prevents transcript/user-message nodes from being returned as the model
reply when a site renders the full prompt back into a response-matching element
(the reported Claude browser case).

RC82 fixes remain: prompt-echo exact-match guard, user-message DOM exclusion,
and tolerant browser-chat message validation that accepts engine requests whose
final role is not `user` as long as a user text message exists.
