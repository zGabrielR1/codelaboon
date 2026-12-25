"""Find free model offers in the news and on the web, and connect one you approve.

A page on the internet can name any address as a "free API", and whatever a task
sends there, code included, goes to whoever runs it. So the scout only proposes;
nothing is added until you approve that address.
"""

import argparse
import hashlib
import ipaddress
import json
import os
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode, urljoin, urlsplit

import requests

if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from codelaboon import news
from codelaboon.compatible_endpoints import (
    KNOWN_FREE_SOURCES, add_endpoint, stored_endpoints, update_endpoint)

TRUST = ('official', 'catalog', 'press', 'search', 'social')
# Codelaboon has its own provider for these: see codelaboon configure.
BUILT_IN = ('example.com', 'example.org', 'openrouter.ai', 'openai.com', 'anthropic.com', 'googleapis.com', 'groq.com', 'cerebras.ai',
            'nvidia.com', 'mistral.ai', 'vercel.sh', 'z.ai')
SEARCHES = ('free llm api',)


def public_base_url(value):
    """An https address on a public host name, or ``''``."""
    try:
        parts = urlsplit(str(value or '').strip())
        host, port = (parts.hostname or '').lower(), parts.port
    except ValueError:
        return ''
    if parts.scheme != 'https' or parts.username or parts.password or parts.query or parts.fragment:
        return ''
    if '.' not in host or host.endswith(('.local', '.localhost', '.internal', '.lan')):
        return ''
    try:
        ipaddress.ip_address(host)
        return ''
    except ValueError:
        pass
    return f"https://{host}{f':{port}' if port else ''}{parts.path.rstrip('/')}"


def resolves_publicly(url):
    """Whether a name points only at public addresses, not this machine or its network."""
    try:
        found = socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
        return bool(found) and all(ipaddress.ip_address(row[4][0].split('%')[0]).is_global for row in found)
    except (OSError, ValueError, TypeError):
        return False


def fetch_page(url, redirects=5):
    """Read a page a stranger linked, checking every hop."""
    for _ in range(redirects + 1):
        parts = urlsplit(url)
        if not public_base_url(parts._replace(query='', fragment='').geturl()) or not resolves_publicly(url):
            return ''
        with requests.get(url, timeout=15, allow_redirects=False, stream=True,
                          headers={'User-Agent': 'codelaboon-news/1.0'}) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get('Location', ''))
                continue
            if response.status_code != 200:
                return ''
            body = b''
            for chunk in response.iter_content(65536):
                body += chunk
                if len(body) >= 2_000_000:
                    break
            return body.decode('utf-8', 'replace')
    return ''


def _proposal(base_url, title, source, trust, signup_url=''):
    host = urlsplit(base_url).hostname
    labels = host.split('.')
    # The registered name: modelscope in api-inference.modelscope.cn.
    index = -3 if len(labels) > 2 and labels[-2] in ('co', 'com', 'net', 'org') else -2
    return {'id': hashlib.sha256(base_url.encode()).hexdigest()[:8], 'name': labels[index].title(),
            'host': host, 'base_url': base_url, 'title': title[:160], 'source': source,
            'trust': trust, 'signup_url': signup_url}


def proposals(items=None, known=KNOWN_FREE_SOURCES):
    """Offers that name an API address you have not connected, best source first."""
    if items is None:
        items = news.collect().get('items', [])
    configured = {urlsplit(row['base_url']).hostname for row in stored_endpoints()}
    found = {}
    rows = [_proposal(row['base_url'], row.get('notes', ''), 'curated list', 'catalog', row.get('signup_url', ''))
            for row in known]
    for item in items:
        for value in [item.get('base_url'), *item.get('base_urls', ())]:
            base = public_base_url(value)
            if base:
                rows.append(_proposal(base, item.get('title') or '', item.get('url') or '', item.get('trust') or 'search'))
    named = {}
    for row in rows:
        named.setdefault(row['host'], set()).add(row['source'])
    for row in rows:
        row['mentions'] = len(named[row['host']])
        built_in = any(row['host'] == host or row['host'].endswith('.' + host) for host in BUILT_IN)
        if row['host'] not in configured and not built_in:
            found.setdefault(row['host'], row)
    return sorted(found.values(), key=lambda row: (
        TRUST.index(row['trust']) if row['trust'] in TRUST else len(TRUST), -row['mentions']))


