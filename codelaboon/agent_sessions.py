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

from codelaboon import agent_acp, agent_cli, agent_hub
from codelaboon.context_window import too_long
from codelaboon.crush_engine import SESSION_NOTE

AGENTS = {"opencode": "OpenCode (your setup)", "codelaboon": "OpenCode with Codelaboon's models",
          "claude": "Claude Code (your setup)"}
_SESSION = re.compile(r"\bses_[A-Za-z0-9]{8,64}\b")
_CLAUDE_SESSION = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_ACP_SESSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{3,127}$")
_MODEL = re.compile(r"^[A-Za-z0-9._:/#@+-]{1,200}$")
MAX_MESSAGE = 100_000
MAX_EVENTS = 2000
MAX_TEXT = 20_000
MAX_JOBS = 20

_jobs = OrderedDict()
_lock = threading.Lock()


def agents():
    """Every agent that can be used here: ``{name: label}``."""
    return {**AGENTS, **agent_acp.available(), **agent_cli.available()}


def session_id(text, agent="opencode"):
    """The session ID in what was typed, such as ``opencode -s ses_…``, or ''."""
    text = str(text or "").strip()
    if not text:
        return ""
    if agent not in AGENTS:  # Each ACP agent names sessions its own way.
        word = text.split()[-1]
        if not _ACP_SESSION.match(word):
            raise ValueError("That is not a session ID.")
        return word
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
    return Path(environment("claude").get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def environment(agent):
    """An engine that Codelaboon launched has private OpenCode folders; yours are elsewhere."""
    env = os.environ.copy()
    if agent not in ("codelaboon", "claude") and env.get("CODELABOON_GATEWAY_TOKEN"):
        for name in list(env):
            if name.startswith("OPENCODE_") or name in {f"XDG_{k}_HOME" for k in ("CONFIG", "DATA", "STATE", "CACHE")}:
                del env[name]
    if agent == "claude" and env.get("CODELABOON_GATEWAY_TOKEN"):
        for name in list(env):
            if name.startswith(("ANTHROPIC_", "CLAUDE_")):
                del env[name]
    if env.get("CODELABOON_GATEWAY_TOKEN") and not agent.startswith("codelaboon"):
        # Your own agent must not be pointed at the private folders of the engine around it.
        for name in ("CODEX_HOME", "GROK_HOME", "GROK_DEFAULT_MODEL", "GROK_MODELS_BASE_URL", "GROK_XAI_API_BASE_URL",
                     "XAI_API_KEY", "HERMES_HOME", "PI_CODING_AGENT_DIR", "PI_CONFIG_DIR", "JCODE_HOME",
                     "GOOGLE_GEMINI_BASE_URL", "GEMINI_API_KEY"):
            env.pop(name, None)
    env["CODELABOON_AGENT_DEPTH"] = str(agent_hub.depth() + 1)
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
    if str(name).endswith("agent_send"):  # Say who was asked to do what.
        detail = f"{given.get('agent', '')}: {given.get('message', '')}"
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


def _recorded(agent, session):
    """For engines whose saved sessions are not read: what was asked and done through here."""
    runs = [run for run in agent_hub.runs() if run.get("agent") == agent and run.get("session") == session]
    if not runs:
        raise ValueError("Nothing was done in that session through Codelaboon.")
    messages = []
    for run in reversed(runs):
        done = "\n\n".join(event.get("text") or f"> `{event.get('name')}` {event.get('detail')}".rstrip()
                             for event in run.get("events") or [])
        messages += [{"role": "user", "content": str(run.get("message") or run.get("task") or "")},
                     {"role": "assistant", "content": done}]
    return {"session": session, "title": str(runs[-1].get("task") or session)[:100],
            "project": str(runs[0].get("project") or ""), "messages": messages}


def history(agent, session, project=""):
    """The session's folder and conversation, as chat messages."""
    session = session_id(session, agent)
    if not session:
        raise ValueError("Enter a session ID.")
    if agent_cli.known(agent):
        return _recorded(agent, session)
    if agent not in AGENTS:
        return _acp_history(agent, session, _folder(project))
    if agent == "claude":
        saved = next(_claude_home().glob(f"*/{session}.jsonl"), None)
        if saved is None:
            raise ValueError("No Claude Code session with that ID was found on this computer.")
        folder, messages = _claude_messages(saved)
        title = next((m["content"].split("\n")[0][:100] for m in messages if m["role"] == "user"), session)
        return {"session": session, "title": title, "project": folder, "messages": messages}
    output, errors = _capture([*_prefix(agent), "session", "export", session], _folder(project), environment(agent))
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
    if agent_cli.known(agent):
        wanted, found = os.path.normcase(_folder(project)), {}
        for run in agent_hub.runs():
            if (run.get("agent") == agent and run.get("session")
                    and os.path.normcase(str(run.get("project"))) == wanted):
                found[run["session"]] = str(run.get("task") or "")[:100]
        return [{"id": identity, "title": title} for identity, title in found.items()]
    if agent not in AGENTS:
        return _acp_sessions(agent, _folder(project))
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
                               environment(agent))
    if "[" not in output:
        return []
    return [{"id": row.get("id"), "title": str(row.get("title") or "")[:100]}
            for row in _json_in(output, "[")[:30] if isinstance(row, dict)]


