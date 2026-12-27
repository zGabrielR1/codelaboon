# Codelaboon 1.0.0-rc.141

This release makes choosing a model inside a chat website (`web:MODEL`) reliable, and
adds it to more websites. A mission can use, for example, a fast model for workers and a
thinking one to orchestrate.

## Where you can choose a model

| Website | Choosing a model | Checked on the real page |
|---|---|---|
| Kimi | new | yes, signed out: listing and switching |
| GLM (Z.ai) | new | yes, signed out: listing; only one model is open to guests |
| Grok | new | no: built from the page's own scripts, as guests see no model menu |
| ChatGPT, Gemini, Claude | already there | no |
| DeepSeek, Muse | not available | - |

List a website's models with, for example, `codelaboon kimi-browser models`. This sends no
message. If the menu cannot be read, the command now says why and saves the page's
structure, without its text, so the website can be supported.

For websites you add yourself, the new `modelItem` selector names the entries of the model
menu when they are not marked up as a menu.

## Fixes

- **No silent stand-in.** If the website opened an upgrade offer and kept its old model,
  that old model answered as if it were the one you asked for. Codelaboon now checks the
  website's menu after choosing and reports the problem. Nothing is sent.
- **Used-up models.** A model greyed out with a limit message now counts as a usage
  limit. It rests for an hour and a mission moves to the next model.
- **Models your account lacks.** A mission leaves them alone for six hours instead of
  trying again a minute later.
- **Exact names.** Part of a name is accepted only if it fits one model.
- **Fewer clicks.** A model that is already selected is not selected again on every message.
- Entries such as "More models" or an effort level are no longer listed as models. Models
  inside such a further menu cannot be chosen yet.

The check relies on the website marking the selected model in its menu. Where a website
does not, a failed change still cannot be noticed.

No signed-in account was used for any of these tests.
