# 1.0.0-rc.172

When a model refuses a conversation as too long, Kilo compacts it and answers in the same turn, but still reports the refusal and exits as failed. For `codelaboon-kilo`, that turn now succeeds and shows only the answer.

If no answer follows, the error is shown as before.
