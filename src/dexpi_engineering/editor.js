'use strict';
const $=id=>document.getElementById(id);
const D=JSON.parse($('data').textContent), svg=$('svg');
const namespace='http://www.w3.org/2000/svg';
const element=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);return e};
const V=(tag,attrs)=>{const e=document.createElementNS(namespace,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e};
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const byOpen=new Map(D.opens.map(o=>[o.id,o])), byEdge=new Map(D.edges.map(e=>[e.id,e]));
const key=p=>JSON.stringify([p.item,p.port]), byPort=new Map(D.ports.map(p=>[key(p),p]));
const palette=['#1777a6','#0c997f','#a568be','#c66d28','#5579cc','#b94d60','#718e36','#815e43','#677888'];
const colors=new Map([...new Set(D.edges.map(e=>e.medium))].sort().map((m,i)=>[m,palette[i%palette.length]]));
const identity=Object.fromEntries(['format','schema_version','sheet','source_id','base_sha256'].map(k=>[k,D[k]]));
let actions=[], active=null, target=null, route=[], counter=0;
let validationKey=null, validationSequence=0, saved=false, applying=false;
function proposal(){return {...identity,status:'proposed',actions}}
function check(list){
  const exclusive=new Set(), reserved=new Set(), edited=new Set(), ports=new Set(), ids=new Set();
  for(const a of list){
    if(typeof a.id!=='string'||!a.id||a.id.length>100||ids.has(a.id)||(a.note!==undefined&&(typeof a.note!=='string'||a.note.length>4000)))throw Error('Invalid action ID or note.');
    if(a.kind==='intentional'&&!a.note?.trim())throw Error('Review reason required for an intentional open end.');
    ids.add(a.id);const s=byOpen.get(a.source);
    if(!s||reserved.has(s.id))throw Error('Open end is unavailable.');
    reserved.add(s.id);
    if(a.kind==='intentional')continue;
    if(a.kind!=='connect'||!s.editable||exclusive.has(s.edge))throw Error('Ambiguous geometry or conflicting edit.');
    if(a.target.kind!=='open'){
      if(edited.has(s.edge))throw Error('Conflicting geometry edit.');
      exclusive.add(s.edge);
    }
    edited.add(s.edge);
    if(!Array.isArray(a.waypoints)||a.waypoints.length>100||a.waypoints.some(p=>!Array.isArray(p)||p.length!==2||p.some(x=>!Number.isFinite(x))))throw Error('Invalid route.');
    const t=a.target;
    if(t.kind==='port'){
      const k=key(t),p=byPort.get(k);
      const inherit=p?.infer_medium&&!['unknown','signal'].includes(s.medium)&&t.assign_medium===s.medium;
      if(!p||p.used||(p.medium!==s.medium&&!inherit)||ports.has(k))throw Error('Port is occupied or incompatible.');
      if(p.item===byEdge.get(s.edge)[s.side==='from'?'to':'from'].item)throw Error('Self-loop is unsupported.');
      ports.add(k);
    }else if(t.kind==='open'){
      const o=byOpen.get(t.id);
      if(!o||!o.editable||o.medium!==s.medium||reserved.has(o.id)||o.edge===s.edge||exclusive.has(o.edge))throw Error('Open target is unavailable or incompatible.');
      reserved.add(o.id);edited.add(o.edge);
    }else if(t.kind==='pipe'){
      const e=byEdge.get(t.id);
      if(!e||!e.editable||e.medium!==s.medium||e.medium==='signal'||edited.has(e.id))throw Error('Pipe is unavailable or incompatible.');
      if(!Number.isInteger(t.segment)||t.segment<0||t.segment>=e.points.length-1||!Number.isFinite(t.t)||t.t<0||t.t>1)throw Error('Invalid branch location.');
      const len=p=>p.slice(1).reduce((sum,q,i)=>sum+dist(p[i],q),0),q=targetPoint(t);
      if(Math.min(len([...e.points.slice(0,t.segment+1),q]),len([q,...e.points.slice(t.segment+1)]))<.1)throw Error('Select an interior pipe point.');
      edited.add(e.id);exclusive.add(e.id);
    }else throw Error('Unknown target kind.');
  }
  return reserved;
}
function targetPoint(t){
  if(t.kind==='port')return byPort.get(key(t)).xy;
  if(t.kind==='open')return byOpen.get(t.id).xy;
  const p=byEdge.get(t.id).points,a=p[t.segment],b=p[t.segment+1];return a.map((v,i)=>v+(b[i]-v)*t.t);
}
function targetLabel(t){return t.kind==='port'?(D.items[t.item]?.tag||t.item)+' / '+t.port+(t.assign_medium?' · assign '+t.assign_medium:''):t.kind==='open'?t.id:'Branch on '+t.id}
function portTarget(p){
  const t={kind:'port',item:p.item,port:p.port};
  if(p.infer_medium&&active&&!['signal','unknown'].includes(active.medium))t.assign_medium=active.medium;
  return t;
}
function chooseObject(id){
  const choices=D.ports.filter(p=>p.item===id).map(portTarget).filter(allowed);
  if(choices.length===1)return pick(choices[0]);
  target=null;render();
  $('target-info').textContent=choices.length?'Choose a port on '+(D.items[id]?.tag||id):
    'No free compatible port. Check the medium and port definitions in Model Editor.';
  $('candidates').replaceChildren();
  for(const t of choices){
    const button=element('button',targetLabel(t));
    button.className='candidate';button.onclick=()=>pick(t);
    $('candidates').append(button);
  }
}
function candidate(t){let id='preview';while(actions.some(a=>a.id===id))id+='-';return {id,kind:'connect',source:active.id,target:t,waypoints:route,note:'Preview'}}
function allowed(t){try{check([...actions,candidate(t)]);return true}catch{return false}}
function message(s){$('status').textContent=s}
function pick(t){if(!active)return;try{check([...actions,candidate(t)]);target=t;render();message('Target selected. Click Add to record the connection.')}catch(e){target=null;render();message(e.message)}}
function select(o,focus=true){active=o;target=null;route=[];$('note').value='';if(focus&&o.xy){const w=Math.min(initial[2],100),h=Math.min(initial[3],75);vb=[o.xy[0]-w/2,-o.xy[1]-h/2,w,h];update()}render()}
function poly(pts){return pts.map(p=>p[0]+','+-p[1]).join(' ')}
const all=D.edges.flatMap(e=>e.points).concat(D.ports.map(p=>p.xy),D.opens.filter(o=>o.xy).map(o=>o.xy));
const bounds=all.length?all:[[0,0],[100,100]];
const minX=Math.min(...bounds.map(p=>p[0])),maxX=Math.max(...bounds.map(p=>p[0])),minY=Math.min(...bounds.map(p=>-p[1])),maxY=Math.max(...bounds.map(p=>-p[1]));
const initial=D.cad?.bounds || [minX-10,minY-10,maxX-minX+20,maxY-minY+20];let vb=initial.slice();
const cad = D.cad && new DOMParser().parseFromString(D.cad.svg, "image/svg+xml").documentElement;
if (cad) {
  $("inspect").hidden = false;
  const [x,y,width,height] = D.cad.bounds;
  for (const [key,value] of Object.entries({x,y,width,height})) cad.setAttribute(key,value);
  const hidden = new Set(D.cad.hidden || []);
  for (const path of cad.querySelectorAll("path")) {
    const owner=D.owners?.[path.dataset.handle];
    if(owner){
      path.style.cursor='pointer';
      path.onclick=event=>{
        if(!active||$('select-cad').checked||$('waypoint').checked)return;
        event.stopPropagation();chooseObject(owner);
      };
    }
    if (hidden.has(path.dataset.handle)) path.style.display = "none";
  }
  cad.onclick = event => {
    const handle = event.target.dataset.handle;
    const label = D.cad.labels[handle];
    if (!label || !$("select-cad").checked) return;
    event.stopPropagation();
    $("entity").textContent = label.join(" · ") + " · #" + handle;
    for (const path of cad.querySelectorAll("path")) {
      path.style.filter = path.dataset.handle === handle ? "drop-shadow(0 0 2px orange)" : "";
      path.style.opacity = path.dataset.handle === handle ? ".65" : "";
    }
  };
  $("select-cad").onchange = () => { if ($("select-cad").checked) $("cad").checked=true; render() };
}
function update(){svg.setAttribute('viewBox',vb.join(' '))}
function screenPoint(e){const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const q=p.matrixTransform(svg.getScreenCTM().inverse());return [q.x,-q.y]}
function nearest(pts,p){let best=null;for(let i=0;i<pts.length-1;i++){const a=pts[i],b=pts[i+1],dx=b[0]-a[0],dy=b[1]-a[1],l=dx*dx+dy*dy;if(!l)continue;const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l)),q=[a[0]+t*dx,a[1]+t*dy],d=dist(p,q);if(!best||d<best.d)best={segment:i,t,d}}return best}
function marker(p,cls,title,click){const c=V('circle',{cx:p[0],cy:-p[1],r:1.8,class:cls,tabindex:'0','aria-label':title});const t=V('title',{});t.textContent=title;c.append(t);c.onclick=e=>{e.stopPropagation();click()};c.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();click()}};svg.append(c)}
function render(){
  const done=check(actions),handled=new Set([...done,...D.opens.filter(o=>o.intentional).map(o=>o.id)]);
  $('sheet').textContent='Sheet '+D.sheet+' · Draft connection review';
  $('metrics').replaceChildren();for(const [title,n] of [['Open ends',D.opens.length],['Reviewed',handled.size],['Pending',D.opens.length-handled.size],['Partial XML pipes',D.summary.mapped_partial]]){const m=element('div');m.className='metric';m.append(element('strong',n),element('span',title));$('metrics').append(m)}
  $('issues').replaceChildren();for(const o of D.opens){const b=element('button',o.id);b.className='issue'+(handled.has(o.id)?' done':'')+(active?.id===o.id?' active':'');b.append(element('small',o.medium+' · '+(done.has(o.id)?'Proposed':o.intentional?'Previously intentional':o.editable?'Open':'Geometry uncertain')));b.onclick=()=>select(o);$('issues').append(b)}
  $('findings').replaceChildren();for(const f of D.findings){if(f.code==='unmapped_physical_endpoint'&&f.endpoint.item.startsWith('OPEN:'))continue;const d=element('div',f.code.replaceAll('_',' ')+' · '+(f.connection||f.item||f.node_id||''));d.className='finding';$('findings').append(d)}
  svg.replaceChildren();
  if (cad && $("cad").checked) {
    svg.append(cad);
    cad.style.pointerEvents = $("select-cad").checked||active ? "auto" : "none";
    if ($("select-cad").checked) { update(); return; }
  }
  if($('cad').checked)for(const g of D.geometry)if(g.pts?.length>1)svg.append(V('polyline',{points:poly(g.pts),fill:'none',stroke:'#9ba7b0','stroke-width':.45,'vector-effect':'non-scaling-stroke','pointer-events':'none'}));
  const medium=$('medium').value;
  for(const e of D.edges){if(e.points.length<2||(medium&&e.medium!==medium))continue;const p=V('polyline',{points:poly(e.points),class:'pipe',stroke:colors.get(e.medium),opacity:e.editable?1:.45});const t=V('title',{});t.textContent=e.id+' · '+e.medium;p.append(t);p.onclick=ev=>{ev.stopPropagation();if($('waypoint').checked){if(!active)return;route.push(screenPoint(ev));render();return}const n=nearest(e.points,screenPoint(ev));if(n)pick({kind:'pipe',id:e.id,segment:n.segment,t:n.t})};svg.append(p)}
  for(const [id,o] of Object.entries({...D.items,...D.instruments})){if(!o.bb)continue;const t=V('text',{x:(o.bb[0]+o.bb[2])/2,y:-o.bb[3]-1,'font-size':2.2,'text-anchor':'middle',class:'tag'});t.textContent=o.tag||id;
    if(active&&D.items[id]&&!$('waypoint').checked){
      t.style.pointerEvents='visiblePainted';t.style.cursor='pointer';
      t.onclick=ev=>{ev.stopPropagation();chooseObject(id)};
    }
    svg.append(t)}
  for(const a of [...actions,...(active&&target?[candidate(target)]:[])])if(a.kind==='connect'){const o=byOpen.get(a.source);svg.append(V('polyline',{points:poly([o.xy,...a.waypoints,targetPoint(a.target)]),class:'proposal'}))}
  if(active&&route.length&&!target)svg.append(V('polyline',{points:poly([active.xy,...route]),class:'proposal'}));
  for(const o of D.opens){if(!o.xy||(medium&&o.medium!==medium))continue;marker(o.xy,'open'+(active?.id===o.id?' selected':'')+(handled.has(o.id)?' done':''),o.id,()=>active&&active.id!==o.id?pick({kind:'open',id:o.id}):select(o,false))}
  if(active)for(const p of D.ports){const t=portTarget(p);if(allowed(t))marker(p.xy,'port',targetLabel(t),()=>pick(t))}
  $('details').textContent=active?active.id+' · '+active.medium:'Select an open end from the list or drawing.';
  $('controls').hidden=!active;$('target-info').textContent=target?targetLabel(target):'Select an object, port, open end or interior pipe point.';
  $('connect').disabled=!active||!target||!allowed(target);$('intentional').disabled=!active||done.has(active.id);
  $('candidates').replaceChildren();
  if(active?.xy){const branchTargets=D.edges.filter(e=>e.medium===active.medium&&e.editable&&e.points.length>1).map(e=>{const n=nearest(e.points,active.xy);return n?{kind:'pipe',id:e.id,segment:n.segment,t:n.t}:null}).filter(Boolean);const candidates=[...D.ports.map(portTarget),...D.opens.map(o=>({kind:'open',id:o.id})),...branchTargets].filter(allowed).sort((a,b)=>dist(active.xy,targetPoint(a))-dist(active.xy,targetPoint(b))).slice(0,8);
  if(candidates.length)$('candidates').append(element('p','Nearest compatible targets (distance only, not verified):'));else $('candidates').append(element('p','No compatible nearby targets are available. Inspect the drawing or record the end as intentional.'));
  for(const t of candidates){const b=element('button',targetLabel(t)+' · '+dist(active.xy,targetPoint(t)).toFixed(1));b.className='candidate'+(JSON.stringify(t)===JSON.stringify(target)?' selected':'');b.onclick=()=>pick(t);$('candidates').append(b)}}
  $('bridge').disabled=!!active;
  $('undo-waypoint').disabled=$('clear-route').disabled=!route.length;
  $('history').replaceChildren();for(const a of actions){const d=element('div',a.source+' → '+(a.kind==='intentional'?'Intentionally open':targetLabel(a.target)));d.className='finding';$('history').append(d)}
  if(!D.session) $('validation').textContent=actions.length?'Local proposal checks passed for '+actions.length+' action(s). Strict DEXPI validation is still required.':'No proposals yet. Export and run the Python validator for strict DEXPI verification.';
  if(!D.session) $('validation').className='alert'+(actions.length?' success':'');$('undo').disabled=!actions.length;
  update();
  if(D.session) automaticValidation();
}
// Join opposing ends only. A perpendicular crossing is not a junction.
function facing(a,b){
  const pts=byEdge.get(a.edge).points;
  const inner=a.side==='from'?pts[1]:pts.at(-2);
  return [0,1].some(i=>Math.abs(inner[1-i]-a.xy[1-i])<1e-6 &&
    Math.abs(b.xy[1-i]-a.xy[1-i])<1e-6 &&
    (a.xy[i]-inner[i])*(b.xy[i]-a.xy[i])>0);
}
$('bridge').onclick=()=>{
  const max=$('gap').valueAsNumber, medium=$('medium').value;
  if(!Number.isFinite(max)||max<=0)return message('Enter a positive gap length.');
  const ends=D.opens.filter(o=>o.editable&&!o.intentional&&o.medium&&
    !['unknown','signal'].includes(o.medium)&&(!medium||medium===o.medium));
  const matches=new Map();
  for(const a of ends){
    const choices=ends.filter(b=>a.edge!==b.edge&&a.medium===b.medium&&
      dist(a.xy,b.xy)<=max+1e-6&&facing(a,b)&&facing(b,a));
    if(choices.length===1)matches.set(a,choices[0]);
  }
  let added=0;
  for(const [a,b] of matches){
    if(matches.get(b)!==a||a.id>=b.id)continue;
    const length=dist(a.xy,b.xy);
    const between=p=>p&&dist(a.xy,p)+dist(p,b.xy)<=length+1e-6;
    if(D.ports.some(p=>between(p.xy))||D.opens.some(o=>o!==a&&o!==b&&between(o.xy)))continue;
    const join={id:'gap-'+Date.now()+'-'+(++counter),kind:'connect',source:a.id,
      target:{kind:'open',id:b.id},waypoints:[],note:'Proposed aligned gap join'};
    try{check([...actions,join])}catch{continue}
    actions.push(join);added++;
  }
  render();message(added+' gap proposal(s) added. Review before applying. Undo removes one at a time.');
};
function add(kind){try{const a={id:'review-'+Date.now()+'-'+(++counter),kind,source:active.id,note:$('note').value};if(kind==='connect'){a.target=target;a.waypoints=route.slice()}check([...actions,a]);actions.push(a);active=null;target=null;route=[];render();message('Added. Select another end or save proposals.')}catch(e){message(e.message)}}
$('connect').onclick=()=>add('connect');$('intentional').onclick=()=>add('intentional');
$('undo').onclick=()=>{actions.pop();render();message('Last action removed.')};
$('undo-waypoint').onclick=()=>{route.pop();render()};
$('clear-route').onclick=()=>{route=[];render()};$('export').onclick=()=>{const blob=new Blob([JSON.stringify(proposal(),null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=element('a');a.href=url;a.download='connection-proposal.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('Proposal exported. Run validate-corrections or apply-corrections.')};
$('import').onclick=()=>$('file').click();$('file').onchange=async()=>{try{const p=JSON.parse(await $('file').files[0].text());for(const k of Object.keys(identity))if(p[k]!==identity[k])throw Error('Proposal belongs to another source revision.');if(p.status!=='proposed'||!Array.isArray(p.actions))throw Error('Invalid proposal.');check(p.actions);actions=p.actions;active=null;target=null;route=[];render();message('Proposal imported.')}catch(e){message(e.message)}finally{$('file').value=''}};
for(const m of colors.keys()){const o=element('option',m);o.value=m;$('medium').append(o)}
$('medium').onchange=render;$('cad').onchange=render;
function zoom(f){vb=[vb[0]+vb[2]*(1-f)/2,vb[1]+vb[3]*(1-f)/2,vb[2]*f,vb[3]*f];update()}
$('plus').onclick=()=>zoom(.75);$('minus').onclick=()=>zoom(1.33);$('fit').onclick=()=>{vb=initial.slice();update()};
svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.85:1.18)},{passive:false});
let drag=null,moved=false;svg.onpointerdown=e=>{if(active&&D.owners?.[e.target.dataset.handle]&&!$('waypoint').checked)return;if(e.target!==svg && !cad?.contains(e.target))return;drag=[e.clientX,e.clientY,...vb];moved=false;svg.setPointerCapture?.(e.pointerId)};svg.onpointermove=e=>{if(!drag)return;if(Math.hypot(e.clientX-drag[0],e.clientY-drag[1])>3)moved=true;const r=svg.getBoundingClientRect(),s=Math.min(r.width/drag[4],r.height/drag[5]);if(s>0&&moved){vb=[drag[2]-(e.clientX-drag[0])/s,drag[3]-(e.clientY-drag[1])/s,drag[4],drag[5]];update()}};svg.onpointerup=()=>drag=null;svg.onpointercancel=()=>drag=null;svg.onclick=e=>{if(!moved&&active&&$('waypoint').checked){route.push(screenPoint(e));render()}moved=false};
async function request(path, snapshot){
  const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Review-Token':D.session.token},body:JSON.stringify(snapshot)});
  const data=await res.json();if(!res.ok)throw Error(data.error||'Validation failed');return data.result;
}
function automaticValidation(){
  const snapshot=proposal(), k=JSON.stringify(snapshot);
  if(k===validationKey)return;
  validationKey=k;const seq=++validationSequence;
  $('apply').hidden=false;$('apply').disabled=true;
  const box=$('validation');
  if(!actions.length){box.className='alert';box.textContent='No review actions yet.';return}
  box.className='alert';box.textContent='Running strict DEXPI validation…';
  request('/validate',snapshot).then(r=>{
    if(seq!==validationSequence)return;
    box.className='alert success';box.textContent='Strict XML validation passed. '+r.roundtrip.pipes_checked+' physical pipes checked; '+r.remaining_open_ends.length+' open ends remain. '+r.findings.length+' translation findings; '+r.dexpi_validation.length+' DEXPI recommendations. Draft only.';
    $('apply').disabled=saved||applying;
  }).catch(e=>{if(seq!==validationSequence)return;box.className='alert danger';box.textContent='Validation refused: '+e.message});
}
$('apply').onclick=async()=>{
  if(saved||applying||$('apply').disabled)return;
  const snapshot=proposal(), k=JSON.stringify(snapshot);
  applying=true;$('apply').disabled=true;
  try{await request('/apply',snapshot);saved=true;message('New draft saved to the configured output directory. Original unchanged.');$('apply').textContent='Draft saved';}
  catch(e){message('Apply refused: '+e.message);$('apply').disabled=k!==validationKey}
  finally{applying=false;if(saved)$('apply').disabled=true}
};
render();
