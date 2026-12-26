"""Authenticated web task operations, backed by the same durable CLI queue."""
import json
from pathlib import Path
import re


def configuration():
    from codelaboon.work import configuration as load
    from codelaboon.paths import config_dir
    if not (config_dir()/'work.json').is_file():return None,None,None
    return load()


def task_records(value, root, include_deleted=False):
    from codelaboon.task_lifecycle import deleted
    from codelaboon.work_queue import task_index
    configured = (task for task in value.get('tasks', [])
                  if isinstance(task, dict) and isinstance(task.get('id'), str))
    return {identity: task for identity, task in task_index(configured, root).items()
            if include_deleted or not deleted(root, identity)}


def snapshot():
    from codelaboon.engine_tasks import catalog
    from codelaboon import __version__
    path,value,root=configuration()
    result={'version':__version__,'workspace':str(Path.cwd().resolve()),'configured':bool(path),
            'worker':{'running':False,'paused':False},'engines':catalog(),'tasks':[]}
    if path is None:return result
    from codelaboon.work_monitor import snapshot as monitored
    state=monitored(path)
    records=task_records(value,root)
    pending={task['id']:task for task in state['pending']}
    from codelaboon.watch import read_state
    try:scheduling=read_state(root/'state.json')
    except (OSError,ValueError):scheduling={}
    done=set(scheduling.get('done',[]))
    result['worker']={key:state[key] for key in ('running','paused','completed','service')}
    for identity,task in records.items():
        row=pending.get(identity,{'id':identity,'state':'completed' if identity in done else 'queued',
            'cycles_completed':scheduling.get('cycles',{}).get(identity,0),
            'blocked':False,'depends_on':task.get('depends_on',[]),
            'review_required':bool(task.get('review_required')),'review':scheduling.get('review',{}).get(identity),
            'scheduled_at':float(task.get('schedule_at') or 0),
            'last_attempt':state['latest_attempts'].get(identity)})
        result['tasks'].append({**row,'title':task.get('prompt','').splitlines()[0][:100] if task.get('prompt') else identity,
            'objective':task.get('prompt','')[:16000],'project':task['project'],'scope':task.get('scope',''),
            'permissions':task.get('permissions','default'),'profile':task.get('profile','coding'),
            'elevation':task.get('elevation','none'),'supervision':task.get('supervision',{'enabled':False}),
            'engine':task.get('swarm',{}).get('engine','jcode') if task.get('swarm') else 'configured harness',
            'swarm':task.get('swarm'),'gui_regression':bool(task.get('regression',{}).get('gui')),'verification':task.get('verify_argv',[])})
        from codelaboon.task_settings import read
        result['tasks'][-1]['execution_settings']=read(root,task)
        from codelaboon import autonomy
        if autonomy.enabled(task):
            mission=autonomy.load(root,task)
            result['tasks'][-1]['mission']={key:mission.get(key) for key in ('number','directive','note','orchestrator_model','models','role_models')}
            result['tasks'][-1]['mission']['history']=mission.get('history',[])[-10:]
        from codelaboon.work_queue import controls
        result['tasks'][-1]['retry_pending']=(controls(root,identity)/'RETRY.json').is_file()
    return result


def selected(identity,include_deleted=False):
    if not isinstance(identity,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',identity):
        raise ValueError('Invalid task ID')
    path,value,root=configuration()
    if root is None:raise ValueError('No worker configuration yet')
    record=task_records(value,root,include_deleted).get(identity)
    if not record:raise ValueError('Unknown task ID')
    return path,root,record


def _redact_log(text):
    text=text.replace('\0','<NUL>')
    text=re.sub(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))','',text)
    text=re.sub(r'(?i)(bearer\s+|(?:api[_-]?key|access[_-]?token|password)\s*[=:]\s*)[^\s,;]+',r'\1[redacted]',text)
    text=re.sub(r'sk-[A-Za-z0-9_-]+','[redacted]',text)
    return text


def _read_log_tail(source, limit=65536):
    try:
        with source.open('rb') as stream:
            stream.seek(0,2);size=stream.tell();stream.seek(max(0,size-limit));raw=stream.read(limit)
    except FileNotFoundError:
        return '', 0
    return _redact_log(raw.decode('utf-8',errors='replace')), size


