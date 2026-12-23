# RC88: desktop-app model routing plan

This RC records the phased plan for routing desktop AI apps into Codelaboon
model selection (like engines), without recompiling desktop apps.

See `docs/desktop-app-routing.md` for the phased plan:
- Phase 0: inventory + contract (supported base URL/proxy knobs, app profiles)
- Phase 1: local router profiles / supported API-base-URL routing
- Phase 2: opt-in managed local proxy for apps without base URL support
- Phase 3: Connections/UI + policy controls
- Phase 4: hardening, smoke matrix, security review

No runtime behavior change in this RC; it commits the objective and phases.
