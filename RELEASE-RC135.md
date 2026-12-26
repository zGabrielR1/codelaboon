# Codelaboon 1.0.0-rc.135

## The right culprit

In a non-stop mission whose team used only its own accounts (Grok Build, Antigravity, Devin), a failed
cycle rested the mission's own model, which had not been used. With one model listed, the orchestrator
then had none to ask and fell back to the built-in rotation.

That model is now left alone, and when every account is used up the mission keeps the same assignment for
when one is free again.

Found by running a mission through the background worker with stand-in programs that report a used-up
account. No real account was run into its limit.
