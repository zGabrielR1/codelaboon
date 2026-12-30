"""Launch Grok Build (grok), the agent that Cursor became.

By default grok runs as it ships: its own settings, its own sign-in and its own
models, with Codelaboon nowhere in between.

Naming a Codelaboon model (PROVIDER/MODEL, or free) switches to the gateway lane
instead: a separate GROK_HOME (never the user's ~/.grok) whose custom models all
point at the loopback gateway.
"""
import json
import os
from pathlib import Path
import subprocess

from codelaboon.paths import config_dir

# Subcommands that manage the installation or account run plain.
PLAIN_SUBCOMMANDS = ('login', 'logout', 'update', 'models', 'mcp', 'plugin', 'inspect', 'help', 'sessions', 'setup')
TOKEN_VARIABLE = 'CODELABOON_GATEWAY_TOKEN'
PREFIX = 'codelaboon/'


def _ours(model):
    return model == 'free' or '/' in model


def _model_argument(arguments):
    """``(index, value, joined)`` of --model or -m, or None."""
    for index, argument in enumerate(arguments):
        flag, joined, value = argument.partition('=')
        if flag in ('--model', '-m'):
            if not joined:
                value = arguments[index + 1] if index + 1 < len(arguments) else ''
            return index, value, bool(joined)
    return None


def wants_gateway(arguments):
    """Whether a Codelaboon model was asked for, by argument or by a task."""
    arguments = list(arguments)
    if arguments and arguments[0] in PLAIN_SUBCOMMANDS:
        return False
    found = _model_argument(arguments)
    if found:
        return _ours(found[1])
    return _ours(os.environ.get('CODELABOON_TASK_CHAT_MODEL') or os.environ.get('CODELABOON_TASK_MODEL') or '')


def permissions():
    """A task has nobody to ask, so it may at least edit; full access approves everything."""
    from codelaboon.execution_policy import full_access
    if full_access():
        return ['--always-approve']
    return ['--permission-mode', 'acceptEdits'] if os.environ.get('CODELABOON_HEADLESS_TASK') == '1' else []


def launch_own(binary, arguments):
    plain = arguments and arguments[0] in PLAIN_SUBCOMMANDS
    env = dict(os.environ)
    if env.get('GROK_MODELS_BASE_URL', '').startswith('http://127.0.0.1'):
        # Left over from a gateway session around this one; it would hide your account.
        for name in ('GROK_HOME', 'GROK_DEFAULT_MODEL', 'GROK_MODELS_BASE_URL', 'GROK_XAI_API_BASE_URL',
                     'XAI_API_KEY', TOKEN_VARIABLE):
            env.pop(name, None)
    return subprocess.call([binary, *([] if plain else permissions()), *arguments],
                           cwd=Path.cwd().resolve(), env=env)


def settings(rows, default, url):
    """The config.toml of the gateway lane. JSON strings are valid TOML strings."""
    name = json.dumps(PREFIX + default)
    lines = ['# Written by Codelaboon for each session; edits are lost.', '[cli]', 'auto_update = false', '',
             '[models]', f'default = {name}', f'web_search = {name}', f'session_summary = {name}', '']
    for row in rows:
        lines += [f'[model.{json.dumps(PREFIX + row["id"])}]', f'model = {json.dumps(row["id"])}',
                  f'base_url = {json.dumps(url)}', f'name = {json.dumps(row.get("name") or row["id"])}',
                  f'env_key = "{TOKEN_VARIABLE}"', 'api_backend = "chat_completions"', f'context_window = {row.get("context") or 128000}', '']
    return '\n'.join(lines)


def choose(arguments, rows, local_only):
    """The model to use and the arguments with it named the way grok knows it."""
    ids = [row['id'] for row in rows]
    found = _model_argument(arguments)
    wanted = found[1] if found else (os.environ.get('CODELABOON_TASK_CHAT_MODEL')
                                     or os.environ.get('CODELABOON_TASK_MODEL') or '')
    wanted = wanted.removeprefix(PREFIX)
    if wanted and wanted != 'free' and wanted not in ids:
        raise RuntimeError(f'{wanted} is not listed for this session, so Grok Build cannot use it')
    default = wanted or (ids[0] if local_only else 'free')
    rest = list(arguments)
    if found:
        index, _, joined = found
        del rest[index:index + (1 if joined else 2)]
    return default, ['-m', PREFIX + default, *rest]


def launch(binary, arguments, profile, local_only, rows, url, token):
    if profile == 'security':
        from codelaboon.execution_policy import with_security_prompt
        arguments = with_security_prompt('Grok Build', arguments, ('-p', '--print', '--prompt'))
    project = Path.cwd().resolve()
    default, command = choose(list(arguments), rows, local_only)
    if default == 'free' and not any(row['id'] == 'free' for row in rows):
        rows = [{'id': 'free', 'name': 'Free (Auto)'}, *rows]
    directory = config_dir() / 'grok'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    from codelaboon import agent_mcp, mcp_servers
    (directory / 'config.toml').write_text(
        settings(rows, default, url) + agent_mcp.grok_toml(profile, local_only)
        + mcp_servers.grok_toml(profile, local_only), encoding='utf-8')
    env = dict(os.environ, GROK_HOME=str(directory), GROK_DEFAULT_MODEL=PREFIX + default,
               GROK_MODELS_BASE_URL=url, GROK_XAI_API_BASE_URL=url, XAI_API_KEY=token, **{TOKEN_VARIABLE: token})
    extra = list(permissions())
    return subprocess.call([binary, *extra, *command], cwd=project, env=env)
