"""Local workspace actions shared by the web UI and stdio MCP."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Literal
from urllib.parse import urlsplit


def run_command(argv: list[str]) -> dict:
    """Run an executable and arguments in the workspace, with a 30-second limit."""
    if not isinstance(argv, list) or not 1 <= len(argv) <= 64 or any(
        not isinstance(arg, str) or len(arg) > 4096 or "\0" in arg for arg in argv
    ) or not argv[0].strip():
        raise ValueError("Enter a JSON array containing an executable and its arguments.")
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(argv, cwd=Path.cwd(), stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.STDOUT, timeout=30)
        except subprocess.TimeoutExpired:
            raise ValueError("The command exceeded 30 seconds. Use a desktop terminal for longer commands.") from None
        size = output.tell()
        output.seek(max(0, size - 16384))
        return {"exit_code": result.returncode, "output": output.read(16384).decode(errors="replace"),
                "truncated": size > 16384}


def open_workspace_terminal() -> dict:
    """Open the system terminal in the workspace directory."""
    from codelaboon.task_launch import open_terminal

    open_terminal(Path.cwd())
    return {"message": "Opened a terminal in the workspace directory."}


def _default_folder() -> Path:
    """The configured default project folder, or the workspace directory."""
    candidate = ""
    try:
        from codelaboon.settings import load

        candidate = str(load().get("default_project") or "")
    except Exception:
        candidate = ""
    folder = Path(os.path.expandvars(candidate)).expanduser() if candidate.strip() else Path.cwd()
    return folder if folder.is_dir() else Path.cwd()


def _launch_file_manager(folder: Path) -> None:
    """Open *folder* in the OS file explorer (Explorer / Finder / xdg-open)."""
    if os.name == "nt":
        try:
            os.startfile(folder)  # noqa: S606 - validated existing directory
            return
        except OSError:
            subprocess.Popen(["explorer", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return
    last_error = None
    for command in (["xdg-open", str(folder)], ["gio", "open", str(folder)],
                    ["kde-open", str(folder)], ["gnome-open", str(folder)]):
        try:
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return
        except OSError as error:
            last_error = error
    raise last_error or OSError("No file manager opener available")


def open_folder(path=None) -> dict:
    """Open a project directory in the system file manager.

    A blank path opens the configured default project folder (or the
    workspace directory), so every chat's Open-folder button works even
    before a folder is typed into that chat.
    """
    if path is None or (isinstance(path, str) and not path.strip()):
        folder = _default_folder()
    else:
        if not isinstance(path, str) or len(path) > 4096 or "\0" in path:
            raise ValueError("Enter a project folder path.")
        folder = Path(os.path.expandvars(path)).expanduser()
        if not folder.is_dir():
            raise ValueError("Select an existing project directory")
    folder = folder.resolve()
    try:
        _launch_file_manager(folder)
    except OSError:
        raise ValueError("Could not open the project folder. Open it from your file manager instead.") from None
    return {"message": f"Opened {folder}", "path": str(folder)}


_PICKER = threading.Lock()
_TK_PICKER = """
import sys, tkinter
from tkinter import filedialog
root = tkinter.Tk()
root.withdraw()
root.attributes('-topmost', True)
root.update()
chosen = filedialog.askdirectory(parent=root, initialdir=sys.argv[1], title='Choose the project folder', mustexist=True)
sys.stdout.buffer.write(str(chosen or '').encode('utf-8'))
"""


def _picker_commands(start: Path) -> list[list[str]]:
    """Folder dialogs to try, the desktop's own file manager style first."""
    tk = [sys.executable, "-c", _TK_PICKER, str(start)]
    if os.name == "nt":
        return [tk]  # Tk shows the Explorer folder dialog on Windows.
    if sys.platform == "darwin":
        return [["osascript", "-e", 'on run argv\nPOSIX path of (choose folder with prompt "Choose the project folder" '
                 'default location (POSIX file (item 1 of argv)))\nend run', str(start)], tk]
    zenity = ["zenity", "--file-selection", "--directory", "--title=Choose the project folder", f"--filename={start}/"]
    kdialog = ["kdialog", "--title", "Choose the project folder", "--getexistingdirectory", str(start)]
    native = [kdialog, zenity] if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() else [zenity, kdialog]
    return [command for command in native if shutil.which(command[0])] + [tk]


