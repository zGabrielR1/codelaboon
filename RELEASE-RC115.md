# Codelaboon 1.0.0rc115

## Failed checks are reported as failed checks

Since RC111, a cycle that failed while its model had a rate limit was counted as
the limit. That included cycles whose work ran and whose acceptance checks then
failed: the orchestrator was skipped and never heard about the failure. Those
now go to the orchestrator again.
