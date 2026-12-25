# Codelaboon 1.0.0rc109

## Scout stays on the public internet

The scout reads pages and addresses that strangers publish. A link could point
at this computer or your local network, directly or through a redirect. Every
hop is now checked and private addresses are refused.

Connected providers are named after their domain, such as `modelscope`, not the
first part of the host name.

## Engines and teams

- The task form said OpenCode (or OMP) was not installed when only your own copy
  was present, although Codelaboon launches that copy. It now counts.
- A team was refused when the single engine selected above it was not installed.
- A team task was run through the background worker for the first time: both
  engines took their turn, the check passed and the task completed.

## Daily health check

GitHub's shared runners are often rate limited by free providers. That is now a
warning; the check fails only when a route answers wrongly or cannot be reached.

## Free (Auto) and limits

A model whose replies show its limit is nearly spent is now skipped by
free (Auto) too, unless nothing else is left.
