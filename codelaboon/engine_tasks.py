"""Engine-specific headless task protocols and offline availability."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ENGINES = ('jcode','opencode','omp','kilo','claude','codex','crush','devin','antigravity','hermes','grok')
NAMES = {'jcode':'Jcode','opencode':'OpenCode','omp':'OMP','kilo':'Kilo','claude':'Claude Code','codex':'Codex',
         'crush':'Crush','devin':'Devin (formerly Windsurf)','antigravity':'Antigravity','hermes':'Hermes',
         'grok':'Grok Build (formerly Cursor)'}
# The model that means "my own account" for engines that can run on one.
OWN_ACCOUNT = {'devin':'devin/account-default','antigravity':'default','grok':'default'}


def catalog():
    from codelaboon.external_engines import managed_executable
    from codelaboon.runtime_management import inspect, is_enabled
    rows=[]
    for engine in ENGINES:
        if engine=='devin':
            from codelaboon.account_engines import executable
            try:executable();installed=True
            except ValueError:installed=False
        elif engine in ('opencode','omp'):
            from codelaboon.external_engines import existing_binary
            # The launcher reuses your own install before preparing the bundled copy.
            installed=(inspect(engine)['state'] not in ('not_installed','unavailable')
                       or bool(existing_binary(engine)) or managed_executable(engine) is not None)
        elif engine in ('antigravity','grok'):
            from codelaboon.external_engines import existing_binary
            installed=bool(existing_binary(engine)) or managed_executable(engine) is not None
        elif engine=='hermes':
            from codelaboon.external_engines import existing_binary
            installed=bool(existing_binary(engine))
        else:
            installed=bool(shutil.which(engine)) if engine!='jcode' else bool(os.environ.get('CODELABOON_JCODE_BIN') and Path(os.environ['CODELABOON_JCODE_BIN']).is_file())
            installed=installed or managed_executable(engine) is not None
        enabled=is_enabled(engine)
        rows.append({'id':engine,'name':NAMES[engine],'account_model':OWN_ACCOUNT.get(engine,''),'installed':installed and enabled,'enabled':enabled,'native_swarm':engine=='jcode',
            'worker_limit':1000 if engine=='jcode' else 1,
            'coordination':'native swarm' if engine=='jcode' else 'portable coordinator',
            'native_account':engine=='devin',
            'prepare_command':'codelaboon accounts devin setup' if engine=='devin' else 'hermes portal login' if engine=='hermes' else f'codelaboon tui --engine {engine} --setup'})
    return rows


def command(engine, model, prompt_file):
    if engine not in ENGINES:raise ValueError('Unsupported task engine')
    if engine=='devin':
        from codelaboon.account_engines import task_command
        return task_command(model,prompt_file)
    native_model=model if model.startswith('codelaboon/') else 'codelaboon/'+model
    wire_model=model.removeprefix('codelaboon/')
    if engine in ('opencode','kilo'):
        # --file is a variadic yargs option: trailing prose becomes another
        # filename. Put the positional message before it, with files last.
        return ['run','Execute the attached task specification.','--format','json','--model',native_model,'--file',str(prompt_file)]
    prompt=prompt_file.read_text(encoding='utf-8')
    if engine=='omp':return ['--print','--mode','json','--model',native_model,prompt]
    if engine=='claude':return ['-p',prompt,'--output-format','json','--model',wire_model]
    if engine=='codex':return ['exec','--skip-git-repo-check','--json','--model',wire_model,prompt]
    if engine=='crush':return ['run','--quiet',prompt]
    if engine=='antigravity':return ['-p',prompt]
    if engine=='hermes':return ['-z',prompt]
    if engine=='grok':return ['-p',prompt,'--no-auto-update',*([] if wire_model=='default' else ['-m',wire_model])]
    return ['--model',wire_model,'run','--json',prompt]


def protocol_object(value, engine, field):
    if not isinstance(value, dict):
        raise RuntimeError(f'{engine} returned an invalid {field}: expected a JSON object')
    return value


def run(engine, model, prompt_file, runtime):
    """Require a complete native response; acceptance checks remain independent."""
    if engine=='devin':
        from codelaboon.account_engines import run_task
        from codelaboon.execution_policy import profile,security_prompt
        if profile()=='security':
            guided=runtime/'security-task.md';runtime.mkdir(parents=True,exist_ok=True)
            guided.write_text(security_prompt()+'\n\n'+prompt_file.read_text(encoding='utf-8'),encoding='utf-8')
            prompt_file=guided
        return run_task(model,prompt_file,runtime)
    arguments=command(engine,model,prompt_file)
    env=dict(os.environ,CODELABOON_NATIVE_DIR=str(runtime/engine),CODELABOON_TASK_MODEL=model.removeprefix('codelaboon/'),CODELABOON_HEADLESS_TASK='1')
    # Workers given the same instruction must not end up in each other's website chat.
    env.setdefault('CODELABOON_BROWSER_SESSION',str(runtime))
    source=Path(__file__).with_name('cli.py')
    process=subprocess.Popen([sys.executable,str(source),'tui','--engine',engine,'--',*arguments],
        stdout=subprocess.PIPE,stderr=sys.stderr,text=True,encoding='utf-8',errors='replace',env=env,start_new_session=os.name!='nt')
    try:
        if engine in ('claude','crush','jcode','antigravity','hermes','grok'):
            output,_=process.communicate()
            if process.returncode:
                # The reason is often only on stdout, such as a used-up account.
                print((output or '')[-4000:],file=sys.stderr,flush=True)
                raise RuntimeError(f'{engine} task failed (exit={process.returncode})')
            if engine in ('crush','antigravity','hermes','grok'):text=output
            else:
                try:
                    result = json.loads(output)
                except ValueError as error:
                    raise RuntimeError(f'{engine} returned invalid JSON in its final response') from error
                result = protocol_object(result, engine, 'final response')
                if engine=='claude' and (result.get('is_error') or result.get('subtype')!='success'):
                    raise RuntimeError('Claude task did not report success')
                text=result.get('result' if engine=='claude' else 'text','')
            if not isinstance(text,str) or not text.strip():raise RuntimeError(f'{engine} returned no final response')
            return text
        texts=[];complete=False;failure=False
        for line in process.stdout:
            try:event=json.loads(line)
            except ValueError:
                print(line,end='',file=sys.stderr);continue
            if not isinstance(event,dict):failure=True;continue
            kind=event.get('type')
            if kind in ('error','turn.failed'):failure=True
            if engine in ('opencode','kilo'):
                if kind in ('text','step_finish'):
                    part = protocol_object(event.get('part'), engine, f'{kind} event part')
                    if kind=='text':texts.append(part.get('text',''))
                    elif part.get('reason')=='stop':complete=True
            elif engine=='codex':
                if kind=='item.completed':
                    item = protocol_object(event.get('item'), engine, 'completed item')
                    if item.get('type')=='agent_message':texts.append(item.get('text',''))
                if kind=='turn.completed':complete=True
            elif engine=='omp' and kind=='message_end':
                message = protocol_object(event.get('message'), engine, 'message_end event message')
                if message.get('role')=='assistant':
                    content = message.get('content', [])
                    if not isinstance(content, list):
                        raise RuntimeError(f'{engine} returned invalid assistant content: expected a JSON array')
                    for value in content:
                        part = protocol_object(value, engine, 'assistant content entry')
                        if part.get('type')=='text':texts.append(part.get('text',''))
                    if message.get('stopReason')=='stop':complete=True
                    if message.get('stopReason') in ('error','aborted'):failure=True
            if texts:
                from codelaboon.task_conversation import save_reply
                save_reply('\n'.join(text for text in texts if isinstance(text,str)),partial=True)
            if kind not in ('text','item.completed','message_end'):
                print(json.dumps(event),file=sys.stderr,flush=True)
        code=process.wait()
        if code or failure or not complete or not any(isinstance(text,str) and text.strip() for text in texts):
            raise RuntimeError(f'{engine} task incomplete or failed (exit={code}, final={complete})')
        return '\n'.join(text for text in texts if isinstance(text,str))
    except BaseException:
        from codelaboon.watch import terminate
        if process.poll() is None:terminate(process)
        raise
    finally:
        process.stdout.close()
