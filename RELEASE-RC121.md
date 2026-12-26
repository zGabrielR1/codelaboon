# Codelaboon 1.0.0rc121

## Damaged settings files are kept

If `providers.toml` had a typo, saving any one provider rewrote the file from
defaults, erasing every other saved API key, and reported success. Saving now
stops and names the file and the problem. `codelaboon configure` says so before
asking for a key. The website provider list and `settings.json` are treated the
same way.

Fix or move the damaged file, then save again.

## Messages instead of tracebacks

- A `work.json` that holds something other than an object.
- `codelaboon tasks --open` with a port out of range.
