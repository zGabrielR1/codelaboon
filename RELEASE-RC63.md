# RC63 detects new releases at launch and updates in the background

- Engine launches now check — throttled to once a day, answered from an on-disk cache in the config directory — whether a newer Codelaboon release is published. When one is, launch prints one line and a detached, single-flight background process runs the normal verified update (core plus installed engines); the next launch uses it, and the running instance is never replaced under itself.
- Opt-outs are environment-only: `CODELABOON_UPDATE_CHECK=0` disables checking entirely, `CODELABOON_NO_AUTO_UPDATE=1` keeps the check and notice without auto-running, and `CODELABOON_UPDATE_INTERVAL_SECONDS` overrides the throttle. Offline launches fall back to the cached answer silently.
- `codelaboon update --check` reports manually (exit 0 = current, 2 = update available, 1 = unknown). Updating works the same way as installing: the verified release-wheel flow, or re-running the curl installer.
- The install/update procedure is now documented for versioned projects in Foundry (`docs/install-and-update.md`, decision 0005), with the reusable decision logic as the stdlib-only `foundry.updatecheck` module.
