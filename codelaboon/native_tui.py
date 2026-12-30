"""Launch the vendored OpenCode or OMP source fork in the caller's project."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid

import requests

from codelaboon.paths import config_dir, development_dir

VENDOR = Path(__file__).resolve().parent / "_vendor"
ENGINES = {"opencode": "opencode", "omp": "oh-my-pi"}


def bun_executable():
    configured = os.environ.get("CODELABOON_BUN")
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    found = shutil.which("bun")
    if found:
        return found
    local = development_dir() / "runtime/node_modules/bun/bin"
    executable = local / ("bun.exe" if os.name == "nt" else "bun")
    if executable.is_file():
        return str(executable)
    # The npm Bun wrapper can retain this filename on Linux as well.
    alternate = local / "bun.exe"
    if os.name != "nt" and alternate.is_file() and os.access(alternate, os.X_OK):
        return str(alternate)
    installed = config_dir() / "runtime/bun/node_modules/bun/bin" / ("bun.exe" if os.name == "nt" else "bun")
    if installed.is_file():
        return str(installed)
    alternate = installed.with_name("bun.exe")
    if os.name != "nt" and alternate.is_file() and os.access(alternate, os.X_OK):
        return str(alternate)
    marker = config_dir() / "runtime/native-clis/bun/current.json"
    try:
        candidate = Path(json.loads(marker.read_text())["executable"])
        if candidate.is_relative_to(marker.parent) and candidate.is_file():
            return str(candidate)
    except (OSError, ValueError, KeyError):
        pass
    raise RuntimeError("Bun has not been installed")


def ensure_bun():
    try:
        return bun_executable()
    except RuntimeError:
        from codelaboon.external_engines import setup as install_native
        return str(install_native("bun"))


def source_root(engine):
    name = ENGINES[engine]
    direct = development_dir() / "vendor" / name
    if os.environ.get("CODELABOON_DEV_RUNTIME") == "1" and (direct / "UPSTREAM.json").is_file():
        return direct
    from codelaboon.engine_assets import record, archive_for
    info = record(engine)
    destination = direct if os.environ.get("CODELABOON_DEV_RUNTIME") == "1" else (
        config_dir() / "runtime" / f"{name}-{info['sha256'][:16]}")
    if not (destination / "UPSTREAM.json").is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        archive = archive_for(engine)
        with tempfile.TemporaryDirectory(prefix=f".{name}-", dir=destination.parent) as temporary:
            staging = Path(temporary) / "source"
            staging.mkdir()
            with tarfile.open(archive) as bundle:
                bundle.extractall(staging, filter="data")
            if not (staging / "UPSTREAM.json").is_file():
                raise RuntimeError(f"Invalid packaged {name} sources")
            try:
                staging.rename(destination)
            except OSError:
                if not (destination / "UPSTREAM.json").is_file():
                    raise
    return destination


def dependency_snapshot(root):
    """Check hoisted package manifests without descending into dependency trees."""
    modules = root / 'node_modules'
    snapshot = {}
    for directory in modules.iterdir():
        if directory.name.startswith('.') or not directory.is_dir():
            continue
        packages = directory.iterdir() if directory.name.startswith('@') else [directory]
        for package in packages:
            manifest = package / 'package.json'
            if not manifest.is_file():
                continue
            with manifest.open('rb') as stream:
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024 or b'\0' in raw or not isinstance(json.loads(raw), dict):
                raise ValueError('Invalid runtime dependency manifest: '+str(manifest))
            snapshot[manifest.relative_to(root).as_posix()] = hashlib.sha256(raw).hexdigest()
    if not snapshot:
        raise ValueError('Runtime dependencies are missing')
    return snapshot


def check_startup(engine, root, bun):
    """Exercise the actual startup imports before accepting an installation."""
    if engine == 'opencode':
        command = [bun, 'run', '--conditions=browser', '--preload',
                   str(root / 'node_modules/@opentui/solid/scripts/preload.ts'),
                   str(root / 'packages/opencode/src/index.ts'), '--help']
    else:
        command = [bun, str(root / 'packages/coding-agent/src/cli.ts'), '--help']
    env = {**os.environ, 'OPENCODE_DISABLE_MODELS_FETCH':'true',
           'OPENCODE_DISABLE_DEFAULT_PLUGINS':'true', 'OPENCODE_DISABLE_AUTOUPDATE':'true'}
    with tempfile.TemporaryFile() as diagnostic:
        try:
            result = subprocess.run(command, cwd=root, env=env, stdout=subprocess.DEVNULL,
                                    stderr=diagnostic, timeout=60)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError('Runtime startup verification timed out; setup was not marked ready') from error
        if result.returncode:
            diagnostic.seek(0, os.SEEK_END)
            diagnostic.seek(max(0, diagnostic.tell()-2048))
            detail = diagnostic.read().decode('utf-8', errors='replace').replace('\0', '<NUL>')
            raise RuntimeError('Runtime startup verification failed; setup was not marked ready. '+detail)


def setup(engine, force=False):
    from codelaboon.runtime_management import require_enabled
    require_enabled(engine)
    if engine == "hermes":
        from codelaboon.hermes_engine import setup as hermes_setup
        return hermes_setup()
    if engine in ("claude", "kilo", "crush", "jcode", "codex", "antigravity", "grok"):
        from codelaboon.external_engines import setup as install_external
        return install_external(engine)
    root = source_root(engine)
    bun = ensure_bun()
    version = subprocess.check_output([bun, "--version"], text=True).strip().split(".")
    if tuple(int(part) for part in version[:3]) < (1, 3, 10):
        raise RuntimeError("The source TUI requires Bun >=1.3.10")
    marker = root / '.codelaboon-ready'
    repair = bool(force)
    if (root / 'node_modules').exists():
        try:
            current = dependency_snapshot(root)
            if marker.is_file():
                previous = json.loads(marker.read_text(encoding='utf-8'))
                repair = repair or bool(previous.get('dependency_manifests') and previous['dependency_manifests'] != current)
        except (OSError, ValueError, AttributeError):
            repair = True
    marker.unlink(missing_ok=True)
    if repair and (root / 'node_modules').exists():
        modules = root / 'node_modules'
        if modules.is_symlink() or modules.resolve().parent != root.resolve():
            raise RuntimeError('Refusing to relocate dependencies outside the selected runtime')
        backup = root / ('.codelaboon-corrupt-dependencies-'+uuid.uuid4().hex)
        modules.rename(backup)
        print('Preserved damaged runtime dependencies at '+str(backup), file=sys.stderr)
    command = [bun, "install", "--ignore-scripts", "--linker", "hoisted"]
    if os.name == 'nt':
        command.extend(['--backend', 'copyfile'])
    if os.environ.get("CODELABOON_DEV_RUNTIME") != "1":
        command.append("--production")
    # Importing only runtime workspaces changes the root manifest. Bun must
    # reconcile the upstream lockfile with that reduced workspace on setup.
    if repair:
        # A hardlinked cache can share the corruption. Never reuse it for repair.
        with tempfile.TemporaryDirectory(prefix='.codelaboon-clean-cache-', dir=root.parent) as cache:
            subprocess.run([*command, '--cache-dir', cache], cwd=root, check=True)
    else:
        subprocess.run(command, cwd=root, check=True)
    if engine == "omp":
        install_omp_native(root)
        subprocess.run([bun, "scripts/generate-docs-index.ts"],
                       cwd=root / "packages/coding-agent", check=True)
    if engine == "opencode":
        # Seed model metadata at installation, never by blocking the first render.
        models = root / ".codelaboon-models.json"
        try:
            response = requests.get("https://models.dev/api.json", timeout=(5, 10))
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
            data = {}
        models.write_text(json.dumps(data), encoding="utf-8")
    print('Verifying '+engine+' dependency manifests and startup imports...', file=sys.stderr)
    snapshot = dependency_snapshot(root)
    check_startup(engine, root, bun)
    from codelaboon.engine_assets import record
    info = record(engine)
    temporary_marker = root / ('.codelaboon-ready-'+uuid.uuid4().hex+'.tmp')
    temporary_marker.write_text(json.dumps({'format':3, 'engine':engine,
        'development':os.environ.get('CODELABOON_DEV_RUNTIME') == '1',
        'version':info.get('version'), 'archive_sha256':info.get('sha256'),
        'dependency_manifests':snapshot})+'\n', encoding='utf-8')
    temporary_marker.replace(marker)


def ready(root):
    try:
        marker = json.loads((root / '.codelaboon-ready').read_text(encoding='utf-8'))
        return marker.get('format') == 3 and marker.get('dependency_manifests') == dependency_snapshot(root)
    except (OSError, ValueError, AttributeError):
        return False


def install_omp_native(root):
    """Use the matching published native addon, verifying npm's SHA-512 digest."""
    version = json.loads((root / "packages/natives/package.json").read_text(encoding="utf-8"))["version"]
    metadata = requests.get(f"https://registry.npmjs.org/@oh-my-pi/pi-natives/{version}", timeout=30)
    metadata.raise_for_status()
    dist = metadata.json()["dist"]
    response = requests.get(dist["tarball"], timeout=120)
    response.raise_for_status()
    algorithm, expected = dist["integrity"].split("-", 1)
    if algorithm != "sha512" or base64.b64encode(hashlib.sha512(response.content).digest()).decode() != expected:
        raise RuntimeError("OMP native package integrity check failed")
    systems = {"Windows": "win32", "Linux": "linux", "Darwin": "darwin"}
    architectures = {"AMD64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}
    tag = f"{systems[platform.system()]}-{architectures[platform.machine()]}"
    with tarfile.open(fileobj=io.BytesIO(response.content)) as archive:
        files = [member for member in archive if member.isfile()
                 and Path(member.name).name.startswith(f"pi_natives.{tag}") and member.name.endswith(".node")]
        if not files:
            raise RuntimeError(f"OMP does not publish a native addon for {tag}")
        native = root / "packages/natives/native"
        native.mkdir(parents=True, exist_ok=True)
        for member in files:
            (native / Path(member.name).name).write_bytes(archive.extractfile(member).read())


def opencode_config(rows, url, token):
    from codelaboon.context_window import window
    from codelaboon.desktop_mcp import vision_model
    providers = {}
    for api, identifier, package in (("chat", "codelaboon", "@ai-sdk/openai-compatible"),
                                     ("responses", "codelaboon-chatgpt", "@ai-sdk/openai"),
                                     ("anthropic", "codelaboon-claude", "@ai-sdk/anthropic"),
                                     ("google", "codelaboon-gemini", "@ai-sdk/google")):
        models = {row["id"]: {"name": row["name"], "tool_call": True,
                              **({"attachment": True, "modalities": {"input": ["text", "image"], "output": ["text"]}}
                                 if vision_model(row["id"]) else {}),
                              "limit": {"context": window(row), "output": 4096}}
                  for row in rows if row["api"] == api}
        if models:
            providers[identifier] = {"npm": package, "name": {"chat": "codelaboon", "responses": "ChatGPT",
                                     "anthropic": "Claude", "google": "Gemini"}[api],
                                     "options": {"baseURL": url, "apiKey": token}, "models": models}
    from codelaboon.execution_policy import full_access
    policy={"permission":{"*":"allow","external_directory":"allow"}} if full_access() else {}
    return {**policy,"model": "codelaboon/free", "small_model": "codelaboon/free",
            "autoupdate": False, "share": "disabled", "provider": providers,
            "compaction": {"auto": True, "prune": True, "reserved": 8192}}


def omp_config(rows, url):
    from codelaboon.context_window import window
    return {"providers": {"codelaboon": {
        "baseUrl": url, "apiKey": "CODELABOON_GATEWAY_TOKEN", "authHeader": True,
        "models": [{"id": row["id"], "name": row["name"],
                    "api": {"responses": "openai-responses", "anthropic": "anthropic-messages",
                            "google": "google-generative-ai"}.get(row["api"], "openai-completions"),
                    "reasoning": False, "input": ["text"],
                    "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
                    "contextWindow": window(row), "maxTokens": 4096} for row in rows]
    }}}


def _binary_resolution(engine):
    """Existing/managed engine binary with its version, or None to use vendored source.

    OpenCode falls back to a checksum-verified managed download when no existing
    installation is found; the vendored source runtime stays the last resort.
    CODELABOON_ENGINE_SOURCE=vendored forces the vendored source runtime
    (used by the native UI smoke checks, which verify the fork's own UI).
    """
    if os.environ.get('CODELABOON_ENGINE_SOURCE') == 'vendored':
        return None
    from codelaboon.external_engines import resolved_binary
    try:
        resolved = resolved_binary(engine)
    except Exception:
        resolved = None
    if resolved:
        return resolved
    if engine != "opencode":
        return None
    try:
        return resolved_binary(engine, download=True)
    except Exception as error:
        print(f'No usable OpenCode binary found ({error}); using the vendored source runtime.',
              file=sys.stderr)
        return None


# Anything else in first place is taken as the folder to open.
_OPENCODE_1_COMMANDS = frozenset((
    'acp', 'agent', 'attach', 'auth', 'completion', 'db', 'debug', 'export', 'github', 'import', 'mcp', 'models',
    'plugin', 'pr', 'providers', 'run', 'serve', 'session', 'stats', 'uninstall', 'upgrade', 'web'))
_OPENCODE_2_COMMANDS = frozenset((
    'acp', 'api', 'auth', 'debug', 'machine', 'mcp', 'mini', 'models', 'pair', 'plugin', 'reload', 'run',
    'serve', 'service', 'session', 'stats', 'uninstall', 'update', 'upgrade'))


def _takes_private_server(args):
    """Whether this OpenCode 2 subcommand accepts --standalone; it rejects the flag elsewhere."""
    command, sub = args[0], args[1] if len(args) > 1 else ''
    if command in ('acp', 'pair', 'serve', 'service', 'uninstall', 'update', 'upgrade'):
        return False
    if command in ('auth', 'debug', 'mcp', 'plugin', 'session'):
        rejected = {'debug': ('heap-dump', 'paths'), 'mcp': ('add',), 'plugin': ('add', 'remove')}
        return bool(sub) and not sub.startswith('-') and sub not in rejected.get(command, ())
    return True


def _opencode_binary_args(version, arguments, project):
    """Adapt Codelaboon's engine arguments to an installed OpenCode binary."""
    args = list(arguments)
    if args[:1] in (["--version"], ["--help"], ["-v"], ["-h"]):
        return args
    modern = bool(version and version >= (2, 0, 0))
    head = ["--standalone"] if modern else []
    if args and args[0] in ("import", "export"):
        return head + (["session", args[0], *args[1:]] if modern else args)
    if args and args[0] in (_OPENCODE_2_COMMANDS if modern else _OPENCODE_1_COMMANDS):
        return (head if modern and _takes_private_server(args) else []) + args
    if modern:
        # The 2.x TUI takes its model from configuration, not a --model flag.
        cleaned = []
        skip = False
        for item in args:
            if skip:
                skip = False
                continue
            if item == "--model":
                skip = True
                continue
            if item.startswith("--model="):
                continue
            cleaned.append(item)
        args = cleaned
    return head + [str(project), *args]


def _omp_overlay(state, rows, url, theme, local_only):
    """Write the launch-time OMP overlay (models + settings) into the private profile.

    This replaces the vendored fork patches when an existing OMP installation is
    reused: the gateway models file and the settings defaults are plain files
    the upstream binary reads from its agent directory.
    """
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True)
    (state / "models.json").write_text(json.dumps(omp_config(rows, url)), encoding="utf-8")
    settings_path = state / "settings.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        settings = {}
    from codelaboon import native_themes
    dark = theme or os.environ.get("CODELABOON_THEME") or native_themes.DEFAULT
    settings.update({
        "theme.dark": dark,
        "theme.light": f"{dark}-light",
        "startup.checkUpdate": False,
        "collapseChangelog": True,
        "compaction.reserveTokens": 1024 if local_only else 4096,
        "compaction.keepRecentTokens": 2048 if local_only else 8192,
    })
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return state / "models.json"


