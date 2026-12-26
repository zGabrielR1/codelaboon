# Codelaboon 1.0.0-rc.138

## Resting missions no longer hold up other tasks

When every model in a non-stop mission was resting, the background worker looked for new free offers
before scheduling anything else. If the saved news was out of date, that meant crawling the web first,
and no other task could start until it finished: 5 seconds in our test, longer when a news site is slow.
It now uses the saved news and refreshes it in the background, which took 0.1 seconds.

The note "Every model is resting" also goes away once the mission has a model again.

## Readable text

Some messages showed garbled characters, such as `âœ“ Configured` instead of `✓ Configured`. So did the Kimi,
GLM and DeepSeek names in the model picker. All of them are repaired, and a test now catches new ones.

## For anyone running the tests

`python -m unittest discover -s tests` recorded made-up results in your own `~/.config/codelaboon`
(`routing.sqlite3` and `model-health.json`). They have their own names, so they did not change which model
Codelaboon picks. The suite now uses a temporary folder, as `scripts/test.sh` already did. Entries from
earlier runs are not removed.
