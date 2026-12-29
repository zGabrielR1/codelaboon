"""What every agent is doing, across processes and projects.

Each message Codelaboon hands to an agent leaves a small record in the
configuration folder, so the web page, the command line and other agents all see
the same work and can stop it. Sessions that the agents keep themselves are
read from their own files, without changing them.
"""

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from codelaboon.paths import config_dir, home

MAX_RUNNING = 6  # Agents calling agents must not be able to multiply without end.
MAX_DEPTH = 3
HEARTBEAT = 2.0
LOST_AFTER = 20.0
RECENT = 180.0
KEPT = 50
_RUN = re.compile(r"^[0-9a-f]{32}$")


def depth():
    """How many agents deep the current process already is."""
    try:
        return max(0, int(os.environ.get("CODELABOON_AGENT_DEPTH", "0")))
    except ValueError:
        return 0


def _root():
    path = config_dir() / "agent-runs"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def write(record):
    """Save a run's state. Failing to is not a reason to fail the work."""
    try:
        path = _root() / f"{record['run']}.json"
        temporary = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps({**record, "beat": time.time()}), encoding="utf-8")
        _retry(os.replace, temporary, path)
    except OSError:
        pass


def _retry(action, *arguments):
    """Windows refuses to replace or open a file for the instant another process holds it."""
    for attempt in range(20):
        try:
            return action(*arguments)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.02)


def _read(path):
    try:
        record = json.loads(_retry(lambda: path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    if not record.get("done") and time.time() - float(record.get("beat") or 0) > LOST_AFTER:
        record.update(done=True, lost=True)  # Its process ended without saying so.
    return record


def runs():
    """Every known run, newest first."""
    found = [record for record in map(_read, _root().glob("*.json")) if record]
    return sorted(found, key=lambda record: record.get("started") or 0, reverse=True)


def run(identity):
    if not _RUN.match(str(identity)):
        return None
    return _read(_root() / f"{identity}.json")


def prune():
    for record in [r for r in runs() if r.get("done")][KEPT:]:
        for suffix in (".json", ".stop"):
            (_root() / f"{record['run']}{suffix}").unlink(missing_ok=True)


def ask_to_stop(identity):
    """Ask whichever process owns the run to stop it."""
    record = run(identity)
    if not record or record.get("done"):
        return False
    (_root() / f"{identity}.stop").touch()
    return True


def stop_wanted(identity):
    return (_root() / f"{identity}.stop").exists()


def _database(agent, env):
    if agent == "codelaboon":
        state = Path(os.environ.get("CODELABOON_NATIVE_DIR") or config_dir() / "native")
        return state / "data/opencode/opencode.db"
    base = Path(env.get("XDG_DATA_HOME") or home() / ".local/share")
    return base / agent / f"{agent}.db"


def _from_database(agent, env, limit):
    """Sessions of OpenCode or Kilo, read without touching the database."""
    path = _database(agent, env)
    if not path.is_file():
        return []
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return []
    try:
        tables = {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}
        table = "session_v2" if "session_v2" in tables else "session" if "session" in tables else ""
        if not table:
            return []
        columns = {row[1] for row in connection.execute(f"pragma table_info({table})")}
        busy = "time_busy, time_idle" if {"time_busy", "time_idle"} <= columns else "null, null"
        rows = connection.execute(
            f"select id, title, directory, time_updated, {busy} from {table} "
            "where parent_id is null and time_archived is null order by time_updated desc limit ?", (limit,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    now = time.time()
    found = []
    for identity, title, directory, updated, started, idle in rows:
        updated = (updated or 0) / 1000
        if started:  # OpenCode says when a turn began and ended.
            working = (not idle or started > idle) and now - max(updated, started / 1000) < 3600
        else:
            working = now - updated < RECENT
        found.append({"agent": agent, "id": identity, "title": str(title or "")[:100],
                      "project": str(directory or ""), "updated": updated, "working": bool(working)})
    return found


def _from_claude(env, limit):
    base = Path(env.get("CLAUDE_CONFIG_DIR") or home() / ".claude") / "projects"
    saved = []
    for path in base.glob("*/*.jsonl"):
        try:
            saved.append((path.stat().st_mtime, path))
        except OSError:
            continue
    found = []
    for updated, path in sorted(saved, reverse=True)[:limit]:
        title, folder = "", ""
        try:
            with path.open(encoding="utf-8", errors="replace") as stream:
                for number, line in enumerate(stream):
                    if number > 40 or (title and folder):
                        break
                    try:
                        row = json.loads(line)
                        folder = folder or str(row.get("cwd") or "")
                        content = (row.get("message") or {}).get("content")
                    except (ValueError, AttributeError):
                        continue
                    if not title and row.get("type") == "user" and not row.get("isMeta") and isinstance(content, str):
                        title = content.strip().split("\n")[0][:100]
        except OSError:
            continue
        found.append({"agent": "claude", "id": path.stem, "title": title, "project": folder,
                      "updated": updated, "working": time.time() - updated < RECENT})
    return found


def saved_sessions(environment, limit=15, project=""):
    """Recent sessions of the agents that keep them on this computer, across all projects.

    ``environment(agent)`` gives the environment that agent would be started with.
    ``working`` means it is in a turn now, or wrote very recently.
    """
    wide = 200 if project else limit
    found = []
    for agent in ("opencode", "kilo", "codelaboon"):
        found += _from_database(agent, environment(agent), wide)
    found += _from_claude(environment("claude"), wide)
    if project:
        wanted = os.path.normcase(os.path.realpath(project))
        found = [row for row in found
                 if row["project"] and os.path.normcase(os.path.realpath(row["project"])) == wanted]
    return sorted(found, key=lambda row: row["updated"], reverse=True)[:limit]