def _acp_start(agent, folder):
    try:
        return subprocess.Popen(
            agent_acp.command(agent), cwd=folder, env=environment(agent), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
            **({} if os.name == "nt" else {"start_new_session": True}))
    except OSError as error:
        raise ValueError(f"Could not start the agent: {error}") from None


def _acp_history(agent, session, folder):
    messages = []

    def add(role, text):
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += text
        else:
            messages.append({"role": role, "content": text})

    def update(row):
        kind, content = row.get("sessionUpdate"), row.get("content")
        if kind in ("user_message_chunk", "agent_message_chunk") and isinstance(content, dict):
            add("user" if kind.startswith("user") else "assistant", str(content.get("text") or ""))
        elif kind == "tool_call":
            add("assistant", f"\n\n> `{str(row.get('kind') or 'tool')[:60]}` {str(row.get('title') or '')[:200]}\n\n")

    process = _acp_start(agent, folder)
    timer = agent_acp.guarded(process, 90)
    try:
        link = agent_acp.Connection(process)
        if not link.initialize().get("loadSession"):
            raise ValueError("This agent cannot reopen a session.")
        link.on_update = update
        link.request("session/load", {"sessionId": session, "cwd": folder, "mcpServers": []})
    finally:
        timer.cancel()
        _end(process)
    rows = [{"role": row["role"], "content": row["content"].strip()[:MAX_TEXT]}
            for row in messages if row["content"].strip()]
    title = next((row["content"].split("\n")[0][:100] for row in rows if row["role"] == "user"), session)
    return {"session": session, "title": title, "project": folder, "messages": rows[-200:]}


def _acp_sessions(agent, folder):
    process = _acp_start(agent, folder)
    timer = agent_acp.guarded(process, 60)
    try:
        link = agent_acp.Connection(process)
        if "list" not in (link.initialize().get("sessionCapabilities") or {}):
            return []
        rows = link.request("session/list", {"cwd": folder}).get("sessions") or []
    finally:
        timer.cancel()
        _end(process)
    return [{"id": row.get("sessionId"), "title": str(row.get("title") or "")[:100]}
            for row in rows[:30] if isinstance(row, dict)]


def _end(process):
    """End a process we started, with anything it started."""
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except (OSError, subprocess.TimeoutExpired):
        process.kill()


