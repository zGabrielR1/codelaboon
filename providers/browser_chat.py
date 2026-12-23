"""Text chat through a signed-in chat website in a headless browser.

Codelaboon drives the chat page over the Chrome DevTools Protocol using its
own isolated Obscura (or Chromium-family) profile, so no specific desktop
browser or browser add-on is required.  Sign in once in any browser; only the
site's cookies and local storage are imported into Codelaboon's owner-only
profile.  The
existing browser-extension loopback bridge remains as a fallback when no
headless engine is available.  These providers are text-only (no tool
calling) and join Free (Auto) routing when enabled; they are never probed
automatically.
"""

import json
import secrets
import time
import webbrowser
from pathlib import Path

from requests import Response

from codelaboon.paths import config_dir
from providers import browser_headless
from providers.base import BaseProvider
from providers.claude.firefox_bridge import SITES, chat as extension_chat

MODEL = "web-default"


def profile_marker(site):
    return config_dir() / f"{site}-browser-extension-enabled"


def extension_manifest():
    manifest = Path(__file__).resolve().parent.parent / "codelaboon/integrations/chat-browser/manifest.json"
    if not manifest.is_file():
        raise ValueError("The Codelaboon browser extension files are missing.")
    return manifest


def enable_site(site):
    if site == "claude":
        from providers.claude.browser_provider import enable

        return enable()
    if site not in SITES:
        raise ValueError(f"Unknown browser chat site: {site}")
    manifest = extension_manifest()
    marker = profile_marker(site)
    marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.touch(mode=0o600)
    return manifest


def browser_status(site):
    """What detection can actually prove about a browser-chat site.

    ``enabled`` is only the local setup marker ÔÇö being signed in (and,
    for the extension fallback, the add-on being loaded) can only be
    proven by running the bridge (Test connection). This reports the
    marker, Firefox presence/default status, and extension files so
    the UI can say exactly what is missing instead of a bare enabled.
    """
    from providers.claude.firefox_bridge import find_firefox, firefox_is_default

    if site == "claude":
        from providers.claude.browser_provider import profile_marker as claude_marker

        marker = claude_marker()
    else:
        marker = profile_marker(site)
    executable = find_firefox()
    is_default = firefox_is_default()
    try:
        manifest_found = extension_manifest().is_file()
    except ValueError:
        manifest_found = False
    hints = []
    if marker.is_file():
        hints.append("setup done ÔÇö test the connection to verify sign-in "
                     "(headless engine imports your browser cookies automatically)")
    else:
        hints.append("not set up: run Setup, sign in to the site in any "
                     "browser, then Test connection")
    if executable:
        hints.append(f"Firefox found ({executable}, extension fallback)")
        if is_default is False:
            hints.append("not the default browser (fallback launches Firefox directly)")
    else:
        hints.append("extension fallback: Firefox not found ÔÇö install it or set CODELABOON_FIREFOX")
    if not manifest_found:
        hints.append("extension fallback files missing from this installation")
    hints.append("temporary extension add-ons unload when the browser closes ÔÇö reload after a restart")
    return {
        "enabled": marker.is_file(),
        "firefox_found": bool(executable),
        "firefox_path": executable or "",
        "firefox_is_default": is_default,
        "manifest_found": manifest_found,
        "hint": "; ".join(hints),
    }


def setup_site(site):
    manifest = enable_site(site)
    config = SITES[site]
    label = config["label"]
    print("Codelaboon's headless browser engine needs no specific browser; it is prepared automatically on first test or chat.")
    print(f"Sign in to {label} in any browser (Firefox, Chrome, Edge, Brave, or Chromium), then run codelaboon {site}-browser test.")
    print(f"Optional extension fallback manifest: {manifest}")
    print("Extension fallback: temporary add-ons unload when the browser closes; reload after a restart.")
    print(f"Cookie import from your browser is automatic; an export can also be placed at {browser_headless.cookie_import_dir() / (site + '.json')}.")
    print(f"If {label} keeps its sign-in in localStorage, export it as JSON to {browser_headless.cookie_import_dir() / (site + '-storage.json')}.")
    webbrowser.open(config["start_url"], new=2)


def bridge_chat(prompt, *, background=False, site="claude"):
    """Run one prompt headlessly, falling back to the extension bridge."""
    config = SITES.get(site)
    if config is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    try:
        return browser_headless.chat(
            prompt,
            site=site,
            label=config["label"],
            start_url=config["start_url"],
            background=background,
            timeout=120.0,
        )
    except (browser_headless.BrowserUnavailableError, browser_headless.BrowserChatError) as headless_error:
        # Obscura/headless can be slow or fail to load heavy SPAs; fall back to the
        # pre-Obscura extension bridge when available.
        try:
            return extension_chat(prompt, background=background, site=site)
        except ValueError as error:
            raise ValueError(
                f"{headless_error} The browser extension fallback also did not connect: {error}"
            ) from error


