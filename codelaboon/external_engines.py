"""Optional upstream native CLIs, downloaded unchanged and checksum verified."""
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
import zipfile

import requests

from codelaboon.paths import config_dir, home

CLAUDE_RELEASES = "https://downloads.claude.ai/claude-code-releases"
GROK_RELEASES = "https://x.ai/cli/unified"
ANTIGRAVITY_MANIFESTS = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests"
OPENCODE_VERSION = "2.4.5"
KILO_VERSION = "7.8.27"
CRUSH_VERSION = "0.101.0"
JCODE_VERSION = "0.99.1"
CODEX_VERSION = "0.169.0"
BUN_VERSION = "1.4.4"
_BINARY_ENV = {"opencode": "CODELABOON_OPENCODE_BIN", "omp": "CODELABOON_OMP_BIN",
               "antigravity": "CODELABOON_ANTIGRAVITY_BIN"}
_BINARY_NAMES = {"antigravity": ("agy", "antigravity")}


def target(engine):
    systems = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}
    architectures = {"x86_64": "x64", "AMD64": "x64", "aarch64": "arm64", "arm64": "arm64", "ARM64": "arm64"}
    try:
        system, arch = systems[platform.system()], architectures[platform.machine()]
    except KeyError as error:
        raise RuntimeError("This platform does not have a supported native CLI build") from error
    if engine in ("crush", "jcode", "devin"):
        return f"{system}-{arch}"
    musl = system == "linux" and platform.libc_ver()[0] == "musl"
    if engine == "grok":
        if musl:
            raise RuntimeError("Grok Build does not support musl-based Linux")
        return {"darwin": "macos"}.get(system, system) + "-" + {"x64": "x86_64", "arm64": "aarch64"}[arch]
    if engine == "claude" and system == "windows":
        system = "win32"
    if engine == "bun":
        arch = "aarch64" if arch == "arm64" else arch
        return f"{system}-{arch}" + ("-musl" if musl else "") + ("-baseline" if arch == "x64" else "")
    suffix = "-baseline" if engine == "kilo" and arch == "x64" else ""
    return f"{system}-{arch}{suffix}" + ("-musl" if musl else "")


def metadata(url):
    with requests.get(url, timeout=(10, 30)) as response:
        response.raise_for_status()
        return response.json()


def version_tuple(value):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", str(value or ""))
    return tuple(int(part) for part in match.groups()) if match else None


def executable_version(path):
    try:
        output = subprocess.check_output([str(path), "--version"], text=True, timeout=10,
                                         stderr=subprocess.STDOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return version_tuple(output)


def pinned_version(engine):
    return {"opencode": OPENCODE_VERSION, "kilo": KILO_VERSION, "crush": CRUSH_VERSION,
            "jcode": JCODE_VERSION, "codex": CODEX_VERSION, "bun": BUN_VERSION}.get(engine)


def stable_version(engine):
    """Version an update would install: the pin, or upstream's current stable channel."""
    pinned = pinned_version(engine)
    if pinned:
        return pinned
    if engine == "claude":
        with requests.get(CLAUDE_RELEASES + "/stable", timeout=(10, 30)) as response:
            response.raise_for_status()
            version = response.text.strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise RuntimeError("Claude Code returned an invalid release version")
        return version
    if engine == "devin":
        version = metadata('https://static.devin.ai/cli/current/manifest.json').get('version', '')
        if not isinstance(version, str) or not re.fullmatch(r'[0-9][A-Za-z0-9._-]{0,79}', version):
            raise RuntimeError('Invalid Devin release version')
        return version
    if engine == "antigravity":
        return _antigravity_manifest()['version']
    if engine == "grok":
        return _grok_version()
    return None


def _grok_version():
    pointer = "latest-windows" if platform.system() == "Windows" else "latest"
    with requests.get(f"{GROK_RELEASES}/{pointer}", timeout=(10, 30)) as response:
        response.raise_for_status()
        version = response.text.strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise RuntimeError("Grok Build returned an invalid release version")
    return version


def _antigravity_platform():
    system_name = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}[platform.system()]
    arch = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "amd64"
    name = f"{system_name}_{arch}"
    if system_name == "linux" and platform.libc_ver()[0] == "musl":
        name += "_musl"
    return name


