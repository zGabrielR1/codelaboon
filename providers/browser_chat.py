"""Text chat through Codelaboon's Firefox extension on chat websites.

Generalizes the Claude.ai browser provider: the user signs in to the
chat site in Firefox, loads the temporary add-on
(``codelaboon/integrations/chat-browser``), and replies are driven in
the signed-in page through the one-request loopback bridge.  These
providers are text-only (no tool calling) and join Free (Auto) routing
when enabled; they are never probed automatically.
"""

import json
import secrets
import time
import webbrowser
from pathlib import Path

from requests import Response

from codelaboon.paths import config_dir
from providers.base import BaseProvider
from providers.claude.firefox_bridge import SITES, chat as bridge_chat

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


def setup_site(site):
    manifest = enable_site(site)
    label = SITES[site]["label"]
    print("In Firefox, open about:debugging#/runtime/this-firefox and select Load Temporary Add-on.")
    print(f"Select this manifest: {manifest}")
    print(f"Sign in to {label} in that tab, then run codelaboon {site}-browser test.")
    webbrowser.open(SITES[site]["start_url"], new=2)


def test_site(site):
    provider_class = {"kimi": KimiProvider, "deepseek": DeepSeekProvider, "glm": GLMProvider}.get(site)
    if provider_class is None:
        raise ValueError(f"Unknown browser chat site: {site}")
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
        if not messages or messages[-1].get("role") != "user":
            raise ValueError(f"{self.site_label} browser chat requires a final user message.")
        parts = []
        for message in messages:
            role, content = message.get("role"), message.get("content")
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
    """Kimi (Moonshot) web chat through a signed-in Firefox session."""

    site_id = "kimi"
    site_label = "Kimi"
    display_name = "Kimi (Firefox)"
    model_names = {MODEL: "Kimi · Browser default (Firefox)"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in Kimi session."}


class GLMProvider(BaseBrowserChatProvider):
    """GLM (Z.ai) web chat through a signed-in Firefox session."""

    site_id = "glm"
    site_label = "GLM"
    display_name = "GLM (Firefox)"
    model_names = {MODEL: "GLM · Browser default (Firefox)"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in GLM (Z.ai) session."}


class DeepSeekProvider(BaseBrowserChatProvider):
    """DeepSeek web chat through a signed-in Firefox session."""

    site_id = "deepseek"
    site_label = "DeepSeek"
    display_name = "DeepSeek (Firefox)"
    model_names = {MODEL: "DeepSeek · Browser default (Firefox)"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in DeepSeek session."}
