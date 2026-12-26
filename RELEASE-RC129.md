# Codelaboon 1.0.0rc129

## Damaged queue state

If the task queue's `state.json` was damaged, `codelaboon work status` and
`codelaboon swarm --status` printed a JSON position or a traceback. They now name
the file and say to move it aside. The file is left as it is.

## Web request

A deeply nested JSON request to the desktop endpoint dropped the connection. It is
now answered with an error.
