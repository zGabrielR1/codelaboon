"""Run desktop AI apps on Codelaboon's models, the way engines do.

``launch`` writes the app's own settings (keeping a copy of what was there),
starts the loopback gateway in the background and opens the app; ``restore``
puts the settings back and stops that gateway.  No app is patched.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import uuid
import webbrowser

from codelaboon.command_line import port_number
from codelaboon.paths import config_dir
from codelaboon.proxy import credential, desktop_models

PORT = 8766


def _roots():
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    return local, Path("/Applications")


def _found(*patterns):
    for root, pattern in patterns:
        try:
            match = next(iter(sorted(root.glob(pattern))), None)
        except OSError:
            continue
        if match:
            return str(match)
    return ""


def installed(app):
    local, applications = _roots()
    if app == "claude-desktop":
        return _found((local, "AnthropicClaude/claude.exe"), (local, "Packages/Claude_*"),
                      (applications, "Claude.app"))
    if app == "codex":
        return _found((local, "Packages/OpenAI.Codex_*"), (local, "Programs/Codex/Codex.exe"),
                      (applications, "Codex.app")) or shutil.which("codex") or ""
    if app == "vscode":
        return shutil.which("code") or _found((local, "Programs/Microsoft VS Code/Code.exe"),
                                              (applications, "Visual Studio Code.app"))
    if app == "antigravity":
        return _found((local, "Programs/Antigravity/Antigravity.exe"), (applications, "Antigravity.app"))
    return ""


def profile(app, model="free", port=PORT):
    base = f"http://127.0.0.1:{port}"
    key = "the key printed by: codelaboon proxy --show-token"
    start = f"codelaboon proxy --port {port} --model {model}"
    if app == "claude-desktop":
        return {"mode": "api-base-url", "start": start, "steps": [
            "Help > Troubleshooting > Enable Developer Mode.",
            "Developer > Configure Third-Party Inference, choose Gateway, static API key, Bearer.",
            f"Base URL {base} and {key}.",
            "Models: " + json.dumps(desktop_models(model)["inferenceModels"])]}
    if app == "codex":
        return {"mode": "api-base-url", "start": start, "steps": [
            f"Set CODELABOON_PROXY_KEY to {key}.",
            "Add to ~/.codex/config.toml (the two top lines go before any [section]):",
            f'model_provider = "codelaboon"\nmodel = "{model}"\n\n[model_providers.codelaboon]\n'
            f'name = "Codelaboon"\nbase_url = "{base}/v1"\nwire_api = "responses"\n'
            'env_key = "CODELABOON_PROXY_KEY"',
            "Restart Codex."]}
    if app == "vscode":
        return {"mode": "api-base-url", "start": start, "steps": [
            "Codelaboon's own connector for Claude Code: codelaboon ide --help",
            f"Extensions with an OpenAI-compatible option (Cline, Continue, Roo): base URL {base}/v1, "
            f"model {model}, and {key}."]}
    if app == "antigravity":
        return {"mode": "unsupported", "start": "", "steps": [
            "Antigravity has no documented setting for a custom model endpoint. "
            "Use the engine instead: codelaboon tui --engine antigravity"]}
    raise ValueError("Unknown app")


APPS = {"claude-desktop": "Claude desktop", "codex": "Codex", "vscode": "VS Code extensions",
        "antigravity": "Antigravity"}


MANAGED = ("claude-desktop", "codex")
CODEX_TOP = ("model", "model_provider")
INSTALL = {
    "codex": {"win32": ["winget", "install", "--id", "9PLM9XGG6VKS", "-s", "msstore"],
              "url": "https://learn.chatgpt.com/docs/app"},
    "claude-desktop": {"url": "https://claude.com/docs/third-party/claude-desktop/installation"},
}


def _state_path(app):
    return config_dir() / f"desktop-app-{app}.json"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".codelaboon.tmp")
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)
    os.replace(pending, path)


def _read(path):
    try:
        return path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        return None


def codex_config_path():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def claude_library():
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        raise ValueError("Claude Desktop on Linux is configured by an administrator file; use connect instead.")
    return base / "Claude-3p" / "configLibrary"


def _split_codex(text):
    """Separate top-level lines from tables, dropping any Codelaboon provider table."""
    lines = text.splitlines()
    first = next((index for index, line in enumerate(lines) if line.lstrip().startswith("[")), len(lines))
    tables, ours = [], False
    for line in lines[first:]:
        if line.lstrip().startswith("["):
            ours = line.strip().startswith(("[model_providers.codelaboon]", "[model_providers.codelaboon."))
        if not ours:
            tables.append(line)
    return lines[:first], tables


def _is_key(line, names):
    return line.split("=", 1)[0].strip().strip('"') in names and "=" in line


def _codex_document(top, tables, block):
    text = "\n".join([*top, *tables]).strip("\n")
    text = (text + "\n" if text else "") + block
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise ValueError("The Codex configuration has a layout this cannot edit safely; "
                         "use: codelaboon desktop-apps connect codex") from None
    return text


def _setup_codex(model, port, token):
    path = codex_config_path()
    original = _read(path)
    try:
        tomllib.loads(original or "")
    except tomllib.TOMLDecodeError:
        raise ValueError(f"{path} is not valid TOML; fix it first.") from None
    top, tables = _split_codex(original or "")
    previous = [line for line in top if _is_key(line, CODEX_TOP)]
    top = [line for line in top if not _is_key(line, CODEX_TOP)]
    ours = [f"model = {json.dumps(model)}", 'model_provider = "codelaboon"']
    block = ("\n[model_providers.codelaboon]\n"
             'name = "Codelaboon"\n'
             f'base_url = "http://127.0.0.1:{port}/v1"\n'
             'wire_api = "responses"\n'
             f'http_headers = {{ Authorization = {json.dumps("Bearer " + token)} }}\n')
    document = _codex_document(ours + top, tables, block)
    state = _state(("codex")) or {"previous": previous, "existed": original is not None}
    if original is not None and not _state("codex"):
        _write(path.with_name("config.toml.before-codelaboon"), original)
    _write(path, document)
    _write(_state_path("codex"), json.dumps(state))
    return str(path)


def _restore_codex(state):
    path = codex_config_path()
    top, tables = _split_codex(_read(path) or "")
    # Keep whatever was changed since; only take our own entries back out.
    top = [line for line in top if not _is_key(line, CODEX_TOP)]
    document = _codex_document(state.get("previous", []) + top, tables, "")
    if not state.get("existed") and not document.strip():
        path.unlink(missing_ok=True)
    else:
        _write(path, document)
    return str(path)


def _claude_meta(library):
    text = _read(library / "_meta.json")
    if text is None:
        return {"appliedId": None, "entries": []}
    try:
        meta = json.loads(text)
        if not isinstance(meta, dict) or not isinstance(meta.get("entries", []), list):
            raise ValueError
    except ValueError:
        raise ValueError("Claude's saved configurations have an unexpected layout; "
                         "use: codelaboon desktop-apps connect claude-desktop") from None
    return meta


def _setup_claude(model, port, token, models):
    library = claude_library()
    meta = _claude_meta(library)
    state = _state("claude-desktop") or {"applied": meta.get("appliedId"), "id": str(uuid.uuid4())}
    names = list(dict.fromkeys([model, *models]))
    settings = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": f"http://127.0.0.1:{port}",
        "inferenceGatewayApiKey": token,
        "inferenceGatewayAuthScheme": "bearer",
        "modelDiscoveryEnabled": False,
        "inferenceModels": [row for name in names for row in desktop_models(name)["inferenceModels"]],
    }
    entries = [row for row in meta.get("entries", []) if row.get("id") != state["id"]]
    meta.update(appliedId=state["id"], entries=entries + [{"id": state["id"], "name": "Codelaboon"}])
    _write(library / (state["id"] + ".json"), json.dumps(settings, indent=2))
    _write(library / "_meta.json", json.dumps(meta, indent=2))
    _write(_state_path("claude-desktop"), json.dumps(state))
    return str(library)


def _restore_claude(state):
    library = claude_library()
    meta = _claude_meta(library)
    meta["entries"] = [row for row in meta.get("entries", []) if row.get("id") != state["id"]]
    if meta.get("appliedId") == state["id"]:
        meta["appliedId"] = state.get("applied")
    _write(library / "_meta.json", json.dumps(meta, indent=2))
    (library / (state["id"] + ".json")).unlink(missing_ok=True)
    return str(library)


def _state(app):
    try:
        return json.loads(_state_path(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def configured(app):
    return _state_path(app).is_file()


def setup(app, model="free", port=PORT, models=()):
    """Point the app at the gateway.  Returns the file or folder written."""
    if app not in MANAGED:
        raise ValueError("Automatic setup covers: " + ", ".join(MANAGED))
    for name in (model, *models):
        if not name or any(ord(c) < 33 for c in name) or (name != "free" and "/" not in name):
            raise ValueError("Choose free or PROVIDER/MODEL")
    token = credential(config_dir() / "proxy.token")
    if app == "codex":
        return _setup_codex(model, port, token)
    return _setup_claude(model, port, token, models)


def restore(app):
    state = _state(app)
    if not state:
        raise ValueError("Codelaboon has not changed this app's settings.")
    target = _restore_codex(state) if app == "codex" else _restore_claude(state)
    _state_path(app).unlink(missing_ok=True)
    if not any(configured(name) for name in MANAGED):
        stop_gateway()
    return target


def open_app(app):
    """Start the installed app; returns False when it has to be opened by hand."""
    names = {"codex": ("Codex", "ChatGPT"), "claude-desktop": ("Claude",)}[app]
    try:
        if os.name == "nt":
            query = "Get-StartApps | Where-Object { $_.Name -in @(" + ",".join(f"'{n}'" for n in names) \
                + ") } | Select-Object -First 1 -ExpandProperty AppID"
            found = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                   capture_output=True, text=True, timeout=30).stdout.strip()
            if not found:
                return False
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + found])
        elif sys.platform == "darwin":
            return any(subprocess.run(["open", "-a", name], capture_output=True).returncode == 0 for name in names)
        else:
            return False
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def install(app):
    """Run the vendor's documented installer, or open its download page."""
    row = INSTALL.get(app)
    if not row:
        raise ValueError("No installer is known for this app.")
    command = row.get(sys.platform)
    if command and shutil.which(command[0]):
        return subprocess.call(command)
    webbrowser.open(row["url"])
    print("Download it from " + row["url"])
    return 0


