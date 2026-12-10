"""Multiple user-configured OpenAI-compatible endpoints.

Each endpoint is stored in ``providers.toml`` under ``[compatible]`` as one
inline-table entry in ``endpoints`` and loaded as its own provider named by
its slug id, so models appear as ``<endpoint-id>/<model>`` (for example
``kitani/<model>``) alongside the built-in providers.  Anything a provider
catalogue can tell us -- whether the base URL still answers, which models
it lists, and which of those models are explicitly free -- is available
secret-free through :func:`inspect_endpoints` and ``codelaboon compatible``.

``KNOWN_FREE_SOURCES`` is the extension point for future discovery: a
curated catalogue of signup-required free endpoints that ``compatible
sources`` can suggest.  It is deliberately data-only; no network is needed
to list it, and entries are never added to the configuration implicitly.
"""

import argparse
import json
import re
import sys
from urllib.parse import urlsplit

RESERVED_IDS = {
    "free", "task", "local", "chatgpt", "claude", "claude_browser",
    "gemini", "freebuff", "hermes", "qoder", "copilot", "nvidia", "openrouter",
    "openrouter_free", "luna", "ourfree", "kilo", "pollinations", "howtofix",
    "vercel", "vercel_free", "freeai", "mistral_labs", "groq", "cerebras",
    "zai_free", "wusrouter", "windsurf", "devin",
}

_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

# Curated signup-required free OpenAI-compatible sources.  ``free_lane`` is
# only asserted where the operator of the endpoint documents free models;
# model-level zero pricing is always rechecked live from the catalogue.
KNOWN_FREE_SOURCES = (
    {
        "name": "Kitani",
        "base_url": "https://api.kitani.ai/v1",
        "signup_url": "",
        "free_lane": True,
        "notes": "Free models reported by the operator; confirm live with `compatible check`.",
    },
)


