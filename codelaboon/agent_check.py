"""``codelaboon agent check``: find out which agent connections work on this computer."""

import shutil
import subprocess
import tempfile
import time

from codelaboon import agent_acp, agent_cli, engine_tasks
from codelaboon import agent_sessions as sessions

PROMPT = "Reply with the single word OK. Do not use any tools."


def installed():
    """``[(name, found)]`` for every agent this code knows how to call. Sends nothing."""
    present = sessions.agents()
    for name, program in (("opencode", "opencode"), ("claude", "claude")):
        if not (shutil.which(program) or agent_cli.find(program)):
            present.pop(name, None)
    known = dict.fromkeys([*sessions.AGENTS, *agent_acp.BUILTIN, *agent_cli.names(), *agent_acp.custom()])
    return [(name, name in present) for name in known]


def ask(name, auto=False, timeout=180):
    """Send one small prompt in an empty folder: ``(worked, what came back)``."""
    with tempfile.TemporaryDirectory(prefix="codelaboon-check-", ignore_cleanup_errors=True) as folder:
        if git := shutil.which("git"):  # Some agents only work inside a repository.
            subprocess.run([git, "init", "-q", folder], capture_output=True, timeout=30)
        try:
            view = sessions.send(name, PROMPT, project=folder, auto=auto)
        except ValueError as error:
            return False, str(error)
        events, deadline = view["events"], time.monotonic() + timeout
        while not view["done"]:
            if time.monotonic() > deadline:
                sessions.stop(view["job"])
                return False, f"No answer in {timeout} seconds."
            time.sleep(0.5)
            view = sessions.poll(view["job"], len(events))
            events = events + view["events"]
    errors = [event["text"] for event in events if event["kind"] == "error"]
    if errors:
        return False, errors[-1].strip()
    said = " ".join(event["text"] for event in events if event["kind"] == "text").strip()
    return bool(said), said or "It finished without saying anything."


def report(names, auto=False, timeout=180):
    """Print the result for each name; the exit status is 1 if any failed."""
    if not names:
        for name, found in installed():
            note = " (needs --auto)" if agent_cli.engine_of(name) in agent_cli.NO_PROMPTS and \
                agent_cli.known(name) else ""
            print(f"{'found' if found else 'missing':8} {name}{note}")
        print("\nName the ones to try, for example: codelaboon agent check claude codex\n"
              "Each gets one small prompt, which uses a little of your quota or credits.")
        return 0
    failed = 0
    for name in names:
        print(f"{name}: asking...", flush=True)
        worked, text = ask(name, auto, timeout)
        failed += not worked
        print(f"{name}: {'OK' if worked else 'FAILED'}\n  " + text[-800:].replace("\n", "\n  "), flush=True)
    return 1 if failed else 0