def _call(port, path, body=None, timeout=10):
    """One authenticated loopback request to the gateway."""
    token = credential(config_dir() / "proxy.token")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        return response.read()


def gateway_state(port=PORT):
    """"ours" when our gateway answers, "other" when something else holds the port, else ""."""
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)):
            return ""
    try:
        return "ours" if isinstance(json.loads(_call(port, "/v1/models")).get("data"), list) else "other"
    except (OSError, ValueError, AttributeError):
        return "other"


def start_gateway(model="free", port=PORT):
    """Start a background gateway unless one is running.  Returns True if it started one."""
    state = gateway_state(port)
    if state == "ours":
        return False
    if state:
        raise ValueError(f"Port {port} is used by another program. Choose another with --port.")
    options = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} \
        if os.name == "nt" else {"start_new_session": True}
    log = config_dir() / "desktop-gateway.log"
    with open(log, "ab") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "codelaboon", "proxy", "--port", str(port), "--model", model],
            cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL,
            stdout=output, stderr=output, **options)
    _write(_state_path("gateway"), json.dumps({"pid": process.pid, "port": port, "model": model}))
    deadline = time.time() + 90
    while time.time() < deadline and process.poll() is None:
        if gateway_state(port) == "ours":
            return True
        time.sleep(0.5)
    raise ValueError(f"The gateway did not start. See {log}")


