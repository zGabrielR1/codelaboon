# Codelaboon 1.0.0-rc.145

This release improves the security testing harness and closes a hole in how Codelaboon
reads project folders. Updating is recommended.

## Security testing

- The security profile (`--profile security`) now tells the agent about the built-in
  `codelaboon security` commands, in what order to use them, and to wait for your
  approval of a scope. Before, the prompt did not mention them.
- `codelaboon security report --source result.json --output report.md` turns a result
  into a readable report, most severe findings first.
- The `tls` check notes certificates that expire within 30 days.
- The `headers` check notes headers that name a software version, without keeping it.

The two new notes can show as `new` when an older result is compared with a retest.

## The hole

A repository's `.git/config` can name programs that Git starts while running ordinary
commands such as `git status`. An agent allowed to write a project's files could write
such a setting, and so could whoever prepared a folder you were given. Codelaboon then
started the program as you, outside the agent's limits, when it watched a task, showed
its changes or collected a repair.

Earlier versions are affected.

## What changes

Those calls now switch off the settings that start programs, including every filter
defined by the repository itself.

- Filters in your own Git settings, such as a usual Git LFS installation, stay on.
- Filters set up in one repository only (`git lfs install --local`, `git-crypt`) are
  off during these calls, so their files can appear as changed.
- If a repository's filter cannot be switched off, Codelaboon reports that Git details
  are unavailable and runs nothing.

## Limits

This covers Codelaboon's own Git calls. It does not change what Git does when you or an
agent run it. An agent that rewrites the settings in the instant between the check and
the command is not stopped.

## What was tested

Tests plant such settings in a temporary repository and confirm nothing runs, on Windows.
