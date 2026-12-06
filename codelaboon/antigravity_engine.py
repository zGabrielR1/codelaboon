"""Launch Antigravity CLI (agy) on Codelaboon's Gemini-protocol gateway lane.

agy only speaks the Gemini native protocol to a custom endpoint, so the
Codelaboon overlay is a settings override file (never the user's own
settings.json) plus GOOGLE_GEMINI_BASE_URL/GEMINI_API_KEY from the loopback
gateway, and one custom model per gateway model served over the google
channel. Conversations stay in agy's own store under ~/.gemini, so native
resume (--conversation/--continue) keeps working inside and outside Codelaboon.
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
            'Sign in with "codelaboon login gemini" or configure a Gemini connection first')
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
    default = default_model(rows, local_only)
    directory = home() / '.gemini' / 'antigravity-cli'
    directory.mkdir(parents=True, exist_ok=True)
    override = directory / 'codelaboon-settings.json'
    override.write_text(json.dumps(settings(rows, default), indent=2) + '\n', encoding='utf-8')
    env = dict(os.environ, GEMINI_API_KEY=token,
               GOOGLE_GEMINI_BASE_URL=url[:-3] if url.endswith('/v1') else url)
    command = [binary, '--settings', str(override), '--model', 'codelaboon/' + default, *arguments]
    return subprocess.call(command, cwd=project, env=env)
