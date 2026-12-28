"""Drive a coding agent's own session from the web chat.

The agent does the work, with its own tools and permissions; this module sends
it messages and reads back what it did. ``opencode`` is the user's installed
OpenCode, so a session is the same one their terminal shows. ``codelaboon`` is
OpenCode as Codelaboon launches it, with the providers configured here.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path

AGENTS = {"opencode": "OpenCode (your setup)", "codelaboon": "OpenCode with Codelaboon's models",
          "claude": "Claude Code (your setup)"}
_SESSION = re.compile(r"\bses_[A-Za-z0-9]{8,64}\b")
_CLAUDE_SESSION = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_MODEL = re.compile(r"^[A-Za-z0-9._:/#@+-]{1,200}$")
MAX_MESSAGE = 100_000
MAX_EVENTS = 2000
MAX_TEXT = 20_000
MAX_JOBS = 20

_jobs = OrderedDict()
_lock = threading.Lock()


def session_id(text, agent="opencode"):
    """The session ID in what was typed, such as ``opencode -s ses_…``, or ''."""
    text = str(text or "").strip()
    if not text:
        return ""
    found = (_CLAUDE_SESSION if agent == "claude" else _SESSION).search(text)
    if not found:
        raise ValueError("That is not a Claude Code session ID." if agent == "claude"
                         else "That is not an OpenCode session ID. It starts with ses_.")
    return found.group(0)


def _own_opencode():
    found = shutil.which("opencode")
    if not found:
        raise ValueError("OpenCode is not installed or not on PATH.")
    # npm installs a .cmd shim on Windows. Start the program behind it, so that
    # no argument is ever read by the command processor.
    if os.name == "nt" and Path(found).suffix.lower() in (".cmd", ".bat"):
        package = Path(found).parent / "node_modules"
        for candidate in (package / "@opencode/cli/bin/opencode.exe", package / "opencode-ai/bin/opencode.exe"):
            if candidate.is_file():
                return str(candidate)
    return found


def _own_claude():
    found = shutil.which("claude")
    if not found:
        from codelaboon.external_engines import managed_executable
        found = managed_executable("claude")
    if not found:
        raise ValueError("Claude Code is not installed.")
    return str(found)


def _claude_home():
    return Path(_environment("claude").get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def _environment(agent):
    """An engine that Codelaboon launched has private OpenCode folders; yours are elsewhere."""
    env = os.environ.copy()
    if agent == "opencode" and env.get("CODELABOON_GATEWAY_TOKEN"):
        for name in list(env):
            if name.startswith("OPENCODE_") or name in {f"XDG_{k}_HOME" for k in ("CONFIG", "DATA", "STATE", "CACHE")}:
                del env[name]
    if agent == "claude" and env.get("CODELABOON_GATEWAY_TOKEN"):
        for name in list(env):
            if name.startswith(("ANTHROPIC_", "CLAUDE_")):
                del env[name]
    return env


def _prefix(agent):
    if agent == "opencode":
        return [_own_opencode()]
    if agent == "codelaboon":
        # -P: a project folder must not be able to replace Codelaboon's modules.
        return [sys.executable, "-P", "-m", "codelaboon", "tui", "--engine", "opencode", "--"]
    raise ValueError("Unknown agent")


def command(agent, session="", model="", auto=False):
    """The command for one message; the message itself goes to standard input."""
    if agent == "claude":
        args = [_own_claude(), "-p", "--output-format", "stream-json", "--verbose"]
        if session:
            args += ["--resume", session_id(session, agent)]
        if auto:
            args += ["--permission-mode", "bypassPermissions"]
        return args
    args = [*_prefix(agent), "run", "--format", "json"]
    if session:
        args += ["--session", session_id(session)]
    if model:
        if not _MODEL.match(model) or model.startswith("-"):
            raise ValueError("Invalid model name")
        args += ["--model", model]
    if auto:
        args.append("--auto")
    return args


def _folder(project):
    path = Path(str(project or "").strip() or Path.cwd()).expanduser()
    if not path.is_dir():
        raise ValueError("The project folder does not exist.")
    return str(path.resolve())


def _capture(args, cwd, env, timeout=90):
    try:
        done = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"OpenCode did not answer: {error}") from None
    return done.stdout or "", done.stderr or ""


def _json_in(output, opening):
    start = output.find(opening)
    if start < 0:
        raise ValueError("OpenCode returned nothing readable.")
    try:
        return json.JSONDecoder().raw_decode(output[start:])[0]
    except ValueError:
        raise ValueError("OpenCode returned nothing readable.") from None


def _tool_line(name, state):
    """One line saying what a tool did."""
    state = state if isinstance(state, dict) else {}
    given = state.get("input") if isinstance(state.get("input"), dict) else {}
    detail = next((str(given[key]) for key in
                   ("command", "filePath", "path", "pattern", "url", "query", "description") if given.get(key)), "")
    return {"kind": "tool", "name": str(name or "tool")[:60], "detail": detail.split("\n")[0][:200],
            "status": str(state.get("status") or "")[:20]}


def parse_event(line):
    """``(session, event or None)`` for one line of ``run --format json``."""
    try:
        row = json.loads(line)
        kind = row.get("type")
    except (ValueError, AttributeError):
        return "", None
    session = str(row.get("sessionID") or "")
    part = row.get("part") if isinstance(row.get("part"), dict) else {}
    if kind == "text" and part.get("text"):
        return session, {"kind": "text", "text": str(part["text"])[:MAX_TEXT]}
    if kind == "tool_use":
        return session, _tool_line(part.get("tool"), part.get("state"))
    if kind == "error":
        error = row.get("error")
        data = error.get("data") if isinstance(error, dict) else None
        message = (data or {}).get("message") if isinstance(data, dict) else None
        return session, {"kind": "error", "text": str(message or error)[:600]}
    return session, None


def parse_claude(line):
    """``(session, events)`` for one line of Claude Code's ``stream-json``."""
    try:
        row = json.loads(line)
        kind = row.get("type")
    except (ValueError, AttributeError):
        return "", []
    session = str(row.get("session_id") or "")
    events = []
    if kind == "assistant":
        for part in (row.get("message") or {}).get("content") or []:
            if part.get("type") == "text" and part.get("text"):
                events.append({"kind": "text", "text": str(part["text"])[:MAX_TEXT]})
            elif part.get("type") == "tool_use":
                events.append(_tool_line(part.get("name"), {"input": part.get("input")}))
    elif kind == "result" and row.get("is_error"):
        events.append({"kind": "error", "text": str(row.get("result") or row.get("subtype"))[:600]})
    return session, events