def stop_gateway():
    """Stop the gateway started here, and only while it still answers as ours."""
    state = _state("gateway")
    if not state:
        return False
    stopped = gateway_state(state["port"]) == "ours"
    if stopped:
        os.kill(state["pid"], signal.SIGTERM)
    _state_path("gateway").unlink(missing_ok=True)
    return stopped


def verify(app, model="free", port=PORT):
    """Send one tiny request the way the app would, and return the reply body."""
    prompt = "Reply with only: ready"
    if app == "codex":
        path, body = "/v1/responses", {"model": model, "input": prompt, "stream": False}
    else:
        path, body = "/v1/messages", {"model": model, "max_tokens": 64,
                                      "messages": [{"role": "user", "content": prompt}]}
    try:
        return _call(port, path, body, timeout=300).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raise ValueError(f"{model} did not answer: {error.read(500).decode('utf-8', 'replace')}") from error
    except OSError as error:
        raise ValueError(f"The gateway on port {port} did not answer: {error}") from error


def launch(app, model="free", port=PORT, models=()):
    """Gateway first, then settings, then the app: a failure changes no settings."""
    if app not in MANAGED:
        raise ValueError("Automatic setup covers: " + ", ".join(MANAGED))
    running = _state("gateway")
    if gateway_state(port) == "ours" and running and running.get("model") != model:
        stop_gateway()
        time.sleep(1)
    started = start_gateway(model, port)
    try:
        target = setup(app, model, port, models)
    except (ValueError, OSError):
        if started:
            stop_gateway()
        raise
    opened = open_app(app)
    return target, opened


