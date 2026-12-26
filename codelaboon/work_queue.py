"""Shared durable scheduling rules for the service, supervisor and status UI."""
import hashlib
import json
import os
from pathlib import Path
import time


def controls(root, task_id):
    return Path(root) / 'task-controls' / hashlib.sha256(task_id.encode()).hexdigest()


def task_index(configured, root, *, project_root=None, on_invalid=None):
    """Choose one record per ID before testing whether its project is runnable."""
    tasks = {}
    for task in configured:
        tasks.setdefault(task['id'], task)
    claimed = set(tasks)
    for item in sorted((root / 'inbox').glob('*.json')):
        try:
            task = json.loads(item.read_text(encoding='utf-8'))
            validate_inbox_task(task)
            identity = task['id']
            if identity in claimed:
                continue
            claimed.add(identity)
            if project_root is not None and not (project_root / task['project']).resolve().is_dir():
                raise ValueError('Project directory unavailable')
        except (OSError, RuntimeError, ValueError) as error:
            if on_invalid is not None:
                on_invalid(item, error)
            continue
        tasks[identity] = task
    return tasks


def validate_inbox_task(task):
    if not isinstance(task, dict):
        raise ValueError('Expected a task object')
    for field in ('id', 'project', 'prompt'):
        value = task.get(field)
        if not isinstance(value, str) or (field != 'prompt' and not value):
            raise ValueError(f'Invalid task {field}')
        value.encode('utf-8')
    checks = task.get('verify_argv')
    if not isinstance(checks, list) or (not checks and ('swarm' not in task or task.get('regression') or
            task.get('elevation','none')!='none' or task.get('profile')=='security')) or not all(
            isinstance(check, list) and check and all(isinstance(part, str) for part in check)
            for check in checks):
        raise ValueError('verify_argv must contain nonempty lists of string arguments')
    for field in ('execution_settings', 'supervision'):
        if field in task and not isinstance(task[field], dict):
            raise ValueError(f'Expected a task {field} object')
    depends_on = task.get('depends_on', [])
    if not isinstance(depends_on, list) or len(depends_on) > 100 or not all(
            isinstance(item, str) and item and len(item) <= 128 for item in depends_on):
        raise ValueError('depends_on must be a list of task IDs')
    if task['id'] in depends_on:
        raise ValueError('A task cannot depend on itself')
    if 'review_required' in task and not isinstance(task['review_required'], bool):
        raise ValueError('review_required must be a boolean')
    if 'schedule_at' in task and (not isinstance(task['schedule_at'], (int, float))
                                  or isinstance(task['schedule_at'], bool)):
        raise ValueError('schedule_at must be an epoch timestamp')
    if 'swarm' in task:
        validate_swarm(task['swarm'])


