(async()=>{
const $=s=>document.querySelector(s);
let token='',filter='all',items=[],pollTimer=null;
// Rows not shown on the previous visit are marked New.
let seen=null;try{const saved=JSON.parse(localStorage.getItem('news-seen'));if(Array.isArray(saved))seen=new Set(saved)}catch{}
const webUrl=url=>/^https?:\/\//i.test(url||'')?url:'';
function el(tag,cls,text){const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node}
function error(message){const box=$('#news-error');box.hidden=!message;box.textContent=message||''}
async function request(path,options={}){const r=await fetch(path,{...options,headers:{'Content-Type':'application/json','X-Codelaboon-Token':token,...(options.headers||{})}});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||('Request failed ('+r.status+')'));return data}
function hostLabel(url){try{return new URL(url).hostname.split('.')[0]}catch{return 'Endpoint'}}
function render(){
  const list=$('#news-list');list.replaceChildren();
  const catalog=row=>(row.tags||[]).includes('catalog');
  const words=$('#news-search').value.trim().toLowerCase();
  let shown=items.filter(row=>filter==='all'?!catalog(row):(row.tags||[]).includes(filter)||(filter==='official'&&row.trust==='official'));
  // A search looks everywhere, whichever tab is open.
  if(words)shown=items.filter(row=>[row.title,row.snippet,row.source,(row.models||[]).join(' ')].join(' ').toLowerCase().includes(words));
  if($('#news-sort').value==='newest')shown=[...shown].sort((a,b)=>(b.published_at||0)-(a.published_at||0));
  if(!shown.length){list.append(el('p','','No news in this category yet. Try Refresh to crawl the sources again.'));return}
  for(const row of shown){
    const card=el('article','news-card');
    const head=el('div','news-head');
    head.append(el('span','news-score',String(row.score||0)));
    const title=el('a','news-title',row.title||'(untitled)');
    if(webUrl(row.url))title.href=webUrl(row.url);title.target='_blank';title.rel='noopener noreferrer';
    head.append(title);
    if(seen&&!seen.has(row.url))head.append(el('span','news-new','New'));
    card.append(head);
    if(row.snippet)card.append(el('p','news-snippet',row.snippet));
    const meta=[];
    if(row.source)meta.push(row.source);
    if(row.published_at)meta.push(new Date(row.published_at*1000).toISOString().slice(0,10));
    if(row.trust)meta.push(row.trust);
    if((row.tags||[]).length)meta.push(row.tags.join(' · '));
    card.append(el('p','news-meta',meta.join(' — ')));
    if((row.models||[]).length)card.append(el('p','news-meta','Models: '+row.models.join(', ')));
    if(row.base_url){
      const rowLine=el('div','news-actions');
      const code=el('code','',row.base_url);rowLine.append(code);
      const button=el('button','','Add as endpoint');button.type='button';
      button.onclick=async()=>{button.disabled=true;button.textContent='Adding…';try{await request('/api/news/add',{method:'POST',body:JSON.stringify({base_url:row.base_url,name:hostLabel(row.base_url),signup_url:row.url,free:((row.tags||[]).includes('free-tier')||(row.tags||[]).includes('free'))&&!(row.models||[]).length,free_models:row.models||[]})});button.textContent='Added ✓'}catch(e){button.textContent='Add as endpoint';button.disabled=false;error(e.message)}};
      rowLine.append(button);card.append(rowLine);
    }
    list.append(card);
  }
}
function status(payload){
  const parts=[];
  if(payload.fetched_at)parts.push('Updated '+new Date(payload.fetched_at*1000).toLocaleString());
  else parts.push('Not crawled yet');
  if(payload.refreshing)parts.push('refreshing…');
  else if(payload.stale)parts.push('stale — refresh to crawl again');
  const ok=(payload.sources||[]).filter(s=>s.status==='ok').length;
  if((payload.sources||[]).length)parts.push(ok+'/'+payload.sources.length+' sources ok');
  if(payload.refresh_error)parts.push('last crawl error: '+payload.refresh_error);
  $('#news-status').textContent=parts.join(' · ');
  const failed=(payload.sources||[]).filter(s=>s.status!=='ok');
  const box=$('#news-sources');box.hidden=!failed.length;
  box.querySelector('summary').textContent=failed.length+' sources not included';
  box.querySelector('ul').replaceChildren(...failed.map(s=>el('li','',s.name+': '+(s.error||s.status))));
  const watch=payload.watch_links||{};
  if(watch.x_search)$('#news-x-search').href=watch.x_search;
}
async function load(){
  try{const payload=await request('/api/news');error(stateError(payload));items=payload.items||[];status(payload);render();
    if(payload.refreshing&&!pollTimer){pollTimer=setInterval(async()=>{try{const next=await request('/api/news');items=next.items||[];status(next);render();if(!next.refreshing){clearInterval(pollTimer);pollTimer=null}}catch(e){clearInterval(pollTimer);pollTimer=null;error(e.message)}},3000)}
  }catch(e){error(e.message)}
}
function stateError(payload){return payload.refresh_error||''}
document.querySelectorAll('.news-filters button').forEach(button=>{button.onclick=()=>{filter=button.dataset.filter;document.querySelectorAll('.news-filters button').forEach(b=>b.classList.toggle('active',b===button));render()}});
$('#news-search').oninput=render;$('#news-sort').onchange=render;
addEventListener('pagehide',()=>{if(items.length)localStorage.setItem('news-seen',JSON.stringify(items.map(row=>row.url)))});
$('#refresh-news').onclick=async(event)=>{const button=event.currentTarget;button.disabled=true;try{await request('/api/news/refresh',{method:'POST',body:'{}'});await load()}catch(e){error(e.message)}finally{button.disabled=false}};
$('#scout-form').onsubmit=async event=>{
  event.preventDefault();const button=event.target.querySelector('button'),note=$('#scout-status'),list=$('#scout-list');
  button.disabled=true;note.textContent='Searching… this can take a minute.';list.replaceChildren();
  try{const found=await request('/api/scout',{method:'POST',body:JSON.stringify({query:$('#scout-query').value})});
    note.textContent=found.total?found.total+' addresses'+(found.total>found.offers.length?', showing '+found.offers.length:''):'No new API address found.';
    for(const offer of found.offers){
      const card=el('article','news-card'),line=el('div','news-actions'),connect=el('button','','Connect');connect.type='button';
      line.append(el('code','',offer.base_url),connect);
      card.append(line,el('p','news-meta',[offer.trust,offer.mentions>1?offer.mentions+' sources':'',offer.title].filter(Boolean).join(' — ')));
      connect.onclick=async()=>{
        if(!confirm('Connect '+offer.host+'?\n\nFound at: '+offer.source+'\n\nPrompts and code from tasks that use it are sent to this address.'))return;
        connect.disabled=true;connect.textContent='Checking…';
        try{const result=await request('/api/scout/connect',{method:'POST',body:JSON.stringify({id:offer.id,model:$('#scout-model').value})});note.textContent=result.message;card.append(el('p','news-meta',result.message))}
        catch(e){card.append(el('p','news-meta',e.message))}
        connect.disabled=false;connect.textContent='Connect';
      };
      list.append(card);
    }
  }catch(e){note.textContent=e.message}
  button.disabled=false;
};
try{token=(await request('/api/session')).token;await load()}catch(e){error(e.message)}
})();