def _claude_rows(path):
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def _claude_messages(path):
    """``(folder, messages)`` from a saved Claude Code session."""
    folder, messages = "", []
    for row in _claude_rows(path):
        folder = folder or str(row.get("cwd") or "")
        role = row.get("type")
        if role not in ("user", "assistant") or row.get("isMeta") or row.get("isSidechain") \
                or (row.get("message") or {}).get("model") == "<synthetic>":
            continue
        content = (row.get("message") or {}).get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        pieces = []
        for part in content or []:
            if part.get("type") == "text" and part.get("text"):
                pieces.append(part["text"])
            elif part.get("type") == "tool_use":
                line = _tool_line(part.get("name"), {"input": part.get("input")})
                pieces.append(f"> `{line['name']}` {line['detail']}".rstrip())
        text = "\n\n".join(pieces).strip()[:MAX_TEXT]
        if not text:
            continue  # Tool results come back as user rows with no text.
        if role == "assistant" and messages and messages[-1]["role"] == "assistant":
            messages[-1]["content"] += "\n\n" + text
        else:
            messages.append({"role": role, "content": text})
    return folder, messages[-200:]


def history(agent, session, project=""):
    """The session's folder and conversation, as chat messages."""
    session = session_id(session, agent)
    if not session:
        raise ValueError("Enter a session ID.")
    if agent == "claude":
        saved = next(_claude_home().glob(f"*/{session}.jsonl"), None)
        if saved is None:
            raise ValueError("No Claude Code session with that ID was found on this computer.")
        folder, messages = _claude_messages(saved)
        title = next((m["content"].split("\n")[0][:100] for m in messages if m["role"] == "user"), session)
        return {"session": session, "title": title, "project": folder, "messages": messages}
    output, errors = _capture([*_prefix(agent), "session", "export", session], _folder(project), _environment(agent))
    try:
        data = _json_in(output, "{")
        rows = data["messages"]
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"Could not read that session. {errors.strip()[-300:]}".strip()) from None
    info = data.get("info") or {}
    messages = []
    for row in rows:
        # OpenCode 2 has typed rows; 1.x has a role and a list of parts.
        role = row.get("type") or (row.get("info") or {}).get("role")
        if role == "user":
            text = row.get("text") or "\n".join(
                part.get("text", "") for part in row.get("parts") or [] if part.get("type") == "text")
        elif role == "assistant":
            pieces = []
            for part in row.get("content") or row.get("parts") or []:
                if part.get("type") == "text" and part.get("text"):
                    pieces.append(part["text"])
                elif part.get("type") == "tool":
                    line = _tool_line(part.get("name") or part.get("tool"), part.get("state"))
                    pieces.append(f"> `{line['name']}` {line['detail']}".rstrip())
            text = "\n\n".join(pieces)
        else:
            continue
        if not text.strip():
            continue
        if role == "assistant" and messages and messages[-1]["role"] == "assistant":
            messages[-1]["content"] += "\n\n" + text[:MAX_TEXT]
        else:
            messages.append({"role": role, "content": text.strip()[:MAX_TEXT]})
    directory = str((info.get("location") or {}).get("directory") or info.get("directory") or "")
    return {"session": session, "title": str(info.get("title") or session)[:100],
            "project": directory, "messages": messages[-200:]}