def _antigravity_manifest():
    manifest = metadata(f"{ANTIGRAVITY_MANIFESTS}/{_antigravity_platform()}.json")
    version, url, digest = manifest.get('version', ''), manifest.get('url', ''), manifest.get('sha512', '')
    if not re.fullmatch(r'[0-9][A-Za-z0-9._-]{0,79}', str(version)):
        raise RuntimeError('Invalid Antigravity release version')
    from urllib.parse import urlsplit
    parsed = urlsplit(str(url))
    if parsed.scheme != 'https' or parsed.hostname != 'storage.googleapis.com' or parsed.username \
            or parsed.password or parsed.query or parsed.fragment or '/antigravity-cli/' not in parsed.path:
        raise RuntimeError('Unexpected Antigravity release asset host/path')
    if not re.fullmatch(r'[a-fA-F0-9]{128}', str(digest)):
        raise RuntimeError('Antigravity release lacks a valid SHA-512 checksum')
    return {'version': str(version), 'url': str(url), 'sha512': str(digest)}


def _managed_record(engine):
    marker = config_dir() / "runtime/native-clis" / engine / "current.json"
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        path = Path(data["executable"]).resolve()
        if path.is_relative_to(marker.parent.resolve()) and path.is_file():
            return {"engine": engine, "version": str(data.get("version", "")),
                    "executable": path, "marker": marker}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        pass
    return None


def current_managed(engine):
    """The Codelaboon-managed install of an engine, if one was ever downloaded."""
    return _managed_record(engine)


def cleanup_managed(engine, keep_executable):
    """Remove superseded managed installs, keeping the active version directory."""
    directory = (config_dir() / "runtime/native-clis" / engine).resolve()
    keep = Path(keep_executable).resolve()
    active = next((parent for parent in keep.parents if parent.parent == directory), None)
    removed = []
    if not directory.is_dir():
        return removed
    for child in directory.iterdir():
        if child.is_dir() and child.resolve() != active:
            shutil.rmtree(child, ignore_errors=True)
            if not child.exists():
                removed.append(child)
    return removed


def opencode_asset():
    system_name = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}[platform.system()]
    arch = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "x64"
    name = f"opencode-{system_name}-{arch}"
    if arch == "x64":
        name += "-baseline"
    if system_name == "linux" and platform.libc_ver()[0] == "musl":
        name += "-musl"
    return name + (".zip" if system_name in ("windows", "darwin") else ".tar.gz")


def _existing_candidates(engine):
    candidates = []
    override = os.environ.get(_BINARY_ENV.get(engine, ""), "").strip()
    if override:
        candidates.append(Path(override).expanduser())
    for name in _BINARY_NAMES.get(engine, (engine,)):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if engine == "opencode":
        candidates.append(home() / ".opencode/bin/opencode")
    for name in _BINARY_NAMES.get(engine, (engine,)):
        candidates.append(home() / ".local/bin" / name)
    return candidates


def existing_binary(engine):
    """First existing (non-managed) installation path for an engine, or None."""
    for candidate in _existing_candidates(engine):
        if candidate.is_file():
            return str(candidate.resolve())
    return None


def resolved_binary(engine, download=False):
    """Existing (or Codelaboon-managed) engine binary as ``(path, version)`` or None.

    Existing installations win so Codelaboon rides the user's own engine updates;
    ``download=True`` additionally fetches the managed OpenCode binary as a fallback.
    """
    if engine not in ("opencode", "omp"):
        raise ValueError("Unknown binary-reused engine")
    explicit = bool(os.environ.get(_BINARY_ENV.get(engine, ""), "").strip())
    for index, candidate in enumerate(_existing_candidates(engine)):
        if not candidate.is_file():
            continue
        version = executable_version(candidate)
        if version is None:
            if explicit and index == 0:
                return str(candidate.resolve()), None
            continue
        if engine == "opencode" and version < (1, 0, 0):
            continue
        return str(candidate.resolve()), version
    managed = current_managed(engine)
    if managed:
        return str(managed["executable"]), version_tuple(managed["version"])
    if download and engine == "opencode":
        return str(setup("opencode")), version_tuple(OPENCODE_VERSION)
    return None


