const $=s=>document.querySelector(s);
let token='',connections=[],compatible=[],selectedKey='',loading=false;
const names={freeai:'FreeAI',mistral_labs:"Mistral Labs",chatgpt:'ChatGPT',claude:'Claude',gemini:'Google Gemini',freebuff:'Freebuff',qoder:'Qoder',copilot:'GitHub Copilot',vercel:'Vercel AI Gateway',howtofix:'HowToFix',wusrouter:'WusRouter',groq:'Groq',cerebras:'Cerebras',openrouter:'OpenRouter',nvidia:'NVIDIA',luna:'Luna'};
try{if(localStorage.getItem('codelaboon.theme')==='light')document.body.classList.add('light')}catch{}
async function request(path,body){const response=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Codelaboon-Token':token},...(body?{body:JSON.stringify(body)}:{})});const value=await response.json();if(!response.ok)throw Error(value.error||'Connection request failed');return value}
function error(text){$('#connection-error').textContent=text;$('#connection-error').hidden=!text}
const browserSetup=$('#claude-browser-setup');
const browserTest=$('#claude-browser-test');
const browserStatus=$('#claude-browser-status');
let browserEnabled=false,browserWorking=false;
function renderBrowser(state){
 $('#claude-browser').hidden=!state;
 browserEnabled=!!state?.enabled;
 browserSetup.disabled=browserWorking;
 browserTest.disabled=browserWorking||!browserEnabled;
 if(!browserWorking&&browserStatus.dataset.hint!==(state?.hint||'')){
  browserStatus.textContent=state?.hint||(browserEnabled?'Enabled locally. Test the browser connection before chatting.':'Enable the provider to prepare browser chat.');browserStatus.dataset.hint=state?.hint||'';
 }
 }
}
async function browserAction(action){
 browserWorking=true;browserSetup.disabled=true;browserTest.disabled=true;
 browserStatus.textContent=action==='test'?'Waiting for the browser and Claude.ai…':'Preparing browser chat…';
 try{
  const value=await request('/api/claude-browser/'+action,{});
  if(action==='setup'){
   browserEnabled=true;
   $('#claude-browser-manifest').value=value.manifest;
   $('#claude-browser-steps').hidden=false;
   browserStatus.textContent='Provider enabled. Test the connection; Codelaboon prepares its headless engine on first use.';
  }else{
   browserStatus.textContent='Connection verified. Claude.ai returned a reply.';
   $('#claude-browser-chat').hidden=false;
  }
 }catch(e){browserStatus.textContent=e.message}
 finally{browserWorking=false;browserSetup.disabled=false;browserTest.disabled=!browserEnabled}
}
browserSetup.onclick=()=>browserAction('setup');
browserTest.onclick=()=>browserAction('test');
$('#claude-browser-copy').onclick=async()=>{
 const path=$('#claude-browser-manifest');
 try{await navigator.clipboard.writeText(path.value);browserStatus.textContent='Extension manifest path copied.'}
 catch{path.focus();path.select();browserStatus.textContent='Extension manifest path selected. Use your copy shortcut.'}
};
const siteBrowserState={};
function renderBrowserSite(site,state){
 const section=$('#'+site+'-browser');if(!section)return;section.hidden=!state;
 const setup=$('#'+site+'-browser-setup'),testBtn=$('#'+site+'-browser-test'),status=$('#'+site+'-browser-status');
 const enabled=!!state?.enabled;siteBrowserState[site]=enabled;
 if(setup)setup.disabled=false;
 if(testBtn)testBtn.disabled=!enabled;
 if(status){const hint=state?.hint||(enabled?'Enabled locally. Test the browser connection before chatting.':'Enable the provider to prepare browser chat.');if(status.dataset.hint!==hint){status.textContent=hint;status.dataset.hint=hint}}
 if(setup)setup.onclick=()=>siteBrowserAction(site,'setup');
 if(testBtn)testBtn.onclick=()=>siteBrowserAction(site,'test');
 const copy=$('#'+site+'-browser-copy');if(copy)copy.onclick=async()=>{const path=$('#'+site+'-browser-manifest');try{await navigator.clipboard.writeText(path.value);status.textContent='Extension manifest path copied.'}catch{path.focus();path.select();status.textContent='Extension manifest path selected. Use your copy shortcut.'}};
}
async function siteBrowserAction(site,action){
 const setup=$('#'+site+'-browser-setup'),testBtn=$('#'+site+'-browser-test'),status=$('#'+site+'-browser-status');
 if(setup)setup.disabled=true;if(testBtn)testBtn.disabled=true;
 if(status)status.textContent=action==='test'?'Waiting for the browser…':'Preparing browser chat…';
 try{
  const value=await request('/api/'+site+'-browser/'+action,{});
  if(action==='setup'){siteBrowserState[site]=true;$('#'+site+'-browser-manifest').value=value.manifest;$('#'+site+'-browser-steps').hidden=false;if(status)status.textContent='Provider enabled. Test the connection; Codelaboon prepares its headless engine on first use.'}
  else{if(status)status.textContent='Connection verified. The site returned a reply.';const chat=$('#'+site+'-browser-chat');if(chat)chat.hidden=false}
 }catch(e){if(status)status.textContent=e.message}
 finally{if(setup)setup.disabled=false;if(testBtn)testBtn.disabled=!siteBrowserState[site]}
}
function render(){
 for(const [kind,target] of [['account','#account-connections'],['key','#key-connections']]){
  const list=$(target);list.replaceChildren();
  for(const connection of connections.filter(c=>c.kind===kind)){
   const row=document.createElement('div');row.className='connection-row';row.dataset.provider=connection.id;
   const name=document.createElement('span');name.className='connection-name';name.textContent=names[connection.id]||connection.id;
   const status=document.createElement('span');const pending=connection.login?.status==='pending';status.className='connection-status'+(connection.configured?' connected':'');
   status.textContent=pending?'Waiting for browser authorization':connection.login?.status==='failed'?'Sign-in needs another try':connection.configured?'Connected on this computer':'Not connected';
   const button=document.createElement('button');button.textContent=kind==='key'?(connection.configured?'Replace key':'Add key'):(connection.configured?'Sign in again':'Sign in');button.disabled=pending;
   button.onclick=async()=>{if(kind==='key'){selectedKey=connection.id;$('#connection-key-title').textContent='Connect '+name.textContent;$('#connection-key').value='';$('#connection-key-error').textContent='';$('#connection-key-dialog').showModal();$('#connection-key').focus();return}
    button.disabled=true;error('');try{await request('/api/auth/'+connection.id,{});await refresh()}catch(e){error(e.message);button.disabled=false}};
   row.append(name,status,button);
   if(pending||connection.login?.status==='failed'){
    const detail=document.createElement('div');detail.className='connection-detail';
    const link=connection.login?.verification_uri;if(link&&/^https?:\/\//.test(link)){const a=document.createElement('a');a.href=link;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Open sign-in page';detail.append(a)}
    if(connection.login?.user_code){const code=document.createElement('strong');code.className='connection-code';code.textContent=connection.login.user_code;detail.append(code)}
    const message=document.createElement('div');message.textContent=connection.login?.message||'Complete sign-in in the provider page. This page updates automatically.';detail.append(message);row.append(detail)
   }
   list.append(row)
  }
 }
}
let editingCompatible=null;
function openCompatible(endpoint){
 editingCompatible=endpoint||null;
 $('#compatible-dialog-title').textContent=endpoint?('Configure '+endpoint.name):'Add compatible endpoint';
 $('#compatible-name').value=endpoint?.name||'';
 $('#compatible-base-url').value=endpoint?.base_url||'';
 $('#compatible-key').value='';
 $('#compatible-key').placeholder=endpoint?'Leave blank to keep saved key':'';
 $('#compatible-free').checked=!!endpoint?.free;
 $('#compatible-free-models').value=(endpoint?.configured_free_models||endpoint?.free_models||[]).join(', ');
 $('#compatible-keyless').checked=false;
 $('#compatible-detect').hidden=!endpoint;
 $('#compatible-error').textContent='';
 $('#compatible-dialog').showModal();$('#compatible-name').focus()
}
function renderCompatible(){
 const list=$('#compatible-connections');if(!list)return;list.replaceChildren();
 for(const endpoint of compatible){
  const row=document.createElement('div');row.className='connection-row';
  const name=document.createElement('span');name.className='connection-name';name.textContent=endpoint.name;
  const status=document.createElement('span');status.className='connection-status'+(endpoint.configured?' connected':'');
  status.textContent=endpoint.base_url+' · '+(endpoint.configured?'Connected on this computer':'Not configured')+(endpoint.free?' · free lane':'')+((endpoint.free_models||[]).length?(' · free models: '+endpoint.free_models.join(', ')):'')+(endpoint.enabled===false?' · disabled':'');
  const actions=document.createElement('span');actions.className='browser-actions';
  const configure=document.createElement('button');configure.textContent='Configure';configure.onclick=()=>openCompatible(endpoint);
  const button=document.createElement('button');button.textContent='Remove';
  button.onclick=async()=>{if(!confirm('Remove endpoint '+endpoint.name+'?'))return;button.disabled=true;try{await request('/api/compatible/remove',{endpoint:endpoint.id});await refresh()}catch(e){error(e.message);button.disabled=false}};
  actions.append(configure,button);row.append(name,status,actions);list.append(row)
 }
}
async function refresh(){if(loading||!token)return;loading=true;try{const value=await request('/api/connections');error('');renderBrowser(value.claude_browser);renderBrowserSite('kimi',value.kimi_browser);renderBrowserSite('deepseek',value.deepseek_browser);renderBrowserSite('glm',value.glm_browser);const next=JSON.stringify(value.connections);if(next!==JSON.stringify(connections)){connections=value.connections;render()}const nextCompatible=JSON.stringify(value.compatible||[]);if(nextCompatible!==JSON.stringify(compatible)){compatible=value.compatible||[];renderCompatible()}}catch(e){error(e.message)}finally{loading=false}}
$('#refresh-connections').onclick=refresh;
$('#cancel-connection-key').onclick=()=>{$('#connection-key-dialog').close();$('#connection-key').value=''};
$('#connection-key-dialog').addEventListener('close',()=>{$('#connection-key').value=''});
$('#connection-key-form').onsubmit=async event=>{event.preventDefault();$('#save-connection-key').disabled=true;try{await request('/api/providers/configure',{provider:selectedKey,api_key:$('#connection-key').value});$('#connection-key').value='';$('#connection-key-dialog').close();await refresh()}catch(e){$('#connection-key-error').textContent=e.message}finally{$('#save-connection-key').disabled=false}};
$('#add-compatible').onclick=()=>openCompatible(null);
$('#cancel-compatible').onclick=()=>{$('#compatible-dialog').close();$('#compatible-key').value=''};
$('#compatible-dialog').addEventListener('close',()=>{$('#compatible-key').value='';editingCompatible=null});
$('#compatible-detect').onclick=async()=>{if(!editingCompatible)return;const button=$('#compatible-detect');button.disabled=true;try{const value=await request('/api/compatible/detect',{endpoint:editingCompatible.id});if(value.detected&&value.detected.length){$('#compatible-free-models').value=value.detected.join(', ');$('#compatible-error').textContent='Detected '+value.detected.length+' free model(s) from the catalog — Save to apply.'}else{$('#compatible-error').textContent='Catalog carries no pricing/free markers — enter free model IDs manually.'}}catch(e){$('#compatible-error').textContent=e.message}finally{button.disabled=false}};
$('#compatible-form').onsubmit=async event=>{event.preventDefault();$('#save-compatible').disabled=true;try{const freeModels=$('#compatible-free-models').value.split(',').map(s=>s.trim()).filter(Boolean);if(editingCompatible){await request('/api/compatible/update',{endpoint:editingCompatible.id,name:$('#compatible-name').value,base_url:$('#compatible-base-url').value,api_key:$('#compatible-key').value,free:$('#compatible-free').checked,free_models:freeModels})}else{await request('/api/compatible',{name:$('#compatible-name').value,base_url:$('#compatible-base-url').value,api_key:$('#compatible-key').value,free:$('#compatible-free').checked,free_models:freeModels,keyless:$('#compatible-keyless').checked})}editingCompatible=null;$('#compatible-dialog').close();await refresh()}catch(e){$('#compatible-error').textContent=e.message}finally{$('#save-compatible').disabled=false}};
(async()=>{try{token=(await request('/api/session')).token;await refresh()}catch(e){error(e.message)}})();
setInterval(()=>{if(!document.hidden&&connections.some(c=>c.login?.status==='pending'))refresh()},1500);

window.addEventListener('focus',refresh);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