def sessions(agent, project=""):
    """Recent sessions of the project folder."""
    if agent == "claude":
        folder = _claude_home() / re.sub(r"[^A-Za-z0-9]", "-", _folder(project))
        saved = sorted(folder.glob("*.jsonl"), key=lambda path: path.stat().st_mtime, reverse=True)[:30]
        found = []
        for path in saved:
            title = next((m["content"].split("\n")[0][:100] for m in _claude_messages(path)[1]
                          if m["role"] == "user"), path.stem)
            found.append({"id": path.stem, "title": title})
        return found
    output, _errors = _capture([*_prefix(agent), "session", "list", "--format", "json"], _folder(project),
                               _environment(agent))
    if "[" not in output:
        return []
    return [{"id": row.get("id"), "title": str(row.get("title") or "")[:100]}
            for row in _json_in(output, "[")[:30] if isinstance(row, dict)]


class Job:
    """One message being worked on."""

    def __init__(self, args, message, project, session, env=None, parse=None):
        self.parse = parse or (lambda line: (lambda s, e: (s, [e] if e else []))(*parse_event(line)))
        self.id = uuid.uuid4().hex
        self.session = session
        self.project = project
        self.events = []
        self.done = False
        self.stopped = False
        self.started = time.time()
        options = {} if os.name == "nt" else {"start_new_session": True}
        try:
            self.process = subprocess.Popen(
                args, cwd=project, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace", **options)
        except OSError as error:
            raise ValueError(f"Could not start the agent: {error}") from None
        self.errors = []
        threading.Thread(target=self._read_errors, daemon=True).start()
        threading.Thread(target=self._read, args=(message,), daemon=True).start()

    def _read_errors(self):
        for line in self.process.stderr:
            self.errors = [*self.errors[-20:], line]

    def _read(self, message):
        try:
            self.process.stdin.write(message)
            self.process.stdin.close()
        except OSError:
            pass
        for line in self.process.stdout:
            session, events = self.parse(line)
            self.session = session or self.session
            self.events.extend(events[:max(0, MAX_EVENTS - len(self.events))])
        status = self.process.wait()
        if self.stopped:
            self.events.append({"kind": "error", "text": "Stopped."})
        elif status != 0 or not self.events:
            reason = "".join(self.errors).strip()[-600:]
            if status != 0 or reason:
                self.events.append({"kind": "error", "text": reason or f"The agent exited with status {status}."})
        self.done = True

    def stop(self):
        if self.process.poll() is not None:
            return
        self.stopped = True
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)],
                               capture_output=True, timeout=15)
            else:
                os.killpg(self.process.pid, signal.SIGTERM)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()

    def view(self, after=0):
        done = self.done  # Read first, so a finished job never loses its last events.
        return {"job": self.id, "session": self.session, "project": self.project,
                "events": self.events[max(0, after):], "done": done}


