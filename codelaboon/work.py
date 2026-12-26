"""Control the persistent worker without keeping the terminal open."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import uuid

from codelaboon.watch import save
from codelaboon.paths import config_dir

SOURCE = Path(__file__).resolve().parent.parent


def configuration(path=None):
    if path is None:
        installed = config_dir() / 'work.json'
        if not installed.exists():
            raise ValueError('Initialize the background worker with codelaboon work init')
        path = installed
    path = Path(path).resolve()
    config = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(config, dict):
        raise ValueError(f'{path} must contain a JSON object')
    return path, config, (path.parent / config.get('runtime', '.watch')).resolve()


def initialize(path=None):
    target = Path(path).resolve() if path else config_dir() / 'work.json'
    if target.exists():
        raise ValueError('Worker configuration already exists: ' + str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    worker = ['{python}', '{source}/codelaboon/cloud_worker.py', '--provider', 'free',
              '--model', 'free', '--runtime', '{runtime}', '{prompt_file}']
    builder = ['{python}', '{source}/codelaboon/cloud_worker.py', '--agent', '--model', 'free',
               '--runtime', '{runtime}', '{prompt_file}']
    save(target, {'runtime': 'work-runtime', 'poll_seconds': 15,
        'orchestrator': {'url': 'http://127.0.0.1:18765/v1/chat/completions', 'model': 'local-router'},
        'harnesses': [
            {'id': 'free-planner', 'location': 'cloud', 'stages': ['plan'], 'argv': worker},
            {'id': 'rust-builder', 'location': 'cloud', 'stages': ['build'], 'argv': builder}],
        'tasks': []})
    print('Created ' + str(target))
    return target


def running(root):
    path = root / 'service.lock'
    if not path.exists():
        return False
    with path.open('r+b' if os.name=='nt' else 'rb') as lock:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(lock, fcntl.LOCK_UN)
        except OSError:
            return True
    return False


def status(path=None, *, include_active=True):
    path, config, root = configuration(path)
    state_path = root / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
    from codelaboon.work_queue import task_index
    tasks = task_index(config.get('tasks', []), root).values()
    done = set(state.get('done', []))
    active = []
    if include_active:
        from codelaboon.work_monitor import attempt_rows
        for _ in attempt_rows(root, active):
            pass
    from codelaboon.work_queue import controls, scheduled_at
    def task_status(task):
        from codelaboon.task_settings import apply as apply_settings
        task=apply_settings(root,task)
        control = controls(root, task['id'])
        return {'id': task['id'], 'project': task['project'],
                'stage': 'build' if task['id'] in state.get('plans', {}) or task.get('swarm', {}).get('controller') == 'worker' else 'plan',
                'swarm': task.get('swarm'), 'cycles_completed': state.get('cycles', {}).get(task['id'], 0),
                'next_run': state.get('next_run', {}).get(task['id'], 0),
                'paused': (control/'PAUSE').exists(), 'stopped': (control/'STOP').exists(),
                'blocked': (control/'BLOCKED').exists(),
                'depends_on': task.get('depends_on', []), 'review_required': bool(task.get('review_required')),
                'scheduled_at': max(float(task.get('schedule_at') or 0), scheduled_at(root, task['id'])),
                'review': state.get('review', {}).get(task['id']),
                'permissions':task.get('permissions','default'),'profile':task.get('profile','coding'),
                'scope':task.get('scope',''),'elevation':task.get('elevation','none'),'supervision':task.get('supervision',{'enabled':False})}
    alive = running(root)
    info = root/'service-info.json'
    service_info = json.loads(info.read_text()) if info.exists() else {}
    return {'running': alive, 'service': service_info, 'stop_requested': (root / 'STOP').exists(),
            'paused': (root / 'PAUSE').exists(), 'config': str(path),
            'runtime': str(root), 'completed': len(done), 'done': sorted(done),
            'pending': [task_status(task) for task in tasks if task['id'] not in done and not (controls(root,task['id'])/'DELETED.json').exists()],
            'active_or_interrupted_attempts': active,
            'cooldowns': {key: round(until - time.time()) for key, until in
                          state.get('cooldowns', {}).items() if until > time.time()}}


def start(path=None):
    path, _, root = configuration(path)
    if running(root):
        print('Already running. Use work status or work resume.')
        return
    root.mkdir(parents=True, exist_ok=True)
    (root / 'STOP').unlink(missing_ok=True)
    from codelaboon.service import background
    background(path)


def control(action, path=None, task_id=None, message=''):
    _, config, root = configuration(path)
    if task_id:
        from codelaboon.work_queue import task_index
        if task_id not in task_index(config.get('tasks', []), root):
            raise ValueError('Unknown task ID')
        from codelaboon.work_queue import controls
        directory=controls(root,task_id);directory.mkdir(parents=True,exist_ok=True)
        if action=='resume':
            if (directory/'STOP').exists():raise ValueError('Stopped tasks require a new queued task')
            (directory/'PAUSE').unlink(missing_ok=True)
            (directory/'RESET_SUPERVISION').touch()
        elif action=='block':
            (directory/'BLOCKED').touch()
        elif action=='unblock':
            (directory/'BLOCKED').unlink(missing_ok=True)
        elif action=='approve':
            if (directory/'STOP').exists():raise ValueError('Stopped tasks require a new queued task')
            (directory/'REVIEW_APPROVE').touch()
        elif action=='request-changes':
            (directory/'REVIEW_CHANGES.json').write_text(json.dumps(
                {'message': str(message or ''), 'created': time.time()}), encoding='utf-8')
        elif action=='schedule':
            from codelaboon.work_queue import parse_schedule_at
            at = parse_schedule_at(message)
            if at is None:raise ValueError('Schedule action needs an epoch or ISO timestamp (--at)')
            (directory/'SCHEDULED.json').write_text(json.dumps({'at': at}), encoding='utf-8')
        elif action=='stop':
            (directory/'STOP').touch()
        elif action=='pause':
            (directory/'PAUSE').touch()
        else:
            raise ValueError(f'Unsupported task control: {action}')
        print(action.capitalize()+': '+task_id)
        return
    root.mkdir(parents=True, exist_ok=True)
    if action in ('stop', 'pause'):
        (root / ('STOP' if action == 'stop' else 'PAUSE')).touch()
        print(action.capitalize() + ' requested; the active attempt finishes first.')
    elif action == 'resume':
        (root / 'PAUSE').unlink(missing_ok=True)
        print('Resumed scheduling. Use work start if the service is stopped.')


def add(project, instruction, checks, path=None, swarm=None, permissions='default', profile='coding', supervise=None, scope='', review_interval=15, allowed_paths=None, elevation='none',execution_settings=None,regression=None,depends_on=None,review_required=False,schedule_at=None):
    path, config, root = configuration(path)
    if execution_settings is not None:
        from codelaboon.task_settings import validate as validate_settings
        execution_settings=validate_settings(execution_settings)
        if swarm is None:raise ValueError('Model settings require a continuous swarm')
        swarm={**swarm,'model':execution_settings['worker_model'],'controller':'worker'}
    if swarm is not None:
        from codelaboon.work_queue import validate_swarm
        validate_swarm(swarm)
        if swarm['controller'] == 'local' and not config.get('orchestrator'):
            raise ValueError('Local-controlled swarms require an orchestrator in work configuration')
    foreground = bool(swarm and swarm.get('foreground_desktop'))
    if foreground and (profile != 'coding' or elevation != 'none'):
        raise ValueError('Foreground desktop requires a coding task without elevation')
    if permissions not in ('default','full') or profile not in ('coding','security'):raise ValueError('Invalid execution policy')
    if elevation not in ('none','root','administrator'):raise ValueError('Invalid elevation selection')
    if not isinstance(scope,str):raise ValueError('Scope must be text')
    if elevation!='none' and (permissions!='full' or not scope.strip()):raise ValueError('Elevated tasks require --permissions full and explicit --scope')
    if profile=='security' and not scope.strip():raise ValueError('Security tasks require an explicit --scope')
    if supervise is None:supervise=bool(config.get('orchestrator')) and (not swarm or swarm.get('controller')!='worker')
    if supervise and not config.get('orchestrator'):raise ValueError('Active supervision requires a local orchestrator configuration')
    from codelaboon.supervision import validate
    validate({'enabled':bool(supervise),'interval':review_interval,'allowed_paths':allowed_paths or []})
    if allowed_paths and not supervise:raise ValueError('Allowed-path enforcement requires supervision')
    project = Path(project).resolve()
    if not project.is_dir():
        raise ValueError('Project directory does not exist')
    if not instruction.strip():
        raise ValueError('An instruction is required')
    if not checks and (swarm is None or regression or elevation!='none' or profile=='security'):
        raise ValueError('At least one acceptance command is required for this task policy')
    if not all(
            isinstance(check, list) and check and all(isinstance(p, str) for p in check)
            for check in checks):
        raise ValueError('Acceptance commands must be nonempty argument arrays')
    if (regression or foreground or execution_settings is not None or supervise or permissions!='default' or profile!='coding' or (swarm and swarm.get('engine','jcode')!='jcode')) and running(root):
        info=root/'service-info.json';features=json.loads(info.read_text()).get('features',[]) if info.exists() else []
        required={'task-execution-policy'} | ({'active-supervision'} if supervise else set()) | ({'privilege-cases'} if elevation!='none' else set())
        if swarm and swarm.get('engine','jcode')!='jcode':required.add('task-engine-selection')
        if swarm and swarm.get('engine')=='devin':required.add('native-account-engines')
        if foreground:required.add('foreground-desktop')
        if regression:required.add('regression-workflow')
        if regression and regression.get('gui'):required.add('gui-regression')
        if execution_settings is not None:required.add('task-execution-settings')
        if not required.issubset(features):raise ValueError('Restart the background worker after upgrading before queuing supervised/policy tasks; nothing was queued')
    if depends_on is not None and (not isinstance(depends_on, (list, tuple)) or len(depends_on) > 100
            or not all(isinstance(item, str) and item and len(item) <= 128 for item in depends_on)):
        raise ValueError('depends_on must be a list of task IDs')
    if schedule_at is not None:
        from codelaboon.work_queue import parse_schedule_at
        schedule_at = parse_schedule_at(schedule_at)
    task_id = 'instruction-' + uuid.uuid4().hex
    if depends_on and task_id in depends_on:
        raise ValueError('A task cannot depend on itself')
    if depends_on:
        from codelaboon.work_queue import task_index
        state_path = root / 'state.json'
        state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
        known = set(task_index(config.get('tasks', []), root)) | set(state.get('done', []))
        unknown = [item for item in depends_on if item not in known]
        if unknown:  # IDs are made when a task is queued, so this one would never finish.
            raise ValueError('No task has the ID ' + ', '.join(unknown) + '; this one would wait for it forever')
    task = {'id': task_id, 'project': str(project), 'prompt': instruction,
            'verify_argv': checks}
    if depends_on:task['depends_on']=list(dict.fromkeys(depends_on))
    if review_required:task['review_required']=True
    if schedule_at is not None:task['schedule_at']=float(schedule_at)
    if regression:task['regression']=regression
    if elevation!='none':task['elevation']=elevation
    if permissions!='default':task['permissions']=permissions
    if profile!='coding':task['profile']=profile
    if scope.strip():task['scope']=scope.strip()
    if supervise:task['supervision']={'enabled':True,'interval':review_interval,'allowed_paths':allowed_paths or []}
    if swarm is not None:
        task['swarm'] = swarm
    if execution_settings is not None:task['execution_settings']={**execution_settings,'revision':'queued'}
    inbox = root / 'inbox'
    inbox.mkdir(parents=True, exist_ok=True)
    save(inbox / (task_id + '.json'), task)
    print('Queued ' + task_id + ('. Awaiting an explicit privilege worker-case and native OS approval.' if elevation!='none' else '. The running worker picks it up automatically.'))
    return task_id


def inspect(path=None):
    result = status(path)
    state = 'stopped'
    if result['running']:
        state = 'stopping' if result['stop_requested'] else 'paused' if result['paused'] else 'running'
    print(f"Worker: {state} | completed: {result['completed']} | pending: {len(result['pending'])}")
    for attempt in result['active_or_interrupted_attempts']:
        print('Attempt: {task} / {stage} / {harness}\nLogs: {logs}'.format_map(attempt))
    for task in result['pending']:
        label = 'Awaiting elevation approval' if task.get('elevation','none')!='none' else 'Stopped' if task['stopped'] else 'Paused' if task['paused'] else 'Queued'
        print((label + ': {id} / {stage} / {project}').format_map(task))
        print('  permissions='+task.get('permissions','default')+' | profile='+task.get('profile','coding')+' | supervision='+('local' if task.get('supervision',{}).get('enabled') else 'off'))
        if task.get('swarm'):
            print('  Swarm: ' + task['swarm']['controller'] + ' | verified cycles: ' + str(task['cycles_completed']))
    if result['cooldowns']:
        print('Cloud cooldowns (seconds): ' + json.dumps(result['cooldowns']))
    print('Runtime: ' + result['runtime'])


def menu(path=None):
    while True:
        inspect(path)
        print('\nstart | pause | resume | stop | add | status | logs | exit')
        try:
            action = input('work> ').strip().lower()
            if action in ('exit', 'quit', 'q'):
                return
            if action == 'start':
                start(path)
            elif action in ('pause', 'resume', 'stop'):
                control(action, path)
            elif action == 'add':
                project = input('Project directory: ').strip()
                instruction = input('Instruction: ').strip()
                check = input('Acceptance command (for example: python -m unittest discover -s tests): ')
                from codelaboon.command_line import split_command
                add(project, instruction, [split_command(check)], path)
            elif action == 'logs':
                logs(path)
        except (OSError, ValueError, EOFError) as error:
            print(str(error))
            if isinstance(error, EOFError):
                return


def logs(path=None):
    _, _, root = configuration(path)
    for name in ('supervisor.log', 'service.stderr.log'):
        target = root / name
        if target.exists():
            print(name + ':\n' + '\n'.join(target.read_text(encoding='utf-8', errors='replace').splitlines()[-30:]))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='codelaboon work', description=__doc__)
    parser.add_argument('action', nargs='?', default='menu',
                        choices=['menu', 'init', 'enable', 'disable', 'start', 'stop', 'pause', 'resume', 'status', 'logs', 'add',
                                 'block', 'unblock', 'approve', 'request-changes', 'schedule'])
    parser.add_argument('instruction', nargs='?')
    parser.add_argument('--config')
    parser.add_argument('--project')
    parser.add_argument('--check', action='append', default=[])
    parser.add_argument('--checks-json', help='Exact JSON array of argument arrays')
    parser.add_argument('--task', dest='task_id', help='Filter status/logs to one task ID')
    parser.add_argument('--watch', action='store_true', help='Refresh status every two seconds; Ctrl+C closes the view')
    parser.add_argument('--follow', action='store_true', help='Follow logs, including new attempts for --task')
    parser.add_argument('--lines', type=int, default=30, help='Initial log tail length (1-2000)')
    parser.add_argument('--elevation',choices=['none','root','administrator'],default='none',help='Queue awaiting an explicitly approved native privileged case')
    parser.add_argument('--permissions',choices=['default','full'],default='default',help='Full disables agent approval gates; it does not grant root')
    parser.add_argument('--profile',choices=['coding','security'],default='coding')
    parser.add_argument('--scope',default='',help='Allowed objective/targets; required for security tasks')
    parser.add_argument('--supervise',action=argparse.BooleanOptionalAction,default=None)
    parser.add_argument('--review-interval',type=int,default=15)
    parser.add_argument('--allow-path',action='append',default=[],help='Relative file pattern; pause if observed edits leave this list')
    parser.add_argument('--depends-on',action='append',default=[],help='Task ID that must complete before this one runs; repeatable')
    parser.add_argument('--review',action='store_true',help='Park for review after each verified cycle instead of completing automatically')
    parser.add_argument('--schedule-at',help='Earliest start as epoch seconds or ISO-8601 timestamp')
    parser.add_argument('--at',help='Schedule timestamp for the schedule action (epoch or ISO-8601)')
    parser.add_argument('--message',default='',help='Reviewer message for request-changes')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if args.watch and args.action!='status':parser.error('--watch belongs to status')
    if args.follow and args.action!='logs':parser.error('--follow belongs to logs')
    if args.task_id and args.action not in ('status','logs'):parser.error('--task belongs to status/logs')
    if args.action == 'init':
        initialize(args.config)
    elif args.action == 'enable':
        from codelaboon.autostart import enable
        path, _, root = configuration(args.config)
        (root / 'STOP').unlink(missing_ok=True)
        print('Autostart registered: ' + str(enable(path)))
    elif args.action == 'disable':
        from codelaboon.autostart import disable
        disable()
    elif args.action == 'menu':
        menu(args.config)
    elif args.action == 'start':
        start(args.config)
    elif args.action in ('stop', 'pause', 'resume', 'block', 'unblock', 'approve', 'request-changes', 'schedule'):
        control(args.action, args.config,args.instruction,args.message or args.at or '')
    elif args.action == 'status':
        if args.watch or args.task_id:
            from codelaboon.work_monitor import watch
            watch(args.config,args.task_id,follow=args.watch,as_json=args.json)
            return
        if args.json:
            print(json.dumps(status(args.config), indent=2))
        else:
            inspect(args.config)
    elif args.action == 'logs':
        if not 1<=args.lines<=2000:parser.error('--lines must be between 1 and 2000')
        from codelaboon.work_monitor import logs as follow_logs
        follow_logs(args.config,args.task_id,args.follow,args.lines)
    elif args.action == 'add':
        if not args.project or not args.instruction:
            parser.error('add requires --project and an instruction')
        from codelaboon.command_line import split_command, warn_missing_programs
        checks = json.loads(args.checks_json) if args.checks_json else [split_command(c) for c in args.check]
        if not checks:
            parser.error('provide --check or --checks-json')
        add(args.project, args.instruction, checks, args.config,permissions=args.permissions,profile=args.profile,supervise=args.supervise,scope=args.scope,review_interval=args.review_interval,allowed_paths=args.allow_path,elevation=args.elevation,depends_on=args.depends_on or None,review_required=args.review,schedule_at=args.schedule_at)
        warn_missing_programs(checks, args.project)


if __name__ == '__main__':
    main()