def logs(identity,attempt_id=None):
    _,root,_=selected(identity)
    if attempt_id is not None:
        if not isinstance(attempt_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',attempt_id):raise ValueError('Invalid attempt ID')
        source=root/attempt_id/'result.json'
        if not source.resolve().is_relative_to(root.resolve()):raise ValueError('Attempt escapes runtime')
        row=json.loads(source.read_text(encoding='utf-8'))
        if row.get('task')!=identity:raise ValueError('Attempt belongs to another task')
        attempt={'logs':str(root/attempt_id)}
    else:
        from codelaboon.work_monitor import latest_attempts
        attempt=latest_attempts(root,identity).get(identity)
    if not attempt:return {'task':identity,'text':'','attempt':None,'truncated':False}
    attempt_dir=Path(attempt['logs'])
    source=attempt_dir/'output.log'
    if not source.resolve().is_relative_to(root.resolve()):raise ValueError('Log path is outside the worker runtime')
    text,size=_read_log_tail(source)
    meta={}
    try:
        result=json.loads((attempt_dir/'result.json').read_text(encoding='utf-8'))
        meta={'status':result.get('status'),'phase':result.get('phase'),'stage':result.get('stage'),
              'engine':result.get('engine'),'failure_kind':result.get('failure_kind'),'exit_code':result.get('exit_code')}
    except (OSError,ValueError):
        meta={}
    extra=[]
    for name in ('orchestrator.log','check-1.log','check-2.log','check-3.log'):
        path=attempt_dir/name
        if path.exists():
            extra.append(name)
    if not text.strip():
        parts=[]
        if meta.get('phase') or meta.get('status'):
            parts.append('Status: '+str(meta.get('status') or 'unknown')+' phase=' + str(meta.get('phase') or 'unknown'))
        if extra:
            parts.append('Available logs: '+', '.join(extra))
        partial=attempt_dir/'reply.partial.txt'
        if partial.exists():
            tail,_=_read_log_tail(partial, 8192)
            if tail.strip(): parts.append('Latest partial reply:\n'+tail.strip()[-4000:])
        text='\n'.join(parts) if parts else 'No output yet. Waiting for the next attempt.'
    return {'task':identity,'text':text,'attempt':attempt_dir.name,'truncated':size>65536,'meta':meta,'extra_logs':extra}


def conversation(identity):
    _,root,task=selected(identity)
    from codelaboon.task_conversation import history,attempt_events
    events=attempt_events(root,identity)
    return {'task':identity,'messages':history(root,identity),'events':events[-40:]}


def message(body):
    path,root,task=selected(body.get('task'))
    mode=body.get('mode','guidance')
    if mode!='note':
        if task.get('elevation','none')!='none':raise ValueError('Elevated tasks accept notes only; guidance requires a new reviewed task/case')
        from codelaboon.work import status
        worker=status(path)
        pending=next((row for row in worker.get('pending',[]) if row['id']==task['id']),None)
        from codelaboon.work_queue import controls
        if (pending and pending.get('stopped')) or (controls(root,task['id'])/'STOP').exists():raise ValueError('This task was explicitly stopped; resume work in a new task')
        completed=task['id'] in _completed(root)
        if completed and not task.get('swarm'):raise ValueError('Follow-up execution requires a continuous task')
        if completed and worker.get('running') and 'task-conversations' not in worker.get('service',{}).get('features',[]):
            raise ValueError('Restart the worker at a safe checkpoint to enable follow-up conversation turns')
        if worker.get('running') and 'operator-interventions' not in worker.get('service',{}).get('features',[]):
            raise ValueError('Restart the worker at a safe checkpoint to enable task guidance. Notes are available now.')
    from codelaboon.task_conversation import post
    row=post(root,task['id'],body.get('message_id'),body.get('text'),mode)
    if mode=='guidance' and not worker.get('running') and not worker.get('paused'):
        from codelaboon.work import start
        try:start(path)
        except (OSError,ValueError,RuntimeError):
            return {**row,'execution_error':'Your message is saved, but the worker could not start. Use Start worker; do not send it again.'}
    return row


def _completed(root):
    try:return json.loads((root/'state.json').read_text(encoding='utf-8')).get('done',[])
    except FileNotFoundError:return []


def settings(identity,body=None):
    path,root,task=selected(identity)
    from codelaboon.task_settings import read,write
    row=read(root,task)
    from codelaboon.work import status
    worker=status(path)
    compatible=not worker['running'] or 'task-execution-settings' in worker.get('service',{}).get('features',[])
    pending=next((item for item in worker['pending'] if item['id']==identity),None)
    editable=bool(task.get('swarm')) and task.get('elevation','none')=='none' and compatible and identity not in _completed(root) and not (pending and pending.get('stopped'))
    reason='' if editable else 'Settings require a continuous non-elevated active task and a current worker. Older workers must be restarted safely first.'
    if body is not None:
        if not editable:raise ValueError(reason)
        row=write(root,task,body.get('values'),body.get('expected_revision'))
    latest=None
    for file in root.glob('*/result.json'):
        try:
            attempt=json.loads(file.read_text(encoding='utf-8'))
            if attempt.get('task')==identity and (latest is None or attempt.get('started',0)>latest.get('started',0)):latest=attempt
        except (OSError,ValueError):continue
    return {**row,'editable':editable,'reason':reason,'latest_attempt':None if latest is None else {'status':latest.get('status'),'settings':latest.get('execution_settings')}}


def changes(identity):
    _,root,task=selected(identity)
    from codelaboon.task_changes import snapshot
    result=snapshot(task['project']);latest=None
    for file in root.glob('*/result.json'):
        try:
            attempt=json.loads(file.read_text(encoding='utf-8'))
            if attempt.get('task')==identity and (latest is None or attempt.get('started',0)>latest[0]):latest=(attempt.get('started',0),file.parent)
        except (OSError,ValueError):continue
    result['attempt_observation']=None
    if latest:
        try:result['attempt_observation']=json.loads((latest[1]/'project-changes.json').read_text(encoding='utf-8'))
        except FileNotFoundError:pass
    return result


def _opencode_models():
    import shutil, subprocess
    binary = shutil.which('opencode')
    if not binary:
        return []
    try:
        result = subprocess.run([binary, 'models'], capture_output=True, text=True, timeout=8)
    except Exception:
        return []
    if result.returncode != 0:
        return []
    rows = []
    for line in result.stdout.splitlines():
        model = line.strip()
        if model and not model.startswith('#'):
            rows.append({'id': model, 'kind': 'opencode', 'provider': 'opencode'})
    return rows


def model_choices(cli, engine=''):
    rows=[{'id':'free','kind':'cloud','provider':'auto'}]
    seen = {'free'}
    if engine in ('grok','antigravity'):
        rows.insert(0,{'id':'default','kind':'account','provider':engine,'name':'Your own account'})
        seen.add('default')
    for name,provider in cli.providers.items():
        models=getattr(provider,'models',None) or getattr(provider,'default_models',[])
        names=getattr(provider,'model_names',{}) or {}
        if isinstance(models,(list,tuple)):
            for model in models:
                if not isinstance(model,str):
                    continue
                item={'id':name+'/'+model,'kind':'local' if name=='local' else 'cloud','provider':name}
                if model in names:
                    item['name']=names[model]
                if item['id'] not in seen:
                    seen.add(item['id']); rows.append(item)
        if isinstance(names, dict):
            for model, label in names.items():
                if not isinstance(model,str):
                    continue
                item={'id':name+'/'+model,'kind':'local' if name=='local' else 'cloud','provider':name,'name':label}
                if item['id'] not in seen:
                    seen.add(item['id']); rows.append(item)
    if engine in ('', 'opencode'):
        for item in _opencode_models():
            if item['id'] not in seen:
                seen.add(item['id']); rows.append(item)
    return {'models':rows,'notice':'Configured/default IDs, not availability guarantees. You may enter another provider/model ID. No model requests are made by this picker.'}


def control(identity,action,message=''):
    if action=='delete':
        _,root,task=selected(identity,include_deleted=True)
        from codelaboon.task_lifecycle import delete
        return delete(root,task)
    if action=='retry':
        path,root,task=selected(identity)
        from codelaboon.task_attempts import retry
        from codelaboon.work import status
        retry(root,task,status(path))
        return {'task':identity,'action':action,'message':'Retry queued at the next checkpoint; active work and verification policy are unchanged'}
    if action not in ('pause','resume','stop','block','unblock','approve','request-changes','schedule'):raise ValueError('Unsupported task control')
    path,root,task=selected(identity)
    if action=='resume':
        from codelaboon.work_queue import controls
        reset=controls(root,identity)/'RESET_CHECK_FAILURES';reset.parent.mkdir(parents=True,exist_ok=True);reset.touch()
    if task.get('swarm'):
        from codelaboon.swarm import control as apply
        apply(action,identity,path,message)
    else:
        from codelaboon.work import control as apply
        apply(action,path,identity,message)
    return {'task':identity,'action':action,'message':'Control requested; active work may finish first'}


def notepad(identity,body=None):
    """Durable per-task notepad: list/get/set/delete persistent KV memory."""
    _,root,_=selected(identity)
    from codelaboon.task_notepad import delete_key, read, set_key
    if body is None:
        return {'task':identity,'values':read(root,identity)}
    if not isinstance(body,dict):raise ValueError('Invalid notepad request')
    operation=body.get('op','list')
    if operation=='list':
        return {'task':identity,'values':read(root,identity)}
    if operation=='get':
        values=read(root,identity)
        return {'task':identity,'key':body.get('key'),'value':values.get(str(body.get('key') or '')),'values':values}
    if operation=='set':
        values=set_key(root,identity,body.get('key'),body.get('value'))
        return {'task':identity,'key':body.get('key'),'values':values}
    if operation=='delete':
        values=delete_key(root,identity,body.get('key'))
        return {'task':identity,'key':body.get('key'),'values':values}
    raise ValueError('Unsupported notepad operation')


def enqueue(body):
    if not isinstance(body,dict):raise ValueError('Invalid task request')
    def text(key,limit,required=True):
        value=body.get(key,'')
        if not isinstance(value,str) or (required and not value.strip()) or len(value)>limit:raise ValueError('Provide a valid '+key)
        return value.strip()
    objective=text('objective',12000);project=text('project',4096);scope=text('scope',4096,required=False);model=text('model',512)
    if not Path(project).expanduser().is_dir():raise ValueError('Select an existing project directory')
    from codelaboon.engine_tasks import catalog
    engine=body.get('engine','jcode')
    team=body.get('team') or []
    # A team names its own engines, so it is settled before the single engine is checked.
    if not isinstance(team,list) or len(team)>6 or any(not isinstance(item,str) or len(item)>512 for item in team):
        raise ValueError('Invalid team')
    if team:
        from codelaboon.team import member
        ready={row['id'] for row in catalog() if row['installed']}
        missing=sorted({member(item)[0] for item in team}-ready)
        if missing:raise ValueError('Install these engines before queueing the team: '+', '.join(missing))
        engine=member(team[0])[0]
    installed=next((row for row in catalog() if row['id']==engine),None)
    if not installed or not installed['installed']:raise ValueError('Install the selected engine before queueing a GUI task')
    permissions=body.get('permissions','default')
    if permissions not in ('default','full') or body.get('profile','security') not in ('coding','security') or body.get('elevation','none') not in ('none','root','administrator'):
        raise ValueError('Invalid task policy')
    if type(body.get('supervise',False)) is not bool:raise ValueError('Invalid supervision selection')
    if permissions=='full' and body.get('confirm_full') is not True:raise ValueError('Explicitly acknowledge full native tool permissions')
    checks=body.get('checks',[])
    if not isinstance(checks,list) or len(checks)>20 or any(not isinstance(argv,list) or not argv or len(argv)>100 or any(not isinstance(part,str) or not part or len(part)>4096 for part in argv) for argv in checks):
        raise ValueError('Verification must contain nonempty argument arrays, not shell strings')
    foreground=body.get('foreground_desktop',False)
    if type(foreground) is not bool:raise ValueError('Invalid desktop selection')
    if foreground and '/' not in model:raise ValueError('Desktop tasks require an explicit vision-capable provider/model')
    options={key:body.get(key,default) for key,default in (('workers',4 if engine=='jcode' and not team else 1),('timeout',1800),('interval',60),('cycles',0))}
    if any(type(value) is not int for value in options.values()):raise ValueError('Budgets must be whole numbers')
    allowed=body.get('allowed_paths',[])
    if not isinstance(allowed,list) or len(allowed)>100 or any(not isinstance(item,str) for item in allowed):raise ValueError('Invalid file allowlist')
    depends_on=body.get('depends_on',[])
    if not isinstance(depends_on,list) or len(depends_on)>100 or any(not isinstance(item,str) or not item or len(item)>128 for item in depends_on):
        raise ValueError('Invalid depends_on selection')
    if type(body.get('review_required',False)) is not bool:raise ValueError('Invalid review_required selection')
    from codelaboon.swarm import enqueue as add
    mission=None
    if body.get('autonomous',False) is not False:
        if body['autonomous'] is not True:raise ValueError('Invalid mission selection')
        mission={'models':body.get('models') or [],'orchestrator_model':body.get('orchestrator_model') or '',
            'role_models':body.get('role_models') or {},'hourly_limit':body.get('hourly_limit') or 0}
        options['interval']=body.get('interval',5)
    extra={} if mission is None else {'mission':mission}
    if team:extra['team']=team;options['workers']=1
    identity=add(objective,checks=checks,model=model,controller='worker',project=Path(project).expanduser(),
        permissions=permissions,profile=body.get('profile','security'),scope=scope,
        supervise=body.get('supervise',False),allowed_paths=allowed,review_interval=body.get('review_interval',15),
        elevation=body.get('elevation','none'),engine=engine,start_worker=False,execution_settings=body.get('execution_settings'),foreground_desktop=foreground,depends_on=depends_on or None,review_required=body.get('review_required',False),schedule_at=body.get('schedule_at'),**extra,**options)
    from codelaboon.work import start
    try:start()
    except (OSError,RuntimeError,ValueError) as error:
        return {'task':identity,'worker_started':False,'message':f'Task was queued, but the worker could not start ({str(error)[:240]}). Run codelaboon work start; do not queue a duplicate.'}
    return {'task':identity,'worker_started':True,'message':'Queued; elevated work awaits a reviewed native privilege case' if body.get('elevation','none')!='none' else 'Queued for the background worker'}


def attempts(identity):
    _,root,_=selected(identity)
    from codelaboon.task_attempts import history
    return {'task':identity,'attempts':history(root,identity)}


def worker_control(action):
    if action not in ('start','pause','resume'):raise ValueError('Unsupported worker action')
    path,_,_=configuration()
    if path is None:raise ValueError('Queue a task or initialize the worker first')
    from codelaboon.work import start,control
    if action=='start':start(path)
    else:control(action,path)
    return {'action':action,'message':'Worker scheduling '+action+' requested. Task scopes, grants and verification are unchanged.'}


def gui_desktop(identity, action=None):
    import base64
    from codelaboon.watch import save

    _, root, record = selected(identity)
    if not record.get('regression', {}).get('gui'):
        raise ValueError('This task has no GUI flow')
    candidates = []
    for path in root.glob('*/result.json'):
        if not path.resolve().is_relative_to(root.resolve()):
            continue
        try:
            result = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if result.get('task') == identity:
            candidates.append((result['started'], path.parent, result['status']))
    if not candidates:
        return {'phase': 'queued'}
    _, attempt, status = max(candidates)
    session = next((attempt / name for name in ('gui-after', 'gui-before')
                    if (attempt / name / 'live.json').is_file()), None)
    if session is None:
        return {'phase': 'waiting for desktop'}
    state = json.loads((session / 'live.json').read_text(encoding='utf-8'))
    if action is not None:
        operation = action.get('action')
        if status != 'running' or state['phase'] not in ('verifying', 'paused'):
            raise ValueError('The verification desktop is not active')
        if operation == 'takeover':
            (session / 'hold').touch()
        elif operation == 'resume':
            (session / 'hold').unlink(missing_ok=True)
        elif operation == 'click' and state['phase'] == 'paused' and (session / 'hold').exists():
            x, y = action.get('x'), action.get('y')
            if type(x) is not int or type(y) is not int or action.get('frame') != state.get('frame'):
                raise ValueError('Use the latest desktop frame')
            if (session / 'input.json').exists():
                raise ValueError('Wait for the previous click to be applied')
            save(session / 'input.json', {'x': x, 'y': y, 'frame': state['frame']})
        else:
            raise ValueError('Take over the desktop before sending input')
        return {'action': operation}
    state['active'] = status == 'running' and state['phase'] in ('verifying', 'paused')
    for label, frame in (('image', session / 'frame.png'),
                         ('before', attempt / 'before.png'), ('after', attempt / 'after.png')):
        if frame.is_file() and frame.stat().st_size < 3_000_000:
            state[label] = base64.b64encode(frame.read_bytes()).decode('ascii')
    return state
