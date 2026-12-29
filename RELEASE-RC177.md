# 1.0.0-rc.177

A chat that failed to convert on rc.173 to rc.175 kept an empty agent session,
so converting skipped it from then on. Choosing "Turn into agent session" or
"Turn all chats into agent sessions" now removes the leftover prompt, error and
session first, then converts it. Chats you have continued since are not touched.