def read_pages(items, limit=24):
    """Feeds rarely name the API address; the pages they link to often do."""
    def readable(item):
        url = str(item.get('url') or '')
        # Google News links lead to a script, not to the article.
        return (not item.get('base_url') and public_base_url(url.split('?')[0].split('#')[0])
                and not url.startswith('https://news.google.com/'))

    def read(item):
        try:
            found = news._BASE_URL_RE.findall(fetch_page(item['url']))
        except Exception:
            return item, []
        return item, list(dict.fromkeys(url.rstrip('/') for url in found))[:80]

    with ThreadPoolExecutor(max_workers=6) as pool:
        for item, found in pool.map(read, [item for item in items if readable(item)][:limit]):
            item['base_urls'] = found
    return items


def search(query):
    """Pages to read for addresses: GitHub lists and Hacker News stories."""
    found = []
    words = urlencode({'q': f'{query} in:name,description', 'sort': 'stars', 'per_page': 8})
    try:
        for repo in json.loads(news._get(f'https://api.github.com/search/repositories?{words}'))['items']:
            found.append({'title': repo['full_name'], 'trust': 'search',
                          'url': f"https://raw.githubusercontent.com/{repo['full_name']}/"
                                 f"{repo['default_branch']}/README.md"})
    except Exception as error:
        print(f'GitHub search failed: {error}', file=sys.stderr)
    try:
        words = urlencode({'query': query, 'tags': 'story', 'hitsPerPage': 10})
        for hit in json.loads(news._get(f'https://hn.algolia.com/api/v1/search_by_date?{words}'))['hits']:
            if hit.get('url'):
                found.append({'title': str(hit.get('title') or ''), 'trust': 'social', 'url': hit['url']})
    except Exception as error:
        print(f'Hacker News search failed: {error}', file=sys.stderr)
    return found


def probe(base_url):
    """``(status, model ids)`` without a key: ``open``, ``needs_key`` or ``unreachable``."""
    if not resolves_publicly(base_url):
        return 'unreachable', []
    try:
        response = requests.get(base_url + '/models', timeout=10, allow_redirects=False)
        if response.status_code in (401, 403):
            return 'needs_key', []
        rows = response.json()['data'] if response.status_code == 200 else []
        models = [str(row['id']) for row in rows if isinstance(row, dict) and row.get('id')]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return 'unreachable', []
    return ('open', models) if models else ('unreachable', [])


def answering(base_url, models, tries=15):
    """The models that reply to a one-word message with no key. A readable list proves nothing.

    Catalogues mix in speech and embedding models, so a model that cannot chat is
    skipped; two refusals for want of a key end the search.
    """
    refused = 0
    for model in models[:tries]:
        try:
            response = requests.post(base_url + '/chat/completions', timeout=30, allow_redirects=False, json={
                'model': model, 'messages': [{'role': 'user', 'content': 'hi'}], 'max_tokens': 1})
            if response.status_code == 200 and response.json()['choices']:
                return [model] + [name for name in models if name != model]
            refused += response.status_code in (401, 403)
            if refused == 2 or response.status_code == 429:
                break
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass
    return []


def key_goal(proposal):
    """The operator's goal. Built from the address alone, never from news text."""
    return (f"Get a free API key for the API at {proposal['base_url']}. Open "
            f"{proposal['signup_url'] or 'https://' + proposal['host']} in the browser. When the key is on the "
            f"clipboard, use save_provider with name {proposal['name']} and base_url {proposal['base_url']}. "
            "Never add a payment method, start a paid plan or a trial that bills later, or buy anything.")


