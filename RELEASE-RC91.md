# Codelaboon 1.0.0rc91

## Browser chat
- New provider **ChatGPT (Browser)** (`chatgpt_browser`): `codelaboon chatgpt-browser login`, then `test`.
- Browser models can now call tools, so they can work as agents inside engines. The model writes a tool call as text, it is converted for the engine, and the engine runs it under its own permissions.
- A conversation stays in the same website chat; only new messages are typed. A full chat is summarised into a new one, and a deleted chat is rebuilt from history.
- `codelaboon <site>-browser models` reads the site's model menu; pick one as `web:NAME`.
- One request at a time per site profile.
- Signed-out ChatGPT pages are detected. A human verification check is reported, not bypassed; `CODELABOON_BROWSER_HEADLESS=0` shows the window so you can complete it.
- Obscura is no longer used (see `docs/obscura.md`).

## Non-stop missions
    codelaboon swarm --autonomous --engine opencode --workers 1 --project PATH --models deepseek/web-default,chatgpt_browser/web-default "GOAL"

- After every cycle an orchestrator reads the report and check results and assigns the next task with a role. It never marks the goal finished; pause or stop the task to end it.
- Models cool down on rate limits, blocks, sign-in errors and outages, and the next one takes over, the orchestrator included. `--hourly-limit N` switches before the provider limits you.
- Without `--models`, only free models are used.
- Restart a running background worker after upgrading.

## Web interface
- One navigation rail and stylesheet for all pages; new Engines page (engines, model pool, doctor).
- Website accounts: enable, sign in, test, load models and forget chats from the page.
- Tasks: mission setup and history, approve / request changes, block / unblock, notepad.

## Not verified
- No live website was exercised for this release: the ChatGPT selectors, model menus and chat resume need a signed-in test on each site.
- Automating a chat website may be against its terms and can get an account limited. Use official APIs for work that must be reliable.
