# Codelaboon 1.0.0rc102

## Scout: free models from the news and the web

`codelaboon scout` lists API addresses you have not connected, read from the news,
GitHub lists of free APIs and Hacker News. `--search "QUERY"` searches for
something in particular. Being listed does not mean an address is free or honest. `codelaboon scout connect ID` checks the
address, shows where the offer was found and asks you first.

- APIs that answer a one-word test message without a key are added as free providers.
- APIs that need a key: with `--model PROVIDER/VISION-MODEL`, the desktop
  operator signs up in your browser, asking before sensitive steps. Passwords,
  codes, CAPTCHAs and payments stay with you.

A free offer in the news can be wrong or hostile: whatever a task sends to an
address goes to whoever runs it. That is why each address needs your approval.

## Switching before limits run out

When a reply's rate-limit headers show a model nearly spent, it rests until the
reset and another takes over. Providers that send no such headers still switch
after a refusal, or at your `--hourly-limit`.

Non-stop missions without a model list now pick up providers you connect while
they run, and say when offers are waiting and every model is resting.

## Not verified

No sign-up through the desktop operator has been run, and no news offer has been
connected.
