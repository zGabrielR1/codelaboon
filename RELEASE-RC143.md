# Codelaboon 1.0.0-rc.143

This release fixes two faults in the terminal task screen and one in the project's own check.

- A refresh asked for while another was running could list every task twice.
- Closing the screen while it refreshed could end with an error.
- `scripts/verify.sh` stopped on Windows because the console could not print its check marks.

## What was tested

New tests reproduce both task screen faults without a terminal window: they fail on rc.142
and pass now. The check script was run on Windows.
