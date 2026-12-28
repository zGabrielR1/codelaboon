# Codelaboon 1.0.0-rc.147

A small release.

- **Grok Build and the security profile.** It was refused outright. A one-off prompt
  (`-p`) and queued security tasks now run with the instructions in front of the prompt.
  Interactive sessions are still refused.
- **macOS checks.** rc.143 to rc.146 were published without their macOS checks: GitHub had
  no Apple silicon runner free. An Intel macOS runner now runs them as well.

No real Grok Build session was run; the tests use a stand-in for the engine.
