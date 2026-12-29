"""Launch Hermes Agent itself as a task engine, in an isolated profile.

This is the opt-in "genuine Hermes" path: the worker is a real Hermes Agent
process (its own memory, skills, kanban and checkpoints under an isolated
``HERMES_HOME``), not a Codelaboon engine shaped like one. Default task
workers stay on the Codelaboon supervisor (Hermes-like coordination plus
independent verification); selecting the ``hermes`` engine for a task runs
this instead. Auth is seeded read-only from an existing Hermes login
(symlinked ``auth.json``) or from Codelaboon's own ``login hermes`` session;
no Nous credentials are ever written back to the user's Hermes store.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from codelaboon.paths import config_dir, home


def resolve_binary():
    found = shutil.which('hermes')
    if found:
        return found
    candidate = home() / '.local/bin/hermes'
    if candidate.is_file():
        return str(candidate)
    raise RuntimeError(
        'Hermes Agent is not installed. Install it (see '
        'https://hermes-agent.nousresearch.com), sign in with `hermes portal login`, '
        'then retry — or pick another engine for this task.')


def _profile_home():
    return Path(os.environ.get('CODELABOON_NATIVE_DIR') or config_dir()) / 'hermes'


def _seed_auth(profile):
    target = profile / 'auth.json'
    if target.exists():
        return
    real = home() / '.hermes' / 'auth.json'
    if real.is_file():
        try:
            target.symlink_to(real)
            return
        except OSError:
            try:
                shutil.copy2(real, target)
                return
            except OSError:
                pass
    from codelaboon import hermes_auth
    session = hermes_auth.load_session()
    if session and session.get('access_token'):
        from datetime import datetime, timezone
        expires = session.get('expires_at')
        entry = {
            'access_token': session['access_token'],
            'refresh_token': session.get('refresh_token', ''),
            'portal_base_url': hermes_auth._portal_url(session),
            'inference_base_url': hermes_auth.inference_base_url(session),
            'expires_at': (datetime.fromtimestamp(expires, timezone.utc).isoformat()
                           if isinstance(expires, (int, float)) else ''),
        }
        (profile / 'auth.json').write_text(
            json.dumps({'version': 1, 'providers': {'nous': entry}}), encoding='utf-8')


def _real_default_model():
    config = home() / '.hermes' / 'config.yaml'
    try:
        text = config.read_text(encoding='utf-8')
    except OSError:
        return ''
    model_block = re.search(r'^model:\s*\n((?:\s+.*\n?)+)', text, re.M)
    scope = model_block.group(1) if model_block else text
    match = re.search(r'^\s+default:\s*"?([^"\n#]+)"?\s*$', scope, re.M)
    return match.group(1).strip() if match else ''


def _seed_config(profile, model):
    target = profile / 'config.yaml'
    if target.exists():
        return
    target.write_text(f'model:\n  provider: nous\n  default: "{model}"\n', encoding='utf-8')


def _wire_model(arguments):
    if os.environ.get('CODELABOON_TASK_MODEL'):
        return os.environ['CODELABOON_TASK_MODEL'].removeprefix('codelaboon/')
    if os.environ.get('CODELABOON_TASK_CHAT_MODEL'):
        return os.environ['CODELABOON_TASK_CHAT_MODEL'].removeprefix('codelaboon/')
    for index, value in enumerate(arguments):
        if value in ('-m', '--model') and index + 1 < len(arguments):
            return arguments[index + 1]
    return ''


def setup():
    binary = resolve_binary()
    profile = _profile_home()
    profile.mkdir(parents=True, exist_ok=True)
    _seed_auth(profile)
    model = _wire_model([]) or _real_default_model()
    if model and model != 'free':
        _seed_config(profile, model)
    version = subprocess.check_output([binary, '--version'], text=True, timeout=30).strip()
    return {'engine': 'hermes', 'executable': binary, 'profile': str(profile), 'version': version.splitlines()[0] if version else ''}


def launch(binary, arguments, profile_name='coding', local_only=False):
    from codelaboon.execution_policy import profile as task_profile, with_security_prompt
    if task_profile(profile_name) == 'security':
        arguments = with_security_prompt('Hermes', arguments, ('-z',))
    profile = _profile_home()
    profile.mkdir(parents=True, exist_ok=True)
    _seed_auth(profile)
    model = _wire_model(arguments)
    if model == 'free' or not model:
        model = _real_default_model()
    if not model or model == 'free':
        raise RuntimeError(
            'Hermes engine needs a concrete model: set the task model to a Nous model '
            '(e.g. hermes/<model>) or configure a default with `hermes model`.')
    _seed_config(profile, model)
    from codelaboon import agent_mcp
    agent_mcp.write_hermes_yaml(profile / 'config.yaml', task_profile(profile_name), local_only)
    env = dict(os.environ, HERMES_HOME=str(profile))
    command = [binary]
    if not any(value in ('-m', '--model') for value in arguments):
        command += ['-m', model]
    command += list(arguments)
    return subprocess.call(command, cwd=str(Path.cwd()), env=env)
