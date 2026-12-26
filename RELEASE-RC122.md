# Codelaboon 1.0.0rc122

## Ports and folders

- `codelaboon web --port 99999` printed a Python traceback.
- `codelaboon desktop-apps connect codex --port 99999` printed a configuration
  that could not work and reported success.
- `codelaboon storage` outside a source checkout printed a traceback.

Each now ends with one line saying what is wrong.
