"""Turn API-shaped conversations into chat-page text and back again.

A chat website only understands text, while engines speak in roles and tool
calls.  Tools are described in the prompt; the model asks for one by writing a
JSON object with the ``codelaboon_call`` key, which is converted back into a
normal ``tool_calls`` entry.  The engine executes it under its own permissions.
"""

import json
import secrets
import time

from requests import Response

CALL_KEY = "codelaboon_call"
MAX_TOOL_TEXT = 60_000


def content_text(content, label):
    if content is None:
        return ""
    if isinstance(content, list):
        if any(not isinstance(part, dict) or part.get("type") != "text" for part in content):
            raise ValueError(f"{label} browser chat accepts text input only.")
        return "\n".join(part.get("text", "") for part in content)
    if not isinstance(content, str):
        raise ValueError(f"{label} browser chat supports text messages only.")
    return content


def _call_json(call):
    function = call.get("function") or {}
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            pass
    return json.dumps({CALL_KEY: {"name": function.get("name"), "arguments": arguments}},
                      ensure_ascii=False, sort_keys=True)


def normalize(messages, label):
    """Validate engine messages and flatten them to ``{role, content}`` text rows."""
    rows, names = [], {}
    for message in messages:
        role = message.get("role")
        if role == "developer":
            role = "system"
        text = content_text(message.get("content"), label)
        if role == "assistant":
            calls = list(message.get("tool_calls") or [])
            if message.get("function_call"):
                calls.append({"function": message["function_call"]})
            for call in calls:
                names[call.get("id")] = (call.get("function") or {}).get("name")
            if calls:
                text = "\n".join(filter(None, [text, *(_call_json(call) for call in calls)]))
        elif role in ("tool", "function"):
            name = message.get("name") or names.get(message.get("tool_call_id")) or "tool"
            if len(text) > MAX_TOOL_TEXT:
                half = MAX_TOOL_TEXT // 2
                text = text[:half] + "\n[output shortened]\n" + text[-half:]
            role, text = "tool", f"[{name} result]\n{text}"
        elif role not in ("system", "user"):
            raise ValueError(f"{label} browser chat supports text messages only.")
        rows.append({"role": role, "content": text})
    return rows


def function_tools(tools):
    result = []
    for tool in tools or []:
        function = tool.get("function") if isinstance(tool, dict) else None
        if isinstance(function, dict) and function.get("name"):
            result.append(function)
    return result


def reminder(*, required=False, continuing=False):
    """Closing lines for a message that offers tools; chat sites otherwise refuse to use them."""
    if continuing:
        return "\n\n(For another action, reply with a codelaboon_call text block. When the task is complete, answer normally.)"
    text = ("\n\n---\nTo act, reply with only a code block holding the tool call:\n"
            "```text\n{\"" + CALL_KEY + "\": {\"name\": \"TOOL_NAME\", \"arguments\": {}}}\n```\n"
            "You do have the tools listed for this chat: a program reads your reply, runs the call and sends you "
            "the result. Do not say you lack access or ask the person to run anything.")
    return text if required else text + " When the task is complete, answer normally."


OMITTED = "\n\n[Middle of this message omitted to fit the chat. Re-read files if you need details.]\n\n"


