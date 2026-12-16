# RC84: tolerate prompt-rendering differences in browser echo guard

This RC fixes the remaining browser-chat prompt-echo case seen with OpenCode.

Some chat UIs render the sent prompt back with small leading-character
differences (for example dropped/normalized prefix characters), which bypassed
RC83's exact-prefix check. The headless echo guard now also detects a long
prompt echo when a distinctive prompt chunk appears near the start of the
captured response.

RC83/RC82 fixes remain: long-prefix echo guard, exact/short-tail echo guard,
user-message DOM exclusion, and tolerant browser-chat message validation.
