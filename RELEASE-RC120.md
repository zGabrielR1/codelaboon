# Codelaboon 1.0.0rc120

## Prompts and messages

- `codelaboon configure` with a provider that does not exist asked for its API
  key, and could save it under that name. It now lists the known providers and
  stops.
- A prompt with no input to read (a pipe or script), or cancelled with Ctrl-C,
  printed a Python traceback. It now ends with a line or quietly.
- Usage and error lines of commands such as `sessions` and `routing` left out the
  command name.
