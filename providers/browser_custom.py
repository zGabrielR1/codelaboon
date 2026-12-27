"""Chat websites the user adds, configured like compatible endpoints.

A custom site needs only a name and the address of its chat page.  Page
selectors are optional: without them the generic chat-box and reply detection
in ``cdp-automation.js`` is used.  An entry whose id is a built-in site
overrides that site's selectors, so a changed page can be fixed without a
release.
"""

import argparse
import json
import os
import re
import sys
from urllib.parse import urlsplit

from codelaboon.paths import config_dir
from providers.browser_sites import BUILTIN, SITES

FILE = "browser-providers.json"
PREFIX = "web_"
SELECTORS = ("composer", "send", "response", "stop", "signedOut", "modelSwitcher", "modelItem",
             "freshSelectors", "excludeResponse")


def path():
    return config_dir() / FILE


def stored():
    try:
        rows = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    result = []
    for row in rows if isinstance(rows, list) else []:
        try:
            result.append(normalize(row))
        except ValueError:
            continue
    return result


def _save(rows):
    try:
        json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        raise ValueError(f"{path()} cannot be read, so nothing was saved: {error}") from None
    path().parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    pending = path().with_suffix(".tmp")
    pending.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    os.replace(pending, path())


def normalize(raw):
    if not isinstance(raw, dict):
        raise ValueError("A website provider must be an object.")
    name = str(raw.get("name") or "").strip()
    identifier = str(raw.get("id") or "").strip().lower()
    if not identifier:
        identifier = PREFIX + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    builtin = identifier in BUILTIN
    if not builtin and not re.fullmatch(PREFIX + r"[a-z0-9_]{1,32}", identifier):
        raise ValueError("Give the website a short name using letters or digits.")
    url = str(raw.get("url") or (BUILTIN[identifier]["start_url"] if builtin else "")).strip()
    parts = urlsplit(url)
    local = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if (parts.scheme != "https" and not (parts.scheme == "http" and local)) or not parts.hostname or parts.username:
        raise ValueError("Enter the https address of the chat page, without credentials.")
    selectors = {}
    for key, value in (raw.get("selectors") or {}).items():
        values = [value] if isinstance(value, str) else value
        if key not in SELECTORS or not isinstance(values, list):
            raise ValueError(f"Unknown or invalid selector: {key}")
        values = [item.strip() for item in values if isinstance(item, str) and item.strip()]
        if len(values) > 12 or any(len(item) > 300 for item in values):
            raise ValueError(f"Too many or too long selectors for {key}.")
        if values:
            selectors[key] = values
    try:
        context = int(raw.get("context_chars") or 120_000)
    except (TypeError, ValueError):
        raise ValueError("The context size must be a number of characters.") from None
    if not 4_000 <= context <= 2_000_000:
        raise ValueError("The context size must be between 4,000 and 2,000,000 characters.")
    return {"id": identifier, "name": name or (BUILTIN[identifier]["label"] if builtin else identifier),
            "url": url, "selectors": selectors, "context_chars": context}


def add(raw):
    row = normalize(raw)
    rows = [other for other in stored() if other["id"] != row["id"]]
    if len(rows) >= 40:
        raise ValueError("At most 40 website providers can be configured.")
    _save(rows + [row])
    register()
    return row


def remove(identifier):
    rows = stored()
    kept = [row for row in rows if row["id"] != identifier]
    if len(kept) == len(rows):
        return False
    _save(kept)
    register()
    return True


def override(site):
    """Page settings handed to the automation script for ``site``, or None."""
    for row in stored():
        if row["id"] == site and (row["selectors"] or site not in BUILTIN):
            settings = dict(row["selectors"])
            if site not in BUILTIN:
                settings["label"] = row["name"]
            return settings
    return None


def register():
    """Make the shared site registry match the stored file."""
    rows = {row["id"]: row for row in stored() if row["id"] not in BUILTIN}
    for site in [site for site in SITES if site not in BUILTIN and site not in rows]:
        del SITES[site]
    for site, row in rows.items():
        parts = urlsplit(row["url"])
        SITES[site] = {
            "label": row["name"], "provider": site, "start_url": row["url"],
            "domains": (parts.hostname.removeprefix("www."),),
            "origins": (f"{parts.scheme}://{parts.netloc}",),
            "context_chars": row["context_chars"], "custom": True,
        }
    return rows


def provider_class(site):
    """A provider class for one custom site."""
    from providers.browser_chat import MODEL, BaseBrowserChatProvider

    label = SITES[site]["label"]
    return type("CustomBrowser_" + site, (BaseBrowserChatProvider,), {
        "site_id": site, "site_label": label, "display_name": label + " (Browser)",
        "model_names": {MODEL: label + " · Browser default"},
        "model_descriptions": {MODEL: f"Chat using the model on your signed-in {label} page."},
    })


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="codelaboon sites", description="Chat websites added as providers.")
    parser.add_argument("action", choices=("add", "list", "remove", "login", "test", "models"))
    parser.add_argument("name", nargs="?", help="Name for add; id for the other actions")
    parser.add_argument("--url", default="", help="Address of the chat page")
    parser.add_argument("--selector", action="append", default=[], metavar="KEY=CSS",
                        help="Page selector, repeatable. Keys: " + ", ".join(SELECTORS))
    parser.add_argument("--context-chars", type=int)
    args = parser.parse_args(arguments)
    try:
        register()
        if args.action == "list":
            for row in stored():
                print(f"{row['id']:<24} {row['url']}")
            return 0
        if not args.name:
            raise ValueError("Name the website.")
        if args.action == "add":
            selectors = {}
            for item in args.selector:
                key, separator, value = item.partition("=")
                if not separator:
                    raise ValueError("Write selectors as KEY=CSS.")
                selectors.setdefault(key, []).append(value)
            builtin = args.name in BUILTIN
            row = add({"id": args.name if builtin else "", "name": "" if builtin else args.name, "url": args.url,
                       "selectors": selectors, "context_chars": args.context_chars})
            print(f"Saved {row['id']}. Sign in with: codelaboon sites login {row['id']}")
            return 0
        if args.action == "remove":
            if not remove(args.name):
                raise ValueError("No such website provider.")
            return 0
        if args.name not in SITES:
            raise ValueError("No such website provider.")
        from providers import browser_chat, browser_headless

        if args.action == "login":
            browser_chat.enable_site(args.name)
            browser_headless.login(args.name, label=SITES[args.name]["label"],
                                   start_url=SITES[args.name]["start_url"])
        elif args.action == "test":
            print(browser_chat.test_site(args.name))
        else:
            print("\n".join(browser_chat.discover_models(args.name)) or "The site did not list any models.")
    except (ValueError, RuntimeError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0
