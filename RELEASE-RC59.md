# RC59 simplifies continuous task setup

- Make scope, file allowlists and verification commands optional for standard coding swarms. Add read-only, objective-related and entire-project scope presets, optional reviewer timing and configured model suggestions.
- Count successful runs without independent checks while recording verification as skipped. Keep explicit scope and checks for security and elevated tasks.
- Enforce the cycle timeout even when no verification time is reserved. Record missing, empty or unreadable separate-planner output as an attempt failure without dispatching workers.

Restart the background worker after upgrading before queueing a swarm without checks.
