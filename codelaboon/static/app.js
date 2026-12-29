const browserSites={claude_browser:'claude',chatgpt_browser:'chatgpt',deepseek:'deepseek',kimi:'kimi',glm:'glm',muse:'muse',gemini_browser:'gemini',grok_browser:'grok'};
const params=new URLSearchParams(location.search);
const requestedTask=params.get('task');
const requestedProvider=params.get('provider');
const $=s=>document.querySelector(s);let token='',providers=[],busy=false,discovery=0;
let sessions=[];try{sessions=JSON.parse(localStorage.getItem('codelaboon.chats')||'[]');if(!Array.isArray(sessions))sessions=[]}catch{}
let current=null,controller=null,showArchived=false,sending='',pendingTimer=0;
function showPending(provider){const item=document.createElement('article');item.className='message assistant pending';const role=document.createElement('div');role.className='role';role.textContent=providers.find(p=>p.name===provider)?.label||provider;const content=document.createElement('div');content.className='content';content.setAttribute('role','status');item.append(role,content);const started=Date.now();const tick=()=>{const seconds=Math.round((Date.now()-started)/1000);content.textContent='Waiting for the reply'+(seconds>2?' · '+seconds+' s':'')+(browserSites[provider]&&seconds>5?' · the website is working in a browser window':'')};tick();clearInterval(pendingTimer);pendingTimer=setInterval(tick,1000);$('#messages').append(item);$('#thread').scrollTop=$('#thread').scrollHeight}
function saveDraft(){if(!current)return;try{localStorage.setItem('codelaboon.draft.'+current.id,$('#prompt').value||sending);localStorage.setItem('codelaboon.activeDraft',JSON.stringify({chat:current,text:$('#prompt').value||sending}))}catch{}}
function restoreDraft(){try{$('#prompt').value=localStorage.getItem('codelaboon.draft.'+current.id)||''}catch{}}
$('#prompt').addEventListener('input',saveDraft);
window.addEventListener('beforeunload',saveDraft);
function persist(){try{localStorage.setItem('codelaboon.chats',JSON.stringify(sessions))}catch{showError('Browser storage is full. Export your conversation to keep a copy.')}}
function showError(text){if($('#error').textContent!==text)$('#error').textContent=text;$('#error').hidden=!text}
async function api(path,options){const r=await fetch(path,options);const data=await r.json();if(!r.ok)throw Object.assign(Error(data.error||'Request failed'),{overflow:data.overflow});return data}
function newChat(){if(busy)return;saveDraft();current={id:crypto.randomUUID(),title:'New conversation',provider:$('#provider').value,model:$('#model').value,project:$('#chat-project')?.value||'',messages:[]};render();$('#prompt').value='';$('#prompt').focus();document.body.classList.remove('show-sidebar')}
function render(){document.body.classList.toggle('has-conversation',!!current?.messages.length);$('#session-count').textContent=sessions.filter(s=>!!s.archived===showArchived).length;const nav=$('#sessions');nav.replaceChildren();for(const s of sessions.filter(s=>!!s.archived===showArchived&&s.title.toLowerCase().includes($('#history-search').value.toLowerCase()))){const b=document.createElement('button');b.textContent=s.title;b.className=s.id===current?.id?'active':'';b.onclick=async()=>{if(busy)return;saveDraft();current=s;restoreDraft();const projectInput=$('#chat-project');if(projectInput)projectInput.value=s.project||'';$('#provider').value=s.provider;await loadModels(s.model);render();document.body.classList.remove('show-sidebar')};nav.append(b)}$('#title').textContent=current?.title||'New conversation';$('#archive').textContent=current?.archived?'Restore':'Archive';$('#welcome').hidden=!!current?.messages.length;const messages=$('#messages');messages.replaceChildren();for(const m of current?.messages||[]){const item=document.createElement('article');item.className='message '+m.role;const role=document.createElement('div');role.className='role';role.textContent=m.role==='user'?'You':current?.taskId?'Orchestrator':m.route||'codelaboon';item.append(role);const content=document.createElement('div');content.className='content';renderMarkdown(content,m.content);item.append(content);const copy=document.createElement('button');copy.className='copy';copy.textContent='Copy';copy.onclick=async()=>{try{await navigator.clipboard.writeText(m.content);copy.textContent='Copied'}catch{showError('Clipboard unavailable. Select and copy the message.')}};item.append(copy);messages.append(item)}}
function fillProviders(selected){
 const picker=$('#provider');
 picker.replaceChildren(...providers.map(p=>new Option((p.label||p.name)+(p.keyless?' · keyless':p.configured?'':browserSites[p.name]?' · setup required':' · needs key'),p.name)));
 if(providers.some(p=>p.name===selected))picker.value=selected;
}
async function loadModels(preferred){const version=++discovery;const provider=$('#provider').value;$('#qoder-alert').hidden=provider!=='qoder';const browserSite=browserSites[provider];const endpoint=providers.find(p=>p.name===provider)?.endpoint;$('#claude-browser-link').hidden=!browserSite&&!endpoint;if(endpoint){$('#claude-browser-link').href='/connections#compatible-'+provider;$('#claude-browser-link').textContent='Change URL or API key'}if(browserSite){$('#claude-browser-link').href='/connections#'+browserSite+'-browser';$('#claude-browser-link').textContent=(providers.find(p=>p.name===provider)?.label||provider).replace(' (Browser)','')+' browser setup'}$('#model').replaceChildren(new Option('Loading models…',''));$('#send').disabled=true;showError('');try{const data=await api('/api/models?provider='+encodeURIComponent(provider));if(version!==discovery)return;contextSizes[provider]=data.context||{};$('#model').replaceChildren(...data.models.map(m=>new Option(data.names?.[m]||m,m)));if(!data.models.length)$('#model').append(new Option('No models available',''));if(data.models.includes(preferred))$('#model').value=preferred;const p=providers.find(p=>p.name===provider);$('#connection').textContent=provider==='free'?'Routes across available free models':browserSite?(data.models.length?'Signed-in website · chats are kept between messages':'Setup required'):p?.keyless?'No key required':p?.configured?'Provider configured':'API key needed';if(!data.models.length&&!browserSite)showError('No models found. Configure this provider or refresh the catalogue.')}catch(e){if(version===discovery)showError(e.message)}finally{if(version===discovery)$('#send').disabled=busy||!$('#model').value}}
$('#provider').onchange=()=>{if(current?.messages.length)newChat();loadModels()};$('#refresh').onclick=()=>loadModels($('#model').value);$('#new').onclick=newChat;$('#menu').onclick=()=>{document.body.classList.toggle(innerWidth<=800?'show-sidebar':'hide-sidebar')};
for(const b of document.querySelectorAll('[data-prompt]'))b.onclick=()=>{$('#prompt').value=b.dataset.prompt;$('#prompt').focus()};
$('#prompt').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('#composer').requestSubmit()}};document.addEventListener('keydown',e=>{if(e.altKey&&e.key.toLowerCase()==='n'){e.preventDefault();newChat()}});
$('#composer').onsubmit=async e=>{e.preventDefault();const text=$('#prompt').value.trim();if(busy||!text||!$('#model').value)return;if(!current)newChat();const chat=current;chat.provider=$('#provider').value;chat.model=$('#model').value;const messages=[...chat.messages,{role:'user',content:text}];busy=true;$('#send').disabled=true;$('#provider').disabled=true;$('#model').disabled=true;$('#refresh').disabled=true;$('#compose-label').textContent='Waiting for '+(providers.find(p=>p.name===chat.provider)?.label||chat.provider)+'…';showError('');try{chat.messages=messages;render();$('#thread').scrollTop=$('#thread').scrollHeight;controller=new AbortController();$('#stop').hidden=false;sending=text;$('#prompt').value='';showPending(chat.provider);const data=await ask(chat,messages,controller.signal);chat.messages.push({role:'assistant',content:data.reply,route:data.route});if(!sessions.includes(chat)){chat.title=text.slice(0,45);sessions.unshift(chat)}persist();sending='';saveDraft();render();$('#thread').scrollTop=$('#thread').scrollHeight}catch(err){chat.messages=messages.slice(0,-1);if(!$('#prompt').value)$('#prompt').value=text;sending='';saveDraft();render();showError(err.name==='AbortError'?browserSites[chat.provider]?'Stopped waiting. The website may still finish the reply.':chat.provider==='free'?'Stopped waiting. The selected provider may still finish.':'Stopped waiting. The provider may still finish and bill the request.':err.message)}finally{clearInterval(pendingTimer);sending='';$('#stop').hidden=true;controller=null;busy=false;$('#send').disabled=!$('#model').value;$('#provider').disabled=false;$('#model').disabled=false;$('#refresh').disabled=false;$('#compose-label').textContent=chat.summary?'History is saved in this browser · the model gets a summary of earlier messages':'History is saved in this browser';$('#prompt').focus()}};
// Auto compaction: a long chat keeps every message on screen, but the model is given
// a summary of the older ones and the recent ones word for word.
const COMPACT_CHARS=60000,KEEP_CHARS=20000;
// Tokens each model can read, where its provider says. A token is about four characters,
// so a small model is compacted at about half its window.
const contextSizes={};
function compactLimit(chat){
 const size=contextSizes[chat.provider]?.[chat.model]||(chat.provider==='local'?8192:0);
 // What this model has refused before, for a provider that gives no size.
 const learned=chat.limit?.model===chat.provider+'/'+chat.model?chat.limit.chars:COMPACT_CHARS;
 return Math.min(learned,size?Math.max(8000,size*2):COMPACT_CHARS);
}
const chatSize=rows=>rows.reduce((total,m)=>total+m.content.length,0);
async function summarize(provider,model,earlier,messages,signal,limit=100000){
 let transcript=messages.map(m=>(m.role==='user'?'User: ':'Assistant: ')+m.content).join('\n\n').slice(-limit);
 if(earlier)transcript='Summary of what came before:\n'+earlier+'\n\n'+transcript;
 const request='Summarise this conversation so it can be continued without the original. Keep goals, decisions, facts, file and code names, and open questions. Under 1500 words. Reply with the summary only.\n\n<conversation>\n'+transcript+'\n</conversation>';
 try{const data=await api('/api/chat',{signal,method:'POST',headers:{'Content-Type':'application/json','X-Codelaboon-Token':token},body:JSON.stringify({provider,model,messages:[{role:'user',content:request}]})});return (data.reply||'').slice(0,12000)}
 catch(error){if(error.name==='AbortError')throw error;return ''}
}
// Where the messages that stay word for word begin: a user message near the end.
function keepFrom(messages,from,most=KEEP_CHARS){
 let keep=messages.length-1;
 while(keep>from&&messages.length-keep<12&&chatSize(messages.slice(keep-1))<=most)keep--;
 while(keep<messages.length-1&&messages[keep].role!=='user')keep++;
 return keep;
}
async function compacted(chat,messages,signal){
 // The signed-in websites keep their own chat and summarise it themselves.
 if(browserSites[chat.provider])return messages;
 let summary=chat.summary&&chat.summary.upto<messages.length?chat.summary:null;
 const view=()=>[...(summary?[{role:'user',content:'Summary of our conversation so far:\n'+summary.text},{role:'assistant',content:'Understood.'}]:[]),...messages.slice(summary?.upto||0).map(({role,content})=>({role,content}))];
 let rows=view();
 const limit=compactLimit(chat);
 if(chatSize(rows)<=limit&&rows.length<=150)return rows;
 const from=summary?.upto||0,keep=keepFrom(messages,from,Math.min(KEEP_CHARS,limit/3));
 if(keep>from){
  $('#compose-label').textContent='Summarising earlier messages…';
  const text=await summarize(chat.provider,chat.model,summary?.text,messages.slice(from,keep),signal,Math.min(100000,limit));
  if(text){summary=chat.summary={upto:keep,text};rows=view()}
 }
 return rows.slice(-190); // The server takes at most 200.
}
// Sends the chat. If the model says it is too long, compact harder and send it once more.
async function ask(chat,messages,signal){
 const send=rows=>api('/api/chat',{signal,method:'POST',headers:{'Content-Type':'application/json','X-Codelaboon-Token':token},body:JSON.stringify({provider:chat.provider,model:chat.model,messages:rows})});
 const rows=await compacted(chat,messages,signal);
 try{return await send(rows)}
 catch(error){
  if(!error.overflow||browserSites[chat.provider])throw error;
  chat.limit={model:chat.provider+'/'+chat.model,chars:Math.max(4000,Math.floor(chatSize(rows)/2))};
  const shorter=await compacted(chat,messages,signal);
  if(chatSize(shorter)>=chatSize(rows))throw error;
  return send(shorter);
 }
}
$('#export').onclick=()=>{if(!current?.messages.length){showError('Start a conversation before exporting.');return}const blob=new Blob([JSON.stringify(current,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='codelaboon-chat.json';a.click();URL.revokeObjectURL(url)};
(async()=>{try{const data=await api('/api/providers');token=data.token;providers=data.providers;fillProviders('free');newChat();try{const draft=JSON.parse(localStorage.getItem('codelaboon.activeDraft')||'null');if(draft?.chat&&providers.some(p=>p.name===draft.chat.provider)&&Array.isArray(draft.chat.messages)&&typeof draft.text==='string'){current=sessions.find(s=>s.id===draft.chat.id)||draft.chat;$('#provider').value=current.provider;$('#chat-project').value=current.project||'';$('#prompt').value=draft.text;render()}}catch{}if(browserSites[requestedProvider]&&providers.some(p=>p.name===requestedProvider)){$('#provider').value=requestedProvider;newChat()}await loadModels(current?.model);await refreshTaskChats(true)}catch(e){showError(e.message)}})();


$('#stop').onclick=()=>controller?.abort();
const projectInput=$('#chat-project');function syncProjectLink(){const link=$('#chat-task-link');if(link)link.href='/tasks?project='+encodeURIComponent(projectInput?.value||'')}if(projectInput)projectInput.addEventListener('input',()=>{if(current){current.project=projectInput.value;if(sessions.includes(current))persist()}syncProjectLink()});$('#chat-open-folder').onclick=async event=>{const button=event.currentTarget;button.disabled=true;try{const chosen=await TaskActions.pickFolder(projectInput?.value||current?.project);if(chosen.path&&projectInput){projectInput.value=chosen.path;projectInput.dispatchEvent(new Event('input',{bubbles:true}))}}catch(e){showError(e.message)}finally{button.disabled=false}};syncProjectLink();
$('#history-search').oninput=render;
$('#archived').onclick=()=>{showArchived=!showArchived;$('#archived').textContent=showArchived?'Show active':'Show archived';render()};
$('#archive').onclick=()=>{if(busy||!current||!sessions.includes(current))return;current.archived=!current.archived;persist();newChat()};
$('#rename').onclick=()=>{if(busy||!current||!sessions.includes(current))return;const title=prompt('Conversation name',current.title);if(title?.trim()){current.title=title.trim().slice(0,100);persist();render()}};

for(const action of document.querySelectorAll('.action-menu button'))action.addEventListener('click',()=>document.querySelector('.actions').open=false);
document.addEventListener('click',event=>{if(!event.target.closest('.actions'))document.querySelector('.actions').open=false});

$('#prompt').addEventListener('keydown',event=>{if(event.key==='ArrowUp'&&!event.shiftKey&&!$('#prompt').value){const previous=[...(current?.messages||[])].reverse().find(row=>row.role==='user');if(previous){event.preventDefault();$('#prompt').value=previous.content;saveDraft()}}});

// Task threads use the same library, renderer and composer as regular chats.
let taskChats=[],taskState=null,taskLoading=false;
const taskPendingMessages=new Map();
const regularRender=render;
render=function(){
 regularRender();
 const active=!!current?.taskId;document.body.classList.toggle('task-chat',active);
 let context=$('#task-context');
 if(!context){context=document.createElement('div');context.id='task-context';context.className='toolbar';context.hidden=true;$('.toolbar').after(context)}
 context.hidden=!active;
 $('#archive').disabled=active;$('#rename').disabled=active;
 if(active){
  $('#send').disabled=busy;$('#compose-label').textContent='Saved to this task \u00b7 Replies arrive automatically';
  context.replaceChildren();const heading=document.createElement('h1');heading.className='task-chat-title';heading.textContent=current.title;context.append(heading);const label=document.createElement('span');label.textContent='Orchestrator \u00b7 '+(taskState?.activity||'Loading')+' \u00b7 Worker '+(taskState?.worker?.paused?'paused':taskState?.worker?.running?'running':'stopped');context.append(label);
  const controls=[...(!taskState?.worker?.running?[['Start worker','start',true]]:[]),...(taskState?.worker?.paused?[['Resume worker','resume',true]]:[]),...(taskState?.activity==='paused'?[['Resume task','resume',false]]:!['completed','stopped'].includes(taskState?.activity)?[['Pause task','pause',false]]:[])];
  for(const [label,action,worker] of controls){
   const b=document.createElement('button');b.textContent=label;b.disabled=worker&&action==='start'&&!!taskState?.worker?.running;b.onclick=async()=>{try{await taskRequest(worker?'/api/tasks/worker':'/api/tasks/control',worker?{action}:{task:current.taskId,action});await refreshTaskChats()}catch(e){showError(e.message)}};context.append(b)
  }
  const open=document.createElement('button');open.textContent='Open in engine';open.id='open-native-task';open.onclick=()=>TaskActions.open(current.taskId,taskState?.task?.engine);context.append(open);const projectLabel=document.createElement('span');projectLabel.textContent=taskState?.task?.project?'Project: '+taskState.task.project:'';context.append(projectLabel);const folder=document.createElement('button');folder.textContent='Open folder';folder.onclick=async()=>{try{await TaskActions.openFolder(taskState?.task?.project)}catch(e){showError(e.message)}};context.append(folder);
  const remove=document.createElement('button');remove.textContent='Delete task';remove.id='delete-chat-task';remove.onclick=()=>TaskActions.remove(current.taskId);context.append(remove);
  const link=document.createElement('a');link.href='/tasks?task='+encodeURIComponent(current.taskId);link.textContent='Task controls';context.append(link);
 }
 if(!showArchived)for(const task of taskChats.filter(t=>t.title.toLowerCase().includes($('#history-search').value.toLowerCase()))){
  const button=document.createElement('button');button.textContent=task.title;button.title='Task conversation \u00b7 '+task.state;button.className=task.id===current?.taskId?'active':'';button.dataset.task=task.id;button.onclick=()=>openTaskChat(task.id).catch(e=>showError(e.message));$('#sessions').append(button)
 }
 $('#session-count').textContent=sessions.filter(s=>!!s.archived===showArchived).length+(showArchived?0:taskChats.length);
};
function taskRequest(path,body){return api(path,{method:'POST',headers:{'Content-Type':'application/json','X-Codelaboon-Token':token},body:JSON.stringify(body)})}
async function openTaskChat(identity){
 if(busy)return;saveDraft();
 const value=await api('/api/task-chat?task='+encodeURIComponent(identity),{headers:{'X-Codelaboon-Token':token}});
 taskState=value;current={id:'task:'+identity,taskId:identity,title:value.task.title,messages:value.messages.filter(m=>!m.note)};
 history.replaceState(null,'','/?task='+encodeURIComponent(identity));restoreDraft();render();showError(value.latest_error||'');
 document.body.classList.remove('show-sidebar');$('#thread').scrollTop=$('#thread').scrollHeight;
}
async function refreshTaskChats(initial=false){
 if(!token||taskLoading)return;taskLoading=true;
 try{
  const state=await api('/api/tasks',{headers:{'X-Codelaboon-Token':token}});const listChanged=JSON.stringify(taskChats.map(t=>[t.id,t.title,t.state]))!==JSON.stringify(state.tasks.map(t=>[t.id,t.title,t.state]));taskChats=state.tasks;TaskActions.configure(token,state.engines);
  if(current?.taskId&&!taskChats.some(t=>t.id===current.taskId)){current=null;taskState=null;newChat();showError('This task was deleted.');return}
  const selected=initial?requestedTask:current?.taskId;
  if(selected){
   if(current?.taskId!==selected)await openTaskChat(selected);
   else{const value=await api('/api/task-chat?task='+encodeURIComponent(selected),{headers:{'X-Codelaboon-Token':token}});if(current?.taskId!==selected)return;const thread=$('#thread'),atBottom=thread.scrollHeight-thread.scrollTop-thread.clientHeight<100;
    const changed=JSON.stringify(current.messages)!==JSON.stringify(value.messages.filter(m=>!m.note));const stateChanged=taskState?.activity!==value.activity||taskState?.worker?.running!==value.worker.running||taskState?.worker?.paused!==value.worker.paused;taskState=value;current.messages=value.messages.filter(m=>!m.note);current.title=value.task.title;if(changed||stateChanged||listChanged)render();if(changed&&atBottom)thread.scrollTop=thread.scrollHeight;
    showError(value.latest_error||'')}
  }else if(initial||listChanged)render();
 }catch(e){if(current?.taskId)showError(e.message)}finally{taskLoading=false}
}
$('#composer').addEventListener('submit',async e=>{
 if(!current?.taskId)return;e.preventDefault();e.stopImmediatePropagation();const text=$('#prompt').value.trim();if(busy||!text)return;
 busy=true;$('#send').disabled=true;const identity=current.taskId;
 try{let pending=taskPendingMessages.get(identity);if(!pending||pending.text!==text){pending={task:identity,text,mode:'guidance',message_id:crypto.randomUUID()};taskPendingMessages.set(identity,pending)}const result=await taskRequest('/api/tasks/messages',pending);taskPendingMessages.delete(identity);$('#prompt').value='';saveDraft();await refreshTaskChats();showError(result.execution_error||'')}
 catch(error){showError(error.message)}finally{busy=false;render();$('#prompt').focus()}
},true);
const normalNewChat=newChat;
newChat=function(){if(busy)return;history.replaceState(null,'','/');taskState=null;normalNewChat();$('#compose-label').textContent='History is saved in this browser';$('#send').disabled=!$('#model').value};
$('#new').onclick=newChat;
let lastTaskPoll=0;
setInterval(()=>{
 if(document.hidden)return;
 if(current?.taskId||Date.now()-lastTaskPoll>=10000){
  lastTaskPoll=Date.now();
  refreshTaskChats();
 }
},2500);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshTaskChats()});

document.addEventListener('task-deleted',event=>{
 const identity=event.detail.task;try{localStorage.removeItem('codelaboon.draft.task:'+identity);const draft=JSON.parse(localStorage.getItem('codelaboon.activeDraft')||'null');if(draft?.chat?.taskId===identity)localStorage.removeItem('codelaboon.activeDraft')}catch{}
 taskPendingMessages.delete(identity);if(current?.taskId===identity){current=null;taskState=null;newChat()}refreshTaskChats();showError('')
});
document.addEventListener('task-opened',event=>{showError('');const note=document.createElement('p');note.className='task-action-notice';note.setAttribute('role','status');note.textContent=event.detail.message;$('#task-context')?.append(note);setTimeout(()=>note.remove(),6000)});

// An update replaces the files on disk, but the running server stays as it was.
async function checkVersion(){
 try{
  const data=await api('/api/version');
  if(!data.updated)return;
  let note=$('#restart-note');
  if(!note){note=document.createElement('p');note.id='restart-note';note.setAttribute('role','status');$('#error').before(note)}
  note.textContent='Codelaboon '+data.updated+' is installed, but this server is still the old version. Stop codelaboon web with Ctrl+C, start it again, then reload this page.';
 }catch{} // The server may be restarting.
}
checkVersion();setInterval(checkVersion,60000);
