"""Leave a model before its provider refuses it, from the headers it sends."""

import json
import os
import re
import tempfile
import time
from datetime import datetime

from codelaboon.paths import data_dir

MAX_WAIT = 24 * 3600


def _path():
    return data_dir() / 'model-limits.json'


def _read():
    try:
        value = json.loads(_path().read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def reset_seconds(value, now):
    """``30``, ``6m0s``, ``250ms`` or an ISO time, as seconds from now."""
    text = str(value or '').strip()
    seconds = _number(text)
    if seconds is None:
        parts = re.findall(r'(\d+(?:\.\d+)?)(ms|h|m|s)', text)
        if parts:
            seconds = sum(float(amount) * {'ms': 0.001, 's': 1, 'm': 60, 'h': 3600}[unit] for amount, unit in parts)
        else:
            try:
                seconds = datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp() - now
            except ValueError:
                seconds = 60
    return max(1, min(MAX_WAIT, seconds))


def observe(model, headers, now=None):
    """Rest ``model`` until its reset when a reply says it is nearly spent."""
    moment = time.time() if now is None else now
    try:
        values = {str(name).lower(): value for name, value in headers.items()}
    except (AttributeError, TypeError):
        return
    wait = 0
    for kind, floor in (('requests', 1), ('tokens', 4000)):
        for remaining_name, limit_name, reset_name in (
                (f'x-ratelimit-remaining-{kind}', f'x-ratelimit-limit-{kind}', f'x-ratelimit-reset-{kind}'),
                (f'anthropic-ratelimit-{kind}-remaining', f'anthropic-ratelimit-{kind}-limit',
                 f'anthropic-ratelimit-{kind}-reset')):
            remaining, limit = _number(values.get(remaining_name)), _number(values.get(limit_name))
            if remaining is None:
                continue
            # A small allowance is not "nearly spent" while most of it is left.
            threshold = floor if limit is None else min(floor if kind == 'requests' else max(floor, limit * 0.05), limit / 2)
            if remaining <= threshold:
                wait = max(wait, reset_seconds(values.get(reset_name), moment))
    if wait:
        spent(model, wait, moment)


def spent(model, seconds, now=None):
    """Rest ``model`` for ``seconds``: its provider says the limit is reached."""
    moment = time.time() if now is None else now
    state = {name: until for name, until in _read().items() if isinstance(until, (int, float)) and until > moment}
    state[model] = max(state.get(model, 0), moment + max(1, min(MAX_WAIT, seconds)))
    try:
        _path().parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(prefix='.limits-', dir=_path().parent)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(state, stream)
        os.replace(temporary, _path())
    except OSError:
        pass  # Advisory: a request never fails over bookkeeping.


def report(pool, now=None):
    """Rows for every model a mission has used or a usage limit is resting."""
    moment = time.time() if now is None else now
    rows = {name: {'model': name, 'until': row.get('until', 0), 'reason': row.get('reason', ''),
                   'calls_last_hour': len(row.get('uses', []))} for name, row in pool.items()}
    for name, value in _read().items():
        if not isinstance(value, (int, float)) or value <= moment:
            continue
        row = rows.setdefault(name, {'model': name, 'until': 0, 'reason': '', 'calls_last_hour': None})
        if value > row['until'] or row['until'] <= moment:
            row.update(until=value, reason='usage_limit')
    return [rows[name] for name in sorted(rows)]


def until(model, now=None):
    moment = time.time() if now is None else now
    value = _read().get(model, 0)
    return value if isinstance(value, (int, float)) and value > moment else 0
