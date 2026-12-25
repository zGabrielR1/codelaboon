# Codelaboon 1.0.0rc113

## Teams from the command line

Teams could only be queued from the web interface. Repeat `--member` in turn
order:

```bash
codelaboon swarm "Keep improving the tests" --autonomous --member claude --member opencode --check "python -m pytest"
```
