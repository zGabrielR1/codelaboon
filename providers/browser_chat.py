"""Text chat through a signed-in chat website in a headless browser.

Codelaboon drives the chat page over the Chrome DevTools Protocol using its
own Chrome/Edge/Chromium profile, so no specific desktop
browser or browser add-on is required.  Sign in once with the ``login``
command, which opens Codelaboon's owner-only profile for the site.  The
existing browser-extension loopback bridge remains as a fallback when no
headless engine is available.  The sites are text-only, so tool
calling is emulated in text) and join Free (Auto) routing when enabled; they are never probed
automatically.
"""

import os
from pathlib import Path

from codelaboon.paths import config_dir
from providers import browser_custom, browser_headless, browser_protocol, browser_sessions
from providers.base import BaseProvider
from providers.browser_sites import SITES as SITE_REGISTRY
from providers.claude.firefox_bridge import SITES, chat as extension_chat

MODEL = "web-default"
PICKED = "web:"  # "web:<name in the site's model menu>"
MAX_MESSAGE_CHARS = 120_000
HANDOFF = ("This chat is getting long. Write a handoff summary so a new chat can continue the work: "
           "the goal, decisions made, files and commands involved, current state, and what remains. "
           "Reply with the summary only.")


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
    if site_config(site) is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    manifest = extension_manifest()
    marker = profile_marker(site)
    marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.touch(mode=0o600)
    return manifest


def browser_status(site):
    """What detection can actually prove about a browser-chat site.

    ``enabled`` is only the local setup marker — being signed in (and,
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
        hints.append("setup done — test the connection to verify sign-in "
                     "(sign in with codelaboon <site>-browser login)")
    else:
        hints.append("not set up: run Setup, sign in with the login command, "
                     "then Test connection")
    if executable:
        hints.append(f"Firefox found ({executable}, extension fallback)")
        if is_default is False:
            hints.append("not the default browser (fallback launches Firefox directly)")
    else:
        hints.append("extension fallback: Firefox not found — install it or set CODELABOON_FIREFOX")
    if not manifest_found:
        hints.append("extension fallback files missing from this installation")
    hints.append("temporary extension add-ons unload when the browser closes — reload after a restart")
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
    config = site_config(site)
    label = config["label"]
    print("Codelaboon uses your installed Chrome, Edge, Chromium, or Brave.")
    print(f"Run codelaboon {site}-browser login to sign in, then codelaboon {site}-browser test.")
    if site in SITES:
        print(f"Optional extension fallback manifest: {manifest}")
        print("Extension fallback: temporary add-ons unload when the browser closes; reload after a restart.")


def site_config(site):
    """Label and address of a built-in or user-added site."""
    return SITES.get(site) or SITE_REGISTRY.get(site)


def bridge_chat(prompt, *, background=False, site="claude", resume_url=None, model=None):
    """Run one prompt headlessly, falling back to the extension bridge."""
    config = site_config(site)
    if config is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    extra = {name: value for name, value in (("resume_url", resume_url), ("model", model)) if value}
    try:
        return browser_headless.chat(
            prompt,
            site=site,
            label=config["label"],
            start_url=config["start_url"],
            background=background,
            **extra,
        )
    except browser_headless.BrowserUnavailableError as unavailable:
        if resume_url or model or site not in SITES:
            raise ValueError(str(unavailable)) from unavailable
        try:
            return extension_chat(prompt, background=background, site=site)
        except ValueError as error:
            raise ValueError(
                f"{unavailable} The browser extension fallback also did not connect: {error}"
            ) from error


def test_site(site):
    provider_class = PROVIDER_CLASSES.get(site)
    if provider_class is None and SITE_REGISTRY.get(site, {}).get("custom"):
        provider_class = browser_custom.provider_class(site)
    if provider_class is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    if not profile_marker(site).is_file():
        enable_site(site)
    return provider_class("").chat(
        MODEL, [{"role": "user", "content": "Reply with only: Codelaboon browser bridge works."}]
    )


def discover_models(site):
    """Read and remember the models offered in the site's own menu."""
    config = site_config(site)
    if config is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    names = browser_headless.list_models(site=site, label=config["label"], start_url=config["start_url"])
    browser_sessions.cache_models(site, names)
    return names


