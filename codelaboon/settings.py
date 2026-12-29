"""Persistent workspace settings shared by the web UI, engines and CLI.

Stored as ``settings.json`` in the config directory.  Environment
variables, where they already exist for a setting, still take precedence
over the saved value so scripts and tests keep working unchanged.
"""

import json
import os
import tempfile
import threading
from pathlib import Path

from codelaboon.paths import config_dir

DEFAULTS = {
    "routing_preset": "balanced",
    "model_checks": True,
    "routing_metrics": True,
    "full_access_default": False,
    "update_checks": True,
    "browser_watch": True,
    "agent_tools": True,
    "default_project": "",
}

_LOCK = threading.RLock()
_CACHE = [None, None, {}]


def _path():
    return config_dir() / "settings.json"


def _valid(values):
    result = dict(DEFAULTS)
    if not isinstance(values, dict):
        return result
    if values.get("routing_preset") in ("fast", "balanced", "deep"):
        result["routing_preset"] = values["routing_preset"]
    for key in ("model_checks", "routing_metrics", "full_access_default", "update_checks", "browser_watch", "agent_tools"):
        if isinstance(values.get(key), bool):
            result[key] = values[key]
    if isinstance(values.get("default_project"), str) and len(values["default_project"]) <= 4096 \
            and "\0" not in values["default_project"]:
        result["default_project"] = values["default_project"]
    return result


def load():
    """Effective saved settings (defaults for anything absent/invalid)."""
    path = _path()
    try:
        stat = path.stat()
        stamp = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return dict(DEFAULTS)
    with _LOCK:
        if _CACHE[0] == stamp:
            return dict(_CACHE[2])
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        result = _valid(stored if isinstance(stored, dict) else {})
        _CACHE[:] = [stamp, None, result]
        return dict(result)


def save(values):
    """Validate and persist a settings subset; returns the effective settings."""
    if not isinstance(values, dict):
        raise ValueError("Settings must be an object")
    unknown = set(values) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown settings: " + ", ".join(sorted(unknown)))
    merged = {**load(), **values}
    validated = _valid(merged)
    # Reject mistyped values instead of silently dropping them.
    for key, value in values.items():
        if key == "routing_preset" and value not in ("fast", "balanced", "deep"):
            raise ValueError("Routing preset must be fast, balanced or deep")
        if key in ("model_checks", "routing_metrics", "full_access_default", "update_checks", "browser_watch", "agent_tools") \
                and not isinstance(value, bool):
            raise ValueError(f"Setting {key} must be true or false")
        if key == "default_project" and (not isinstance(value, str) or len(value) > 4096 or "\0" in value):
            raise ValueError("Default project must be a folder path")
    root = config_dir()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _LOCK:
        try:
            json.loads(_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            raise ValueError(f"{_path()} cannot be read, so nothing was saved: {error}") from None
        descriptor, temporary = tempfile.mkstemp(prefix=".settings-", dir=root)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(validated, stream)
                stream.write("\n")
            os.replace(temporary, _path())
        finally:
            Path(temporary).unlink(missing_ok=True)
        _CACHE[:] = [None, None, {}]
    return validated


def env_flag(name):
    """Current value of an env var, or None when unset (settings may apply)."""
    value = os.environ.get(name)
    return None if value is None else value