def detect(model="free", port=PORT):
    return [dict(profile(name, model, port), id=name, label=label, path=installed(name),
                 managed=name in MANAGED, configured=configured(name))
            for name, label in APPS.items()]


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="codelaboon desktop-apps", description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=("detect", "connect", "install", "setup", "launch", "test", "restore"))
    parser.add_argument("app", nargs="?", choices=tuple(APPS))
    parser.add_argument("--model", default="free", help="free or PROVIDER/MODEL the app uses")
    parser.add_argument("--also", action="append", default=[], help="More models for Claude's picker")
    parser.add_argument("--port", type=port_number, default=PORT)
    args = parser.parse_args(arguments)
    if args.action == "detect":
        for row in detect(args.model, args.port):
            state = "configured" if row["configured"] else "installed" if row["path"] else "not found"
            print(f"{row['id']:<15} {state:<11} {'launch' if row['managed'] else row['mode']}")
        print("Gateway: " + ({"ours": "running", "other": "port in use by another program"}.get(
            gateway_state(args.port)) or "not running"))
        return 0
    if not args.app:
        print("Name an app: " + ", ".join(APPS), file=sys.stderr)
        return 2
    try:
        if args.action == "connect":
            row = profile(args.app, args.model, args.port)
            if row["start"]:
                print("First run: " + row["start"])
            print("\n".join(row["steps"]))
        elif args.action == "install":
            return install(args.app)
        elif args.action == "restore":
            print("Restored " + restore(args.app) + ". Restart the app.")
        elif args.action == "test":
            started = start_gateway(args.model, args.port)
            try:
                print(verify(args.app, args.model, args.port)[:1000])
            finally:
                if started:
                    stop_gateway()
        elif args.action == "setup":
            print("Configured " + setup(args.app, args.model, args.port, args.also))
            print(f"Keep this running while you use the app: codelaboon proxy --port {args.port} --model {args.model}")
        else:
            target, opened = launch(args.app, args.model, args.port, args.also)
            print("Configured " + target)
            print("The gateway runs in the background until you restore, or the computer restarts.")
            print("Quit and reopen the app if it was already open." if opened else "Open the app yourself.")
            print(f"When you are done: codelaboon desktop-apps restore {args.app}")
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0