class Job:
    """One message being worked on."""

    def __init__(self, args, message, project, session, env=None, parse=None, agent="", stdin=None):
        self.agent = agent
        self.message = message[:4000]
        self.task = message.strip().split("\n")[0][:200]
        self._saving = threading.Lock()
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
        self._save()
        threading.Thread(target=self._read_errors, daemon=True).start()
        threading.Thread(target=self._read, args=(message if stdin is None else stdin,), daemon=True).start()
        threading.Thread(target=self._report, daemon=True).start()

    def _save(self):
        with self._saving:  # An older state must never be written over the finished one.
            agent_hub.write({"run": self.id, "agent": self.agent, "session": self.session, "project": self.project,
                             "task": self.task, "message": self.message, "started": self.started, "done": self.done,
                             "events": self.events[-200:]})

    def _report(self):
        """Keep the shared record current, and stop when another process asks."""
        last = time.monotonic()
        while not self.done:
            time.sleep(0.25)
            if agent_hub.stop_wanted(self.id):
                self.stop()
            if time.monotonic() - last >= agent_hub.HEARTBEAT:
                self._save()
                last = time.monotonic()
        self._save()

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
        self.process.stdout.close()
        status = self._settle(status)
        if self.stopped:
            self.events.append({"kind": "error", "text": "Stopped."})
        elif status != 0 or not self.events:
            reason = "".join(self.errors).strip()[-600:]
            if status != 0 or reason:
                self.events.append({"kind": "error", "text": reason or f"The agent exited with status {status}."})
        self.done = True
        self._save()

    def _settle(self, status):
        """Last word on the exit status, once all output is read."""
        return status

    def stop(self):
        if self.process.poll() is not None:
            return
        self.stopped = True
        _end(self.process)

    def view(self, after=0):
        done = self.done  # Read first, so a finished job never loses its last events.
        return {"job": self.id, "session": self.session, "project": self.project,
                "events": self.events[max(0, after):], "done": done}


class OverflowRecovery:
    """Kilo reports a too-long conversation, compacts, answers, and still exits as failed.

    The report and the summary that follows it are held back until it is known whether an
    answer came. Events already shown are never taken back, so pollers keep their place.
    """

    def __init__(self, parse):
        self.inner = parse
        self.held = []
        self.recovered = False

    def parse(self, line):
        session, events = self.inner(line)
        shown = []
        for event in events:
            if not self.held and event["kind"] == "error" and too_long(0, event["text"]):
                self.held.append(event)
            elif len(self.held) == 1 and event["kind"] == "text":
                self.held.append(event)  # The compaction summary, not an answer.
            else:
                self.recovered = self.recovered or bool(self.held) and event["kind"] == "text"
                shown.append(event)
        return session, shown

    def settle(self, status):
        """``(events still to show, exit status)`` once the run has ended."""
        if not self.held:
            return [], status
        if self.recovered:
            return [], 0
        return list(reversed(self.held)), status


class CLIJob(Job):
    """An engine that answers in plain text, or in its own kind of event lines."""

    def __init__(self, agent, message, project, session, auto, model):
        command, stdin, env, self.folder = agent_cli.prepare(
            agent, session, message, model, auto, environment(agent))
        engine = agent_cli.engine_of(agent)
        parse = {"codex": agent_cli.parse_codex, "omp": agent_cli.parse_omp, "claude": parse_claude,
                 "kilo": lambda line: (lambda s, e: (s, [e] if e else []))(*parse_event(line))}.get(engine)
        self.plain = parse is None
        self.engine = engine
        if engine == "kilo":
            self.overflow = OverflowRecovery(parse)
            parse = self.overflow.parse
        super().__init__(command, message, project, session, env, parse, agent, stdin)

    def _settle(self, status):
        if self.engine == "codex" and status != 0 and "--skip-git-repo-check" in "".join(self.errors):
            self.errors = ["Codex only works outside a Git folder with auto-approve on. "
                           "Turn on Auto-approve (--auto), or choose a Git folder."]
        if self.engine != "kilo":
            return status
        events, status = self.overflow.settle(status)
        self.events.extend(events)
        return status

    def _read(self, message):
        try:
            if not self.plain:
                super()._read(message)
                return
            try:
                self.process.stdin.write(message)
                self.process.stdin.close()
            except OSError:
                pass
            text = ""
            for line in self.process.stdout:
                text = (text + line)[-200_000:]
            status = self.process.wait()
            self.process.stdout.close()
            if self.engine == "jcode":
                session, reply = agent_cli.parse_jcode(text)
                self.session, text = session or self.session, reply or text
            read = {"grok": agent_cli.parse_grok, "antigravity": agent_cli.parse_antigravity}.get(self.engine)
            parsed = read(text) if read else None
            if parsed:
                session, text, failed = parsed
                self.session = session or self.session
                status = status or int(failed)
            if self.engine == "crush":
                noted = re.search(r"(?m)^" + SESSION_NOTE + r"([\w-]+)\s*$", "".join(self.errors))
                if noted:
                    self.session = noted.group(1)
                    self.errors = ["".join(self.errors).replace(noted.group(0), "")]
            if text.strip():
                self.events.append({"kind": "text", "text": text.strip()[:MAX_TEXT]})
            if self.stopped:
                self.events.append({"kind": "error", "text": "Stopped."})
            elif status != 0 or not self.events:
                reason = "".join(self.errors).strip()[-600:]
                self.events.append({"kind": "error", "text": reason or f"The agent exited with status {status}."})
            self.done = True
            self._save()
        finally:
            if self.folder:
                shutil.rmtree(self.folder, ignore_errors=True)