def parse_schedule_at(value):
    """Epoch seconds from a number, numeric string, or ISO-8601 timestamp."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    from datetime import datetime
    parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
    return parsed.timestamp()


def scheduled_at(root, identity):
    """Park-until timestamp from the SCHEDULED control file, or 0."""
    try:
        value = json.loads((controls(root, identity) / 'SCHEDULED.json').read_text(encoding='utf-8'))
        return float(value.get('at', 0)) if isinstance(value, dict) else 0
    except (OSError, ValueError, TypeError):
        return 0


def ready(task, state, root, now=None):
    moment = time.time() if now is None else now
    control = controls(root, task['id'])
    done = set(state.get('done', []))
    return (task.get('elevation','none')=='none' and task['id'] not in done
            and task['id'] not in state.get('review', {})
            and all(dep in done for dep in task.get('depends_on', []))
            and not (control / 'PAUSE').exists() and not (control / 'STOP').exists()
            and not (control / 'BLOCKED').exists() and not (control/'DELETED.json').exists()
            and scheduled_at(root, task['id']) <= moment
            and float(task.get('schedule_at') or 0) <= moment
            and state.get('next_run', {}).get(task['id'], 0) <= moment)


def record_cycle_success(state, task):
    """Count a verified cycle; finish, park for review, or continue.

    Returns 'done', 'review', or 'continue'. Review-gated tasks wait in
    state['review'] (not ready, not done) until an approve/request-changes
    control is consumed by `consume_reviews`.
    """
    cycles = state.setdefault('cycles', {})
    cycles[task['id']] = cycles.get(task['id'], 0) + 1
    if task.get('review_required') and task.get('elevation', 'none') == 'none':
        state.setdefault('review', {})[task['id']] = {'cycle': cycles[task['id']], 'at': time.time()}
        state.setdefault('plans', {}).pop(task['id'], None)
        return 'review'
    swarm = task.get('swarm')
    if swarm and (not swarm['cycles'] or cycles[task['id']] < swarm['cycles']):
        state.setdefault('plans', {}).pop(task['id'], None)
        return 'continue'
    if task['id'] not in state.setdefault('done', []):
        state['done'].append(task['id'])
    return 'done'


def consume_reviews(root, tasks, state):
    """Apply REVIEW_APPROVE / REVIEW_CHANGES control files queued by operators."""
    changed = False
    for identity, task in tasks.items():
        review = state.get('review', {})
        if identity not in review:
            continue
        directory = controls(root, identity)
        approve = directory / 'REVIEW_APPROVE'
        changes = directory / 'REVIEW_CHANGES.json'
        if approve.exists():
            approve.unlink(missing_ok=True)
            changes.unlink(missing_ok=True)
            review.pop(identity, None)
            if identity not in state.setdefault('done', []):
                state['done'].append(identity)
            changed = True
        elif changes.exists():
            message = ''
            try:
                value = json.loads(changes.read_text(encoding='utf-8'))
                if isinstance(value, dict):
                    message = str(value.get('message') or '')
            except (OSError, ValueError):
                pass
            changes.unlink(missing_ok=True)
            review.pop(identity, None)
            state.setdefault('plans', {}).pop(identity, None)
            state.setdefault('corrections', {})[identity] = (
                message or 'Reviewer requested changes; address the feedback and continue.')
            state.setdefault('next_run', {})[identity] = time.time()
            changed = True
    return changed


def reclaim_stale(root, state, now=None, lease_seconds=300):
    """Requeue attempts whose supervisor died mid-run (stale heartbeat).

    The supervisor is the only writer of scheduling state and runs one
    attempt at a time, so any 'running' record this loop can see at its top
    belongs to a dead incarnation once its heartbeat (or start) is older
    than the lease. Records are marked interrupted exactly like graceful
    shutdowns; acceptance never counts them.
    """
    moment = time.time() if now is None else now
    changed = False
    for result_path in sorted(Path(root).glob('*/result.json')):
        if not result_path.resolve().is_relative_to(Path(root).resolve()):
            continue
        try:
            record = json.loads(result_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get('status') != 'running':
            continue
        heartbeat = result_path.parent / 'heartbeat'
        try:
            reference = heartbeat.stat().st_mtime if heartbeat.exists() else float(record.get('started', 0))
        except OSError:
            reference = float(record.get('started', 0) or 0)
        if moment - reference <= lease_seconds:
            continue
        record.update(status='failed', finished=moment, exit_code=130,
                      verification='not_run', failure_kind='interrupted',
                      recovery='stale heartbeat reclaimed')
        try:
            temporary = result_path.with_name('.result-' + str(os.getpid()) + '.tmp')
            with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
                json.dump(record, stream)
            temporary.replace(result_path)
        except OSError:
            continue
        identity = record.get('task')
        if isinstance(identity, str):
            state.setdefault('last_attempts', {})[identity] = str(result_path.parent)
            state.get('next_run', {}).pop(identity, None)
        changed = True
    return changed


def validate_swarm(options):
    if not isinstance(options, dict) or options.get('controller') not in ('local', 'worker'):
        raise ValueError('Swarm controller must be local or worker')
    for key, minimum, maximum in (('workers', 1, 1000), ('timeout', 1, 86400),
                                  ('interval', 1, 86400), ('cycles', 0, 1000000)):
        value = options.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise ValueError(f'Swarm {key} must be {minimum}–{maximum}')
    if not isinstance(options.get('model'), str) or not options['model'].strip():
        raise ValueError('A swarm model is required')
    if not isinstance(options.get('autonomous', False), bool):
        raise ValueError('autonomous must be a boolean')
    models = options.get('models', [])
    if not isinstance(models, list) or len(models) > 30 or not all(
            isinstance(item, str) and item and len(item) <= 256 for item in models):
        raise ValueError('models must be a list of PROVIDER/MODEL identifiers')
    limit = options.get('hourly_limit', 0)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= 100000:
        raise ValueError('hourly_limit must be 0 or more')
    if not isinstance(options.get('orchestrator_model', ''), str):
        raise ValueError('orchestrator_model must be text')
    role_models = options.get('role_models', {})
    if not isinstance(role_models, dict) or not all(isinstance(value, str) for value in role_models.values()):
        raise ValueError('role_models must map roles to models')
    from codelaboon.autonomy import ROLES
    unknown = sorted(set(role_models) - set(ROLES))
    if unknown:
        raise ValueError(f"Unknown worker role {', '.join(map(str, unknown))}; choose from {', '.join(ROLES)}")
    from codelaboon.engine_tasks import ENGINES
    engine=options.get('engine','jcode')
    foreground = options.get('foreground_desktop', False)
    if not isinstance(foreground, bool):
        raise ValueError('Foreground desktop must be a boolean')
    if foreground and engine not in ('jcode', 'opencode', 'kilo', 'codex', 'claude', 'crush'):
        raise ValueError('Foreground desktop requires Jcode, OpenCode, Kilo, Codex, Claude or Crush')
    if engine not in ENGINES:raise ValueError('Unsupported task engine')
    if engine=='devin' and (not options['model'].startswith('devin/') or not options['model'].split('/',1)[1]):raise ValueError('Use devin/account-default or devin/MODEL for a native account task')
    if options['model'] == 'default' and (engine not in ('grok', 'antigravity') or options.get('team')):
        raise ValueError('Only Grok Build and Antigravity can use the model "default", their own account; '
                         'in a team, name them without a model instead')
    if engine!='jcode' and options['workers']!=1:
        raise ValueError('Portable engine coordinators require --workers 1; Jcode supports the native worker pool')
    team = options.get('team', [])
    if team:
        from codelaboon.team import member
        if not isinstance(team, list) or not all(isinstance(item, str) for item in team) or not 2 <= len(team) <= 6:
            raise ValueError('A team needs two to six members, each ENGINE or ENGINE=PROVIDER/MODEL')
        for item in team:
            member(item)
        if foreground or options['workers'] != 1:
            raise ValueError('A team runs with --workers 1 and without desktop control')
    return options


def swarm_harness(task):
    options = validate_swarm(task['swarm'])
    if options.get('team'):
        members = [part for item in options['team'] for part in ('--member', item)]
        return {'id': 'swarm-' + task['id'], 'location': 'cloud', 'stages': ['build'], 'model': options['model'],
                'capabilities': ['portable-coordinator'], 'timeout_seconds': options['timeout'] + 15,
                'cooldown_seconds': max(30, options['interval']),
                'argv': ['{python}', '{source}/codelaboon/team.py', '--task-file', '{prompt_file}',
                         '--timeout', str(options['timeout']), '--model', options['model'], *members]}
    return {'id': 'swarm-' + task['id'], 'location': 'local' if options.get('foreground_desktop') else 'cloud', 'stages': ['build'],
            'model': options['model'], 'capabilities': ['native-swarm'] if options.get('engine','jcode')=='jcode' else ['portable-coordinator'],
            'timeout_seconds': options['timeout'] + 15, 'cooldown_seconds': max(30, options['interval']),
            'argv': ['{python}', '{source}/codelaboon/swarm.py', '--task-file', '{prompt_file}',
                     '--workers', str(options['workers']), '--timeout', str(options['timeout']),
                     '--model', options['model'],'--engine',options.get('engine','jcode')]}
