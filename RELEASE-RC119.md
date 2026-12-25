# Codelaboon 1.0.0rc119

## Mistyped input

- `codelaboon claude --model` with a provider that does not exist ran the task on
  the default free model without saying so. It now stops with an error.
- `codelaboon vault import` asked for the passphrase before noticing the file was
  missing.
- `codelaboon compatible add` asked for an API key before checking the address.
