"""Launch Antigravity CLI (agy).

By default agy runs as Google ships it: its own settings, its own Google
sign-in and its own models, with Codelaboon nowhere in between.

Naming a Codelaboon model (PROVIDER/MODEL) switches to the gateway lane
instead: a settings override file (never the user's settings.json) plus
GOOGLE_GEMINI_BASE_URL and GEMINI_API_KEY pointing at the loopback gateway.
"""
import json
import os
from pathlib import Path
import subprocess

from codelaboon.paths import home

# agy subcommands that manage the installation/account itself run plain,
# without the gateway overlay.
PLAIN_SUBCOMMANDS = ('update', 'models', 'agents', 'agent', 'usage', 'changelog',
                     'install', 'mcp', 'plugin', 'plugins', 'acp', 'remote-control',
                     'mic-serve', 'conversations', 'help')


def wants_gateway(arguments):
    """Whether a Codelaboon model was asked for, by argument or by a task."""
    arguments = list(arguments)
    if arguments and arguments[0] in PLAIN_SUBCOMMANDS:
        return False
    for index, argument in enumerate(arguments):
        flag, joined, value = argument.partition('=')
        if flag in ('--model', '-m'):
            value = value if joined else (arguments[index + 1] if index + 1 < len(arguments) else '')
            return '/' in value
    return '/' in (os.environ.get('CODELABOON_TASK_CHAT_MODEL') or os.environ.get('CODELABOON_TASK_MODEL') or '')


def launch_own(binary, arguments):
    env = dict(os.environ)
    if env.get('GOOGLE_GEMINI_BASE_URL', '').startswith('http://127.0.0.1'):
        # Left over from a gateway session around this one.
        env.pop('GOOGLE_GEMINI_BASE_URL')
        env.pop('GEMINI_API_KEY', None)
    return subprocess.call([binary, *arguments], cwd=Path.cwd().resolve(), env=env)


def settings(rows, default):
    custom = {}
    for row in rows:
        if row.get('api') != 'google':
            continue
        custom['codelaboon/' + row['id']] = {'apiProvider': 'API_PROVIDER_GOOGLE_GEMINI',
                                              'modelName': row['id']}
    return {'modelProvider': 'gemini', 'model': 'codelaboon/' + default,
            'customModelsConfig': {'customModels': custom}}


def default_model(rows, local_only):
    google = [row for row in rows if row.get('api') == 'google']
    if not google:
        raise RuntimeError(
            'Antigravity can only use Gemini-protocol models through the Codelaboon gateway. '
            'Configure a Gemini API key, or leave out --model to use your own Google sign-in')
    wanted = (os.environ.get('CODELABOON_TASK_CHAT_MODEL') or os.environ.get('CODELABOON_TASK_MODEL') or '')
    wanted = wanted.removeprefix('codelaboon/')
    for row in google:
        if wanted and row['id'] == wanted:
            return row['id']
    return google[0]['id']


def launch(binary, arguments, profile, local_only, rows, url, token):
    project = Path.cwd().resolve()
    if arguments and arguments[0] in PLAIN_SUBCOMMANDS:
        return subprocess.call([binary, *arguments], cwd=project)
    if profile == 'security':
        from codelaboon.execution_policy import with_security_prompt
        arguments = with_security_prompt('Antigravity', arguments, ('-p', '--print', '--prompt'))
    default = default_model(rows, local_only)
    directory = home() / '.gemini' / 'antigravity-cli'
    directory.mkdir(parents=True, exist_ok=True)
    override = directory / 'codelaboon-settings.json'
    # agy refuses to start on "mcpServers" here; it reads MCP servers from its own
    # mcp_config.json, which belongs to the user.
    override.write_text(json.dumps(settings(rows, default), indent=2) + '\n', encoding='utf-8')
    env = dict(os.environ, GEMINI_API_KEY=token,
               GOOGLE_GEMINI_BASE_URL=url[:-3] if url.endswith('/v1') else url)
    command = [binary, '--settings', str(override), '--model', 'codelaboon/' + default]
    from codelaboon.execution_policy import full_access
    # Without it, agy running one prompt refuses every command: it has nobody to ask.
    if full_access() and '--dangerously-skip-permissions' not in arguments:
        command.append('--dangerously-skip-permissions')
    command += arguments
    return subprocess.call(command, cwd=project, env=env)
