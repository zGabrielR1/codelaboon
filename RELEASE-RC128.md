# Codelaboon 1.0.0rc128

## Repairing OpenCode

OpenCode launches from a downloaded binary, but `codelaboon runtime repair`, the
step `doctor` suggests for recovery, rebuilt the bundled source copy instead. A
damaged binary stayed damaged.

Repair now downloads a fresh, checksum-verified binary. If you use your own
OpenCode or OMP install, it says so and leaves it alone. The source runtime is
still rebuilt when that is what launches.