def shorten(text, limit, *, keep=0):
    """Cut the middle of ``text`` to ``limit``, never cutting the first ``keep`` characters."""
    if len(text) <= limit:
        return text
    room = max(limit - len(OMITTED), 0)
    head = min(max(keep, room // 3), room)
    # The end holds the current task or result, so it gets the larger share.
    return text[:head] + OMITTED + (text[-(room - head):] if room > head else "")


def _tool_row(function, detail):
    parameters = function.get("parameters") or {}
    description = str(function.get("description") or "")[:600 if detail == 2 else 120]
    if detail < 2:
        required = set(parameters.get("required") or [])
        parameters = {name: str((spec or {}).get("type") or "any") + ("" if name in required else "?")
                      for name, spec in (parameters.get("properties") or {}).items()}
    row = {"name": function["name"], "description": description, "parameters": parameters}
    if not detail:
        del row["description"]
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def tool_instructions(tools, *, required=None, budget=None):
    """Describe the tools, in less detail when the full schemas exceed ``budget``."""
    for detail in (2, 1, 0):
        rows = [_tool_row(function, detail) for function in tools]
        if budget is None or sum(map(len, rows)) <= budget:
            break
    rule = (f"You must call the tool {required} now." if required and required != "required"
            else "You must call a tool now." if required else
            "When the task is complete, reply normally without any tool call.")
    return (
        "You are running as an agent. You cannot touch files, commands or the network yourself; "
        "the program reading your reply runs tools for you.\n"
        "To call a tool, write one code block containing only this JSON (one block per call):\n"
        "```text\n{\"" + CALL_KEY + "\": {\"name\": \"TOOL_NAME\", \"arguments\": {}}}\n```\n"
        "Stop after your tool calls and wait for the results. Never invent a result. " + rule +
        "\nAvailable tools:\n" + "\n".join(rows)
    )


def render(rows, *, continuing=False):
    """Text to type into the page. ``continuing`` sends only the newest rows."""
    if len(rows) == 1 and rows[0]["role"] in ("user", "tool"):
        return rows[0]["content"]
    if continuing:
        return "\n\n".join(row["content"] if row["role"] in ("user", "tool")
                           else f"{row['role']}:\n{row['content']}" for row in rows)
    return "\n\n".join(f"{row['role']}:\n{row['content']}" for row in rows)


def parse_tool_calls(text, allowed):
    """Split a reply into prose and tool calls. Only offered tool names count."""
    decoder = json.JSONDecoder()
    calls, spans, position = [], [], 0
    while True:
        key = text.find('"' + CALL_KEY + '"', position)
        if key < 0:
            break
        start = text.rfind("{", 0, key)
        if start < 0:
            position = key + 1
            continue
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            position = key + 1
            continue
        position = end
        call = value.get(CALL_KEY) if isinstance(value, dict) else None
        if not isinstance(call, dict) or call.get("name") not in allowed:
            continue
        arguments = call.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                continue
        if not isinstance(arguments, dict):
            continue
        calls.append({
            "id": "call_" + secrets.token_hex(12), "type": "function",
            "function": {"name": call["name"], "arguments": json.dumps(arguments, ensure_ascii=False)},
        })
        spans.append((start, end))
    for start, end in reversed(spans):
        before, after = text[:start].rstrip(), text[end:].lstrip()
        # Drop the code fence (and a rendered "json" label) around a removed call.
        for opening in ("```json", "```text", "```", "\njson", "\nJSON", "\nPlaintext"):
            if before.endswith(opening):
                before = before[: -len(opening)].rstrip()
        if before.strip().lower() in ("json", "plaintext", "text"):
            before = ""
        if after.startswith("```"):
            after = after[3:].lstrip()
        text = "\n".join(filter(None, [before, after]))
    return text.strip(), calls


def completion_response(body, text, calls=()):
    """An OpenAI Chat Completions response (JSON or SSE) for the engine gateway."""
    calls = list(calls)
    finish = "tool_calls" if calls else "stop"
    response = Response()
    response.status_code = 200
    response.encoding = "utf-8"
    response.codelaboon_google_oauth = False
    metadata = {"id": "chatcmpl-" + secrets.token_hex(12), "created": int(time.time()),
                "model": body["model"]}
    message = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
        message["content"] = text or None
    if body.get("stream"):
        response.headers["Content-Type"] = "text/event-stream"
        chunk = dict(metadata, object="chat.completion.chunk")
        delta = dict(message)
        if calls:
            delta["tool_calls"] = [dict(call, index=index) for index, call in enumerate(calls)]
        events = (
            dict(chunk, choices=[{"index": 0, "delta": delta, "finish_reason": None}]),
            dict(chunk, choices=[{"index": 0, "delta": {}, "finish_reason": finish}]),
        )
        wire = "".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n"
    else:
        response.headers["Content-Type"] = "application/json"
        wire = json.dumps(dict(metadata, object="chat.completion",
                               choices=[{"index": 0, "message": message, "finish_reason": finish}]))
    response._content = wire.encode("utf-8")
    response._content_consumed = True
    return response
