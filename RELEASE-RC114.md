# Codelaboon 1.0.0rc114

## Acceptance commands on Windows

`--check "python scripts\test.py"` ran `python scriptstest.py`, because the
command was split with Unix rules. Backslashes now stay, in `swarm`, `work`,
`team` and regression runs. Quoted arguments lose their quotes as expected.