class BaseBrowserChatProvider(BaseProvider):
    """A chat website used as a model, with retained chats and emulated tools."""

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
        if not self.validate_api_key():
            return []
        return [MODEL] + [PICKED + name for name in browser_sessions.cached_models(self.site_id)]

    def _setup_command(self):
        return f"codelaboon {self.site_id}-browser setup"

    def _bridge(self, prompt, **kwargs):
        return bridge_chat(prompt, site=self.site_id, **kwargs)

    def chat(self, model, messages, **kwargs):
        return self._converse(model, messages, **kwargs)[0]

    def _context_limit(self):
        try:
            return int(os.environ["CODELABOON_BROWSER_CONTEXT_CHARS"])
        except (KeyError, ValueError):
            return SITE_REGISTRY[self.site_id]["context_chars"]

    def _converse(self, model, messages, *, tools=None, tool_choice=None, session=None, background=False,
                  update=None, **_):
        """Return ``(text, tool_calls)`` for one turn of a conversation.

        With ``update`` the session keeps one lasting chat: ``messages`` open it, or a
        fresh one once it is full or gone, and otherwise only ``update`` is typed there.
        """
        if not self.validate_api_key():
            raise ValueError(f"Run {self._setup_command()} to enable the browser provider.")
        if model != MODEL and not (model.startswith(PICKED) and model[len(PICKED):].strip()):
            raise ValueError(f"Use web-default or web:MODEL for the {self.site_label} browser provider.")
        picked = model[len(PICKED):].strip() if model.startswith(PICKED) else None
        rows = browser_protocol.normalize(messages or [], self.site_label)
        if not any(row["role"] in ("user", "tool") for row in rows):
            last_role = rows[-1]["role"] if rows else None
            raise ValueError(
                f"{self.site_label} browser chat requires at least one user text message (last role: {last_role!r}).")
        functions = [] if tool_choice == "none" else browser_protocol.function_tools(tools)
        names = [function["name"] for function in functions]
        guide = ""
        if functions:
            required = tool_choice if tool_choice == "required" else (
                (tool_choice.get("function") or {}).get("name") if isinstance(tool_choice, dict) else None)
            guide = browser_protocol.tool_instructions(
                functions, required=required, budget=self._message_limit() // 2)
        session = session or os.environ.get("CODELABOON_BROWSER_SESSION", "")
        text_only = browser_protocol.wants_text(rows)

        lasting = browser_sessions.key(self.site_id, session, model, []) if update else None
        if lasting:
            stored, seen = browser_sessions.find(lasting), 0
        else:
            stored, seen = browser_sessions.resume(self.site_id, session, model, rows, names)
        url = stored["url"] if stored else None
        if url:
            prompt = update or browser_protocol.render(rows[seen:], continuing=True)
            used = stored.get("chars", 0)
            # An engine that is about to summarise its history itself needs no handoff first.
            room = self._context_limit() // 10 if text_only else 0
            if used + len(prompt) > self._context_limit() + room:
                # ``messages`` already hold all that a new lasting chat has to know.
                prompt = self._opening(rows, guide) if lasting else self._compact(url, rows, seen, guide, background)
                url, used = None, 0
        else:
            prompt, used = self._opening(rows, guide), 0
        closing = browser_protocol.reminder(
            required=tool_choice == "required", continuing=bool(url)) if functions and not text_only else ""
        prompt = browser_protocol.shorten(prompt, self._message_limit() - len(closing))
        if not prompt.strip():
            raise ValueError(f"{self.site_label} browser chat requires a nonempty prompt.")

        options = {name: value for name, value in (("resume_url", url), ("model", picked)) if value}
        prompt += closing
        browser_headless.last.url = None
        try:
            reply = self._bridge(prompt, background=background, **options)
        except ValueError as error:
            if not url or "saved chat could not be reopened" not in str(error):
                raise
            # The chat was deleted on the website: rebuild it from the full history.
            closing = closing and browser_protocol.reminder(required=tool_choice == "required")
            prompt, used = browser_protocol.shorten(
                self._opening(rows, guide), self._message_limit() - len(closing)) + closing, 0
            options.pop("resume_url")
            reply = self._bridge(prompt, background=background, **options)
        text, calls = browser_protocol.parse_tool_calls(reply, set(names)) if names else (reply, [])
        answered = rows + [{"role": "assistant", "content": reply}]
        chat_url = getattr(browser_headless.last, "url", None)
        if chat_url and chat_url.rstrip("/") == SITE_REGISTRY[self.site_id]["start_url"].rstrip("/"):
            chat_url = None  # The page has no address of its own to return to.
        browser_sessions.remember(
            lasting or browser_sessions.key(self.site_id, session, model, answered, names),
            chat_url, used + len(prompt) + len(reply), self.site_id, lasting=bool(lasting))
        return text, calls

    def _message_limit(self):
        """Longest single message the site's chat box takes."""
        from providers.browser_sites import SITES
        site = SITES.get(self.site_id) or {}
        return min(MAX_MESSAGE_CHARS, self._context_limit(), site.get("message_chars") or MAX_MESSAGE_CHARS)

    def _opening(self, rows, guide):
        """First message of a new chat: tool guide plus the transcript, shortened if huge."""
        if guide:
            rows = [{"role": "system", "content": guide}] + rows
        # The tool guide leads the message and must survive the shortening.
        return browser_protocol.shorten(
            browser_protocol.render(rows), self._message_limit(), keep=len(guide) + 16 if guide else 0)

    def _compact(self, url, rows, seen, guide, background):
        """Ask the full chat for a handoff, then open a new one with it."""
        try:
            summary = self._bridge(HANDOFF, background=background, resume_url=url)
        except ValueError:
            return self._opening(rows, guide)
        fixed = [row for row in rows if row["role"] == "system"]
        goal = next((row for row in rows if row["role"] == "user"), None)
        kept = fixed + ([goal] if goal else []) + [
            {"role": "system", "content": "Summary of the work so far:\n" + summary}]
        return self._opening(kept + [row for row in rows[seen:] if row is not goal], guide)

    def engine_response(self, model, body):
        """Answer the engine gateway, returning tool calls when the model asks for them."""
        title = browser_protocol.conversation_title(body.get("messages"), body.get("tools"))
        if title:
            return browser_protocol.completion_response(body, title)
        text, calls = self._converse(
            model, body.get("messages", []), tools=body.get("tools"),
            tool_choice=body.get("tool_choice"), background=True)
        return browser_protocol.completion_response(body, text, calls)


class KimiProvider(BaseBrowserChatProvider):
    """Kimi (Moonshot) web chat through a signed-in browser session."""

    site_id = "kimi"
    site_label = "Kimi"
    display_name = "Kimi (Browser)"
    model_names = {MODEL: "Kimi · Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in Kimi session."}


class GLMProvider(BaseBrowserChatProvider):
    """GLM (Z.ai) web chat through a signed-in browser session."""

    site_id = "glm"
    site_label = "GLM"
    display_name = "GLM (Browser)"
    model_names = {MODEL: "GLM · Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in GLM (Z.ai) session."}


class DeepSeekProvider(BaseBrowserChatProvider):
    """DeepSeek web chat through a signed-in browser session."""

    site_id = "deepseek"
    site_label = "DeepSeek"
    display_name = "DeepSeek (Browser)"
    model_names = {MODEL: "DeepSeek · Browser default"}
    model_descriptions = {MODEL: "Text chat using the model available in your signed-in DeepSeek session."}


class ChatGPTBrowserProvider(BaseBrowserChatProvider):
    """ChatGPT web chat through a signed-in browser session."""

    site_id = "chatgpt"
    site_label = "ChatGPT"
    display_name = "ChatGPT (Browser)"
    model_names = {MODEL: "ChatGPT · Browser default"}
    model_descriptions = {MODEL: "Chat using the model available in your signed-in ChatGPT session."}


class MuseProvider(BaseBrowserChatProvider):
    """Meta's Muse agent through a signed-in browser session."""

    site_id = "muse"
    site_label = "Muse"
    display_name = "Muse (Browser)"
    model_names = {MODEL: "Muse · Browser default"}
    model_descriptions = {MODEL: "Chat with your signed-in Muse agent. It can act on apps you connected to it."}


class GeminiBrowserProvider(BaseBrowserChatProvider):
    """Gemini web chat through a signed-in browser session."""

    site_id = "gemini"
    site_label = "Gemini"
    display_name = "Gemini (Browser)"
    model_names = {MODEL: "Gemini · Browser default"}
    model_descriptions = {MODEL: "Chat using the model available in your signed-in Gemini web session."}


class GrokBrowserProvider(BaseBrowserChatProvider):
    """Grok web chat through a signed-in browser session; the Grok Build engine is separate."""

    site_id = "grok"
    site_label = "Grok"
    display_name = "Grok (Browser)"
    model_names = {MODEL: "Grok \u00b7 Browser default"}
    model_descriptions = {MODEL: "Chat using the model available in your signed-in Grok web session."}


PROVIDER_CLASSES = {
    "grok": GrokBrowserProvider,
    "gemini": GeminiBrowserProvider,
    "chatgpt": ChatGPTBrowserProvider,
    "deepseek": DeepSeekProvider,
    "kimi": KimiProvider,
    "glm": GLMProvider,
    "muse": MuseProvider,
}
