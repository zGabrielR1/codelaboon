"""Remember which website chat holds which conversation, and serialise access.

Engines resend the whole history on every request.  When the history matches a
chat Codelaboon already started, only the new messages are typed into that chat.
Otherwise a new chat receives the full transcript, so nothing is ever lost.
"""

import contextlib
import hashlib
import json
import os
import time

from codelaboon.paths import config_dir

MAX_ENTRIES = 400


def _directory():
    path = config_dir() / "browser"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def file_lock(name, timeout=600.0):
    """Cross-process lock. One browser profile can only be open once at a time."""
    with (_directory() / (name + ".lock")).open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        deadline = time.monotonic() + timeout
        while True:
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise ValueError(f"Another request is still using the {name} browser. Retry shortly.")
                time.sleep(0.25)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def key(site, session, model, rows, tool_names=()):
    """Identify a conversation by everything the user and tools said so far.

    Assistant text is left out because engines reformat it, and only the start of
    the system prompt is used because engines put clocks and file lists in it.
    """
    system = next((row["content"][:200] for row in rows if row["role"] == "system"), "")
    said = [[row["role"], row["content"].strip()] for row in rows if row["role"] not in ("system", "assistant")]
    turns = sum(row["role"] == "assistant" for row in rows)
    raw = json.dumps([site, session, model, sorted(tool_names), system, turns, said], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()


def _load():
    try:
        value = json.loads((_directory() / "sessions.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def find(identity):
    return _load().get(identity)


def resume(site, session, model, rows, tool_names=()):
    """The stored chat for a prefix of ``rows`` and how many rows it already has."""
    stored = _load()
    for index in range(len(rows) - 1, 0, -1):
        # A stored conversation ends with the assistant reply at rows[index-1].
        if rows[index - 1]["role"] != "assistant":
            continue
        row = stored.get(key(site, session, model, rows[:index], tool_names))
        if row:
            return row, index
    return None, 0


def remember(identity, url, chars, site, *, lasting=False):
    if not url:
        return
    with file_lock("sessions", timeout=30.0):
        stored = _load()
        stored[identity] = {"url": url, "chars": chars, "site": site, "updated": time.time()}
        if lasting:
            stored[identity]["lasting"] = True
        # Busy workers add an entry per reply; those must not push out a mission's lasting chat.
        order = sorted(stored, key=lambda name: (bool(stored[name].get("lasting")), stored[name].get("updated", 0)))
        for old in order[:-MAX_ENTRIES]:
            del stored[old]
        target = _directory() / "sessions.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(stored), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, target)


def forget(site=None):
    with file_lock("sessions", timeout=30.0):
        stored = {name: row for name, row in _load().items() if site and row.get("site") != site}
        (_directory() / "sessions.json").write_text(json.dumps(stored), encoding="utf-8")


def cached_models(site):
    try:
        value = json.loads((_directory() / "models.json").read_text(encoding="utf-8")).get(site, [])
        return [name for name in value if isinstance(name, str)]
    except (OSError, ValueError, AttributeError):
        return []


def cache_models(site, names):
    target = _directory() / "models.json"
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = {}
    value[site] = list(names)[:50]
    target.write_text(json.dumps(value), encoding="utf-8")