def setup(engine):
    if engine not in ("kilo", "claude", "bun", "crush", "jcode", "codex", "devin", "opencode", "antigravity", "grok"):
        raise ValueError("Unknown optional engine")
    directory = config_dir() / "runtime" / "native-clis" / engine
    directory.mkdir(parents=True, exist_ok=True)
    system = target(engine)
    if engine == "claude":
        with requests.get(CLAUDE_RELEASES + "/stable", timeout=(10, 30)) as response:
            response.raise_for_status()
            version = response.text.strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise RuntimeError("Claude Code returned an invalid release version")
        release = metadata(f"{CLAUDE_RELEASES}/{version}/manifest.json")["platforms"][system]
        url = f"{CLAUDE_RELEASES}/{version}/{system}/claude" + (".exe" if os.name == "nt" else "")
        digest = release["checksum"]
        algorithm = "sha256"
    elif engine == "devin":
        from urllib.parse import urlsplit
        manifest=metadata('https://static.devin.ai/cli/current/manifest.json')
        version=manifest.get('version','')
        if not isinstance(version,str) or not re.fullmatch(r'[0-9][A-Za-z0-9._-]{0,79}',version):raise RuntimeError('Invalid Devin release version')
        operating_system,architecture=system.split('-',1)
        architecture='x86_64' if architecture=='x64' else 'aarch64'
        native=architecture+'-'+{'linux':'unknown-linux','darwin':'apple-darwin','windows':'pc-windows'}[operating_system]
        release=manifest['platforms'][native];url=release['url'];digest=release.get('sha256','');algorithm='sha256'
        parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname!='static.devin.ai' or parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.path.startswith('/cli/'+version+'/'):raise RuntimeError('Unexpected Devin release asset host/path')
        if not re.fullmatch(r'[a-fA-F0-9]{64}',digest):raise RuntimeError('Devin release lacks a valid checksum')
    elif engine == "antigravity":
        manifest = _antigravity_manifest()
        version, url = manifest['version'], manifest['url']
        # The manifest carries a hex SHA-512; setup compares base64 digests.
        algorithm, digest = "sha512", base64.b64encode(bytes.fromhex(manifest['sha512'])).decode()
    elif engine == "grok":
        version = _grok_version()
        filename = f"agent-host-{version}-{system}" + (".exe" if os.name == "nt" else "")
        url, algorithm = f"{GROK_RELEASES}/{filename}", "sha256"
        with requests.get(url + ".sha256", timeout=(10, 30)) as response:
            response.raise_for_status()
            digest = (response.text.split() or [""])[0].lower()
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise RuntimeError("Grok Build release has no valid checksum for this platform")
    elif engine == "codex":
        version = CODEX_VERSION
        arch = "aarch64" if platform.machine() in ("aarch64", "arm64") else "x86_64"
        package = "@openai/codex-" + ({"Linux":"linux","Darwin":"darwin","Windows":"win32"}[platform.system()]) + "-" + ("arm64" if arch=="aarch64" else "x64")
        release = metadata(f"https://registry.npmjs.org/@openai/codex/{version}-" + package.removeprefix("@openai/codex-"))["dist"]
        url = release["tarball"]
        algorithm, digest = release["integrity"].split("-",1)
        if algorithm != "sha512": raise RuntimeError("Codex package lacks SHA-512 integrity")
    elif engine == "opencode":
        version = OPENCODE_VERSION
        filename = opencode_asset()
        base = f"https://github.com/anomalyco/opencode/releases/download/v{version}"
        with requests.get(base + "/SHA256SUMS", timeout=(10, 30)) as response:
            response.raise_for_status()
            digest = next((line.split()[0] for line in response.text.splitlines()
                           if len(line.split()) == 2 and line.split()[1].lstrip('*') == filename), "")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise RuntimeError("OpenCode release has no valid checksum for this platform")
        algorithm, url = "sha256", base + "/" + filename
    elif engine == "jcode":
        version = JCODE_VERSION
        operating_system, architecture = system.split("-", 1)
        operating_system = "macos" if operating_system == "darwin" else operating_system
        architecture = "x86_64" if architecture == "x64" else "aarch64"
        filename = f"jcode-{operating_system}-{architecture}.tar.gz"
        base = f"https://github.com/1jehuang/jcode/releases/download/v{version}"
        with requests.get(base + "/SHA256SUMS", timeout=(10, 30)) as response:
            response.raise_for_status()
            digest = next((line.split()[0] for line in response.text.splitlines()
                           if len(line.split()) == 2 and line.split()[1] == filename), "")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise RuntimeError("Jcode release has no valid checksum for this platform")
        algorithm, url = "sha256", base + "/" + filename
    elif engine == "crush":
        version = CRUSH_VERSION
        system_name, architecture = system.split("-", 1)
        architecture = "x86_64" if architecture == "x64" else architecture
        suffix = "zip" if system_name == "windows" else "tar.gz"
        filename = f"crush_{version}_{system_name.title()}_{architecture}.{suffix}"
        base = f"https://github.com/charmbracelet/crush/releases/download/v{version}"
        with requests.get(base + "/checksums.txt", timeout=(10, 30)) as response:
            response.raise_for_status()
            digest = next((line.split()[0] for line in response.text.splitlines()
                           if len(line.split()) == 2 and line.split()[1] == filename), "")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise RuntimeError("Crush release has no valid checksum for this platform")
        algorithm, url = "sha256", base + "/" + filename
    else:
        version = BUN_VERSION if engine == "bun" else KILO_VERSION
        package = f"@oven/bun-{system}" if engine == "bun" else f"@kilocode/cli-{system}"
        release = metadata(f"https://registry.npmjs.org/{package}/{version}")["dist"]
        url = release["tarball"]
        algorithm, digest = release["integrity"].split("-", 1)
        if algorithm != "sha512":
            raise RuntimeError(f"{engine} package does not provide the expected SHA-512 integrity")
    # Give each verified install its own directory so repairs can activate
    # while a previous copy is running or another installation is in flight.
    destination = directory / f"{version}-{system}-{uuid.uuid4().hex[:12]}"
    binary_name = engine + (".exe" if os.name == "nt" else "")
    print(f"Downloading verified {engine} {version} ({system})...", file=sys.stderr, flush=True)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=directory) as temporary:
        staging = Path(temporary)
        download = staging / "download"
        hasher = hashlib.new(algorithm)
        with requests.get(url, stream=True, timeout=(10, 120)) as response:
            response.raise_for_status()
            with download.open("wb") as stream:
                for chunk in response.iter_content(1024 * 1024):
                    hasher.update(chunk)
                    stream.write(chunk)
        actual = hasher.hexdigest() if algorithm == "sha256" else base64.b64encode(hasher.digest()).decode()
        if actual != digest:
            raise RuntimeError(f"{engine} download checksum mismatch")
        content = staging / "content"
        content.mkdir()
        if engine in ("claude", "grok") or (engine == "antigravity" and url.endswith(".exe")):
            shutil.move(download, content / binary_name)
        elif url.endswith(".zip"):
            with zipfile.ZipFile(download) as archive:
                for member in archive.infolist():
                    if not (content / member.filename).resolve().is_relative_to(content.resolve()):
                        raise RuntimeError("Unsafe path in engine archive")
                archive.extractall(content)
        else:
            with tarfile.open(download) as archive:
                archive.extractall(content, filter="data")
        candidates = [file for file in content.rglob(binary_name) if file.is_file()]
        if engine == "jcode" and not candidates:
            native = list(content.rglob("jcode-*.exe" if os.name == "nt" else "jcode-*.bin"))
            if len(native) == 1:
                native[0].rename(content / binary_name)
                candidates = [content / binary_name]
        if len(candidates) != 1:
            raise RuntimeError(f"Expected one {engine} executable in the verified package")
        relative = candidates[0].relative_to(content)
        candidates[0].chmod(0o755)
        subprocess.run([str(candidates[0]), "--version"], check=True, capture_output=True, timeout=30)
        content.rename(destination)
        record = {"engine": engine, "version": version, "platform": system, "url": url,
                  "integrity": algorithm + ":" + digest, "executable": str(destination / relative)}
        marker = staging / "current.json"
        marker.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        marker.replace(directory / "current.json")
    return destination / relative


