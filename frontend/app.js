'use strict';
const el=id=>document.getElementById(id);
const states={candidate:'待确认',confirmed:'已确认',done:'已完成'};
const statusText={queued:'排队中',running:'处理中',analyzing:'分析中',failed:'失败',done:'已完成'};
let timer,toast,page=0,tab='candidate',generation=0;
function make(tag,text,cls){
  const n=document.createElement(tag);
  if(text!=null)n.textContent=text;
  if(cls)n.className=cls;
  return n;
}
function button(text,fn,cls){
  const n=make('button',text,cls);
  n.type='button';n.onclick=fn;return n;
}
function link(text,url,cls){
  const a=make('a',text,cls);a.href=url;return a;
}
function notice(text){
  clearTimeout(toast);el('notice').textContent=text;el('notice').hidden=false;
  toast=setTimeout(()=>el('notice').hidden=true,4500);
}
function view(id){
  for(const k of ['login','home','detail','todos'])el(k).hidden=k!==id;
  el('tabs').hidden=id==='login';
  for(const a of el('tabs').querySelectorAll('a'))a.classList.toggle('on',a.hash===(id==='todos'?'#todos':'#home'));
  if(id!=='detail')el('detail').replaceChildren();
  if(id==='login'){
    clearTimeout(timer);generation++;el('records').replaceChildren();el('tasks').replaceChildren();
    el('filter').reset();page=0;
  }
}
async function api(path,method='GET',data){
  const headers={'X-PMA':'1'};
  let body=data;
  if(data && !(data instanceof FormData)){headers['Content-Type']='application/json';body=JSON.stringify(data)}
  const r=await fetch('/api/'+path,{method,body,headers});
  if(r.status===401)view('login');
  if(!r.ok){
    const info=await r.json().catch(()=>({}));
    throw Error(typeof info.detail==='string'?info.detail:'请求未成功，请检查输入');
  }
  return r.json();
}
window.addEventListener('unhandledrejection',e=>notice(e.reason.message || '网络异常'));
el('login').onsubmit=async e=>{
  e.preventDefault();const f=e.currentTarget;
  await api('login','POST',{password:f.password.value});f.reset();route();
};
el('logout').onclick=async()=>{await api('logout','POST');view('login');history.replaceState(null,'','#home')};
el('add').onclick=()=>el('file').click();
el('file').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  e.target.value='';
  if(file.size>500*1024*1024)return notice('请上传不超过 500 MiB 的录音');
  const fd=new FormData();fd.append('file',file);
  const add=el('add');add.disabled=true;add.textContent='正在上传…';
  try{
    const r=await api('upload','POST',fd);
    page=0;el('filter').reset();location.hash='job/'+r.id;
  }finally{add.disabled=false;add.textContent='＋ 上传录音'}
};
el('filter').onsubmit=e=>{e.preventDefault();page=0;route()};
function pending(d){return !['done','failed'].includes(d.status)}
function badge(r){return make('span',statusText[r.status]+(pending(r)?' '+r.progress+'%':''),'status '+r.status)}
async function home(g){
  const p=new URLSearchParams(new FormData(el('filter')));
  if(!p.get('day'))p.delete('day');
  p.set('offset',page*20);
  const data=await api('records?'+p);if(g!==generation)return;
  view('home');
  const list=el('records');list.replaceChildren();
  for(const r of data.records){
    const a=link(null,'#job/'+r.id,'item'),group=make('div');
    group.append(make('b',r.title),make('small',r.created.slice(0,16)+' · '+({audio:'录音',asr:'仅转录',text:'文本'}[r.kind])));
    a.append(group,badge(r));list.append(a);
  }
  if(!data.records.length)list.append(make('p',p.get('q')||p.get('day')?'没有匹配的记录':'上传第一段录音，开始记录。','empty'));
  const pages=el('pages');pages.replaceChildren();
  if(page)pages.append(button('上一页',()=>{page--;route()}));
  if(data.more)pages.append(button('下一页',()=>{page++;route()}));
  if(data.records.some(pending))timer=setTimeout(route,4000);
}
function editor(t){
  const f=el('editor').content.firstElementChild.cloneNode(true);
  const [owner,due]=f.querySelectorAll('input'),text=f.querySelector('textarea');
  text.value=t.text;owner.value=t.owner||'';due.value=t.due||'';
  f.querySelector('span').textContent=states[t.state];
  const a=f.querySelector('a');a.href='#job/'+t.record+'/'+t.source;a.textContent=(t.title||'查看原文')+' · '+t.source;
  const [del,save,move]=f.querySelectorAll('button');
  move.textContent={candidate:'确认待办',confirmed:'标记完成',done:'重新打开'}[t.state];
  async function updated(){
    notice('已保存');
    if(location.hash==='#todos')return route();
    if(del.disabled){f.remove();return}
    const d=await api('jobs/'+t.record);const next=d.todos.find(x=>x.id===t.id);
    if(next)f.replaceWith(editor(next));
  }
  del.onclick=async()=>{if(confirm('删除这项待办？录音和原始分析将保留。')){
    await api('todos/'+t.id,'DELETE');del.disabled=true;updated()
  }};
  f.onsubmit=async e=>{
    e.preventDefault();
    const state=e.submitter===move?(t.state==='confirmed'?'done':'confirmed'):t.state;
    await api('todos/'+t.id,'PUT',{text:text.value,owner:owner.value,due:due.value,state});updated();
  };
  return f;
}
async function tasks(g){
  const all=await api('todos');if(g!==generation)return;
  view('todos');
  el('switch').replaceChildren(...Object.keys(states).map(s=>button(states[s]+' '+all.filter(t=>t.state===s).length,()=>{tab=s;route()},s===tab?'chosen':'')));
  const items=all.filter(t=>t.state===tab);
  el('tasks').replaceChildren(...items.map(editor));
  if(!items.length)el('tasks').append(make('p','暂无'+states[tab]+'事项','empty'));
}
function stamp(ms){
  const s=Math.floor(ms/1000);
  return [Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(n=>String(n).padStart(2,'0')).join(':');
}
async function detail(id,focus,g){
  const d=await api('jobs/'+id);if(g!==generation)return;
  view('detail');
  const root=el('detail'),bar=make('div',null,'row');
  bar.append(link('‹ 录音库','#home'),badge(d));
  root.replaceChildren(bar,make('h1',d.title),make('small',d.created+' · 第 '+d.attempts+' 次处理'));
  if(pending(d)){
    const pr=make('progress');pr.max=100;pr.value=d.progress;
    root.append(pr,make('p','可以离开此页，任务将在后台继续。'));
    timer=setTimeout(route,3500);return;
  }
  if(d.error)root.append(make('p',d.error),button('重新处理',async()=>{await api('jobs/'+id+'/retry','POST');route()}));
  const actions=make('div',null,'row'),audio=make('audio');
  if(d.filename){
    audio.controls=true;audio.preload='metadata';audio.src='/api/audio/'+id;
    const player=make('div',null,'player');player.append(audio);root.append(player);
    actions.append(link('下载原始录音',audio.src+'?original=true'));
  }
  actions.append(link('导出 Markdown','/api/export/'+id));root.append(actions);
  const map=new Map();
  function jump(key,play=true){
    const pair=map.get(key);if(!pair)return;
    const [r,b]=pair;b.scrollIntoView({block:'center'});b.focus({preventScroll:true});
    if(d.filename){audio.currentTime=r.start_ms/1000;if(play)audio.play().catch(()=>notice('请点击播放器开始播放'))}
  }
  if(d.kind!=='asr'){
    const box=make('div',null,'card');box.append(make('h2','AI 摘要'),make('small','由模型生成，请对照原文核实。'));
    for(const s of d.summary){
      box.append(make('div',s.text,'note'));
      for(const key of s.sources)box.append(button(key,()=>jump(key),'ref'));
    }
    if(!d.summary.length)box.append(make('p','暂无摘要'));
    root.append(box,make('h2','关联待办'));
    if(!d.todos.length)root.append(make('p','暂无待办候选'));
    d.todos.forEach(t=>root.append(editor(t)));
  }
  const transcript=make('div',null,'card');transcript.append(make('h2',d.filename?'录音原文':'输入原文'));
  if(!d.transcript.length)transcript.append(make('p','暂无可用原文'));
  for(const r of d.transcript){
    const key=r.segment_id,b=button(null,()=>jump(key),'seg');
    b.append(make('time',d.filename?stamp(r.start_ms):key),document.createTextNode(r.text));
    map.set(key,[r,b]);transcript.append(b);
  }
  root.append(transcript);
  audio.ontimeupdate=()=>{for(const [r,b] of map.values())b.classList.toggle('playing',audio.currentTime*1000>=r.start_ms&&audio.currentTime*1000<r.end_ms)};
  if(focus)jump(focus,false);
}
async function route(){
  clearTimeout(timer);const g=++generation;
  const [section,id,key]=location.hash.slice(1).split('/');
  if(section==='job'&&/^[a-f0-9]{32}$/.test(id))return detail(id,key,g);
  if(section==='todos')return tasks(g);
  return home(g);
}
window.onhashchange=()=>{window.scrollTo(0,0);route()};
route().catch(e=>{if(el('login').hidden)notice(e.message)});
