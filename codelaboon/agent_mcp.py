"""Tools that let one agent find, read and call other agents (an MCP server on stdio).

Any MCP client can use it, whether or not Codelaboon launched it:
``codelaboon agent mcp``. ``codelaboon agent connect`` prints the settings.
"""

import atexit
import json
import os
import shlex
import sys
import threading
import time

from codelaboon import __version__, agent_hub
from codelaboon import agent_sessions as sessions

NAME = "codelaboon-agents"
MAX_WAIT = 600
ARGS = ["-P", "-m", "codelaboon", "agent", "mcp"]

_AGENT = {"type": "string", "description": "Agent name from agents_list, such as opencode, claude or kilo"}
_PROJECT = {"type": "string", "description": "Absolute path of the project folder"}
_WAIT = {"type": "integer", "description": "Seconds to wait for it to finish (default 45, at most 600)"}


def _tool(name, description, properties, required=()):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties, "required": list(required)}}


TOOLS = [
    _tool("agents_list", "List the coding agents you can call.", {}),
    _tool("agents_activity",
          "What other agents are doing now: work handed out through Codelaboon, and recent sessions "
          "in every project (working=true means one is busy). Check before editing files others may be editing.",
          {"project": _PROJECT}),
    _tool("sessions_list", "List an agent's sessions in one project.", {"agent": _AGENT, "project": _PROJECT},
          ["agent", "project"]),
    _tool("session_read", "Read what was asked and done in an agent's session.",
          {"agent": _AGENT, "session": {"type": "string"}, "project": _PROJECT,
           "last": {"type": "integer", "description": "How many messages from the end (default 10)"}},
          ["agent", "session"]),
    _tool("agent_send",
          "Give another agent work in a project, in a new session or an existing one. It has not seen your "
          "conversation, so say everything it needs. Returns its reply, or a run ID if it is still working. "
          "Check its result yourself before relying on it.",
          {"agent": _AGENT, "message": {"type": "string"}, "project": _PROJECT,
           "session": {"type": "string", "description": "Omit to start a new session"}, "wait_seconds": _WAIT,
           "model": {"type": "string", "description": "For codelaboon agents only: provider/model; omit for free"}},
          ["agent", "message"]),
    _tool("run_status", "Progress and reply of work another agent is doing.",
          {"run": {"type": "string"}, "wait_seconds": _WAIT}, ["run"]),
    _tool("run_stop", "Stop work that was handed to an agent.", {"run": {"type": "string"}}, ["run"]),
]


def _seconds(value):
    try:
        return max(0, min(MAX_WAIT, int(45 if value is None else value)))
    except (TypeError, ValueError):
        return 45


def _report(record):
    lines = [event["text"] if event["kind"] == "text"
             else f"> {event['name']} {event['detail']}".rstrip() if event["kind"] == "tool"
             else f"Error: {event['text']}" for event in record.get("events") or []]
    state = ("lost: the process running it ended" if record.get("lost")
             else "finished" if record.get("done") else "still working; call run_status with this run ID")
    return (f"run: {record['run']}\nagent: {record.get('agent')}\nsession: {record.get('session') or '(starting)'}\n"
            f"project: {record.get('project')}\nstate: {state}\n\n" + "\n".join(lines))


def _wait(identity, seconds):
    deadline = time.monotonic() + seconds
    while True:
        record = agent_hub.run(identity)
        if record is None:
            raise ValueError("There is no run with that ID.")
        if record.get("done") or time.monotonic() >= deadline:
            return _report(record)
        time.sleep(0.5)


def call(name, given):
    """Run one tool and return its text."""
    if name == "agents_list":
        return "\n".join(f"{agent}: {label}" for agent, label in sessions.agents().items())
    if name == "agents_activity":
        project = str(given.get("project") or "")
        running = [r for r in agent_hub.runs() if not r.get("done")]
        found = agent_hub.saved_sessions(sessions.environment, 15, project)
        return json.dumps({
            "running": [{k: r.get(k) for k in ("run", "agent", "session", "project", "task")} for r in running],
            "recent_sessions": [{**row, "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated"]))}
                                for row in found]}, indent=1)
    if name == "sessions_list":
        return json.dumps(sessions.sessions(str(given.get("agent")), str(given.get("project") or "")), indent=1)
    if name == "session_read":
        found = sessions.history(str(given.get("agent")), str(given.get("session") or ""),
                                 str(given.get("project") or ""))
        last = max(1, min(50, int(given.get("last") or 10)))
        body = "\n\n".join(f"[{row['role']}]\n{row['content']}" for row in found["messages"][-last:])
        return f"{found['title']} ({found['session']}) in {found['project']}\n\n{body}"[-60_000:]
    if name == "agent_send":
        agent, session = str(given.get("agent")), str(given.get("session") or "")
        project = str(given.get("project") or "")
        if session and not project and agent in sessions.AGENTS:
            project = sessions.history(agent, session, os.getcwd())["project"]
        # Only the person, in this server's settings, can let called agents skip their prompts.
        auto = os.environ.get("CODELABOON_AGENT_AUTO") == "1"
        view = sessions.send(agent, given.get("message"), session, project,
                             str(given.get("model") or ""), auto=auto)
        return _wait(view["job"], _seconds(given.get("wait_seconds")))
    if name == "run_status":
        return _wait(str(given.get("run")), _seconds(given.get("wait_seconds")))
    if name == "run_stop":
        stopped = agent_hub.ask_to_stop(str(given.get("run")))
        return "Stopping it." if stopped else "That run is not working."
    raise ValueError("Unknown tool")


