'use strict';
const el = id => document.getElementById(id);
const compass = ['北','东北','东','东南','南','西南','西','西北'];
const statusLine = text => el('status').textContent = text;
const dataURL = image => 'data:' + image.mediaType + ';base64,' + image.data;
let me, places, ready, enabled, drag, pending, drawing = false, active = false;

async function call(action, options = {}) {
  const response = await fetch('/api/' + action, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(options)
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw Error(result.error || '取景失败');
  return result;
}
function button(label, fn, selected) {
  const b = document.createElement('button');
  b.textContent = label;
  b.onclick = fn;
  b.setAttribute('aria-pressed', String(selected));
  return b;
}
function svg(tag, attrs) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs)) s.setAttribute(name, value);
  return s;
}
function drawMap() {
  const map = el('map');
  map.replaceChildren();
  const xs = ready.map(n => n.x), zs = ready.map(n => n.z);
  const cx = (Math.min(...xs)+Math.max(...xs))/2, cz = (Math.min(...zs)+Math.max(...zs))/2;
  const scale = Math.min(252/Math.max(.01, Math.max(...xs)-Math.min(...xs)),
                         124/Math.max(.01, Math.max(...zs)-Math.min(...zs)));
  const points = new Map(ready.map(n => [n.id,[150+(n.x-cx)*scale,85+(n.z-cz)*scale]]));
  const north = svg('text',{x:14,y:20,fill:'#557975'});
  north.textContent='N ↑';
  map.append(north);
  for(const n of ready) {
    const [x1,y1]=points.get(n.id);
    for(const id of n.links) if(points.has(id)) {
      const [x2,y2]=points.get(id);
      map.append(svg('line',{x1,y1,x2,y2,stroke:'#7daba6','stroke-width':2}));
    }
  }
  const buttons = ready.map((n,i) => {
    const home = n.id === me.node;
    const go = () => !home && act('move',{to:n.id});
    const [x,y]=points.get(n.id);
    const g=svg('g',{transform:'translate('+x+','+y+')'});
    const text=svg('text',{'text-anchor':'middle',y:4,fill:home?'#fff':'#175c58'});
    const title=svg('title',{});
    title.textContent=n.name;
    text.textContent=i+1;
    g.append(title,svg('circle',{r:home?15:12,fill:home?'#125e60':'white',stroke:'#34877c'}),text);
    g.onclick=go; map.append(g);
    const b=button(n.name,go,home);
    b.title=n.id;
    const num=document.createElement('span');
    num.className='index';num.textContent=String(i+1).padStart(2,'0');
    const note=document.createElement('small');
    note.textContent=home?'在这里':me.nearby.some(a=>a.id===n.id)?'相邻':n.id;
    b.prepend(num);b.append(note);
    return b;
  });
  el('places').replaceChildren(...buttons);
}
function update(r) {
  const rebuild = !me || me.node!==r.me.node || me.posture!==r.me.posture;
  me=r.me; enabled=r.selfie;
  el('view').src=dataURL(r.image);el('view').hidden=false;
  el('place').textContent=me.name+' · '+me.posture;
  const labels = [];
  if(me.grid) labels.push('演示网格');
  if(me.approx) labels.push('近似视角，使用'+me.imagePosture+'姿图');
  if(r.frame.simulated) labels.push('模拟光照');
  const env=r.frame.environment;
  labels.push(me.variant==='自动'?env.season+'季 · '+env.weather:me.variant);
  el('quality').textContent=labels.join('　');
  el('clock').textContent=env.time.slice(11,16)+' 本地';
  el('angle').textContent=compass[Math.round(me.yaw/45)%8]+' '+Math.round(me.yaw)%360+'°';
  el('needle').setAttribute('transform','rotate('+(-me.yaw)+')');
  el('variant').value=me.variant;
  if(rebuild) {
    drawMap();
    el('poses').replaceChildren(...me.can.map(p=>button(p,()=>act('posture',{posture:p}),p===me.posture)));
  }
}
async function act(action, args) {
  if(active || drawing)return;
  active=true;
  try{
    const r=await call(action,args);
    update(r);
    if(r.route?.length>1){
      const route=r.route.map(k=>places.find(p=>p.id===k).name).join(' → ');
      statusLine(route+'　'+r.meters+' 米');
    } else statusLine('拖动画面环顾四周，方向键微调');
  }catch(err){statusLine(err.message)}
  finally{active=false}
}
async function flush(){
  if(drawing)return;
  drawing=true;
  try{
    while(pending){
      const next=pending;pending=null;
      update(await call('look',next));
    }
  }catch(e){statusLine(e.message)}
  finally{drawing=false}
}
function turn(x,y){
  if(!me || active)return;
  pending={yaw:(pending?.yaw??me.yaw)+x,pitch:Math.max(-90,Math.min(90,(pending?.pitch??me.pitch)+y))};
  flush();
}
const stage=el('stage');
stage.onpointerdown=e=>{
  if(!me || active || e.target.closest('button') || e.button!==0)return;
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,yaw:me.yaw,pitch:me.pitch};
  stage.setPointerCapture(e.pointerId);
};
stage.onpointermove=e=>{
  if(!drag || e.pointerId!==drag.id)return;
  pending={yaw:drag.yaw-(e.clientX-drag.x)*108/stage.clientWidth,
    pitch:Math.max(-90,Math.min(90,drag.pitch+(e.clientY-drag.y)*66/stage.clientHeight)),quick:true};
  drag.last=pending;flush();
};
stage.onlostpointercapture=()=>{
  if(drag?.last){pending={...drag.last,quick:false};flush()}
  drag=null;
};
for(const b of document.querySelectorAll('[data-x]'))b.onclick=()=>turn(Number(b.dataset.x),0);
document.addEventListener('keydown',e=>{
  if(document.querySelector('dialog[open]') || e.target.closest('select,textarea,input'))return;
  const delta={ArrowUp:[0,12],ArrowDown:[0,-12],ArrowLeft:[-15,0],ArrowRight:[15,0]}[e.key];
  if(delta){e.preventDefault();turn(...delta)}
});
el('variant').onchange=()=>act('look',{variant:el('variant').value});
el('level').onclick=()=>act('look',{pitch:0});
async function capture(action,args={}) {
  if(active || drawing)return;
  active=true;
  el('photo').disabled=el('selfie').disabled=true;
  statusLine(action==='photo'?'正在拍照…':'正在生成自拍…');
  try{
    const r=await call(action,args);
    const url=dataURL(r.image);
    el('taken').src=url;
    for(const id of ['save','download']){
      el(id).href=url;el(id).download=r.capture.filename;el(id).hidden=false;
    }
    statusLine('已保存 · '+r.capture.filename);
    el('result').showModal();
  }catch(err){statusLine(err.message)}
  finally{active=false;el('photo').disabled=el('selfie').disabled=false}
}
el('photo').onclick=()=>capture('photo');
el('selfie').onclick=()=>{
  if(!me)return;
  el('setup').hidden=enabled;el('options').hidden=!enabled;
  el('lens').replaceChildren(...ready.map(p=>new Option(p.name+(p.id===me.node?'（手持）':' · '+p.id),p.id,false,p.id===me.node)));
  el('studio').showModal();
};
el('close').onclick=()=>el('studio').close();
el('back').onclick=()=>el('result').close();
el('selfieForm').onsubmit=e=>{
  e.preventDefault();el('studio').close();
  capture('selfie',{cameraNode:el('lens').value,orientation:el('shape').value,prompt:el('prompt').value});
};
async function start(){
  const r=await call('where');
  places=r.places;ready=places.filter(p=>p.ready);
  el('count').textContent=ready.length+' / '+places.length+' 个地点可用';
  await act('view');
  setInterval(async()=>{
    if(document.hidden || drawing || active || drag || document.querySelector('dialog[open]'))return;
    try{
      const s=await (await fetch('/api/me')).json();
      if(s.me.rev!==me?.rev || (me.variant==='自动' && el('clock').textContent.slice(0,5)!==new Date().toTimeString().slice(0,5)))await act('view');
    }catch{statusLine('本地服务连接中断')}
  },3000);
}
start().catch(err=>statusLine(err.message));
