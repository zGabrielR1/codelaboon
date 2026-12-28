const $=s=>document.querySelector(s);
let token='',connections=[],compatible=[],selectedKey='',loading=false;
const names={freeai:'FreeAI',mistral_labs:"Mistral Labs",chatgpt:'ChatGPT',claude:'Claude',gemini:'Google Gemini',freebuff:'Freebuff',qoder:'Qoder',copilot:'GitHub Copilot',vercel:'Vercel AI Gateway',howtofix:'HowToFix',wusrouter:'WusRouter',groq:'Groq',cerebras:'Cerebras',openrouter:'OpenRouter',nvidia:'NVIDIA',luna:'Luna'};
async function request(path,body){const response=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Codelaboon-Token':token},...(body?{body:JSON.stringify(body)}:{})});const value=await response.json();if(!response.ok)throw Error(value.error||'Connection request failed');return value}
function error(text){$('#connection-error').textContent=text;$('#connection-error').hidden=!text}
const siteNotes={};
function renderSites(sites){
 const list=$('#browser-sites');
 if(list.dataset.ready!=='1'){list.replaceChildren();list.dataset.ready='1'}
 for(const site of sites){
  let card=document.getElementById(site.id+'-browser');
  if(!card){
   card=document.createElement('article');card.id=site.id+'-browser';card.className='card';
   card.innerHTML='<h3></h3><p class="card-status" role="status"></p><div class="card-actions"></div><p class="card-note"></p>';
   card.querySelector('h3').textContent=site.label;
   for(const [action,text] of [['setup','Enable'],['login','Sign in'],['test','Test'],['models','Load models'],['forget','Forget chats']]){
    const button=document.createElement('button');button.type='button';button.dataset.action=action;button.textContent=text;
    button.onclick=()=>siteAction(site.id,action);card.querySelector('.card-actions').append(button)
   }
   const chat=document.createElement('a');chat.href='/?provider='+site.provider;chat.textContent='Open chat';card.querySelector('.card-actions').append(chat);
   list.append(card)
  }
  const busy=card.dataset.busy==='1';
  for(const button of card.querySelectorAll('button'))button.disabled=busy||(!site.enabled&&!['setup','login'].includes(button.dataset.action));
  card.querySelector('a').hidden=!site.enabled;
  card.querySelector('.card-status').textContent=site.login?.status==='pending'?'Sign in in the window that opened, then close it.':site.enabled?'Enabled':'Not enabled';
  card.querySelector('.card-status').classList.toggle('connected',site.enabled);
  card.querySelector('.card-note').textContent=siteNotes[site.id]||site.login?.message||(site.models?.length?'Models: '+site.models.join(', '):'')
 }
}
async function siteAction(site,action){
 const card=document.getElementById(site+'-browser');card.dataset.busy='1';
 for(const button of card.querySelectorAll('button'))button.disabled=true;
 siteNotes[site]=action==='test'||action==='models'?'Waiting for the website\u2026':'Working\u2026';card.querySelector('.card-note').textContent=siteNotes[site];
 try{
  const value=await request('/api/'+site+'-browser/'+action,{});
  siteNotes[site]={setup:'Enabled. Sign in next.',login:'',test:'The site returned a reply.',forget:'Saved chats forgotten; the next message starts a new chat.'}[action]??('Models: '+(value.models||[]).join(', '))
 }catch(e){siteNotes[site]=e.message}
 finally{card.dataset.busy='';await refresh()}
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
 // The chat page links here for one endpoint: open its settings once.
 const wanted=compatible.find(endpoint=>location.hash==='#compatible-'+endpoint.id);
 if(wanted){history.replaceState(null,'',location.pathname);openCompatible(wanted)}
}
function renderMcp(servers){
 const list=$('#mcp-servers');list.replaceChildren();
 for(const server of servers){
  const row=document.createElement('div');row.className='connection-row';
  const name=document.createElement('span');name.className='connection-name';name.textContent=server.name;
  const status=document.createElement('span');status.className='connection-status'+(!server.token_env||server.token_set?' connected':'');
  status.textContent=server.url+(server.token_env?' · token from '+server.token_env+(server.token_set?'':' (not set where this workspace runs)'):'');
  const button=document.createElement('button');button.textContent='Remove';
  button.onclick=async()=>{if(!confirm('Remove server '+server.name+'?'))return;button.disabled=true;try{renderMcp((await request('/api/mcp/remove',{name:server.name})).mcp)}catch(e){error(e.message);button.disabled=false}};
  row.append(name,status,button);list.append(row)
 }
}
$('#mcp-form').onsubmit=async event=>{event.preventDefault();$('#save-mcp').disabled=true;$('#mcp-error').textContent='';try{const value=await request('/api/mcp',{name:$('#mcp-name').value,url:$('#mcp-url').value,token_env:$('#mcp-token-env').value.trim()});$('#mcp-form').reset();renderMcp(value.mcp)}catch(e){$('#mcp-error').textContent=e.message}finally{$('#save-mcp').disabled=false}};
async function refresh(){if(loading||!token)return;loading=true;try{const value=await request('/api/connections');error('');renderSites(value.browser_sites||[]);renderMcp(value.mcp||[]);const next=JSON.stringify(value.connections);if(next!==JSON.stringify(connections)){connections=value.connections;render()}const nextCompatible=JSON.stringify(value.compatible||[]);if(nextCompatible!==JSON.stringify(compatible)){compatible=value.compatible||[];renderCompatible()}}catch(e){error(e.message)}finally{loading=false}}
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
setInterval(()=>{if(!document.hidden&&(connections.some(c=>c.login?.status==='pending')||document.querySelector('#browser-sites .card-status')?.closest('#browser-sites').textContent.includes('window that opened')))refresh()},1500);

window.addEventListener('focus',refresh);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