def pick_folder(path=None) -> dict:
    """Show the system's folder chooser on this computer and return the choice."""
    start = _default_folder()
    if isinstance(path, str) and path.strip() and "\0" not in path and len(path) <= 4096:
        candidate = Path(os.path.expandvars(path)).expanduser()
        if candidate.is_dir():
            start = candidate
    if not _PICKER.acquire(blocking=False):
        raise ValueError("A folder window is already open. Finish with it first.")
    try:
        for command in _picker_commands(start.resolve()):
            try:
                result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=600,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                raise ValueError("The folder window was left open too long.") from None
            except OSError:
                continue
            chosen = result.stdout.decode("utf-8", errors="replace").rstrip("\r\n")
            if result.returncode == 0 and chosen:
                folder = Path(chosen).resolve()
                if folder.is_dir():
                    return {"path": str(folder), "message": f"Project folder: {folder}"}
            # zenity, kdialog and osascript exit with 1 when the person cancels.
            if result.returncode in (0, 1) and b"Traceback" not in result.stderr:
                return {"path": None, "message": "No folder chosen."}
    finally:
        _PICKER.release()
    raise ValueError("No folder window is available here. Type the folder path instead.")


def list_tasks() -> dict:
    """List work managed by the local Codelaboon task queue."""
    from codelaboon.task_api import snapshot

    state = snapshot()
    return {key: state[key] for key in ("configured", "worker", "tasks")}


def open_task(task: str, engine: str) -> dict:
    """Open an existing task in an installed native engine."""
    from codelaboon.task_launch import launch

    return launch(task, engine)


def control_task(task: str, action: Literal["pause", "resume"]) -> dict:
    """Pause or resume an existing task at its next checkpoint."""
    from codelaboon.task_api import control

    if action not in ("pause", "resume"):
        raise ValueError("Choose pause or resume.")
    return control(task, action)


class Browser:
    """An isolated Chromium session owned by the calling workspace."""

    def __init__(self, headless=False):
        self.headless = headless
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="desktop-browser")
        self.runtime = self.browser = self.page = None

    def call(self, action, **arguments):
        return self.executor.submit(self._call, action, arguments).result()

    def close(self):
        try:
            self.call("close")
        finally:
            self.executor.shutdown()

    def _close(self):
        try:
            if self.runtime:
                self.runtime.stop()
        finally:
            self.runtime = self.browser = self.page = None

    def _call(self, action, arguments):
        if action == "close":
            self._close()
            return {"message": "Browser session closed."}
        if action == "navigate":
            url = arguments.get("url")
            if not isinstance(url, str) or len(url) > 4096:
                raise ValueError("Enter an HTTP or HTTPS URL.")
            target = urlsplit(url)
            if target.scheme not in ("http", "https") or not target.hostname or target.username is not None:
                raise ValueError("Enter an HTTP or HTTPS URL without credentials.")
        if self.page is None or self.page.is_closed() or not self.browser.is_connected():
            if action != "navigate":
                raise ValueError("Open a page first.")
            try:
                from playwright.sync_api import sync_playwright
            except ImportError:
                raise ValueError("Install codelaboon[desktop] to enable browser control.") from None
            try:
                self._close()
                self.runtime = sync_playwright().start()
                self.browser = self.runtime.chromium.launch(headless=self.headless)
                self.page = self.browser.new_page()
                self.page.set_default_timeout(8000)
            except Exception:
                self._close()
                raise ValueError("Could not start Chromium. Install it with python -m playwright install chromium and use a graphical desktop session.") from None
        try:
            if action == "navigate":
                self.page.goto(url, wait_until="domcontentloaded")
            elif action in ("click", "fill"):
                selector = arguments.get("selector")
                if not isinstance(selector, str) or not selector.strip() or len(selector) > 1000:
                    raise ValueError("Enter a CSS selector or Playwright locator.")
                locator = self.page.locator(selector)
                if action == "click":
                    locator.click()
                else:
                    value = arguments.get("text")
                    if not isinstance(value, str) or len(value) > 16000:
                        raise ValueError("Enter text of up to 16,000 characters.")
                    locator.fill(value)
            elif action != "snapshot":
                raise ValueError("Unknown browser action.")
        except ValueError:
            raise
        except Exception:
            raise ValueError("The browser action could not finish. Check the page and locator, then retry.") from None
        try:
            return {"url": self.page.url, "title": self.page.title(),
                    "snapshot": self.page.locator("body").aria_snapshot(timeout=8000)[:16000]}
        except Exception:
            if action == "snapshot":
                raise ValueError("Could not read the page snapshot. Refresh the snapshot or open a page.") from None
            return {"url": self.page.url, "title": "", "snapshot": "",
                    "message": "Browser action completed. Refresh the snapshot to view the page."}