def launch(engine="opencode", arguments=(), profile="coding", local_only=False, theme=None):
    from codelaboon.execution_policy import profile as task_profile
    from codelaboon.runtime_management import require_enabled
    require_enabled(engine)
    try:
        from codelaboon.skills import ensure_engine_skill
        ensure_engine_skill(engine)
    except Exception:
        pass
    if engine == "hermes":
        from codelaboon.hermes_engine import launch as launch_hermes, resolve_binary
        return launch_hermes(resolve_binary(), arguments, profile, local_only)
    profile=task_profile(profile)
    if engine in ("claude", "kilo", "crush", "jcode", "codex", "antigravity", "grok"):
        from codelaboon.external_engines import launch as launch_external
        return launch_external(engine, arguments, profile, local_only)
    from codelaboon.cli import CodelaboonCLI
    from codelaboon.native_gateway import serve

    binary = _binary_resolution(engine)
    root = bun = None
    if binary is None:
        root = source_root(engine)
        if not ready(root):
            print(f"Preparing or repairing {engine} runtime...", file=sys.stderr)
            setup(engine)
        bun = bun_executable()
    project = Path.cwd().resolve()
    cli = CodelaboonCLI()
    cli.load_providers()
    providers = {"local": cli.providers["local"]} if local_only else cli.providers
    from codelaboon.connections import loader
    with serve(providers,reload_providers=loader(cli,set(providers)),task_class='security' if profile=='security' else None) as (gateway, url), tempfile.TemporaryDirectory(prefix="codelaboon-models-") as temporary:
        if sys.stdout.isatty() and sys.stdin.isatty() and arguments[:1] not in (["run"], ("run",)):
            from codelaboon.install import _step
            result = []
            def discover():
                result.extend(gateway.models(startup=True))
                return True, engine
            ok, message = _step("Load coding workspace", discover)
            if not ok:
                raise RuntimeError(message)
            rows = result
        else:
            rows = gateway.models(startup=True)
        if local_only and not rows:
            raise RuntimeError("No local model is listed. Start Ollama/llama.cpp and configure the local provider.")
        default = os.environ.get("CODELABOON_TASK_CHAT_MODEL") or (rows[0]["id"] if local_only else "free")
        env = os.environ.copy()
        env["CODELABOON_GATEWAY_TOKEN"] = gateway.token
        env["CODELABOON_GATEWAY_URL"] = url
        from codelaboon import native_themes
        env["CODELABOON_DEFAULT_THEME"] = native_themes.DEFAULT
        if theme:
            env["CODELABOON_THEME"] = theme
        if engine == "opencode":
            config = opencode_config(rows, url, gateway.token)
            from codelaboon.desktop_mcp import configure_opencode
            from codelaboon import mcp_servers
            configure_opencode(config, profile)
            mcp_servers.configure_opencode(config, profile, local_only)
            from codelaboon import agent_mcp
            agent_mcp.configure_opencode(config, profile, local_only)
            config["model"] = config["small_model"] = "codelaboon/" + default
            if os.environ.get("CODELABOON_TASK_CHAT_MODEL"):
                config["small_model"]="codelaboon/free"
                config["compaction"]["auto"]=False
            if binary:
                # Launch-time overlay replacing the vendored fork's theme patch.
                config["theme"] = theme or os.environ.get("CODELABOON_THEME") or native_themes.DEFAULT
            if local_only:
                config["enabled_providers"] = ["codelaboon"]
                config["compaction"]["reserved"] = 1024
                for flag in ("MODELS_FETCH", "LSP_DOWNLOAD", "DEFAULT_PLUGINS"):
                    env[f"OPENCODE_DISABLE_{flag}"] = "true"
            if profile == "security":
                config["instructions"] = [str(Path(__file__).parent / "prompts/security.md")]
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
            env["OPENCODE_DISABLE_AUTOUPDATE"] = "true"
            env["OPENCODE_DISABLE_MODELS_FETCH"] = "true"
            env["OPENCODE_DISABLE_DEFAULT_PLUGINS"] = "true"
            env["CODELABOON_RUNTIME"] = "1"
            if not binary:
                snapshot = root / ".codelaboon-models.json"
                if snapshot.is_file():
                    env["OPENCODE_MODELS_PATH"] = str(snapshot)
            state = Path(env.get("CODELABOON_NATIVE_DIR") or config_dir() / "native")
            native_themes.install(engine, state / "config/opencode")
            for kind in ("CONFIG", "DATA", "STATE", "CACHE"):
                env[f"XDG_{kind}_HOME"] = str(state / kind.lower())
            if binary:
                command = [binary[0], *_opencode_binary_args(binary[1], arguments, project)]
            else:
                package = root / "packages/opencode"
                command = [bun, "run", "--conditions=browser", "--preload",
                           str(root / "node_modules/@opentui/solid/scripts/preload.ts"), str(package / "src/index.ts")]
                command.extend(arguments if arguments and arguments[0] in _OPENCODE_1_COMMANDS
                               else [str(project), *arguments])
            cwd = project
        else:
            if local_only:
                env["CODELABOON_SMALL_CONTEXT"] = "1"
            state = Path(env["CODELABOON_NATIVE_DIR"]) / "omp" if env.get("CODELABOON_NATIVE_DIR") else config_dir() / "omp"
            if binary:
                models = _omp_overlay(state, rows, url, theme, local_only)
                command = [binary[0], "--model", "codelaboon/" + default, *arguments]
            else:
                models = Path(temporary) / "models.json"
                models.write_text(json.dumps(omp_config(rows, url)), encoding="utf-8")
                command = [bun, str(root / "packages/coding-agent/src/cli.ts"),
                           "--model", "codelaboon/" + default, *arguments]
            env["CODELABOON_MODELS_FILE"] = str(models)
            native_themes.install(engine, state)
            env["PI_CONFIG_DIR"] = str(state)
            env["PI_CODING_AGENT_DIR"] = str(state)
            from codelaboon import agent_mcp, mcp_servers
            state.mkdir(parents=True, exist_ok=True)
            agent_mcp.write_mcp_json(state / "mcp.json", profile, local_only)
            mcp_servers.write_file(state / "mcp.json", profile, local_only, typed=True)
            if profile == "security":
                command.extend(["--append-system-prompt", str(Path(__file__).parent / "prompts/security.md")])
            cwd = project
        try:
            return subprocess.call(command, cwd=cwd, env=env)
        except KeyboardInterrupt:
            return 130
