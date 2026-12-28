# Codelaboon 1.0.0-rc.148

This release stops an untested target from looking like a clean one.

`codelaboon security assess` printed only the number of findings. If the target did not
answer, or the request budget ran out, that number was zero, and an agent could report
the target as passing.

- `assess` now also says how many checks completed, and lists those that did not run or
  had no answer.
- `scope` shows how many requests it needs and warns when the budget is too small.
- `report` puts a note about incomplete checks above the findings.
- `compare` also shows how many findings persist.
- The security profile tells the agent to report untested checks as untested.

Tested with the unit tests and by running the workflow against a local practice server.
No real agent session was run.

## A correction to rc.147

The Intel macOS runner added there was not assigned a machine on its first runs either, so it
has not yet checked anything. The Apple silicon job did run and pass on the rc.147 code.
