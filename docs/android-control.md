# Android control (plan)

Status: planned, nothing implemented. Some services can only be linked from a
phone; this lets the operator do that on an Android virtual machine.

## Fit with what exists

`codelaboon/operator_agent.py` talks to a *device* with three methods:
`observe() -> (png, width, height)`, `act(action)` and `close()`. Android is a
second device; the approval modes, run records and web page stay as they are.

## Phase 1: an emulator you start yourself

- `AndroidDevice(serial)` over `adb`: `exec-out screencap -p`, `input tap`,
  `input swipe`, `input text`, `input keyevent`.
- Accept only emulator serials (`emulator-NNNN`) or a loopback address unless
  the user names a physical device explicitly.
- Add actions `tap` (the existing `click`), `swipe`, `back`, `home`,
  `open_app`.
- `codelaboon operator --device emulator-5554 "..."`.
- Text entry: `input text` needs escaping and is ASCII only.
- Tests: a fake `adb` executable recording the commands.

## Phase 2: managed virtual machine

- Create and start an Android Virtual Device from the Android SDK tools, with a
  snapshot to reset to. Downloads and SDK licence acceptance are done by the
  user.
- On Linux, KVM; on Windows, the Windows Hypervisor Platform.

## Rules that carry over

- The user signs in to Google or any other account on the device themselves.
- Passwords, one-time codes, CAPTCHAs, payments and SMS verification stop the
  run and ask.
- Emulator detection by an app is not worked around.
