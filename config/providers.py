"""
Provider configuration management for codelaboon.

Handles loading and saving provider configurations from TOML files.
"""

import json
import os
import tempfile
import threading
import tomllib
from pathlib import Path
from typing import Any, Dict


from codelaboon.paths import config_dir as _config_dir

CONFIG_DIR = _config_dir()
PROVIDERS_CONFIG_FILE = CONFIG_DIR / "providers.toml"
_config_lock = threading.RLock()


def _default_config() -> Dict[str, Dict[str, Any]]:
    """Return the default (unconfigured) provider configuration."""
    return {
        "local": {"api_key": "", "base_url": "http://127.0.0.1:11434/v1", "models": []},
        "openrouter_free": {"api_key": "", "models": ["openrouter/free"]},
        "freeai": {"api_key": "", "models": ["auto/coding:free"]},
        "mistral_labs": {"api_key": "", "models": []},
        "groq": {"api_key": "", "models": []},
        "cerebras": {"api_key": "", "models": []},
        "claude_browser": {"api_key": "", "models": []},
        "chatgpt": {
            "api_key": "",
            "models": [],
        },
        "claude": {
            "api_key": "",
            "models": [],
        },
        "gemini": {
            "api_key": "",
            "models": [],
        },
        "freebuff": {
            "api_key": "",
            "models": [],
        },
        "qoder": {
            "api_key": "",
            "models": [],
        },
        "nvidia": {
            "api_key": "",
            "models": ["nemotron-3"],
        },
        "openrouter": {
            "api_key": "",
            "models": ["openai/gpt-3.5-turbo"],
        },
        "luna": {
            "api_key": "",
            "models": ["luna-2"],
        },
        "ourfree": {
            "api_key": "",
            "base_url": "http://127.0.0.1:18899/v1",
            "models": [
                "deepseek-v4.1-flash-free",
                "deepseek-v4-flash-free",
                "glm-5.3-flash-free",
                "mimo-v2.6-flash-free",
                "mimo-v2.5-free",
                "nemotron-3-ultra-free",
                "nemotron-3.5-lightning-free",
                "ling-3.0-flash-fin-free",
                "space-bunny-free",
                "union-alpha",
                "muse-spark-1.3-contributor-free",
                "muse-spark-1.2-contributor-free",
                "jev-1.13-free",
            ],
        },
        "howtofix": {"api_key": "", "models": []},
        "vercel": {"api_key": "", "models": []},
        "vercel_free": {"api_key": "", "models": []},
        "copilot": {"api_key": "", "models": []},
        "wusrouter": {"api_key": "", "models": []},
        "zai_free": {"api_key": "", "models": []},
        "kilo": {
            "api_key": "",
            "models": ["kilo-auto/free", "openrouter/free"],
        },
        "pollinations": {
            "api_key": "",
            "models": ["openai-fast"],
        },
        # Plural OpenAI-compatible endpoints; see codelaboon.compatible_endpoints.
        # The top-level api_key/base_url/models remain a legacy single-endpoint
        # shorthand, converted to one endpoint named "compatible" on load.
        "compatible": {"api_key": "", "base_url": "", "models": [], "endpoints": []},
        "kimi": {"api_key": "", "models": []},
        "deepseek": {"api_key": "", "models": []},
        "glm": {"api_key": "", "models": []},
        "chatgpt_browser": {"api_key": "", "models": []},
        "muse": {"api_key": "", "models": []},
        "gemini_browser": {"api_key": "", "models": []},
        "grok_browser": {"api_key": "", "models": []},
    }


def _string_literal(value: str) -> str:
    """Encode a string as a TOML basic string."""
    return json.dumps(value, ensure_ascii=False)


