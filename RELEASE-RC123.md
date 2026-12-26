# Codelaboon 1.0.0rc123

## Schedules and dependencies are no longer ignored

`codelaboon swarm "..." --schedule-at TIME` without `--continuous` ran the task
immediately. `--depends-on`, `--review`, `--interval`, `--cycles`,
`--controller` and `--review-interval` were ignored the same way. These now stop
with a message saying they belong to `--continuous`.

## Missing check programs

A check naming a program that is not there can never pass, so a mission could
keep running against it. `swarm`, `work add` and `team` now say so. The task is
still queued, because a mission may create the script itself.