class ACPJob(Job):
    """One message to an agent that speaks ACP."""

    def __init__(self, agent, message, project, session, auto):
        self.auto = auto
        self.buffer = ""
        self.calls = {}
        super().__init__([*agent_acp.command(agent)], message, project, session, environment(agent), agent=agent)

    def _add(self, event):
        if len(self.events) < MAX_EVENTS:
            self.events.append(event)

    def _flush(self, whole=True):
        """Hand over finished paragraphs, or everything."""
        cut = len(self.buffer) if whole else self.buffer.rfind("\n\n") + 1
        if cut > 0 and self.buffer[:cut].strip():
            self._add({"kind": "text", "text": self.buffer[:cut].strip()[:MAX_TEXT]})
        if cut > 0:
            self.buffer = self.buffer[cut:]

    def _update(self, row):
        kind = row.get("sessionUpdate")
        if kind == "agent_message_chunk":
            content = row.get("content")
            self.buffer += str(content.get("text") or "") if isinstance(content, dict) else ""
            self._flush(whole=False)
        elif kind in ("tool_call", "tool_call_update"):
            self._flush()
            call = self.calls.setdefault(row.get("toolCallId"), {})
            call.update({key: row[key] for key in ("title", "kind", "status", "rawInput") if row.get(key)})
            if call.get("status") in ("completed", "failed") and not call.get("shown"):
                call["shown"] = True
                line = _tool_line(call.get("kind"), {"input": call.get("rawInput")})
                line["detail"] = line["detail"] or str(call.get("title") or "")[:200]
                line["status"] = "error" if call["status"] == "failed" else "completed"
                self._add(line)

    def _refused(self, title):
        self._flush()
        self._add({"kind": "error", "text": f"Not allowed: {title}. Turn on Auto-approve to permit it."})

    def _read(self, message):
        link = agent_acp.Connection(self.process, allow=self.auto, on_refused=self._refused)
        try:
            capabilities = link.initialize()
            where = {"cwd": self.project, "mcpServers": []}
            if self.session:
                if not capabilities.get("loadSession"):
                    raise ValueError("This agent cannot reopen a session.")
                link.request("session/load", {"sessionId": self.session, **where})
            else:
                self.session = str(link.request("session/new", where).get("sessionId") or "")
            link.on_update = self._update  # Only now: loading replays the old conversation.
            link.request("session/prompt",
                         {"sessionId": self.session, "prompt": [{"type": "text", "text": message}]})
            self._flush()
        except ValueError as error:
            self._flush()
            self._add({"kind": "error", "text": "Stopped." if self.stopped else str(error)})
        finally:
            _end(self.process)
            self.process.wait()
            for pipe in (self.process.stdin, self.process.stdout):
                pipe.close()
            self.done = True
            self._save()


def send(agent, message, session="", project="", model="", auto=False):
    """Start work on ``message``; returns the job to poll."""
    if not isinstance(message, str) or not message.strip() or len(message) > MAX_MESSAGE:
        raise ValueError("Enter a message.")
    if agent_hub.depth() >= agent_hub.MAX_DEPTH:
        raise ValueError("Agents are already calling agents too deeply. Do this yourself.")
    session = session_id(session, agent)
    folder = _folder(project)
    other = agent_cli.known(agent)
    args = None
    if agent in AGENTS:
        args = command(agent, session, model, auto)
    elif not other:
        agent_acp.command(agent)  # Say what is wrong before anything is counted.
    with _lock:
        running = [record for record in agent_hub.runs() if not record.get("done")]
        if session and any(record.get("session") == session for record in running):
            raise ValueError("This session is still working on the previous message.")
        if len(running) >= agent_hub.MAX_RUNNING:
            raise ValueError(f"{len(running)} agents are already working. Wait for one to finish.")
        if session and any(row["id"] == session and row["working"] and row["agent"] == agent
                           for row in agent_hub.saved_sessions(environment, 50) if agent == "opencode"):
            raise ValueError("That session is busy in another window. Wait for it to finish.")
        if agent in AGENTS:
            job = Job(args, message, folder, session, environment(agent),
                      parse_claude if agent == "claude" else None, agent)
        elif other:
            job = CLIJob(agent, message, folder, session, auto, model)
        else:
            job = ACPJob(agent, message, folder, session, auto)
        _jobs[job.id] = job
        agent_hub.prune()
        for key in [key for key, old in _jobs.items() if old.done][:max(0, len(_jobs) - MAX_JOBS)]:
            del _jobs[key]
    return job.view()