def slugify(name):
    """A stable provider id for an endpoint display name."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    slug = re.sub(r"_+", "_", slug)[:40].strip("_")
    if not slug or not slug[0].isalnum():
        slug = "endpoint_" + slug if slug else "endpoint"
    return slug


def validate_base_url(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A base URL is required for a compatible endpoint")
    cleaned = value.strip().rstrip("/")
    if len(cleaned) > 512 or any(ord(char) < 32 or char.isspace() for char in cleaned):
        raise ValueError("Base URL must not contain whitespace or control characters")
    parsed = urlsplit(cleaned)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or (parsed.scheme == "http" and parsed.hostname not in _LOOPBACK_HOSTS)):
        raise ValueError(
            "Compatible endpoints require an HTTPS base URL "
            "(HTTP is allowed only for loopback servers)")
    return cleaned


def validate_signup_url(value):
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or len(value) > 512 or any(
            ord(char) < 32 or char.isspace() for char in value):
        raise ValueError("Signup URL must not contain whitespace or control characters")
    parsed = urlsplit(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Signup URL must be an HTTPS URL without embedded credentials")
    return value.strip()


def _clean_models(values):
    if values is None:
        return []
    if isinstance(values, str):
        values = [item.strip() for item in values.split(",")]
    if not isinstance(values, list):
        raise ValueError("Endpoint models must be a list of model ids")
    models = []
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > 512:
            raise ValueError("Endpoint model ids must be non-empty strings")
        if value.strip() not in models:
            models.append(value.strip())
    return models


def _assign_id(name, taken, preferred=""):
    candidate = preferred if isinstance(preferred, str) and preferred else ""
    if candidate and (candidate in RESERVED_IDS or candidate in taken
                       or slugify(candidate) != candidate):
        candidate = ""
    if not candidate:
        candidate = slugify(name)
        if candidate in RESERVED_IDS:
            candidate = "compat_" + candidate
    base, suffix = candidate, 2
    while candidate in taken:
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


def normalize_endpoint(raw, taken=()):
    """Validate one stored/entered endpoint and assign it a stable provider id."""
    if not isinstance(raw, dict):
        raise ValueError("Each compatible endpoint must be a table")
    name = str(raw.get("name") or "").strip()
    if not name or len(name) > 64 or any(ord(char) < 32 for char in name):
        raise ValueError("Endpoint name must be 1-64 printable characters")
    api_key = raw.get("api_key") or ""
    if not isinstance(api_key, str) or len(api_key) > 16000 or any(
            ord(char) < 32 for char in api_key):
        raise ValueError("Endpoint API key contains invalid characters")
    env = str(raw.get("env") or "").strip()
    if env and not (env.isidentifier() and env.isascii() and not env[0].isdigit()):
        raise ValueError("Endpoint env must be a valid environment variable name")
    endpoint = {
        "name": name,
        "id": _assign_id(name, set(taken), str(raw.get("id") or "")),
        "base_url": validate_base_url(raw.get("base_url")),
        "api_key": api_key.strip(),
        "models": _clean_models(raw.get("models")),
    }
    if raw.get("free") is True:
        endpoint["free"] = True
    if raw.get("keyless") is True:
        endpoint["keyless"] = True
    signup = validate_signup_url(raw.get("signup_url"))
    if signup:
        endpoint["signup_url"] = signup
    if env:
        endpoint["env"] = env
    if raw.get("enabled") is False:
        endpoint["enabled"] = False
    return endpoint


def _compatible_section(config):
    section = config.get("compatible")
    if not isinstance(section, dict):
        section = {}
        config["compatible"] = section
    section.setdefault("api_key", "")
    section.setdefault("base_url", "")
    section.setdefault("models", [])
    if not isinstance(section.get("endpoints"), list):
        section["endpoints"] = []
    return section


def stored_endpoints(config=None):
    """Normalized endpoints from a providers config (or the saved one).

    Invalid rows are skipped rather than breaking every other provider;
    the legacy single ``[compatible]`` key/URL pair becomes one endpoint.
    """
    if config is None:
        from config.providers import get_providers_config

        config = get_providers_config()
    if not isinstance(config, dict):
        return []
    section = config.get("compatible")
    if not isinstance(section, dict):
        return []
    rows = section.get("endpoints") if isinstance(section.get("endpoints"), list) else []
    endpoints, taken = [], set()
    for raw in rows:
        try:
            endpoint = normalize_endpoint(raw, taken)
        except ValueError:
            continue
        taken.add(endpoint["id"])
        endpoints.append(endpoint)
    if not endpoints:
        base_url = str(section.get("base_url") or "").strip()
        api_key = str(section.get("api_key") or "").strip()
        if base_url:
            try:
                legacy = normalize_endpoint(
                    {"name": "Compatible", "id": "compatible", "base_url": base_url,
                     "api_key": api_key,
                     "models": section.get("models") if isinstance(section.get("models"), list) else []},
                    taken)
            except ValueError:
                legacy = None
            if legacy is not None:
                endpoints.append(legacy)
    elif str(section.get("base_url") or "").strip() and not any(
            item["base_url"] == str(section["base_url"]).strip().rstrip("/")
            for item in endpoints):
        # A legacy pair saved next to real endpoints is still one endpoint.
        try:
            endpoints.append(normalize_endpoint(
                {"name": "Compatible", "id": "compatible",
                 "base_url": section.get("base_url"), "api_key": section.get("api_key"),
                 "models": section.get("models") if isinstance(section.get("models"), list) else []},
                taken))
        except ValueError:
            pass
    return endpoints


def _save(section):
    from config.providers import get_providers_config, save_provider_config

    config = get_providers_config()
    config["compatible"] = section
    return save_provider_config("compatible", section)


def add_endpoint(raw, config=None):
    """Validate and persist one endpoint; returns the stored endpoint."""
    from config.providers import get_providers_config

    config = get_providers_config() if config is None else config
    section = _compatible_section(config)
    current = stored_endpoints(config)
    endpoint = normalize_endpoint(raw, {item["id"] for item in current})
    section["endpoints"] = [*current, endpoint]
    if not _save(section):
        raise OSError("Could not save provider settings")
    return endpoint


def remove_endpoint(identifier, config=None):
    """Remove an endpoint by provider id or display name; returns it or None."""
    from config.providers import get_providers_config

    config = get_providers_config() if config is None else config
    section = _compatible_section(config)
    current = stored_endpoints(config)
    wanted = str(identifier or "").strip()
    removed = next((item for item in current
                    if item["id"] == wanted or item["name"].lower() == wanted.lower()
                    or slugify(item["name"]) == slugify(wanted)), None)
    if removed is None:
        return None
    section["endpoints"] = [item for item in current if item is not removed]
    if not _save(section):
        raise OSError("Could not save provider settings")
    return removed


def update_endpoint(identifier, changes, config=None):
    """Replace fields of one endpoint (by id or name); returns the new row."""
    from config.providers import get_providers_config

    config = get_providers_config() if config is None else config
    section = _compatible_section(config)
    current = stored_endpoints(config)
    for index, endpoint in enumerate(current):
        if (endpoint["id"] == identifier or endpoint["name"].lower() == str(identifier).lower()
                or slugify(endpoint["name"]) == slugify(str(identifier))):
            merged = {**endpoint, **changes}
            taken = {item["id"] for position, item in enumerate(current) if position != index}
            updated = normalize_endpoint(merged, taken)
            current[index] = updated
            section["endpoints"] = current
            if not _save(section):
                raise OSError("Could not save provider settings")
            return updated
    return None


def interactive_configure(provider_name):
    """Interactive add/edit used by ``codelaboon configure``; prints the outcome."""
    import getpass

    existing = find_endpoint(provider_name) if provider_name != "compatible" else None
    if provider_name == "compatible" or existing is None:
        name = input("Endpoint name (e.g. Kitani): ").strip()
        if not name:
            print("No endpoint name provided. Using existing configuration.")
            return False
        base_url = input("Base URL (e.g. https://api.kitani.ai/v1): ").strip()
        api_key = getpass.getpass("API key (blank when keyless): ").strip()
        free = input("Does this lane only serve free models? [y/N]: ").strip().lower() in ("y", "yes")
        try:
            endpoint = add_endpoint({"name": name, "base_url": base_url, "api_key": api_key,
                                     "free": free, "keyless": not api_key})
        except (ValueError, OSError) as error:
            print(f"Could not configure endpoint: {error}")
            return False
        print(f"Added compatible endpoint {endpoint['id']} ({endpoint['base_url']}). "
              "Run `codelaboon compatible check` to probe it.")
        return True
    print(f"Configuring compatible endpoint {existing['id']} ({existing['base_url']}):")
    api_key = getpass.getpass("API key (blank to keep the saved key): ").strip()
    base_url = input(f"Base URL [{existing['base_url']}]: ").strip()
    free_answer = input(f"Free lane only? [{'y' if existing.get('free') else 'n'}] "
                        "(y/n, blank to keep): ").strip().lower()
    changes = {}
    if api_key:
        changes["api_key"] = api_key
    if base_url:
        changes["base_url"] = base_url
    if free_answer in ("y", "yes"):
        changes["free"] = True
    elif free_answer in ("n", "no"):
        changes.pop("free", None)
        changes["free"] = False
    try:
        updated = update_endpoint(existing["id"], changes)
    except (ValueError, OSError) as error:
        print(f"Could not configure endpoint: {error}")
        return False
    if updated is None:
        print("Endpoint no longer exists.")
        return False
    print(f"Updated compatible endpoint {updated['id']}.")
    return True


def find_endpoint(identifier, config=None):
    wanted = str(identifier or "").strip()
    for endpoint in stored_endpoints(config):
        if (endpoint["id"] == wanted or endpoint["name"].lower() == wanted.lower()
                or slugify(endpoint["name"]) == slugify(wanted)
                or slugify(endpoint["name"]) == wanted):
            return endpoint
    return None


def make_provider(endpoint):
    from providers.compatible import CustomCompatibleProvider

    return CustomCompatibleProvider(
        api_key=endpoint.get("api_key", ""), models=endpoint.get("models", []),
        base_url=endpoint["base_url"], name=endpoint["name"],
        signup_url=endpoint.get("signup_url", ""), free=endpoint.get("free") is True,
        keyless=endpoint.get("keyless") is True, env=endpoint.get("env", ""),
        enabled=endpoint.get("enabled") is not False)


def inspect_endpoints(endpoints=None, live=False):
    """Secret-free endpoint rows, optionally with a live catalogue probe."""
    if endpoints is None:
        endpoints = stored_endpoints()
    rows = []
    for endpoint in endpoints:
        provider = make_provider(endpoint)
        row = {"id": endpoint["id"], "provider": endpoint["id"],
               "name": endpoint["name"], "base_url": endpoint["base_url"],
               "configured": bool(provider.validate_api_key()),
               "enabled": endpoint.get("enabled") is not False,
               "free": endpoint.get("free") is True,
               "keyless": endpoint.get("keyless") is True,
               "signup_url": endpoint.get("signup_url", ""),
               "status": "not checked", "exists": None}
        if live and row["enabled"]:
            checked = provider.check()
            row.update({key: checked[key] for key in
                        ("status", "exists", "reachable", "http_status", "models",
                         "free_models") if key in checked})
            if "error" in checked:
                row["error"] = checked["error"]
        rows.append(row)
    return rows


def known_sources(config=None):
    configured = {item["base_url"] for item in stored_endpoints(config)}
    return [dict(source, configured=source["base_url"] in configured)
            for source in KNOWN_FREE_SOURCES]


def main(arguments=None):
    parser = argparse.ArgumentParser(
        prog="codelaboon compatible",
        description="Manage multiple OpenAI-compatible endpoints")
    sub = parser.add_subparsers(dest="action", required=True)

    listing = sub.add_parser("list", help="List configured compatible endpoints")
    listing.add_argument("--json", action="store_true")

    add = sub.add_parser("add", help="Add an OpenAI-compatible endpoint")
    add.add_argument("name", help="Display name, e.g. Kitani")
    add.add_argument("--base-url", required=True, help="API base URL, e.g. https://api.kitani.ai/v1")
    add.add_argument("--api-key", help="API key (prompted when omitted, unless --keyless)")
    add.add_argument("--free", action="store_true",
                     help="Assert this lane only serves free models")
    add.add_argument("--keyless", action="store_true", help="Endpoint needs no API key")
    add.add_argument("--signup-url")
    add.add_argument("--env", help="Environment variable holding the API key")
    add.add_argument("--models", help="Comma-separated offline fallback model ids")
    add.add_argument("--disabled", action="store_true", help="Save disabled")

    remove = sub.add_parser("remove", help="Remove an endpoint by id or name")
    remove.add_argument("endpoint")

    check = sub.add_parser("check", help="Probe configured endpoints live")
    check.add_argument("endpoint", nargs="?", help="Only this endpoint id or name")
    check.add_argument("--json", action="store_true")

    sources = sub.add_parser("sources", help="Suggest known free signup endpoints")
    sources.add_argument("--json", action="store_true")

    args = parser.parse_args(arguments)
    try:
        if args.action == "list":
            rows = inspect_endpoints()
            if args.json:
                print(json.dumps(rows, indent=2))
                return 0
            elif not rows:
                print("No compatible endpoints configured. "
                      "Add one with: codelaboon compatible add Kitani --base-url https://api.kitani.ai/v1 --free")
            for row in rows:
                state = "configured" if row["configured"] else "not configured"
                if not row["enabled"]:
                    state += ", disabled"
                if row["free"]:
                    state += ", free lane"
                print(f"{row['id']}\t{row['base_url']}\t{state}")
            return 0
        if args.action == "add":
            api_key = args.api_key
            if api_key is None and not args.keyless:
                import getpass

                api_key = getpass.getpass("API key (blank for none): ")
            endpoint = add_endpoint({
                "name": args.name, "base_url": args.base_url, "api_key": api_key or "",
                "free": True if args.free else False,
                "keyless": True if args.keyless else False,
                "signup_url": args.signup_url or "", "env": args.env or "",
                "models": args.models, "enabled": False if args.disabled else True})
            print(f"Added compatible endpoint {endpoint['id']} ({endpoint['base_url']}). "
                  "Run `codelaboon compatible check` to probe it.")
            return 0
        if args.action == "remove":
            removed = remove_endpoint(args.endpoint)
            if removed is None:
                print(f"No compatible endpoint matches {args.endpoint!r}", file=sys.stderr)
                return 2
            print(f"Removed compatible endpoint {removed['id']}.")
            return 0
        if args.action == "check":
            endpoints = stored_endpoints()
            if args.endpoint:
                match = find_endpoint(args.endpoint)
                if match is None:
                    print(f"No compatible endpoint matches {args.endpoint!r}", file=sys.stderr)
                    return 2
                endpoints = [match]
            rows = inspect_endpoints(endpoints, live=True)
            if args.json:
                print(json.dumps(rows, indent=2))
            else:
                for row in rows:
                    print(f"{row['id']}: {row['status']} "
                          f"(exists={row['exists']}, http={row['http_status']}) "
                          f"models={len(row.get('models') or [])} "
                          f"free_models={len(row.get('free_models') or [])}")
                    for model in row.get("models") or []:
                        mark = "free" if model in (row.get("free_models") or []) else "  "
                        print(f"  [{mark}] {model}")
                if not rows:
                    print("No compatible endpoints configured.")
            healthy = bool(rows) and all(
                row["status"] == "ok" for row in rows if row["enabled"])
            return 0 if healthy else 1
        if args.action == "sources":
            rows = known_sources()
            if args.json:
                print(json.dumps(rows, indent=2))
                return 0
            for row in rows:
                state = "configured" if row["configured"] else "not configured"
                print(f"{row['name']}\t{row['base_url']}\t{state}")
                if row.get("signup_url"):
                    print(f"  sign up: {row['signup_url']}")
                print(f"  add with: codelaboon compatible add {row['name']} "
                      f"--base-url {row['base_url']}"
                      + (" --free" if row.get("free_lane") else ""))
            return 0
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