def test_site(site):
    provider_class = {"kimi": KimiProvider, "deepseek": DeepSeekProvider, "glm": GLMProvider}.get(site)
    if provider_class is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    if not profile_marker(site).is_file():
        enable_site(site)
    return provider_class("").chat(
        MODEL, [{"role": "user", "content": "Reply with only: Codelaboon browser bridge works."}]
    )


class BaseBrowserChatProvider(BaseProvider):
    """Shared text-only chat through a signed-in browser chat page."""

    browser_chat = True
    site_id = ""
    site_label = ""
    display_name = ""
    model_names = {}
    model_descriptions = {}
    default_models = (MODEL,)

    def validate_api_key(self):
        return profile_marker(self.site_id).is_file()

    def list_models(self):
        return [MODEL] if self.validate_api_key() else []

    def chat(self, model, messages, **kwargs):
        if not self.validate_api_key():
            raise ValueError(
                f"Run codelaboon {self.site_id}-browser setup to enable the browser provider.")
        if model != MODEL:
            raise ValueError(f"Use web-default for the {self.site_label} browser provider.")
        if kwargs.get("tools"):
            raise ValueError(f"{self.site_label} browser chat supports text only.")
        if not messages or not any(m.get("role") == "user" for m in messages):
            last_role = messages[-1].get("role") if messages else None
            raise ValueError(
                f"{self.site_label} browser chat requires at least one user text message (last role: {last_role!r}).")
        parts = []
        for message in messages:
            role, content = message.get("role"), message.get("content")
            if role == "developer":
                role = "system"
            if isinstance(content, list):
                if any(part.get("type") != "text" for part in content):
                    raise ValueError(f"{self.site_label} browser chat accepts text input only.")
                content = "\n".join(part.get("text", "") for part in content)
            if role not in ("system", "user", "assistant") or not isinstance(content, str):
                raise ValueError(f"{self.site_label} browser chat supports text messages only.")
            parts.append(f"{role}:\n{content}" if len(messages) > 1 else content)
        prompt = "\n\n".join(parts)
        if not prompt.strip():
            raise ValueError(f"{self.site_label} browser chat requires a nonempty prompt.")
        return bridge_chat(prompt, background=kwargs.get("background", False), site=self.site_id)

    def engine_response(self, model, body):
        """Return a text completion on the shared engine gateway."""
        messages = []
        for message in body.get("messages", []):
            role = message.get("role")
            content = message.get("content")
            if message.get("tool_calls") or message.get("function_call") or role in ("tool", "function"):
                raise ValueError(f"Start a new text conversation to use {self.site_label} browser chat.")
            if role == "developer":
                role = "system"
            if isinstance(content, list):
                if any(part.get("type") != "text" for part in content):
                    raise ValueError(f"{self.site_label} browser chat accepts text input only.")
                content = "\n".join(part.get("text", "") for part in content)
            messages.append({"role": role, "content": content})

        reply = self.chat(model, messages, background=True)
        response = Response()
        response.status_code = 200
        response.encoding = "utf-8"
        response.codelaboon_google_oauth = False
        metadata = {
            "id": "chatcmpl-" + secrets.token_hex(12),
            "created": int(time.time()),
            "model": body["model"],
        }
        if body.get("stream"):
            response.headers["Content-Type"] = "text/event-stream"
            chunk = dict(metadata, object="chat.completion.chunk")
            data = (
                dict(chunk, choices=[{"index": 0, "delta": {"role": "assistant", "content": reply},
                                      "finish_reason": None}]),
                dict(chunk, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            )
            wire = "".join(f"data: {json.dumps(event)}\n\n" for event in data) + "data: [DONE]\n\n"
        else:
            response.headers["Content-Type"] = "application/json"
            wire = json.dumps(dict(
                metadata, object="chat.completion",
                choices=[{"index": 0, "message": {"role": "assistant", "content": reply},
                          "finish_reason": "stop"}],
            ))
        response._content = wire.encode("utf-8")
        response._content_consumed = True
        return response


class KimiProvider(BaseBrowserChatProvider):
    """Kimi (Moonshot) web chat through a signed-in browser session."""

    site_id = "kimi"
    site_label = "Kimi"
    display_name = "Kimi (Browser)"
    model_names = {MODEL: "Kimi ┬À Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in Kimi session."}


class GLMProvider(BaseBrowserChatProvider):
    """GLM (Z.ai) web chat through a signed-in browser session."""

    site_id = "glm"
    site_label = "GLM"
    display_name = "GLM (Browser)"
    model_names = {MODEL: "GLM ┬À Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in GLM (Z.ai) session."}


class DeepSeekProvider(BaseBrowserChatProvider):
    """DeepSeek web chat through a signed-in browser session."""

    site_id = "deepseek"
    site_label = "DeepSeek"
    display_name = "DeepSeek (Browser)"
    model_names = {MODEL: "DeepSeek ┬À Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in DeepSeek session."}
