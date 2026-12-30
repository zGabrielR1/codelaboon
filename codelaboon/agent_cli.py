"""Call the engines that have a one-shot command line.

Two kinds of name: ``codex`` runs your own installation with your own account,
and ``codelaboon-codex`` runs it through Codelaboon, on Codelaboon's providers.
Most of these follow each engine's headless options as this project already uses
them; several have not been run against the real program.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from codelaboon import engine_tasks

OWN = ("codex", "crush", "omp", "hermes", "grok", "devin")
LAUNCHED = ("claude", "codex", "crush", "kilo", "jcode", "omp", "antigravity", "hermes", "grok")
# Run headless, these act without asking, so only the person may start them that way.
NO_PROMPTS = ("crush", "hermes", "omp", "jcode")
RESUMES = ("codex", "omp", "claude", "kilo", "jcode", "crush", "grok", "antigravity")
PREFIX = "codelaboon-"
_ARGUMENT_PROMPT = ("crush", "hermes", "grok", "omp", "antigravity", "jcode")
_LIMIT = 30_000  # Windows limits how long a command line can be.


def engine_of(name):
    return name[len(PREFIX):] if name.startswith(PREFIX) else name


def known(name):
    return name in OWN or (name.startswith(PREFIX) and engine_of(name) in LAUNCHED)


def names():
    return [*OWN, *(PREFIX + engine for engine in LAUNCHED)]


def find(engine):
    """The engine's program on this computer, or None."""
    try:
        if engine == "devin":
            from codelaboon.account_engines import executable
            return executable()
        program = "agy" if engine == "antigravity" else engine
        found = shutil.which(program)
        if found:
            return found
        from codelaboon.external_engines import existing_binary, managed_executable
        found = managed_executable(engine)
        if not found and engine in ("omp", "hermes", "grok", "antigravity"):
            found = existing_binary(engine)
        return str(found) if found else None
    except (ValueError, OSError, RuntimeError):
        return None


def available():
    """``{name: label}`` for the engines that can be started here."""
    found = {}
    for name in names():
        engine = engine_of(name)
        if find(engine):
            label = engine_tasks.NAMES[engine]
            found[name] = (f"{label} with Codelaboon's models" if name.startswith(PREFIX)
                           else f"{label} (your setup)")
    return found


def _arguments(engine, launched, session, message, model, auto, folder):
    """The engine's own arguments, and the text to give it on standard input."""
    if engine == "codex":
        args = ["exec", "--json", *(["--dangerously-bypass-approvals-and-sandbox"] if auto else []),
                *(["--model", model] if model and not launched else []),
                *(["resume", session] if session else []), "-"]
        return args, message
    if engine == "claude":
        return ["-p", "--output-format", "stream-json", "--verbose",
                *(["--resume", session] if session else [])], message
    if engine == "kilo":
        return ["run", "--format", "json", *(["--session", session] if session else []),
                *(["--auto"] if auto else [])], message
    if engine == "devin":
        task = Path(folder) / "task.md"
        task.write_text(message, encoding="utf-8")
        chosen = model.removeprefix("devin/")
        return ["--print", "--prompt-file", str(task),
                *(["--model", chosen] if chosen and chosen != "account-default" else []),
                *(["--permission-mode", "dangerous"] if auto else [])], ""
    # The rest take the prompt as an argument. It must never be read as an option.
    text = " " + message if message.startswith("-") else message
    if engine == "omp":
        return ["--print", "--mode", "json", *(["--resume", session] if session else []),
                *(["--model", model] if model and not launched else []), text], ""
    if engine == "crush":
        return ["run", "--quiet", *(["--session", session] if session else []), text], ""
    if engine == "hermes":
        return ["-z", text], ""
    if engine == "grok":
        return ["-p", text, "--no-auto-update", "--output-format", "json",
                *(["--resume", session] if session else []),
                *(["--always-approve"] if auto and not launched else []),
                *(["-m", model] if model and not launched else [])], ""
    if engine == "antigravity":
        # Without a chosen model this is agy on its own sign-in, so it is told here too.
        return ["--output-format", "json", *(["--conversation", session] if session else []),
                *(["--dangerously-skip-permissions"] if auto else []), "-p", text], ""
    return [*(["--resume", session] if session else []), "run", "--json", text], ""  # jcode


def parse_jcode(output):
    """``(session, reply)`` from ``jcode run --json``, or ``("", "")`` for anything else."""
    try:
        data = json.loads(output[output.index("{"):output.rindex("}") + 1])
        return str(data.get("session_id") or ""), str(data.get("text") or "").strip()
    except (ValueError, AttributeError):
        return "", ""