def managed_executable(engine):
    marker = config_dir() / "runtime/native-clis" / engine / "current.json"
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        path = Path(data["executable"]).resolve()
        if path.is_relative_to(marker.parent.resolve()) and path.is_file():
            return path
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        pass
    return None


def executable(engine):
    if engine == "jcode" and os.environ.get("CODELABOON_JCODE_BIN"):
        return str(Path(os.environ["CODELABOON_JCODE_BIN"]).resolve())
    existing = None
    if engine != "jcode":
        for name in _BINARY_NAMES.get(engine, (engine,)):
            existing = shutil.which(name)
            if existing:
                break
    if existing and engine == "crush":
        try:
            with Path(existing).open("rb") as stream:
                scripted = stream.read(2) == b"#!"
            version = subprocess.check_output([existing, "--version"], text=True, timeout=10) if not scripted else ""
            if not re.search(r"\bv?" + re.escape(CRUSH_VERSION) + r"\b", version):
                existing = None
        except (OSError, subprocess.SubprocessError):
            existing = None
    if existing:
        return existing
    managed = managed_executable(engine)
    if managed:
        return str(managed)
    print(f"Installing optional {engine} native CLI...", file=sys.stderr, flush=True)
    return str(setup(engine))


def choose_model(config, rows, local_only):
    """Point Kilo at the model this run asked for."""
    wanted = os.environ.get("CODELABOON_TASK_CHAT_MODEL")
    default = wanted or (rows[0]["id"] if local_only else "free")
    config["model"] = config["small_model"] = "codelaboon/" + default
    # A task conversation keeps its own history, so the engine must not rewrite it.
    if default.startswith("task/"):
        config["small_model"] = "codelaboon/free"
        config["compaction"]["auto"] = False


