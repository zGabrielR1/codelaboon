"""Talk to any agent that speaks the Agent Client Protocol (ACP) over stdio.

One process per request: initialize, open or load the session, do the work,
exit. The agent keeps its own sign-in, tools and permissions.
"""

import json
import os
import re
import shutil
import threading

from codelaboon.paths import config_dir

BUILTIN = {"kilo": "Kilo (your setup)", "antigravity": "Antigravity (your setup)",
           "jcode": "Jcode (your setup)"}
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,29}$")


def _path():
    return config_dir() / "agents.json"


def custom():
    """Agents the user added: ``{name: command list}``."""
    try:
        stored = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {name: command for name, command in (stored.items() if isinstance(stored, dict) else ())
            if _NAME.match(name) and isinstance(command, list) and command
            and all(isinstance(part, str) for part in command)}


def _save(rows):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def add(name, command, taken):
    if not _NAME.match(name) or name in taken or name in BUILTIN:
        raise ValueError("Use a new name of lowercase letters, digits and hyphens.")
    if not command:
        raise ValueError("Give the command that starts the agent in ACP mode, after --.")
    _save({**custom(), name: list(command)})


def remove(name):
    rows = custom()
    if rows.pop(name, None) is None:
        return False
    _save(rows)
    return True


def _find(name):
    if name in ("kilo", "jcode"):
        found = shutil.which(name)
        if not found:
            from codelaboon.external_engines import managed_executable
            found = managed_executable(name)
    else:
        found = shutil.which("agy")
        if not found:
            from codelaboon.external_engines import existing_binary
            found = existing_binary("antigravity")
    return str(found) if found else None


def available():
    """The ACP agents that can be started here: ``{name: label}``."""
    found = {name: label for name, label in BUILTIN.items() if _find(name)}
    found.update({name: f"{name} (added by you)" for name in custom()})
    return found


def command(name):
    if name in BUILTIN:
        binary = _find(name)
        if not binary:
            raise ValueError(f"{BUILTIN[name].split(' (')[0]} is not installed.")
        return [binary, "acp"]
    rows = custom()
    if name not in rows:
        raise ValueError("Unknown agent")
    program = shutil.which(rows[name][0])
    if not program:
        raise ValueError(f"{rows[name][0]} was not found on PATH.")
    return [program, *rows[name][1:]]


class Connection:
    """JSON-RPC over an agent process's standard input and output."""

    def __init__(self, process, allow=False, on_update=None, on_refused=None):
        self.process = process
        self.allow = allow
        self.on_update = on_update or (lambda update: None)
        self.on_refused = on_refused or (lambda title: None)
        self.number = 0

    def _write(self, message):
        try:
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise ValueError("The agent stopped before it answered.") from None

    def request(self, method, params):
        self.number += 1
        number = self.number
        self._write({"id": number, "method": method, "params": params})
        for line in self.process.stdout:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            if row.get("method") == "session/update":
                self.on_update((row.get("params") or {}).get("update") or {})
            elif row.get("method") == "session/request_permission" and "id" in row:
                self._answer(row)
            elif "method" in row and "id" in row:  # Files and terminals are not offered.
                self._write({"id": row["id"], "error": {"code": -32601, "message": "Not supported"}})
            elif row.get("id") == number:
                if "error" in row:
                    error = row["error"] if isinstance(row["error"], dict) else {}
                    detail = (error.get("data") or {}) if isinstance(error.get("data"), dict) else {}
                    raise ValueError(str(detail.get("message") or error.get("message") or row["error"])[:600])
                return row.get("result") or {}
        raise ValueError("The agent stopped before it answered.")

    def _answer(self, row):
        """Allow once when the user chose auto-approve; otherwise refuse."""
        params = row.get("params") or {}
        wanted = "allow" if self.allow else "reject"
        options = [o for o in params.get("options") or [] if str(o.get("kind", "")).startswith(wanted)]
        options.sort(key=lambda o: o.get("kind") != wanted + "_once")
        if not self.allow:
            self.on_refused(str((params.get("toolCall") or {}).get("title") or "an action")[:200])
        outcome = {"outcome": "selected", "optionId": options[0]["optionId"]} if options \
            else {"outcome": "cancelled"}
        self._write({"id": row["id"], "result": {"outcome": outcome}})

    def initialize(self):
        result = self.request("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}}})
        return result.get("agentCapabilities") or {}


def guarded(process, seconds):
    """A timer that ends ``process`` if a short request never gets its answer."""
    timer = threading.Timer(seconds, process.kill)
    timer.daemon = True
    timer.start()
    return timer
