# Codelaboon 1.0.0rc127

## Installing on a new account

The installer only added its folder to shell startup files that already existed.

- A new macOS account has no `.zshrc`, so `codelaboon` was not found afterwards.
  The same happened to a zsh or fish user who had only `.profile`.
- Running the installer a second time said it could not update PATH, although
  the line was already there.

The login shell's file is now created when it is missing.
