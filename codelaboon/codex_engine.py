"""Native Codex CLI/app-server with an isolated Codelaboon provider profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from codelaboon.paths import config_dir


def launch(binary,arguments,profile,local_only,rows,url,token):
    home=config_dir()/'codex';home.mkdir(parents=True,exist_ok=True,mode=0o700)
    env=dict(os.environ,CODEX_HOME=str(home),CODELABOON_GATEWAY_TOKEN=token)
    for key in ('OPENAI_API_KEY','OPENAI_BASE_URL','CODEX_API_KEY'):env.pop(key,None)
    settings={'model':os.environ.get('CODELABOON_TASK_CHAT_MODEL') or os.environ.get('CODELABOON_TASK_MODEL') or ('free' if not local_only else rows[0]['id']),'model_provider':'codelaboon',
              'model_providers.codelaboon.name':'Codelaboon', 'model_providers.codelaboon.base_url':url,
              'model_providers.codelaboon.env_key':'CODELABOON_GATEWAY_TOKEN',
              'model_providers.codelaboon.wire_api':'responses','model_providers.codelaboon.requires_openai_auth':False,
              'model_providers.codelaboon.supports_websockets':False,
              'analytics.enabled':False}
    from codelaboon.context_window import window
    size=window(next((row for row in rows if row['id']==settings['model']),{'id':settings['model']}))
    settings.update({'model_context_window':size,'model_auto_compact_token_limit':size*3//4})
    if profile=='security': settings['developer_instructions']=(Path(__file__).parent/'prompts/security.md').read_text()
    from codelaboon.desktop_mcp import NAME, enabled, stdio, vision_model
    if enabled(profile):
        settings.update({f"mcp_servers.{NAME}.{key}": value for key, value in stdio().items()})
    from codelaboon.mcp_servers import codex_settings
    settings.update(codex_settings(profile,local_only))
    from codelaboon import agent_mcp
    if agent_mcp.enabled(profile, local_only):
        settings.update({f"mcp_servers.{agent_mcp.NAME}.{key}": value for key, value in agent_mcp.stdio().items()})
    models=[{'slug':row['id'],'display_name':row['name'],'description':row.get('description','Codelaboon verified route'),
             'base_instructions':'You are a coding agent. Use the available tools to complete the user request. Respect tool permissions and report results accurately.',
             'supported_reasoning_levels':[],'shell_type':'unified_exec','visibility':'list','supported_in_api':True,
             'priority':index,'support_verbosity':False,'default_verbosity':None,'apply_patch_tool_type':'freeform',
             'truncation_policy':{'mode':'tokens','limit':8192},'experimental_supported_tools':[],
             'context_window':window(row),'supports_reasoning_summary_parameter':False,'input_modalities':['text', 'image'] if vision_model(row['id']) else ['text'],
             'tool_mode':'direct'} for index,row in enumerate(rows) if row['api']=='chat']
    descriptor,catalog=tempfile.mkstemp(prefix='.models-',suffix='.json',dir=home)
    with os.fdopen(descriptor,'w') as stream:json.dump({'models':models},stream)
    settings['model_catalog_json']=catalog
    # Put enforced provider overrides after SDK arguments; preserve their transport,
    # editor context, permission and MCP flags. Never change the user's Codex home.
    from codelaboon.execution_policy import full_access
    command=[binary,*arguments]
    bypass='--dangerously-bypass-approvals-and-sandbox'
    if full_access() and bypass not in command:command.append(bypass)  # Codex refuses it twice.
    for key,value in settings.items(): command.extend(['-c',key+'='+json.dumps(value)])
    try:
        process=subprocess.Popen(command,env=env,start_new_session=os.name!='nt')
        try:return process.wait()
        except BaseException:
            from codelaboon.watch import terminate
            terminate(process);raise
    finally:Path(catalog).unlink(missing_ok=True)


def wrapper():
    import signal
    def stopped(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stopped)
    if os.name!='nt':signal.signal(signal.SIGHUP,stopped)
    from codelaboon.external_engines import launch as engine
    try:code=engine('codex',sys.argv[1:])
    except KeyboardInterrupt:code=130
    raise SystemExit(code)


if __name__=='__main__': wrapper()
