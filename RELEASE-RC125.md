# Codelaboon 1.0.0rc125

## Cycle limits and non-stop missions

`codelaboon swarm "..." --autonomous --cycles 2` accepted the limit and dropped
it, so the mission kept making model calls until stopped. It now says that a
mission has no cycle limit; use `--continuous --cycles N` for one.

In the web interface, the review screen for a non-stop mission showed the form's
limit even though none applies. It now shows "unlimited".