def handle(request):
    """The reply to one JSON-RPC message, or None when it needs none."""
    method, number = request.get("method"), request.get("id")
    if number is None:
        return None
    params = request.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion") or "2025-06-18",
                  "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": __version__}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text, failed = call(params.get("name"), params.get("arguments") or {}), False
        except (ValueError, OSError, KeyError, TypeError) as error:
            text, failed = str(error), True
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": number, "error": {"code": -32601, "message": "Unknown method"}}
    return {"jsonrpc": "2.0", "id": number, "result": result}


def serve(source=None, sink=None):
    source = source or sys.stdin.buffer
    sink = sink or sys.stdout.buffer
    atexit.register(sessions.stop_all)  # Work does not outlive the client that asked for it.
    writing = threading.Lock()
    calls = []

    def answer(request):
        reply = handle(request)
        if reply:
            with writing:
                try:
                    sink.write((json.dumps(reply) + "\n").encode())
                    sink.flush()
                except (OSError, ValueError):
                    pass  # The client has gone.

    for line in source:
        try:
            request = json.loads(line)
        except ValueError:
            continue
        if not isinstance(request, dict):
            continue
        if request.get("method") != "tools/call":
            answer(request)
            continue
        # A call can wait minutes for another agent; the others must not queue behind it.
        calls = [thread for thread in calls if thread.is_alive()]
        calls.append(threading.Thread(target=answer, args=(request,), daemon=True))
        calls[-1].start()
    for thread in calls:
        thread.join(5)
    return 0


def enabled(profile="coding", local_only=False):
    """Engines Codelaboon launches get these tools in the coding profile, unless switched off."""
    from codelaboon import settings
    return profile == "coding" and not local_only and settings.load()["agent_tools"]


def stdio():
    return {"command": sys.executable, "args": list(ARGS)}


def configure_opencode(config, profile, local_only):
    if enabled(profile, local_only):
        config.setdefault("mcp", {})[NAME] = {"type": "local", "command": [sys.executable, *ARGS]}


def crush_line():
    command, *arguments = [sys.executable, *ARGS]
    return shlex.join(["mcp", "add", NAME, "--type", "stdio", "--command", command,
                       *[part for argument in arguments for part in ("--args", argument)]])


def write_mcp_json(path, profile, local_only):
    """Add or remove these tools in an ``mcpServers`` file, keeping the other servers."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        servers = data["mcpServers"]
    except FileNotFoundError:
        data, servers = {}, {}
    except (OSError, ValueError, KeyError, TypeError):
        return  # Not a file this code wrote or understands: leave it.
    if not isinstance(servers, dict):
        return
    if enabled(profile, local_only):
        servers[NAME] = stdio()
    elif servers.pop(NAME, None) is None:
        return
    path.write_text(json.dumps({**data, "mcpServers": servers}, indent=2), encoding="utf-8")


def write_hermes_yaml(path, profile, local_only):
    """Keep a marked block in Codelaboon's private Hermes settings."""
    begin, end = "# codelaboon-agents:start", "# codelaboon-agents:end"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if begin in text and end in text:
        text = text[:text.index(begin)] + text[text.index(end) + len(end):].lstrip("\n")
    from codelaboon.mcp_servers import hermes_lines
    entries = hermes_lines(profile, local_only)
    if enabled(profile, local_only):
        server = stdio()
        entries += [f"  {NAME}:", f"    command: {json.dumps(server['command'])}",
                    f"    args: {json.dumps(server['args'])}"]
    # A second "mcp_servers" key would replace the one already there.
    if entries and not any(line.startswith("mcp_servers:") for line in text.splitlines()):
        text = "\n".join([text.rstrip("\n"), begin, "mcp_servers:", *entries, end, ""])
    path.write_text(text, encoding="utf-8")


def grok_toml(profile, local_only):
    if not enabled(profile, local_only):
        return ""
    server = stdio()
    return (f"\n[mcp_servers.{NAME}]\ncommand = {json.dumps(server['command'])}\n"
            f"args = {json.dumps(server['args'])}\n")


def connect_text():
    """Settings for MCP clients Codelaboon did not launch."""
    command = [sys.executable, *ARGS]
    quoted = " ".join(json.dumps(part) if " " in part or "\\" in part else part for part in command)
    opencode = {"mcp": {NAME: {"type": "local", "command": command}}}
    generic = {"mcpServers": {NAME: stdio()}}
    return "\n".join((
        "Claude Code:", f"  claude mcp add --scope user {NAME} -- {quoted}", "",
        "OpenCode (~/.config/opencode/opencode.json) and Kilo:", json.dumps(opencode, indent=2), "",
        "Codex (~/.codex/config.toml):", f"[mcp_servers.{NAME}]",
        f"command = {json.dumps(command[0])}", f"args = {json.dumps(command[1:])}", "",
        "Most other clients:", json.dumps(generic, indent=2), "",
        "Agents you call keep their own permission settings. To let them act without asking, add",
        "CODELABOON_AGENT_AUTO=1 to this server's environment."))
