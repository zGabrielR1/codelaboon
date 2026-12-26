"""Update codelaboon in place.

When running from a source checkout this pulls the latest changes (if it is a
git repository) and reinstalls the package for the current user so a new
terminal/session picks up the updated ``codelaboon`` command. When no checkout
is available, it installs a checksum-verified newer official release wheel.
Either way, engines that are already installed are then refreshed to the
versions this release pins (``--no-engine-update`` opts out).

This addresses the common "I changed or pulled code but it didn't take effect"
case: the running interpreter may still import an older installed copy until it
is reinstalled.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional


def _is_git_checkout(root: Path) -> bool:
    git = root / ".git"
    return git.exists()


def _run(command: list[str], cwd: Path) -> tuple[int, str]:
    completed = subprocess.run(
        command,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()
    return completed.returncode, output


def update(editable: bool = True, pull: bool = True, runtime: bool = False, engine="opencode", check_runtime=True, engine_update=True) -> bool:
    """Update from the current source checkout and reinstall.

    Returns True on success.
    """
    from codelaboon.install import _banner, _step, install_package, user_scripts_dir

    root = Path(__file__).resolve().parent.parent
    has_checkout = (root / "pyproject.toml").is_file()
    interactive = callable(getattr(sys.stdout, "isatty", None)) and sys.stdout.isatty()

    if interactive:
        _banner('update and recovery')

    if not has_checkout:
        from codelaboon.release_update import install_latest
        ok, _ = _step('Install verified release', install_latest)
        if not ok:
            return False
        if not finish_runtime_update(root, runtime, engine, check_runtime, engine_update):
            return False
        print('Restart Codelaboon to use the update.')
        return True

    git_output = ""
    if pull and _is_git_checkout(root) and shutil.which("git"):
        def do_pull() -> tuple[bool, str]:
            nonlocal git_output
            code, output = _run(["git", "pull", "--ff-only"], root)
            git_output = output
            if code != 0:
                short = output.splitlines()[-1] if output else "skipped"
                return False, short[:80]
            first = output.splitlines()[0] if output else "up to date"
            return True, first[:80]

        ok, _ = _step("Pull latest changes", do_pull)
        if not ok:
            print("Update stopped. Resolve the pull failure, or use --no-pull to reinstall local changes.")
            return False
    elif pull and _is_git_checkout(root):
        print('Update stopped: Git is unavailable. Install Git or use --no-pull to reinstall local source.')
        return False
    elif pull:
        _step("Pull latest changes", lambda: (True, "not a git checkout"))

    pip_output = ""

    def do_install() -> tuple[bool, str]:
        nonlocal pip_output
        code, output = install_package(editable=editable, quiet=True)
        pip_output = output
        if code != 0:
            return False, "pip install failed"
        return True, "installed"

    ok, _ = _step(
        "Reinstall package",
        do_install,
        detail="editable" if editable else "user",
    )
    if not ok:
        if pip_output:
            tail = "\n".join(pip_output.splitlines()[-12:])
            print("\n  pip output:")
            print("  " + "\n  ".join(tail.splitlines()))
        return False

    if not finish_runtime_update(root, runtime, engine, check_runtime, engine_update):
        return False

    scripts = user_scripts_dir()
    print()
    print(f"  codelaboon updated from: {root}")
    print(f"  Scripts directory: {scripts}")
    print("  Restart `codelaboon` (open a new terminal if PATH changed) to use the update.")
    print()
    return True


def finish_runtime_update(root, prepare, engine, check_runtime=True, engine_update=True):
    if not check_runtime and not prepare:
        print('Runtime verification skipped (--no-runtime-check).')
        return True
    print('\n  Check and repair installed runtimes, then update installed engines (unused engines remain lazy)', flush=True)
    from codelaboon.install import installation_python
    interpreter, _ = installation_python()
    command = [interpreter, '-m', 'codelaboon.runtime_management', 'maintain']
    if engine_update:
        command.append('--update-installed')
    if prepare:
        command.extend(['--prepare', engine])
    # A fresh interpreter imports the updated repair code after pull/install.
    code = subprocess.call(command, cwd=str(root))
    if code:
        print('Core installation finished, but runtime verification failed. Use codelaboon runtime status for recovery steps.')
        return False
    print('  Runtime verification complete.')
    return True


RELEASES_URL = 'https://api.github.com/repos/zGabrielR1/codelaboon/releases?per_page=100'
DEFAULT_INTERVAL_SECONDS = 86400


def _truthy(value):
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'on')


def _falsy(value):
    return str(value or '').strip().lower() in ('0', 'false', 'no', 'off')


def checks_enabled():
    if _falsy(os.environ.get('CODELABOON_UPDATE_CHECK')):
        return False
    if os.environ.get('CODELABOON_UPDATE_CHECK') is not None:
        return True
    try:
        from codelaboon.settings import load
        return load()['update_checks'] is not False
    except Exception:
        return True


def auto_update_enabled():
    return not _truthy(os.environ.get('CODELABOON_NO_AUTO_UPDATE')) and not _falsy(os.environ.get('CODELABOON_AUTO_UPDATE'))


def _interval_seconds():
    try:
        value = int(os.environ.get('CODELABOON_UPDATE_INTERVAL_SECONDS', ''))
        return value if value > 0 else DEFAULT_INTERVAL_SECONDS
    except ValueError:
        return DEFAULT_INTERVAL_SECONDS


def _cache_path():
    from codelaboon.paths import config_dir
    return config_dir() / 'update-check.json'


def _read_cache():
    try:
        value = json.loads(_cache_path().read_text(encoding='utf-8'))
        if isinstance(value, dict) and isinstance(value.get('latest_tag'), str) and value['latest_tag']:
            return {'checked_at': int(value.get('checked_at', 0)), 'latest_tag': value['latest_tag']}
    except (OSError, ValueError, TypeError):
        pass
    return None


def _write_cache(tag, when=None):
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.update-check-' + str(os.getpid()) + '.tmp')
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            json.dump({'checked_at': int(time.time() if when is None else when), 'latest_tag': tag}, stream)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch_latest_tag():
    """Highest published release version (prereleases included), or None."""
    import requests
    from codelaboon.release_update import version as version_key
    with requests.get(RELEASES_URL, timeout=(2, 4)) as response:
        response.raise_for_status()
        releases = response.json()
    if not isinstance(releases, list):
        return None
    tags = []
    for release in releases:  # GitHub does not list them newest first.
        if not isinstance(release, dict) or release.get('draft'):
            continue
        tag = release.get('tag_name')
        if not isinstance(tag, str):
            continue
        try:
            version_key(tag)
        except ValueError:
            continue
        tags.append(tag)
    return max(tags, key=version_key, default=None)


def _available(latest_tag, current):
    from codelaboon.release_update import version as version_key
    try:
        return bool(latest_tag) and version_key(latest_tag) > version_key(current)
    except ValueError:
        return False


def check_for_update(force=False, now=None):
    """Current vs latest published version, using a throttled on-disk cache."""
    from codelaboon import __version__
    now = int(time.time()) if now is None else int(now)
    result = {'current': __version__, 'latest_tag': None, 'available': False,
              'checked_at': 0, 'enabled': checks_enabled()}
    if not result['enabled']:
        return result
    cache = _read_cache()
    if cache and not force and now - cache['checked_at'] < _interval_seconds():
        result.update(latest_tag=cache['latest_tag'], checked_at=cache['checked_at'])
    else:
        try:
            tag = fetch_latest_tag()
        except Exception:
            tag = None
        if tag:
            _write_cache(tag, now)
            result.update(latest_tag=tag, checked_at=now)
        elif cache:
            result.update(latest_tag=cache['latest_tag'], checked_at=cache['checked_at'])
        else:
            return result
    result['available'] = _available(result['latest_tag'], __version__)
    return result


def print_check():
    """`codelaboon update --check`: 0 current, 2 update available, 1 unknown."""
    info = check_for_update(force=True)
    if not info['enabled']:
        print('Update checks are disabled (CODELABOON_UPDATE_CHECK).')
        return 0
    if not info['latest_tag']:
        print('Could not determine the latest release (network unavailable?).')
        return 1
    if info['available']:
        print(f"Update available: {info['latest_tag']} (current {info['current']}). Run: codelaboon update")
        return 2
    print(f"Codelaboon is up to date ({info['current']}).")
    return 0


def _lock_path():
    from codelaboon.paths import config_dir
    return config_dir() / 'update-in-progress.json'


def _update_running():
    try:
        data = json.loads(_lock_path().read_text(encoding='utf-8'))
        pid, started = int(data['pid']), int(data['started_at'])
    except (OSError, ValueError, TypeError, KeyError):
        return False
    if time.time() - started > 7200:
        return False
    if os.name == 'nt':
        return True
    try:
        os.kill(pid, 0)
    except (OSError, TypeError, ValueError):
        return False
    return True


def _source_checkout():
    """Code run from a git checkout must not replace the installed package."""
    return (Path(__file__).resolve().parents[1] / '.git').exists()


def _spawn_background():
    if _source_checkout() or _update_running():
        return False
    from codelaboon.paths import config_dir
    log_dir = config_dir() / 'logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    log = open(log_dir / 'update.log', 'ab')
    try:
        kwargs = {'creationflags': getattr(subprocess, 'DETACHED_PROCESS', 0)} if os.name == 'nt' else {'start_new_session': True}
        subprocess.Popen([sys.executable, '-m', 'codelaboon', 'update', '--background'],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, **kwargs)
    finally:
        log.close()
    return True


def launch_update_notice():
    """At engine launch: report a cached newer release and keep the check and
    auto-update running in the background (once per interval, single-flight)."""
    if not checks_enabled():
        return None
    from codelaboon import __version__
    cache = _read_cache()
    now = int(time.time())
    available = bool(cache) and _available(cache['latest_tag'], __version__)
    stale = not cache or now - cache['checked_at'] >= _interval_seconds()
    if available:
        if auto_update_enabled():
            print(f"Update available: {cache['latest_tag']} (current {__version__}). "
                  'Updating in the background — restart Codelaboon to use it.', file=sys.stderr)
        else:
            print(f"Update available: {cache['latest_tag']} (current {__version__}). "
                  'Run `codelaboon update` to install it.', file=sys.stderr)
    if stale or (available and auto_update_enabled()):
        _spawn_background()
    return cache


def _background_main():
    lock = _lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({'pid': os.getpid(), 'started_at': int(time.time())}), encoding='utf-8')
    try:
        info = check_for_update(force=True)
        if info['available'] and auto_update_enabled():
            print(f"Auto-updating Codelaboon to {info['latest_tag']}...", flush=True)
            update()
        elif info['available']:
            print(f"Update available {info['latest_tag']}; auto-update is disabled.", flush=True)
    finally:
        lock.unlink(missing_ok=True)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--background' in argv:
        return _background_main()
    if '--check' in argv:
        return print_check()
    editable = "--no-editable" not in argv
    pull = "--no-pull" not in argv
    engine = argv[argv.index("--engine") + 1] if "--engine" in argv and argv.index("--engine") + 1 < len(argv) else "opencode"
    return 0 if update(editable=editable, pull=pull,
                       runtime="--prepare-runtime" in argv, engine=engine,
                       check_runtime='--no-runtime-check' not in argv,
                       engine_update='--no-engine-update' not in argv) else 1


if __name__ == "__main__":
    raise SystemExit(main())
