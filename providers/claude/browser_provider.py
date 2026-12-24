"""Text chat through a signed-in Claude.ai page in a headless browser."""

from pathlib import Path

from codelaboon.paths import config_dir
from providers import browser_headless
from providers.browser_chat import BaseBrowserChatProvider
from providers.claude.firefox_bridge import chat as extension_chat

MODEL = "web-default"
START_URL = "https://claude.ai/new"
SITE_LABEL = "Claude.ai"


def profile_marker():
    return config_dir() / "claude-browser-extension-enabled"


def extension_manifest():
    manifest = Path(__file__).resolve().parents[2] / "codelaboon/integrations/claude-browser/manifest.json"
    if not manifest.is_file():
        raise ValueError("The Codelaboon browser extension files are missing.")
    return manifest


def enable():
    manifest = extension_manifest()
    marker = profile_marker()
    marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.touch(mode=0o600)
    return manifest


def setup():
    manifest = enable()
    print("Codelaboon uses your installed Chrome, Edge, Chromium, or Brave.")
    print(f"Run codelaboon claude-browser login to sign in, then codelaboon claude-browser test.")
    print(f"Optional extension fallback manifest: {manifest}")


def chat(prompt, *, background=False, resume_url=None, model=None):
    """Run one Claude.ai prompt headlessly, falling back to the extension bridge."""
    extra = {name: value for name, value in (("resume_url", resume_url), ("model", model)) if value}
    try:
        return browser_headless.chat(
            prompt,
            site="claude",
            label=SITE_LABEL,
            start_url=START_URL,
            background=background,
            **extra,
        )
    except browser_headless.BrowserUnavailableError as unavailable:
        if resume_url or model:
            raise ValueError(str(unavailable)) from unavailable
        try:
            return extension_chat(prompt, background=background, site="claude")
        except ValueError as error:
            raise ValueError(
                f"{unavailable} The browser extension fallback also did not connect: {error}"
            ) from error


def test_connection(provider):
    if not provider.validate_api_key():
        enable()
    return provider.chat(
        MODEL, [{"role": "user", "content": "Reply with only: Codelaboon browser bridge works."}]
    )


class ClaudeBrowserProvider(BaseBrowserChatProvider):
    """Use the account's current browser model."""

    site_id = "claude"
    site_label = SITE_LABEL
    display_name = "Claude.ai (Browser)"
    model_names = {MODEL: "Claude \u00b7 Browser default"}
    model_descriptions = {MODEL: "Chat using the model available in your signed-in Claude.ai session."}

    def validate_api_key(self):
        return profile_marker().is_file()

    def _setup_command(self):
        return "codelaboon claude-browser setup"

    def _bridge(self, prompt, **kwargs):
        return chat(prompt, **kwargs)