def _toml_value(value: Any) -> str:
    """Encode one supported configuration value as TOML (inline tables included)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items())
        return "{" + items + "}"
    return _string_literal(str(value))


def _dump_toml(config: Dict[str, Dict[str, Any]]) -> str:
    """Serialize the supported provider configuration to TOML."""
    lines = []
    for provider_name, provider_config in config.items():
        if not provider_name.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"Invalid provider name for TOML: {provider_name}")

        if not isinstance(provider_config, dict):
            raise ValueError(f"Invalid provider configuration for TOML: {provider_name}")
        lines.append(f"[{provider_name}]")
        for key, value in provider_config.items():
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        CONFIG_DIR.chmod(0o700)
    except OSError:
        pass


def get_providers_config() -> Dict[str, Dict[str, Any]]:
    """
    Get providers configuration from file.

    Creates a default (unconfigured) configuration if none exists.
    """
    if not PROVIDERS_CONFIG_FILE.exists():
        config = _default_config()
        save_providers_config(config)
        return config

    try:
        with open(PROVIDERS_CONFIG_FILE, "rb") as f:
            config = tomllib.load(f)

        if not isinstance(config, dict):
            raise ValueError("providers.toml must contain a table")

        # Ensure every known provider has the expected structure.
        for provider, values in _default_config().items():
            if provider not in config:
                config[provider] = dict(values)
                continue
            if not isinstance(config[provider], dict):
                config[provider] = dict(values)
                continue
            config[provider].setdefault("api_key", "")
            config[provider].setdefault("models", list(values["models"]))
            if provider == "compatible":
                endpoints = config[provider].get("endpoints")
                config[provider]["endpoints"] = endpoints if isinstance(endpoints, list) else []

        return config

    except (tomllib.TOMLDecodeError, ValueError, OSError) as e:
        print(f"Warning: Could not load providers config: {e}")
        return _default_config()


def config_problem() -> str:
    """Why the saved file cannot be rewritten without losing what is in it."""
    try:
        with open(PROVIDERS_CONFIG_FILE, "rb") as f:
            tomllib.load(f)
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as e:
        return f"{PROVIDERS_CONFIG_FILE} cannot be read, so nothing was saved: {e}"
    return ""


def save_provider_config(provider_name: str, config: Dict[str, Any]) -> bool:
    """
    Save configuration for a specific provider.

    Returns:
        True if successful, False otherwise
    """
    try:
        with _config_lock:
            problem = config_problem()
            if problem:
                print(f"Error: {problem}")
                return False
            current_config = get_providers_config()
            current_config[provider_name] = config
            return save_providers_config(current_config)
    except Exception as e:
        print(f"Error saving provider config: {e}")
        return False


def save_providers_config(config: Dict[str, Dict[str, Any]]) -> bool:
    """
    Save providers configuration to file.

    Returns:
        True if successful, False otherwise
    """
    temporary = None
    try:
        payload = _dump_toml(config)
        with _config_lock:
            _ensure_config_dir()
            fd, temporary = tempfile.mkstemp(prefix=".providers-", suffix=".tmp", dir=CONFIG_DIR)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, PROVIDERS_CONFIG_FILE)
            temporary = None
        return True
    except Exception as e:
        print(f"Error saving providers config: {e}")
        return False
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def get_default_models(provider_name: str) -> list:
    """Get default models for a provider."""
    defaults = {
        "chatgpt": [],
        "claude": [
            "claude-sonnet-5-5",
            "claude-opus-5-5",
            "claude-haiku-5-5",
            "claude-fable-5-1",
        ],
        "gemini": [
            "gemini-4-argon",
            "gemini-3.8-flash",
            "gemini-3.1-pro-preview",
            "gemini-3.5-flash-lite",
        ],
        "freebuff": ["mimo/mimo-v2.5"],
        "qoder": ["auto", "performance", "efficient", "ultimate"],
        "nvidia": ["nemotron-3"],
        "openrouter": ["openai/gpt-3.5-turbo"],
        "luna": ["luna-2"],
        "ourfree": [
            "deepseek-v4.1-flash-free",
            "deepseek-v4-flash-free",
        ],
        "howtofix": [],
        "copilot": [],
        "wusrouter": [],
        "kilo": ["kilo-auto/free", "openrouter/free"],
    }

    return defaults.get(provider_name, [])