def parse_grok(output):
    """``(session, reply, failed)`` from Grok's JSON result, or None for anything else."""
    try:
        data = json.loads(output[output.index("{"):output.rindex("}") + 1])
        if data.get("type") == "error":
            return "", "", True
        return str(data["sessionId"]), str(data.get("text") or "").strip(), bool(data.get("is_error"))
    except (ValueError, KeyError, AttributeError):
        return None


def parse_antigravity(output):
    """``(conversation, reply, failed)`` from agy's JSON result, or None for anything else."""
    try:
        data = json.loads(output[output.index("{"):output.rindex("}") + 1])
        return str(data["conversation_id"]), str(data.get("response") or "").strip(), data.get("status") != "SUCCESS"
    except (ValueError, KeyError, AttributeError):
        return None


def prepare(name, session, message, model, auto, environment):
    """``(command, standard input, environment, temporary folder or None)``."""
    engine, launched = engine_of(name), name.startswith(PREFIX)
    label = engine_tasks.NAMES[engine]
    if engine in NO_PROMPTS and not auto:
        raise ValueError(f"{label} runs without asking before it acts. Turn on auto-approve to use it.")
    # Crush does not say which session it used; only Codelaboon's can be looked up.
    if session and (engine not in RESUMES or (engine == "crush" and not launched)):
        raise ValueError(f"{label} cannot continue a session here. Leave the session empty.")
    binary = find(engine)
    if not binary:
        raise ValueError(f"{label} is not installed.")
    if engine in _ARGUMENT_PROMPT:
        if str(binary).lower().endswith((".cmd", ".bat")):
            raise ValueError(f"{label} is installed as a script that cannot safely be given a prompt. "
                             "Install its program, or use another agent.")
        if len(message) > _LIMIT:
            raise ValueError(f"The message is too long for {label}.")
    folder = tempfile.mkdtemp(prefix="codelaboon-agent-") if engine == "devin" else None
    model = model.removeprefix("codelaboon/")
    args, stdin = _arguments(engine, launched, session, message, model, auto, folder)
    env = dict(environment)
    if not launched:
        return [binary, *args], stdin, env, folder
    env["CODELABOON_HEADLESS_TASK"] = "1"
    env["CODELABOON_WORK_PERMISSIONS"] = "full" if auto else "default"
    if model:
        env["CODELABOON_TASK_MODEL"] = env["CODELABOON_TASK_CHAT_MODEL"] = model
    else:
        env.pop("CODELABOON_TASK_MODEL", None)
        env.pop("CODELABOON_TASK_CHAT_MODEL", None)
    # -P: a project folder must not be able to replace Codelaboon's modules.
    return ([sys.executable, "-P", "-m", "codelaboon", "tui", "--engine", engine, "--", *args],
            stdin, env, folder)


def _tool(name, detail="", status=""):
    return {"kind": "tool", "name": str(name or "tool")[:60], "detail": str(detail or "").split("\n")[0][:200],
            "status": str(status or "")[:20]}


def parse_codex(line):
    try:
        event = json.loads(line)
        kind = event["type"]
    except (ValueError, KeyError, TypeError):
        return "", []
    if kind == "thread.started":
        return str(event.get("thread_id") or ""), []
    item = event.get("item") if isinstance(event.get("item"), dict) else {}
    if kind == "item.completed":
        what = item.get("type")
        if what == "agent_message":
            return "", [{"kind": "text", "text": str(item.get("text") or "")}]
        if what == "command_execution":
            return "", [_tool("shell", item.get("command"), item.get("status"))]
        if what == "mcp_tool_call":
            return "", [_tool(f"{item.get('server')}_{item.get('tool')}", "", item.get("status"))]
        if what == "file_change":
            paths = ", ".join(str(change.get("path")) for change in item.get("changes") or []
                              if isinstance(change, dict))
            return "", [_tool("edit", paths, item.get("status"))]
    if kind in ("error", "turn.failed"):
        error = event.get("error") if isinstance(event.get("error"), dict) else event
        return "", [{"kind": "error", "text": str(error.get("message") or "Codex reported a failure.")}]
    return "", []


def parse_omp(line):
    try:
        event = json.loads(line)
        kind = event["type"]
    except (ValueError, KeyError, TypeError):
        return "", []
    if kind == "session":
        return str(event.get("id") or ""), []
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    if kind != "message_end" or message.get("role") != "assistant":
        return "", []
    events = []
    for part in message.get("content") or []:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and part.get("text"):
            events.append({"kind": "text", "text": str(part["text"])})
        elif part.get("type") == "toolCall":
            events.append(_tool(part.get("name")))
    if message.get("stopReason") == "error":
        events.append({"kind": "error", "text": str(message.get("errorMessage") or "OMP reported a failure.")})
    return "", events