def add_open(proposal, models):
    """Add an address that chats without a key; ``None`` when it does not."""
    usable = answering(proposal['base_url'], models)
    if not usable:
        return None
    # No key, so it has nothing to bill.
    return add_endpoint({'name': proposal['name'], 'base_url': proposal['base_url'], 'api_key': '',
                         'keyless': True, 'free': True, 'models': usable[:100]})


def find(query=''):
    """Proposals from the news and the web."""
    items = news.collect().get('items', [])
    queries = [query] if query else SEARCHES
    return proposals(read_pages([item for text in queries for item in search(text)] + items))


def connect(proposal, vision_model='', confirm=input, operate=None):
    status, models = probe(proposal['base_url'])
    if status == 'unreachable':
        print(f"{proposal['base_url']} did not answer with a model list. Nothing was added.")
        return 1
    print(f"{proposal['host']}: {'lists its models without a key' if status == 'open' else 'needs a key'}\n"
          f"Found at: {proposal['source']} ({proposal['trust']})\n"
          f"Prompts and code from tasks that use it are sent to {proposal['host']}.")
    if confirm('Connect it? [y/N] ').strip().lower() != 'y':
        return 1
    endpoint = add_open(proposal, models) if status == 'open' else None
    if endpoint:
        print(f"Added {endpoint['id']}. Missions without a model list can now use it.")
        return 0
    if '/' not in vision_model:
        print('Signing up needs a vision model (--model PROVIDER/MODEL), or do it yourself:\n'
              f"  codelaboon compatible add   (base URL {proposal['base_url']})")
        return 1
    if operate is None:
        from codelaboon.operator_agent import main as operate
    code = operate([key_goal(proposal), '--model', vision_model, '--approval', 'sensitive'])
    saved = next((row for row in stored_endpoints() if row['base_url'] == proposal['base_url']), None)
    if saved is None:
        return code or 1
    # Only a catalogue that states its prices proves a model is free.
    from codelaboon.compatible_endpoints import detect_free_models
    free = detect_free_models(saved)
    if free:
        update_endpoint(saved['id'], {'free_models': free})
        print(f"{len(free)} free models. Missions without a model list can now use them.")
    else:
        print(f"Saved {saved['id']}. Its catalogue does not show which models are free, so name one "
              f"yourself, for example --model {saved['id']}/MODEL.")
    return 0


def main(arguments=None):
    parser = argparse.ArgumentParser(prog='codelaboon scout', description=__doc__.split('\n')[0])
    parser.add_argument('action', nargs='?', default='list', choices=('list', 'connect'))
    parser.add_argument('id', nargs='?', help='Proposal to connect')
    parser.add_argument('--search', metavar='QUERY', help='Also search the web, e.g. "free qwen api"')
    parser.add_argument('--model', default=os.environ.get('CODELABOON_DESKTOP_VISION_MODEL', ''),
                        help='Vision model that signs up for a key, as PROVIDER/MODEL')
    options = parser.parse_args(arguments)
    rows = find(options.search or '')
    if options.action == 'list':
        if not rows:
            print('No new API address found. Try --search, or read the offers with codelaboon news.')
        for row in rows[:30]:
            seen = f", {row['mentions']} sources" if row['mentions'] > 1 else ''
            print(f"{row['id']}  {row['host']}  [{row['trust']}{seen}]  {row['title'][:80]}")
        if len(rows) > 30:
            print(f'... and {len(rows) - 30} more; narrow it with --search.')
        return 0
    row = next((row for row in rows if row['id'] == options.id), None)
    if row is None:
        parser.error('Unknown proposal; run codelaboon scout to list them (repeat --search if you used it)')
    return connect(row, options.model)


if __name__ == '__main__':
    raise SystemExit(main())
