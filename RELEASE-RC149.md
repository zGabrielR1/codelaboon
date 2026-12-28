# Codelaboon 1.0.0-rc.149

This release makes security reports easier to read and covers retesting your own findings.

- Reports put a backslash before almost every hyphen, bracket and underscore. They now
  escape only what would change how the report renders.
- `codelaboon security compare` only compares built-in check results. The new
  `codelaboon security retest` records what you saw when repeating one of your own
  findings, and the report shows it.
- The security profile tells the agent to do that after a fix.
- The Intel macOS runner added in rc.147 was removed; it was never assigned a machine.

Tested with the unit tests. No real agent session was run.
