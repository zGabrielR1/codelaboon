---
name: harness-framework
description: Run the general agentic workflow for multi-step engineering tasks that need state tracking, investigation, implementation, verification, and a session handoff, using every engine available through Codelaboon. Use when asked to apply the harness / FrameworkPrompting, resume tracked work, choose or delegate across coding engines (OpenCode, Codex, Claude, OMP, Kilo, Crush, Jcode, Antigravity), or hand a conversation between engines.
---

# Harness Framework (FrameworkPrompting)

Use the current workspace as the target. Establish the active objective from
the user's request and relevant project instructions. If the project already
uses `CURRENTTASK`, `PROGRESS.md`, or an `AGENTS.md` instruction map, read
them before acting and verify that their assumptions still hold; otherwise use
the host's task tracking or keep state in the session. Create durable tracking
files when the project calls for them or the user requests a handoff.

## See your engines first

Codelaboon implements this harness by default and launches many coding
engines. Before choosing, delegating to, or handing work between engines,
make the catalog explicit instead of assuming:

1. Run `codelaboon runtime status --json` (or read `ENGINES.md` beside this
   skill). For each engine it reports `enabled`, `state`, `version`, `path`,
   `launch_command`, `task_engine`, and `session_library`.
2. Only launch engines that are **enabled and installed**. A disabled engine
   is hidden on purpose: do not launch it; tell the user it can be re-enabled
   with `codelaboon runtime enable --engine <name>`. Disable and remove are
   different: disable hides (files kept), remove deletes installs while the
   engine stays enabled and reinstalls lazily.
3. A missing engine is prepared, not fatal: use its `prepare_command`
   (`codelaboon runtime update --engine <name> --prepare`), or repair with
   `codelaboon runtime repair --engine <name>`. Check `runtime status` again
   after preparing.
4. Prefer the engine already running this session for ordinary work. Reach
   for another engine only for a concrete reason: a second opinion, a
   different harness strength, native swarm workers, or because the user
   asked for that engine.

## Work with an agent outside Codelaboon

When the user names a session of their own OpenCode (`ses_…`), or asks you to
work alongside it, use its session instead of asking them to copy text across:

- `codelaboon agent show ses_…` reads what was asked and done there.
- `codelaboon agent send --session ses_… "message"` sends it work and prints
  its reply and the tools it ran. Pipe a long message to standard input.
- `codelaboon agent sessions --project <folder>` lists that folder's sessions.

Add `--agent claude` for a Claude Code session (its ID is a UUID).
`codelaboon agent list` shows the other agents available, such as `kilo` and
`antigravity`; pass the name to `--agent`, with `--project` for its folder.

If you have the `codelaboon-agents` tools, use those instead of the commands:
`agents_activity` shows who is working where, `agent_send` gives another agent
work (several at once, in different projects, if their files do not overlap),
`run_status` collects it, and `session_read` shows what an agent did.

Send a self-contained message: that agent has not seen this conversation. Check
its result yourself before reporting it. Add `--auto` only if the user told you
to let it run without asking. Do not edit the same files while it is working.

## Run the task

1. **Observe.** Inspect the relevant entry points, existing behavior, and
   available checks. Record the baseline and what would count as success.
   In a Codelaboon workspace the usual checks are `scripts/test.sh`,
   `scripts/verify.sh`, and `codelaboon doctor`.
2. **Model.** Identify the likely cause or the smallest change that meets
   the objective. Separate observations from assumptions. For competing
   explanations, choose a check that can distinguish them.
3. **Experiment.** Make a scoped change and exercise the normal entry point
   (the CLI/TUI the user actually runs, not only unit tests). Use the
   project's existing checks and compare results against the baseline.
   Revise the approach when evidence contradicts it.
4. **Verify.** Review the actual changes against the objective. Look for
   missed requirements, regressions, and claims without evidence. If a check
   cannot run, capture the reason and any substitute evidence.
5. **Synthesize.** Report the outcome, checks, and open work. If the
   workspace uses `CURRENTTASK` or `PROGRESS.md`, update the applicable
   tracker with the verified result, the engine(s) used, unresolved
   blockers, and the next action.

## Use independent approaches, across engines when useful

When the task has multiple defensible approaches and no decisive automated
check, compare candidates against the same criteria. If the host supports
delegation and it is authorized, give independent workers the same brief and
keep their write scopes separate; compare their evidence before selecting.

On a Codelaboon host, the mechanisms are:

- **Same conversation, another engine:** `codelaboon sessions open
  <native-id> --from <engine> --engine <other>` imports the native session
  and enters it in the other engine. Use one engine at a time for a shared
  continuation; concurrent native projections do not merge.
- **Parallel/background workers:** `codelaboon tasks` (durable task queue) and
  `codelaboon swarm`. Check `task_engine` in the status JSON first; engines
  differ in headless protocol, which Codelaboon adapts for you.
- **One-shot headless runs:** `codelaboon <engine> -p "<prompt>"` (or the
  engine's documented print mode) for a bounded question. Confirm the flag
  with `codelaboon <engine> --help` when unsure.
- **Arena comparison:** when approaches are genuinely competing, run them as
  independent attempts against one brief and one verification command, then
  pick by evidence (in a Codelaboon repo, see `docs/arena.md`).

In a single-agent host without Codelaboon, compare the candidates in the same
session and keep the comparison brief.

## Failure handling

- Engine disabled → surface the `runtime enable` command; do not work around it.
- Engine not installed / removed → its `prepare_command` from `runtime status`.
- Engine errors on launch → `codelaboon runtime status --engine <name>`, then
  `codelaboon runtime repair --engine <name>`; report the captured error.
- Session handoff fails → the CLI error names the corrected command; use it.

Keep verification proportional to the task and stay within the user's
objective and the host's permissions. If the user requests a change to the
harness itself, record the specific failure and verify the revised
instructions against that case.