def send(agent, message, session="", project="", model="", auto=False):
    """Start work on ``message``; returns the job to poll."""
    if not isinstance(message, str) or not message.strip() or len(message) > MAX_MESSAGE:
        raise ValueError("Enter a message.")
    session = session_id(session, agent)
    folder = _folder(project)
    args = command(agent, session, model, auto)
    with _lock:
        if session and any(job.session == session and not job.done for job in _jobs.values()):
            raise ValueError("This session is still working on the previous message.")
        job = Job(args, message, folder, session, _environment(agent),
                  parse_claude if agent == "claude" else None)
        _jobs[job.id] = job
        for key in [key for key, old in _jobs.items() if old.done][:max(0, len(_jobs) - MAX_JOBS)]:
            del _jobs[key]
    return job.view()


def poll(identity, after=0):
    job = _jobs.get(str(identity))
    if job is None:
        raise ValueError("That work is no longer tracked. Reload the session to see its result.")
    return job.view(after)


def stop(identity):
    job = _jobs.get(str(identity))
    if job:
        job.stop()
    return {"stopped": bool(job)}


def stop_all():
    for job in list(_jobs.values()):
        job.stop()


def main(argv=None):
    """``codelaboon agent``: let a person, or an engine's shell, work with a session."""
    import argparse
    parser = argparse.ArgumentParser(prog="codelaboon agent", description=main.__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name, text in (("sessions", "list this project's sessions"), ("show", "print a session"),
                       ("send", "send a message and print what the agent did")):
        action = actions.add_parser(name, help=text)
        action.add_argument("--agent", choices=tuple(AGENTS), default="opencode")
        action.add_argument("--project", default="", help="project folder (default: here)")
        if name == "show":
            action.add_argument("session")
        if name == "send":
            action.add_argument("message", nargs="?", help="omit to read it from standard input")
            action.add_argument("--session", default="", help="omit to start a new session")
            action.add_argument("--model", default="")
            action.add_argument("--auto", action="store_true", help="approve what the agent's settings do not deny")
    args = parser.parse_args(argv)
    try:
        if args.action == "sessions":
            for row in sessions(args.agent, args.project):
                print(f"{row['id']}  {row['title']}")
            return 0
        if args.action == "show":
            found = history(args.agent, args.session, args.project)
            print(f"{found['title']} ({found['session']}) in {found['project']}")
            for row in found["messages"]:
                print(f"\n[{row['role']}]\n{row['content']}")
            return 0
        folder = args.project
        if args.session and not folder:  # Work where the session was started.
            folder = history(args.agent, args.session, ".")["project"]
        message = args.message if args.message is not None else sys.stdin.read()
        view = send(args.agent, message, args.session, folder, args.model, args.auto)
        shown, failed = 0, False
        while True:
            for event in view["events"]:
                if event["kind"] == "text":
                    print(event["text"], flush=True)
                elif event["kind"] == "tool":
                    print(f"> {event['name']} {event['detail']}".rstrip(), flush=True)
                else:
                    failed = True
                    print(f"Error: {event['text']}", file=sys.stderr)
            shown += len(view["events"])
            if view["done"]:
                break
            time.sleep(0.5)
            view = poll(view["job"], shown)
        print(f"Session: {view['session']}", file=sys.stderr)
        return 1 if failed else 0
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        stop_all()
        return 130
