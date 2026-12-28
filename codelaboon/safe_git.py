"""Run Git in a project whose configuration an agent may have written.

A repository's own settings can name programs that ordinary commands such as
``git status`` start.  They would run as the user, outside whatever limits the
agent worked under.
"""

import os
import subprocess

# Settings that start a program, switched off for every call.
FIXED = ("core.fsmonitor=false", "core.hooksPath=", "diff.ignoreSubmodules=dirty",
         "protocol.ext.allow=never")


def environment(base=None):
    # A partial clone would otherwise fetch, through whatever transport it names.
    return dict(os.environ if base is None else base, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")


def _repository_filters(project):
    """Filter drivers the repository defines itself; the user's own, such as Git LFS, stay on."""
    result = subprocess.run(["git", "config", "--null", "--show-scope", "--name-only", "--get-regexp", r"^filter\."],
                            cwd=project, capture_output=True, stdin=subprocess.DEVNULL, env=environment(), timeout=5)
    if result.returncode not in (0, 1):  # 1: none are defined.
        raise OSError("Git settings could not be checked.")
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    return sorted({key[len("filter."):key.rindex(".")] for scope, key in zip(fields[::2], fields[1::2])
                   if scope in ("local", "worktree") and key.count(".") > 1})


def command(project, arguments):
    """The argument list for running ``git arguments`` in ``project``; OSError if it cannot be made safe."""
    settings = list(FIXED)
    for name in _repository_filters(project):
        if "=" in name:  # "-c name=value" would split it, and the filter would stay on.
            raise OSError("The repository defines a filter that cannot be switched off.")
        settings += [f"filter.{name}.clean=", f"filter.{name}.smudge=", f"filter.{name}.process=",
                     f"filter.{name}.required=false"]
    arguments = list(arguments)
    if "diff" in arguments:  # An empty diff.external would make Git fail, so diff drivers are refused here.
        place = arguments.index("diff") + 1
        arguments[place:place] = ["--no-ext-diff", "--no-textconv"]
    return ["git", "--no-pager", *(part for setting in settings for part in ("-c", setting)), *arguments]