def poll(identity, after=0):
    job = _jobs.get(str(identity))
    if job is None:
        raise ValueError("That work is no longer tracked. Reload the session to see its result.")
    return job.view(after)


def stop(identity):
    """Stop a task, whether this process runs it or another one does."""
    job = _jobs.get(str(identity))
    if job:
        job.stop()
        return {"stopped": True}
    return {"stopped": agent_hub.ask_to_stop(str(identity))}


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
        action.add_argument("--agent", default="opencode", help="see: codelaboon agent list")
        action.add_argument("--project", default="", help="project folder (default: here)")
        if name == "show":
            action.add_argument("session")
        if name == "send":
            action.add_argument("message", nargs="?", help="omit to read it from standard input")
            action.add_argument("--session", default="", help="omit to start a new session")
            action.add_argument("--model", default="")
            action.add_argument("--auto", action="store_true", help="approve what the agent's settings do not deny")
    actions.add_parser("list", help="list the agents you can use")
    checking = actions.add_parser("check", help="see which agents work: check [NAME ...]")
    checking.add_argument("names", nargs="*", help="omit to see what is installed without sending anything")
    checking.add_argument("--auto", action="store_true", help="needed for agents that never ask before acting")
    checking.add_argument("--timeout", type=int, default=180, help="seconds to wait for each")
    adding = actions.add_parser("add", help="add an ACP agent: add NAME -- command ...")
    adding.add_argument("name")
    adding.add_argument("command", nargs=argparse.REMAINDER)
    actions.add_parser("remove", help="remove an agent you added").add_argument("name")
    actions.add_parser("activity", help="what agents are doing now, in every project")
    actions.add_parser("mcp", help="serve these as tools to an MCP client (stdio)")
    actions.add_parser("connect", help="print the settings that give other apps these tools")
    actions.add_parser("stop", help="stop a running task").add_argument("run")
    args = parser.parse_args(argv)
    try:
        if args.action in ("mcp", "connect"):
            from codelaboon import agent_mcp
            if args.action == "mcp":
                return agent_mcp.serve()
            print(agent_mcp.connect_text())
            return 0
        if args.action == "activity":
            running = [record for record in agent_hub.runs() if not record.get("done")]
            for record in running:
                print(f"running  {record['run']}  {record['agent']}  {record['project']}  {record['task']}")
            for row in agent_hub.saved_sessions(environment):
                state = "working" if row["working"] else "idle"
                print(f"{state:8} {row['agent']}  {row['id']}  {row['project']}  {row['title']}")
            return 0
        if args.action == "stop":
            if agent_hub.ask_to_stop(args.run):
                return 0
            raise ValueError("That run is not working.")
        if args.action == "check":
            from codelaboon import agent_check
            return agent_check.report(args.names, args.auto, args.timeout)
        if args.action == "list":
            for name, label in agents().items():
                print(f"{name:14} {label}")
            return 0
        if args.action == "add":
            agent_acp.add(args.name, args.command[1:] if args.command[:1] == ["--"] else args.command,
                          [*AGENTS, *agent_cli.names()])
            print(f"Added {args.name}. It must speak the Agent Client Protocol on standard input and output.")
            return 0
        if args.action == "remove":
            if agent_acp.remove(args.name):
                return 0
            raise ValueError("No agent you added has that name.")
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
            if args.agent in AGENTS:  # ACP agents are told the folder instead.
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
        if view['session']:
            print(f"Session: {view['session']}", file=sys.stderr)
        return 1 if failed else 0
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        stop_all()
        return 130
