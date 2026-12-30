"""Remote MCP servers the user adds once, handed to engines at launch.

Only the name, URL and the *name* of an environment variable are stored. The
token is read from that variable when an engine starts, so it is never written
to Codelaboon's files.
"""

import argparse
import json
import os
import re
import shlex
import sys
from urllib.parse import urlsplit

from codelaboon.paths import config_dir

# Engines that are given these servers. The others start without them.
ENGINES = ('opencode', 'kilo', 'claude', 'codex', 'jcode', 'crush', 'omp', 'grok', 'hermes')
_NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
_VARIABLE = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,127}')


def _path():
    return config_dir() / 'mcp.json'


def _check(name, server):
    if not _NAME.fullmatch(name) or name == 'codelaboon-desktop':
        raise ValueError('A server name is lower-case letters, digits, "-" or "_", at most 40')
    url = server.get('url')
    parsed = urlsplit(url) if isinstance(url, str) else None
    if (not parsed or any(ord(char) <= 32 for char in url) or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not (parsed.scheme == 'https'
                    or parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', '::1', 'localhost'))):
        raise ValueError('A server needs an HTTPS URL (HTTP only on this computer) without '
                         'credentials, query or fragment')
    variable = server.get('token_env')
    if variable is not None and not (isinstance(variable, str) and _VARIABLE.fullmatch(variable)):
        raise ValueError('--token-env takes the name of an environment variable, not the token itself')


def load():
    try:
        servers = json.loads(_path().read_text(encoding='utf-8'))['servers']
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f'Cannot read {_path()}: {error}') from error
    if not isinstance(servers, dict):
        raise ValueError(f'Cannot read {_path()}')
    for name, server in servers.items():
        _check(name, server if isinstance(server, dict) else {})
    return servers


def save(servers):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.tmp')
    with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as stream:
        json.dump({'servers': servers}, stream, indent=2)
    os.replace(pending, path)


def add(name, url, token_env=None):
    servers = load()
    server = {'url': url}
    if token_env is not None:
        server['token_env'] = token_env
    _check(name, server)
    servers[name] = server
    save(servers)


def remove(name):
    servers = load()
    if servers.pop(name, None) is None:
        raise ValueError('There is no server with that name')
    save(servers)


def rows():
    """For display: never the token, only whether its variable is set."""
    return [{'name': name, 'url': server['url'], 'token_env': server.get('token_env'),
             'token_set': bool(os.environ.get(server.get('token_env') or ''))}
            for name, server in sorted(load().items())]


def active(profile, local_only):
    """Servers for this launch. Like desktop tools, only the coding profile gets them."""
    if profile != 'coding' or local_only:
        return {}
    try:
        servers = load()
    except ValueError as error:
        print(f'Codelaboon: MCP servers not loaded. {error}', file=sys.stderr)
        return {}
    ready = {}
    for name, server in servers.items():
        variable = server.get('token_env')
        if variable and not os.environ.get(variable):
            print(f'Codelaboon: MCP server {name} skipped; set {variable} to use it.', file=sys.stderr)
        else:
            ready[name] = server
    return ready


def configure_opencode(config, profile, local_only):
    """OpenCode and Kilo take their configuration from the environment, not from a file or argv."""
    for name, server in active(profile, local_only).items():
        entry = {'type': 'remote', 'url': server['url'], 'enabled': True}
        if variable := server.get('token_env'):
            entry.update(headers={'Authorization': 'Bearer ' + os.environ[variable]}, oauth=False)
        config.setdefault('mcp', {})[name] = entry


def claude_servers(profile, local_only):
    """Claude Code expands ${NAME} itself, which keeps the token off its command line."""
    result = {}
    for name, server in active(profile, local_only).items():
        result[name] = {'type': 'http', 'url': server['url']}
        if variable := server.get('token_env'):
            result[name]['headers'] = {'Authorization': 'Bearer ${' + variable + '}'}
    return result


def write_file(path, profile, local_only, typed=False):
    """Jcode and OMP read a file in their own home and fill in ${NAME} themselves.

    What was added is remembered beside it, so a removed server goes away and
    anything else in the file stays.
    """
    note = path.with_name('mcp-added.json')
    try:
        added = json.loads(note.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        added = []
    ready = claude_servers(profile, local_only)  # The same shape and ${NAME} form.
    if not ready and not added:
        return
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        servers = data['mcpServers']
    except FileNotFoundError:
        data, servers = {}, {}
    except (OSError, ValueError, KeyError, TypeError):
        return  # Not a file this code wrote or understands: leave it.
    if not isinstance(servers, dict):
        return
    for name in added if isinstance(added, list) else []:
        servers.pop(name, None)
    ready = {name: {key: value for key, value in server.items() if typed or key != 'type'}
             for name, server in ready.items() if name not in servers}
    servers.update(ready)
    data['mcpServers'] = servers
    path.write_text(json.dumps(data, indent=2), encoding='utf-8')
    note.write_text(json.dumps(sorted(ready)), encoding='utf-8')


def crush_lines(profile, local_only):
    """Crush's configuration is shell syntax, so it fills in "$NAME" when it loads."""
    lines = []
    for name, server in active(profile, local_only).items():
        line = shlex.join(['mcp', 'add', name, '--type', 'http', '--url', server['url']])
        if variable := server.get('token_env'):
            # Double quotes so the variable is expanded; its name was checked when added.
            line += ' --header Authorization "Bearer $' + variable + '"'
        lines.append(line)
    return lines


def grok_toml(profile, local_only):
    """Grok reads the token from the named variable itself."""
    lines = []
    for name, server in active(profile, local_only).items():
        lines += ['', f'[mcp_servers.{name}]', 'url = ' + json.dumps(server['url'])]
        if variable := server.get('token_env'):
            lines.append('bearer_token_env_var = ' + json.dumps(variable))
    return '\n'.join(lines) + '\n' if lines else ''


def hermes_lines(profile, local_only):
    """Entries for Hermes' ``mcp_servers``; Hermes fills in ${NAME} itself."""
    lines = []
    for name, server in active(profile, local_only).items():
        lines += [f'  {json.dumps(name)}:', f'    url: {json.dumps(server["url"])}']
        if variable := server.get('token_env'):
            lines += ['    headers:', f'      Authorization: {json.dumps("Bearer ${" + variable + "}")}']
    return lines


def codex_settings(profile, local_only):
    settings = {}
    for name, server in active(profile, local_only).items():
        settings[f'mcp_servers.{name}.url'] = server['url']
        if variable := server.get('token_env'):
            settings[f'mcp_servers.{name}.bearer_token_env_var'] = variable
    return settings


def main(arguments=None):
    parser = argparse.ArgumentParser(
        prog='codelaboon mcp', description='Add remote MCP servers to the engines Codelaboon launches.',
        epilog='Given to ' + ', '.join(ENGINES) + ' in the coding profile.')
    commands = parser.add_subparsers(dest='action', required=True)
    adding = commands.add_parser('add', help='Add or replace a server')
    adding.add_argument('name')
    adding.add_argument('url')
    adding.add_argument('--token-env', help='Environment variable that holds the bearer token')
    commands.add_parser('list')
    commands.add_parser('remove').add_argument('name')
    args = parser.parse_args(arguments)
    try:
        if args.action == 'add':
            add(args.name, args.url, args.token_env)
            print(f'Added {args.name}. Engines that get it: {", ".join(ENGINES)}.')
            if args.token_env and not os.environ.get(args.token_env):
                print(f'Set {args.token_env} before launching; until then the server is skipped.')
            return 0
        if args.action == 'remove':
            remove(args.name)
            print(f'Removed {args.name}.')
            return 0
        servers = load()
        if not servers:
            print('No MCP servers added.')
        else:
            for name, server in sorted(servers.items()):
                variable = server.get('token_env')
                state = '' if not variable else f'  token from {variable} ' + ('(set)' if os.environ.get(variable) else '(NOT set)')
                print(f'{name}  {server["url"]}{state}')
    except ValueError as error:
        parser.exit(1, f'codelaboon mcp: {error}\n')
    return 0
