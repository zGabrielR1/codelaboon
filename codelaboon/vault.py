"""Move configuration, API keys, sign-ins and website cookies between machines.

The export is one passphrase-encrypted file: scrypt derives the key and
AES-256-GCM encrypts and authenticates the contents.  Cookies are read through
the browser itself, because a profile's cookie database is tied to the account
of the machine that wrote it.
"""

import argparse
import base64
import fnmatch
import getpass
import json
import os
from pathlib import Path
import secrets
import sys
import time

from codelaboon.paths import config_dir

FORMAT = "codelaboon-export"
# Only these names are ever read from or written to the configuration folder.
FILES = ("providers.toml", "settings.json", "routing.json", "browser-providers.json",
         "*-session.json", "*-oauth.json", "*-device.json", "*-host.json",
         "*-machine.json", "*-fingerprint.json", "*-browser-extension-enabled")
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MIN_PASSPHRASE = 10
MAX_BYTES = 20 * 1024 * 1024


def allowed(name):
    return (name == os.path.basename(name) and "\\" not in name and name not in ("", ".", "..")
            and any(fnmatch.fnmatchcase(name, pattern) for pattern in FILES))


def _cipher(passphrase, salt, params):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    key = Scrypt(salt=salt, length=32, n=params["n"], r=params["r"], p=params["p"]).derive(
        passphrase.encode("utf-8"))
    return AESGCM(key)


def _header(document):
    return json.dumps({key: document[key] for key in ("format", "version", "kdf", "salt", "nonce")},
                      sort_keys=True).encode()


def seal(payload, passphrase):
    if len(passphrase) < MIN_PASSPHRASE:
        raise ValueError(f"Use a passphrase of at least {MIN_PASSPHRASE} characters.")
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    document = {"format": FORMAT, "version": 1, "kdf": dict(SCRYPT, name="scrypt"),
                "salt": base64.b64encode(salt).decode(), "nonce": base64.b64encode(nonce).decode()}
    data = _cipher(passphrase, salt, SCRYPT).encrypt(nonce, json.dumps(payload).encode(), _header(document))
    document["data"] = base64.b64encode(data).decode()
    return json.dumps(document)


def unseal(text, passphrase):
    from cryptography.exceptions import InvalidTag

    try:
        if len(text) > MAX_BYTES:
            raise ValueError
        document = json.loads(text)
        kdf = document["kdf"]
        # Bounded so a crafted file cannot exhaust memory before authentication.
        if document["format"] != FORMAT or document["version"] != 1 or kdf["name"] != "scrypt" \
                or not (2 ** 14 <= kdf["n"] <= 2 ** 17 and kdf["r"] == 8 and kdf["p"] == 1):
            raise ValueError
        salt, nonce, data = (base64.b64decode(document[key], validate=True)
                             for key in ("salt", "nonce", "data"))
        header = _header(document)
    except (ValueError, KeyError, TypeError):
        raise ValueError("This is not a Codelaboon export file.") from None
    try:
        return json.loads(_cipher(passphrase, salt, kdf).decrypt(nonce, data, header))
    except InvalidTag:
        raise ValueError("Wrong passphrase, or the file was changed.") from None


def collect(*, cookies=False, report=print):
    root = config_dir()
    files = {}
    for path in sorted(root.glob("*")) if root.is_dir() else []:
        if path.is_file() and not path.is_symlink() and allowed(path.name):
            files[path.name] = base64.b64encode(path.read_bytes()).decode()
    sites = {}
    if cookies:
        from providers import browser_custom, browser_headless
        from providers.browser_sites import SITES

        browser_custom.register()
        for site in SITES:
            if not (config_dir() / "browser" / "profiles" / site / "chromium").is_dir():
                continue
            try:
                sites[site] = browser_headless.export_session(site)
            except (ValueError, RuntimeError, OSError) as error:
                report(f"Skipped the {site} sign-in: {error}")
    return {"created": int(time.time()), "files": files, "sites": sites}


def export(destination, passphrase, *, cookies=False, report=print):
    destination = Path(destination)
    if destination.exists():
        raise ValueError(f"{destination} already exists.")
    payload = collect(cookies=cookies, report=report)
    text = seal(payload, passphrase)
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(text)
    return {"files": sorted(payload["files"]), "sites": sorted(payload["sites"])}


def restore(payload, *, overwrite=False, report=print):
    root = config_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    written, skipped = [], []
    for name, encoded in (payload.get("files") or {}).items():
        if not allowed(name):
            report(f"Ignored an unexpected entry: {name!r}")
            continue
        target = root / name
        data = base64.b64decode(encoded)
        if target.exists():
            if target.read_bytes() == data:
                continue
            if not overwrite:
                skipped.append(name)
                continue
            backup = root / "backups" / str(int(time.time()))
            backup.mkdir(mode=0o700, parents=True, exist_ok=True)
            (backup / name).write_bytes(target.read_bytes())
        pending = root / (name + ".import")
        descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.replace(pending, target)
        written.append(name)
    sites = []
    for site, session in (payload.get("sites") or {}).items():
        from providers import browser_custom, browser_headless
        from providers.browser_sites import SITES

        browser_custom.register()
        if site not in SITES:
            continue
        try:
            browser_headless.import_session(site, session)
            sites.append(site)
        except (ValueError, RuntimeError, OSError) as error:
            report(f"Could not restore the {site} sign-in: {error}")
    return {"files": written, "kept": skipped, "sites": sites}


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="codelaboon vault",
                                     description="Encrypted export and import of configuration and sign-ins.")
    parser.add_argument("action", choices=("export", "import"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--cookies", action="store_true", help="Include website sign-ins (export)")
    parser.add_argument("--overwrite", action="store_true", help="Replace differing files (import); old ones are backed up")
    args = parser.parse_args(arguments)
    try:
        if args.action == "import" and not args.file.is_file():
            raise ValueError(f"No such file: {args.file}")
        passphrase = os.environ.get("CODELABOON_VAULT_PASSPHRASE") or getpass.getpass("Passphrase: ")
        if args.action == "export":
            if not os.environ.get("CODELABOON_VAULT_PASSPHRASE") and getpass.getpass("Repeat it: ") != passphrase:
                raise ValueError("The passphrases differ.")
            result = export(args.file, passphrase, cookies=args.cookies)
            print(f"Encrypted {len(result['files'])} files and {len(result['sites'])} website sign-ins to {args.file}.")
        else:
            result = restore(unseal(args.file.read_text(encoding="utf-8"), passphrase), overwrite=args.overwrite)
            print(f"Restored {len(result['files'])} files and {len(result['sites'])} website sign-ins.")
            if result["kept"]:
                print("Kept the existing: " + ", ".join(result["kept"]) + ". Use --overwrite to replace them.")
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0
