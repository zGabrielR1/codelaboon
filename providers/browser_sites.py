"""The one list of chat websites Codelaboon can drive.

Every surface (CLI, web, gateway, routing) reads this registry, so adding a site
means adding it here plus its page selectors in ``cdp-automation.js``.
"""

SITES = {
    "claude": {
        "label": "Claude.ai", "provider": "claude_browser",
        "start_url": "https://claude.ai/new",
        "domains": ("claude.ai",), "origins": ("https://claude.ai",),
        "context_chars": 400_000,
    },
    "chatgpt": {
        "label": "ChatGPT", "provider": "chatgpt_browser",
        "start_url": "https://chatgpt.com/",
        "domains": ("chatgpt.com", "openai.com"), "origins": ("https://chatgpt.com",),
        "context_chars": 240_000,
    },
    "gemini": {
        "label": "Gemini", "provider": "gemini_browser",
        "start_url": "https://gemini.google.com/app",
        # Not all of google.com: cookie import and export must stay off mail and drive.
        "domains": ("gemini.google.com",), "origins": ("https://gemini.google.com",),
        "context_chars": 300_000,
        # The chat box silently drops anything past 32,000 characters.
        "message_chars": 30_000,
        # Gemini shows these as a reply when its own request failed.
        "error_replies": ("I seem to be encountering an error.", "Parece que encontrei um erro.",
                          "Something went wrong.", "Algo deu errado."),
        "extension": False,
    },
    "grok": {
        "label": "Grok", "provider": "grok_browser",
        "start_url": "https://grok.com/",
        # Not x.ai or x.com: those hold the account and the social network.
        "domains": ("grok.com",), "origins": ("https://grok.com",),
        "context_chars": 200_000,
        "extension": False,
    },
    "deepseek": {
        "label": "DeepSeek", "provider": "deepseek",
        "start_url": "https://chat.deepseek.com/",
        "domains": ("deepseek.com",), "origins": ("https://chat.deepseek.com",),
        "context_chars": 200_000,
    },
    "kimi": {
        "label": "Kimi", "provider": "kimi",
        "start_url": "https://www.kimi.com/",
        "domains": ("kimi.com",), "origins": ("https://www.kimi.com", "https://kimi.com"),
        "context_chars": 300_000,
    },
    "glm": {
        "label": "GLM (Z.ai)", "provider": "glm",
        "start_url": "https://chat.z.ai/",
        "domains": ("z.ai",), "origins": ("https://chat.z.ai",),
        "context_chars": 200_000,
    },
    # Meta's Muse is an agent with access to whatever the account connects,
    # so it is never part of automatic (free) routing.
    "muse": {
        "label": "Muse", "provider": "muse",
        "start_url": "https://muse.ai/",
        "domains": ("muse.ai",), "origins": ("https://muse.ai",),
        "context_chars": 100_000,
        "extension": False,  # The add-on does not cover this site.
    },
}

BUILTIN = dict(SITES)  # Websites the user adds join SITES at runtime.


def providers():
    return tuple(row["provider"] for row in SITES.values())


def site_for_provider(provider):
    return next((site for site, row in SITES.items() if row["provider"] == provider), None)


def is_browser_model(identifier):
    return str(identifier).removeprefix("codelaboon/").startswith(tuple(name + "/" for name in providers()))
