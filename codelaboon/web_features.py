"""Web API for website providers, encrypted export, the desktop operator and app profiles.

``web.py`` has already checked the origin and session token before calling in.
"""

from urllib.parse import parse_qs

from codelaboon import operator_agent, vault

MAX_BODY = vault.MAX_BYTES + 65536
GET = ("/api/web-providers", "/api/operator", "/api/operator/screen", "/api/desktop-apps")
POST = ("/api/web-providers", "/api/web-providers/remove", "/api/vault/export", "/api/vault/import",
        "/api/operator", "/api/operator/decide", "/api/operator/stop", "/api/desktop-apps")


def get(path, query):
    """Return ``(status, value, content_type or None)``."""
    if path == "/api/web-providers":
        from providers import browser_custom

        return 200, {"sites": browser_custom.stored(), "selectors": browser_custom.SELECTORS}, None
    if path == "/api/operator":
        return 200, {"runs": operator_agent.latest()}, None
    if path == "/api/operator/screen":
        identifier = parse_qs(query).get("id", [""])[0]
        operator_agent.read(identifier)
        screen = operator_agent.runs_root() / identifier / "screen.png"
        if not screen.is_file():
            return 404, {"error": "No screenshot yet."}, None
        return 200, screen.read_bytes(), "image/png"
    from codelaboon import desktop_apps

    return 200, {"apps": desktop_apps.detect()}, None


def post(path, body, reload_providers):
    """Return ``(status, value)``; ``reload_providers`` runs after settings change."""
    if path == "/api/web-providers":
        from providers import browser_custom

        row = browser_custom.add(body)
        reload_providers()
        return 200, {"site": row}
    if path == "/api/web-providers/remove":
        from providers import browser_custom

        removed = browser_custom.remove(str(body.get("id") or ""))
        reload_providers()
        return (200, {"removed": True}) if removed else (404, {"error": "No such website provider."})
    if path == "/api/vault/export":
        notes = []
        payload = vault.collect(cookies=body.get("cookies") is True, report=notes.append)
        return 200, {"data": vault.seal(payload, str(body.get("passphrase") or "")),
                     "files": len(payload["files"]), "sites": sorted(payload["sites"]), "notes": notes}
    if path == "/api/vault/import":
        notes = []
        payload = vault.unseal(str(body.get("data") or ""), str(body.get("passphrase") or ""))
        result = vault.restore(payload, overwrite=body.get("overwrite") is True, report=notes.append)
        reload_providers()
        return 200, dict(result, notes=notes)
    if path == "/api/desktop-apps":
        from codelaboon import desktop_apps

        app, action = str(body.get("app") or ""), body.get("action")
        model = str(body.get("model") or "free").strip()
        if action == "restore":
            return 200, {"message": "Restored " + desktop_apps.restore(app) + ". Restart the app."}
        if action == "test":
            started = desktop_apps.start_gateway(model)
            try:
                desktop_apps.verify(app, model)
            finally:
                if started:
                    desktop_apps.stop_gateway()
            return 200, {"message": model + " answered through the gateway."}
        if action != "launch":
            return 400, {"error": "Unknown action."}
        target, opened = desktop_apps.launch(app, model)
        return 200, {"message": " ".join((
            "Configured " + target + ".",
            "The gateway runs in the background until you restore.",
            "Quit and reopen the app if it was already open." if opened else "Open the app yourself."))}
    if path == "/api/operator":
        return 200, operator_agent.start(
            str(body.get("goal") or ""), str(body.get("model") or ""),
            approval=str(body.get("approval") or "sensitive"), max_steps=body.get("max_steps") or 40)
    if path == "/api/operator/decide":
        operator_agent.decide(str(body.get("id") or ""), body.get("step"), body.get("approve") is True)
        return 200, {"recorded": True}
    operator_agent.stop(str(body.get("id") or ""))
    return 200, {"stopped": True}