def requested_model(arguments):
    """The ``PROVIDER/MODEL`` named by --model or -m, without any gateway prefix."""
    arguments = list(arguments)
    for index, argument in enumerate(arguments):
        flag, joined, value = argument.partition("=")
        if flag in ("--model", "-m"):
            value = value if joined else (arguments[index + 1] if index + 1 < len(arguments) else "")
            return value.removeprefix("codelaboon/")
    return ""


def reject_unknown(engine, model, known):
    """Claude Code quietly swaps a model it is not offered for the default one."""
    name, separator, _ = model.partition("/")
    if engine == "claude" and separator and name != "task" and name not in known:
        raise RuntimeError(f"There is no provider named {name}, so {model} cannot be used.")


def with_requested(rows, providers, model):
    """Keep the chosen model listed when the quick startup catalogue has not reached it yet."""
    name, _, rest = model.partition("/")
    provider = providers.get(name)
    if not rest or provider is None or any(row["id"] == model for row in rows):
        return rows
    if not provider.validate_api_key():
        raise RuntimeError(f"{name} is not set up, so {model} cannot be used.")
    label = getattr(provider, "model_names", {}).get(rest, rest)
    return [*rows, {"id": model, "name": label, "api": "chat"}]


def launch(engine, arguments=(), profile="coding", local_only=False):
    from codelaboon.execution_policy import profile as task_profile
    profile=task_profile(profile)
    binary = executable(engine)
    if arguments[:1] in (["--version"], ("--version",), ["--help"], ("--help",)) or (
            engine == "crush" and any(flag in arguments for flag in ("--help", "-h"))):
        return subprocess.call([binary, *arguments])
    if engine == "claude" and arguments[:1] in (["auth"], ("auth",)):
        return subprocess.call([binary, *arguments])
    if engine == "antigravity" and not local_only:
        from codelaboon import antigravity_engine
        if not antigravity_engine.wants_gateway(arguments):
            return antigravity_engine.launch_own(binary, arguments)
    if engine == "grok" and not local_only:
        from codelaboon import grok_engine
        if not grok_engine.wants_gateway(arguments):
            return grok_engine.launch_own(binary, arguments)
    from codelaboon.cli import CodelaboonCLI
    from codelaboon.native_gateway import serve
    from codelaboon.native_tui import opencode_config
    cli = CodelaboonCLI()
    cli.load_providers()
    providers = {"local": cli.providers["local"]} if local_only else cli.providers
    reject_unknown(engine, requested_model(arguments), providers)
    if engine in ("claude", "crush", "jcode", "codex", "antigravity", "grok") and not local_only:
        from codelaboon.native_gateway import is_compatible
        providers = {name: provider for name, provider in providers.items()
                     if is_compatible(name, provider)}
    from codelaboon.connections import loader
    with serve(providers,reload_providers=loader(cli,set(providers)),task_class='security' if profile=='security' else None) as (gateway, url):
        rows = with_requested(gateway.models(startup=True), providers, requested_model(arguments))
        if not rows:
            raise RuntimeError("No model is listed for this session")
        if engine == "codex":
            from codelaboon.codex_engine import launch as launch_codex
            return launch_codex(binary, arguments, profile, local_only, rows, url, gateway.token)
        if engine == "jcode":
            from codelaboon.jcode_engine import launch as launch_jcode
            return launch_jcode(binary, arguments, profile, local_only, rows, url, gateway.token)
        if engine == "crush":
            from codelaboon.crush_engine import launch as launch_crush
            return launch_crush(binary, arguments, profile, local_only, rows, url, gateway.token)
        if engine == "claude":
            from codelaboon.claude_engine import launch as launch_claude
            return launch_claude(binary, arguments, profile, local_only, rows, url, gateway.token)
        if engine == "antigravity":
            from codelaboon.antigravity_engine import launch as launch_antigravity
            return launch_antigravity(binary, arguments, profile, local_only, rows, url, gateway.token)
        if engine == "grok":
            from codelaboon.grok_engine import launch as launch_grok
            return launch_grok(binary, arguments, profile, local_only, rows, url, gateway.token)
        config = opencode_config(rows, url, gateway.token)
        from codelaboon.desktop_mcp import configure_opencode
        configure_opencode(config, profile)
        from codelaboon import mcp_servers
        mcp_servers.configure_opencode(config, profile, local_only)
        from codelaboon import agent_mcp
        agent_mcp.configure_opencode(config, profile, local_only)
        choose_model(config, rows, local_only)
        config["enabled_providers"] = list(config["provider"])
        if profile == "security":
            config["instructions"] = [str(Path(__file__).parent / "prompts/security.md")]
        env = dict(os.environ, KILO_CONFIG_CONTENT=json.dumps(config), KILO_DISABLE_AUTOUPDATE="true",
                   KILO_DISABLE_MODELS_FETCH="true", KILO_DISABLE_DEFAULT_PLUGINS="true")
        for kind in ("CONFIG", "DATA", "STATE", "CACHE"):
            env[f"XDG_{kind}_HOME"] = str(config_dir() / "kilo" / kind.lower())
        command = [binary, *arguments]
        if arguments[:1] in (["run"], ("run",)) and not any(
                argument == "--dir" or argument.startswith("--dir=") for argument in arguments):
            command[2:2] = ["--dir", str(Path.cwd().resolve())]
        return subprocess.call(command, env=env)
