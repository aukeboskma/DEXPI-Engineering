'use strict';
const $=id=>document.getElementById(id),D=JSON.parse($('data').textContent);
const E=(tag,text)=>{const a=document.createElement(tag);if(text!==undefined)a.textContent=String(text);return a};
const V=(tag,attrs)=>{const a=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))a.setAttribute(k,String(v));return a};
const ref=c=>({sheet:c.sheet,item:c.item,port:c.port}),key=c=>JSON.stringify([c.sheet,c.item,c.port]),label=c=>c.sheet+' / '+c.item+' / '+c.port;
const connectors=D.report.connectors.filter(c=>c.usable),byKey=new Map(connectors.map(c=>[key(c),c]));
const objects=D.sheets.flatMap(s=>s.items.map(i=>({...i,sheet:s.id}))),objKey=o=>JSON.stringify([o.sheet,o.item??o.id]);
const ports=objects.flatMap(o=>o.ports.map(p=>({sheet:o.sheet,item:o.id,...p})));
const colors=new Map([...new Set(ports.map(p=>p.medium))].sort().map((m,i)=>[m,['#187ea6','#159b78','#9b6fc5','#c78032','#5875bb','#a34e66'][i%6]]));
let linkValidationKey=null,linkValidationSequence=0,applyingLinks=false;
let actions=[],matrix=JSON.parse(JSON.stringify(D.matrix)),seqIndex=0,serial=0,importKind='',savedProject=false,savedMatrix=false;
function status(s){$('status').textContent=s}
function option(select,value,text){const o=E('option',text);o.value=value;select.append(o)}
function download(name,data){const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=E('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function patch(){return {format:D.patch_format,schema_version:1,base_sha256:D.report.sha256,actions}}
function checkLinks(list){
  let links=D.links.map(l=>({...l}));
  for(const a of list){
    if(typeof a.id!=='string'||!a.id.trim()||typeof a.note!=='string'||!a.note.trim()||a.note.length>4000)throw Error('Link ID and review reason required.');
    if(a.kind==='disconnect'){if(!links.some(l=>l.id===a.id))throw Error('Unknown link.');links=links.filter(l=>l.id!==a.id);continue}
    const x=byKey.get(key(a.out)),y=byKey.get(key(a.in));
    if(a.kind!=='connect'||!x||!y||x.sheet===y.sheet||x.direction!=='out'||y.direction!=='in'||x.medium!==y.medium)throw Error('Use different drawings, compatible OUT/IN directions and identical medium.');
    if(links.some(l=>l.id===a.id||[key(l.out),key(l.in)].some(k=>k===key(x)||k===key(y))))throw Error('Connector already linked or duplicated ID.');
    links.push({...a,proposed:true});
  }
  return links;
}
function selected(){return [byKey.get($('out').value),byKey.get($('in').value)]}
function selectConnector(c){const s=$(c.direction==='out'?'out':'in');s.value=key(c);renderLinks()}
function fillSelects(){
  for(const d of ['out','in']){const s=$(d);option(s,'','Select '+d.toUpperCase());for(const c of connectors.filter(c=>c.direction===d))option(s,key(c),label(c)+' · '+c.medium+' · '+(c.code??'no code'))}
}
function overview(links,container='overview',active=null){
  const svg=$(container);svg.replaceChildren();const w=640,h=Math.max(160,Math.ceil(D.sheets.length/3)*110);
  svg.setAttribute('viewBox','0 0 '+w+' '+h);if(container==='overview'&&D.sheets.length>6)svg.style.height=Math.min(650,h)+'px';
  const positions=new Map(D.sheets.map((s,i)=>[s.id,[105+(i%3)*215,50+Math.floor(i/3)*110]]));
  for(const l of links){const a=positions.get(l.out.sheet),b=positions.get(l.in.sheet);if(!a||!b)continue;svg.append(V('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:active?(active.has(l.id)?'#16845c':'#b0bec9'):(l.proposed?'#d18a28':'#16845c'),'stroke-width':active&&active.has(l.id)?5:3,'stroke-dasharray':l.proposed?'7 4':''}))}
  for(const s of D.sheets){const [x,y]=positions.get(s.id),r=V('rect',{x:x-83,y:y-30,width:166,height:60,rx:6,fill:'#fff',stroke:'#9eb2c2'});svg.append(r);const t=V('text',{x,y:y-3,'text-anchor':'middle','font-size':14,fill:'#203c52'});t.textContent='P&ID '+s.id;svg.append(t);const sub=V('text',{x,y:y+15,'text-anchor':'middle','font-size':10,fill:'#587387'});sub.textContent=s.items.length+' objects · '+s.edges.length+' connections';svg.append(sub)}
}
function drawSheets(container,links,route=[],outside=[],groups=[],active=[],conflict=false){
  container.replaceChildren();const used=new Set(links.flatMap(l=>[key(l.out),key(l.in)])),highlight=new Set(route.filter(r=>r.kind==='pipe').map(r=>JSON.stringify([r.sheet,r.id]))),chosen=new Set(selected().filter(Boolean).map(key)),side=new Set(outside.filter(r=>r.kind==='pipe').map(r=>JSON.stringify([r.sheet,r.id])));
  for(const s of D.sheets){
    if(container.id==='drawings'&&$('drawing-filter')?.value&&s.id!==$('drawing-filter').value)continue;
    const card=E('div');card.className='sheet';card.append(E('h3','P&ID '+s.id));const svg=V('svg',{'aria-label':'Drawing '+s.id});card.append(svg);container.append(card);
    const pts=s.edges.flatMap(e=>e.points).concat(s.items.flatMap(o=>o.ports.map(p=>p.xy).filter(p=>Array.isArray(p)&&p.length===2)));
    if(!pts.length)continue;
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;for(const p of pts){minX=Math.min(minX,p[0]);maxX=Math.max(maxX,p[0]);minY=Math.min(minY,-p[1]);maxY=Math.max(maxY,-p[1])}
    const pad=Math.max(4,Math.max(maxX-minX,maxY-minY)*.08);
    svg.setAttribute('viewBox',[minX-pad,minY-pad,maxX-minX+2*pad,maxY-minY+2*pad].join(' '));
    for(const e of s.edges){if(e.points.length<2)continue;const p=V('polyline',{points:e.points.map(q=>q[0]+','+-q[1]).join(' '),class:'line'+(highlight.has(JSON.stringify([s.id,e.id]))?' highlight':side.has(JSON.stringify([s.id,e.id]))?' outside':'')});
      if(!highlight.has(JSON.stringify([s.id,e.id])))p.style.stroke=colors.get(e.medium)||'#8596a5';else if(conflict)p.style.stroke='#b42336';
      const t=V('title',{});t.textContent=e.id+' · '+e.medium;p.append(t);svg.append(p);
      if(container.id==='drawings')for(const [side,pt] of [['from',e.points[0]],['to',e.points.at(-1)]])if(e[side]?.item?.startsWith('OPEN:')){
        const dot=V('circle',{cx:pt[0],cy:-pt[1],r:Math.max(.5,pad*.10),fill:'#fff',stroke:'#c1263d','stroke-width':2,'vector-effect':'non-scaling-stroke'});
        const tip=V('title',{});tip.textContent=e.id+' · unresolved '+side;dot.append(tip);svg.append(dot)
      }}
    for(const o of s.items){
      if(o.bb?.length===4){const [x0,y0,x1,y1]=o.bb;svg.append(V('rect',{x:Math.min(x0,x1),y:-Math.max(y0,y1),width:Math.abs(x1-x0),height:Math.abs(y1-y0),fill:'#dbe9ef','fill-opacity':.4,stroke:'#94aab9','stroke-width':.4}));const t=V('text',{x:(x0+x1)/2,y:-Math.max(y0,y1)-1,'text-anchor':'middle',class:'tag'});t.textContent=o.tag||o.id;svg.append(t)}
      for(const group of groups.filter(g=>g.sheet===s.id&&g.item===o.id)){const xy=o.ports.filter(p=>group.ports.includes(p.port)&&Array.isArray(p.xy)).map(p=>p.xy);if(xy.length>1){const center=[xy.reduce((sum,p)=>sum+p[0],0)/xy.length,xy.reduce((sum,p)=>sum+p[1],0)/xy.length];for(const p of xy)svg.append(V('line',{x1:p[0],y1:-p[1],x2:center[0],y2:-center[1],stroke:'#149b61','stroke-width':3,'vector-effect':'non-scaling-stroke','stroke-dasharray':'3 2'}))}}
      if(active.some(a=>a.sheet===s.id&&a.item===o.id)){const xy=o.ports.filter(p=>Array.isArray(p.xy)).map(p=>p.xy);if(xy.length){const cx=xy.reduce((v,p)=>v+p[0],0)/xy.length,cy=-xy.reduce((v,p)=>v+p[1],0)/xy.length;const marker=V('circle',{cx,cy,r:Math.max(pad*.12,.6),class:'active-object',fill:'#08759c',stroke:'#fff','stroke-width':1,'vector-effect':'non-scaling-stroke'});const t=V('title',{});t.textContent=(o.tag||o.id)+' · expected activation';marker.append(t);svg.append(marker)}}
      const c=connectors.find(c=>c.sheet===s.id&&c.item===o.id);
      if(!c)continue;const p=o.ports.find(p=>p.port===c.port);if(!p?.xy)continue;const marker=V('circle',{cx:p.xy[0],cy:-p.xy[1],r:Math.max(.7,pad*.15),class:'connector'+(used.has(key(c))?' linked':'')+(chosen.has(key(c))?' selected':''),tabindex:'0','aria-label':label(c)});const t=V('title',{});t.textContent=label(c)+' · '+c.direction.toUpperCase();marker.append(t);marker.onclick=()=>selectConnector(c);marker.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectConnector(c)}};svg.append(marker)
    }
  }
}
for(const sheet of D.sheets)option($('drawing-filter'),sheet.id,sheet.id);if(D.sheets.length>12)$('drawing-filter').value=D.sheets[0].id;
$('drawing-filter').onchange=()=>{renderLinks();renderFindings()};
$('review-sheet').disabled=!D.session;
$('import-sheet-review').disabled=!D.session;
const canvas=$('cad-canvas'), viewer=$('cad-view');
let drawing, view, drag, hidden, selectedHandle, anchor, rule, placing;
const libraries=new Map();
function library(){
  const sheet=D.sheets.find(s=>s.id===$('cad-sheet').value);
  if(!libraries.has(sheet.id))libraries.set(sheet.id,structuredClone(sheet.rules||{
    snap_tolerance:.1,pipe_layers:{PROCESS:'process'},blocks:{},tag_attributes:['TAG','TAGNAME']
  }));
  return libraries.get(sheet.id);
}
function ruleKey(){
  const name=drawing.labels[anchor][1];
  return Object.keys(library().blocks).find(key=>key.toLowerCase()===name.toLowerCase())??name;
}
function localPoint(x,y){
  const [ox,oy,a,b,c,d]=drawing.frames[anchor],det=a*d-b*c;
  if(!det)throw Error('Invalid block transform');
  return [(d*(x-ox)-c*(y-oy))/det,(a*(y-oy)-b*(x-ox))/det];
}
function symbolControls(){
  const equipment=['Tank','CentrifugalPump'].includes($('valve-kind').value);
  $('add-part').hidden=equipment;
  $('state-controls').hidden=equipment;
}
$('valve-kind').onchange=()=>{
  if(['Tank','CentrifugalPump'].includes($('valve-kind').value)&&(rule.parts.length||Object.keys(rule.states).length)){
    $('valve-kind').value=rule.class;
    $('symbol-status').textContent='Remove valve parts and states before switching to equipment.';
  }
  symbolControls();
};
function showSymbol(){
  symbolControls();
  const [x,y,a,b,c,d]=drawing.frames[anchor];
  const overlay=V('g',{'pointer-events':'none'});
  canvas.querySelector('g')?.remove();
  canvas.append(overlay);
  for(const id of ['parts','ports','states'])$(id).replaceChildren();
  function row(id,label,remove){
    const button=E('button',label+' ×');
    button.onclick=()=>{remove();showSymbol()};
    $(id).append(button);
  }
  rule.parts.forEach((part,i)=>row('parts',part.block,()=>rule.parts.splice(i,1)));
  const points={};
  for(const [name,[u,v]] of Object.entries(rule.ports)){
    const cx=x+a*u+c*v,cy=-y-b*u-d*v;
    points[name]=[cx,cy];
    row('ports',name+' ('+u.toFixed(2)+', '+v.toFixed(2)+')',()=>{
      delete rule.ports[name];
      delete rule.port_media?.[name];
      rule.states={};
    });
    const media=E('select');
    media.setAttribute('aria-label','Medium for '+name);
    option(media,'','Infer from pipe');
    const current=rule.port_media?.[name];
    for(const value of new Set([...Object.values(library().pipe_layers||{}),current])){
      if(value)option(media,value,value);
    }
    media.value=current||'';
    media.onchange=()=>{
      rule.port_media??={};
      if(media.value)Object.defineProperty(rule.port_media,name,{value:media.value,enumerable:true,configurable:true});
      else delete rule.port_media[name];
    };
    $('ports').append(media);
    overlay.append(V('circle',{cx,cy,r:view[2]/100,fill:'#007b65'}));
    const label=V('text',{x:cx,y:cy,'font-size':view[2]/40,fill:'#005842'});
    label.textContent=name;overlay.append(label);
  }
  for(const [state,groups] of Object.entries(rule.states)){
    row('states',state+' · '+groups.map(g=>g.join(' ↔ ')).join(' | '),()=>delete rule.states[state]);
    if(state===$('state-name').value.trim())for(const group of groups){
      overlay.append(V('polyline',{points:group.map(n=>points[n].join(',')).join(' '),fill:'none',stroke:'#007b65','stroke-width':view[2]/300}));
    }
  }
}
function finishDesign(){
  anchor=null;placing=false;
  $('symbol').hidden=true;$('design').hidden=false;
  canvas.querySelector('g')?.remove();
}
$('design').onclick=()=>{
  anchor=selectedHandle;
  const name=drawing.labels[anchor][1];
  const blocks=library().blocks,key=ruleKey();
  const existing=Object.hasOwn(blocks,key)?blocks[key]:null;
  if(existing&&!['OperatedValve','ButterflyValve','Tank','CentrifugalPump'].includes(existing.class)){
    $('cad-info').textContent='This block already has an unsupported symbol rule.';anchor=null;return;
  }
  const outline=drawing.labels[anchor][0]==='TANK CANDIDATE';
  $('valve-kind').disabled=outline;
  rule=structuredClone(existing||{class:outline?'Tank':'OperatedValve',ports:{}});
  rule.parts??=[];rule.states??={};
  $('symbol-name').textContent=name;
  $('valve-kind').value=rule.class;
  $('symbol').hidden=false;$('design').hidden=true;
  $('symbol-status').textContent=outline
    ? 'Verify this outline. The rule applies to matching outlines on this layer.'
    : 'Place ports and select their media. For valves, define each state.';
  showSymbol();
};
$('finish-design').onclick=finishDesign;
$('add-part').onclick=()=>{
  if(!drawing.frames[selectedHandle]||selectedHandle===anchor||drawing.labels[selectedHandle][0]!=='INSERT')return;
  const offset=localPoint(...drawing.frames[selectedHandle]);
  const block=drawing.labels[selectedHandle][1];
  if(!rule.parts.some(part=>part.block===block&&part.offset.every((v,i)=>v===offset[i])))rule.parts.push({block,offset});
  showSymbol();
};
$('place-port').onclick=()=>{
  const name=$('port-name').value.trim();
  if(!name||name.includes(':')||Object.hasOwn(rule.ports,name)){
    $('symbol-status').textContent='Enter a unique port name.';return;
  }
  placing=name;$('symbol-status').textContent='Click the port location.';
};
$('save-state').onclick=()=>{
  const name=$('state-name').value.trim(),input=$('groups').value.trim();
  const groups=input?input.split('|').map(g=>g.split(',').map(p=>p.trim())):[];
  const ports=groups.flat();
  if(!name||groups.some(g=>g.length<2)||new Set(ports).size!==ports.length||ports.some(n=>!Object.hasOwn(rule.ports,n))){
    $('symbol-status').textContent='Use distinct ports in groups of at least two. Leave groups blank for a closed state.';return;
  }
  Object.defineProperty(rule.states,name,{value:groups,enumerable:true,configurable:true});
  showSymbol();
};
$('save-rule').onclick=()=>{
  if(!Object.keys(rule.ports).length){$('symbol-status').textContent='Place at least one port.';return}
  rule.class=$('valve-kind').value;
  Object.defineProperty(library().blocks,ruleKey(),{value:structuredClone(rule),enumerable:true,configurable:true});
  $('symbol-status').textContent='Saved in this session. Export rules and load them in the DXF import wizard.';
};
$('export-rules').onclick=()=>download('recognition-rules.json',library());
for(const s of D.sheets.filter(s=>s.cad)) option($('cad-sheet'),s.id,s.id);
$('open-cad').disabled=!$('cad-sheet').options.length;
function showView(){canvas.setAttribute('viewBox',view.join(' '));if(anchor)showSymbol()}
function fitCad(){view=drawing.bounds.slice();showView()}
function zoomCad(factor,point){
  const [x,y,w,h]=view;
  const [cx,cy]=point||[x+w/2,y+h/2];
  view=[cx+(x-cx)*factor,cy+(y-cy)*factor,w*factor,h*factor];
  showView();
}
function selectCad(handle,focus){
  selectedHandle=handle;
  $('design').disabled=!drawing.frames?.[handle];
  $('add-part').disabled=$('design').disabled||handle===anchor||drawing.labels[handle][0]!=='INSERT';

  $('cad-info').textContent=drawing.labels[handle].join(' · ')+' · #'+handle;
  let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
  for(const path of canvas.querySelectorAll('path[data-handle]')){
    const match=path.dataset.handle===handle;
    path.style.stroke=match&&path.getAttribute('stroke')!=='none'?'#e45300':'';
    path.style.fill=match&&path.getAttribute('fill')!=='none'?'#e45300':'';
    if(match&&focus){
      const b=path.getBoundingClientRect();
      left=Math.min(left,b.left);top=Math.min(top,b.top);
      right=Math.max(right,b.right);bottom=Math.max(bottom,b.bottom);
    }
  }
  if(focus&&Number.isFinite(left)){
    const inverse=canvas.getScreenCTM().inverse();
    const center=new DOMPoint((left+right)/2,(top+bottom)/2).matrixTransform(inverse);
    const size=Math.max((right-left)*inverse.a,(bottom-top)*inverse.d,drawing.bounds[2]/150);
    view=[center.x-size*2,center.y-size*1.5,size*4,size*3];showView();
  }
}
function searchCad(){
  const query=$('cad-search').value.toLowerCase(),results=$('cad-results');
  results.replaceChildren();
  for(const [handle,label] of Object.entries(drawing.labels)){
    const text=label.join(' · ')+' · #'+handle;
    if(hidden.has(handle)&&!$('cad-hidden').checked)continue;
    if(!text.toLowerCase().includes(query))continue;
    const button=E('button',text);
    button.style.cssText='display:block;width:100%;text-align:left;overflow-wrap:anywhere';
    button.onclick=()=>selectCad(handle,true);
    results.append(button);
  }
}
function loadCad(){
  finishDesign();selectedHandle=null;$('design').disabled=true;
  drawing=D.sheets.find(s=>s.id===$('cad-sheet').value).cad;
  hidden=new Set(drawing.hidden||[]);
  const root=new DOMParser().parseFromString(drawing.svg,'image/svg+xml').documentElement;
  const nested=V('svg',{viewBox:root.getAttribute('viewBox'),x:drawing.bounds[0],y:drawing.bounds[1],width:drawing.bounds[2],height:drawing.bounds[3]});
  const styles=new Map();
  for(const rule of Array.from(root.querySelectorAll('style'),s=>s.textContent).join(' ').matchAll(/\.(C\d+)\s*\{([^}]+)\}/g))styles.set(rule[1],rule[2]);
  for(const path of root.querySelectorAll('path')){
    const node=V('path',{d:path.getAttribute('d'),'data-handle':path.dataset.handle});
    for(const entry of (styles.get(path.getAttribute('class'))||'').split(';')){
      const [name,value]=entry.split(':').map(s=>s.trim());
      if(['stroke','stroke-width','stroke-opacity','fill','fill-opacity'].includes(name)&&/^(none|#[a-f0-9]{6}|[0-9.]+)$/i.test(value))node.setAttribute(name,value);
    }
    node.setAttribute('fill-rule','evenodd');
    if(hidden.has(node.dataset.handle)&&!$('cad-hidden').checked)node.style.display='none';
    node.style.pointerEvents=drawing.labels[node.dataset.handle]?'visiblePainted':'none';
    nested.append(node);
  }
  canvas.replaceChildren(nested);fitCad();
  $('cad-info').textContent='Select a block or text';
  $('cad-search').value='';searchCad();
}
$('open-cad').onclick=()=>{
  const sheet=$('drawing-filter').value;
  if(D.sheets.some(s=>s.id===sheet&&s.cad))$('cad-sheet').value=sheet;
  viewer.showModal();loadCad();
};
$('cad-sheet').onchange=loadCad;
$('cad-hidden').onchange=()=>{for(const path of canvas.querySelectorAll('path'))if(hidden.has(path.dataset.handle))path.style.display=$('cad-hidden').checked?'':'none';searchCad()};
$('cad-search').oninput=searchCad;
$('cad-close').onclick=()=>viewer.close();
$('cad-fit').onclick=fitCad;
$('cad-plus').onclick=()=>zoomCad(.5);
$('cad-minus').onclick=()=>zoomCad(2);
canvas.onwheel=e=>{
  e.preventDefault();
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(canvas.getScreenCTM().inverse());
  zoomCad(e.deltaY<0?.8:1.25,[p.x,p.y]);
};
canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY,...view];canvas.setPointerCapture(e.pointerId)};
canvas.onpointermove=e=>{
  if(!drag)return;
  const scale=canvas.getScreenCTM().a;
  view[0]=drag[2]-(e.clientX-drag[0])/scale;
  view[1]=drag[3]-(e.clientY-drag[1])/scale;showView();
};
canvas.onpointerup=e=>{
  if(!drag)return;
  const click=Math.hypot(e.clientX-drag[0],e.clientY-drag[1])<4;
  drag=null;
  if(click&&placing){
    const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(canvas.getScreenCTM().inverse());
    Object.defineProperty(rule.ports,placing,{value:localPoint(point.x,-point.y),enumerable:true,configurable:true});
    placing=false;$('port-name').value='';showSymbol();return;
  }
  const handles=document.elementsFromPoint(e.clientX,e.clientY).map(p=>p.dataset.handle).filter(h=>drawing.labels[h]);
  const handle=handles.find(h=>drawing.labels[h][0]!=='INSERT')||handles[0];
  if(click&&drawing.labels[handle])selectCad(handle,false);
};
$('review-sheet').onclick=()=>{const sheet=$('drawing-filter').value;if(!sheet){status('Select a drawing first.');return}window.open('/sheet-review?sheet='+encodeURIComponent(sheet),'_blank','noopener')};
$('import-sheet-review').onclick=()=>{if(savedProject||actions.length){status('Save or discard pending link actions, then reopen the project.');return}importKind='sheet';$('file').click()};
function renderLinks(){
  const links=checkLinks(actions),used=new Set(links.flatMap(l=>[key(l.out),key(l.in)]));
  overview(links);drawSheets($('drawings'),links);
  $('candidates').replaceChildren();for(const c of D.candidates){if(used.has(key(c.out))||used.has(key(c.in)))continue;const div=E('div');div.className='candidate';div.append(E('span',c.out.sheet+' → '+c.in.sheet+' · '+c.code+(c.ambiguous?' · ambiguous':'')));const b=E('button','Select');b.onclick=()=>{$('out').value=key(c.out);$('in').value=key(c.in);renderLinks()};div.append(b);$('candidates').append(div)}
  if(!$('candidates').children.length)$('candidates').append(E('p','No unused exact matches. Manual review remains available.'));
  $('link-list').replaceChildren();for(const l of links){const d=E('div');d.className='link';d.append(E('span',l.out.sheet+' / '+l.out.item+' → '+l.in.sheet+' / '+l.in.item+(l.proposed?' · proposed':'')));const b=E('button','Unlink');b.onclick=()=>{try{const note=$('note').value;const next=[...actions,{kind:'disconnect',id:l.id,note}];checkLinks(next);actions=next;renderLinks();status('Disconnection proposed.')}catch(e){status(e.message)}};d.append(b);$('link-list').append(d)}
  $('undo-link').disabled=!actions.length;$('apply-links').hidden=!D.session;if(!D.session)$('apply-links').disabled=true;
  if(!D.session)$('link-validation').textContent=actions.length?actions.length+' proposed action(s). Local checks passed; backend validation is required.':'No pending link actions.';
  else validateLinkProposal();
  $('metrics').replaceChildren();for(const [n,v] of [['Drawings',D.report.sheets],['Objects',D.report.items],['Physical pipes',D.report.physical_edges],['Reviewed links',D.links.length],['Proposed actions',actions.length]]){const m=E('div');m.className='metric';m.append(E('strong',v),E('span',n));$('metrics').append(m)}
}
$('add-link').onclick=()=>{try{const [a,b]=selected();if(!a||!b)throw Error('Select both connectors.');const next=[...actions,{kind:'connect',id:'review-'+Date.now()+'-'+(++serial),out:ref(a),in:ref(b),note:$('note').value}];checkLinks(next);actions=next;renderLinks();status('Link proposed; original project unchanged.')}catch(e){status(e.message)}};
$('undo-link').onclick=()=>{actions.pop();renderLinks();status('Last action removed.')};$('out').onchange=renderLinks;$('in').onchange=renderLinks;
$('export-links').onclick=()=>download('project-link-proposal.json',patch());
function validateLinkProposal(){
  const snapshot=patch(),k=JSON.stringify(snapshot);
  if(k===linkValidationKey)return;
  linkValidationKey=k;const seq=++linkValidationSequence;
  $('apply-links').disabled=true;
  const box=$('link-validation');box.className='notice';
  if(!actions.length){box.textContent='No pending link actions.';return}
  box.textContent='Validating project link proposal…';
  request('/validate-links',snapshot).then(r=>{if(seq!==linkValidationSequence)return;box.textContent='Structural validation passed · '+r.links+' reviewed link(s) in the proposed draft. '+(r.findings?.length??0)+' remaining findings. Native XML validation is a separate export.';box.className='notice success';$('apply-links').disabled=savedProject||applyingLinks}).catch(e=>{if(seq!==linkValidationSequence)return;box.textContent='Validation refused: '+e.message;$('apply-links').disabled=true});
}
async function request(path,data){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Review-Token':D.session.token},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw Error(j.error||'Request refused');return j.result}
$('apply-links').onclick=async()=>{if(savedProject||applyingLinks||$('apply-links').disabled)return;const snapshot=patch();applyingLinks=true;$('apply-links').disabled=true;try{const result=await request('/apply-links',snapshot);savedProject=true;status('New draft saved. Reopen it for further review.');$('link-validation').textContent='New project revision '+result.revision+' saved with '+result.links+' reviewed link(s).';$('link-validation').className='notice success'}catch(e){status(e.message);$('apply-links').disabled=false}finally{applyingLinks=false;if(savedProject)$('apply-links').disabled=true}};
function current(){return matrix.sequences[seqIndex]}
function checkMatrix(m){
  if(m.format!==D.matrix.format||m.schema_version!==1||m.project_sha256!==D.report.sha256||!Array.isArray(m.sequences))throw Error('Matrix does not match project revision.');
  const ids=new Set();
  for(const s of m.sequences){if(!s.id?.trim()||!s.name?.trim()||ids.has(s.id)||!Array.isArray(s.steps)||!s.steps.length)throw Error('Each sequence needs a unique ID, name and at least one step.');ids.add(s.id);const nums=new Set();
    for(const st of s.steps){if(!Number.isInteger(st.number)||!st.name?.trim()||nums.has(st.number)||!Array.isArray(st.activations))throw Error('Invalid or duplicate step.');nums.add(st.number);const seen=new Set();
      for(const a of st.activations){const k=objKey(a),o=objects.find(o=>objKey(o)===k);if(!o||seen.has(k)||typeof a.active!=='boolean'||(a.state!=null&&!o.states.includes(a.state)))throw Error('Unknown or conflicting activation row.');seen.add(k)}
    }
  }return true
}
function markMatrixDirty(){
  invalidateRoute();clearReplay();$('check-results').replaceChildren();$('isolation-results').replaceChildren();
  $('matrix-validation').textContent='Unsaved matrix changes. Export or validate in local server mode.';$('matrix-validation').className='notice';
}
function editMatrix(){renderMatrix();renderRouteOptions();renderChecks();renderFeedback();renderIsolation();markMatrixDirty()}
function renderMatrix(){
  $('sequence').replaceChildren();for(const [i,s] of matrix.sequences.entries())option($('sequence'),String(i),s.id+' · '+s.name);$('sequence').value=String(seqIndex);
  const s=current();$('matrix-table').replaceChildren();$('save-matrix').hidden=!D.session;$('save-matrix').disabled=savedMatrix;
  $('add-step').disabled=!s;$('remove-sequence').disabled=!s;
  if(!s){$('matrix-table').append(E('p','Add a sequence to begin.'));return}
  const info=E('div');info.className='row';info.append(E('span','Step tag:'));const tag=E('input');tag.value=s.step_tag||'';tag.placeholder='External step tag (optional)';tag.oninput=()=>{s.step_tag=tag.value||null;markMatrixDirty()};info.append(tag);$('matrix-table').append(info);
  const table=E('table'),head=E('tr');head.append(E('th','Object / drawing'));
  for(const st of s.steps){const th=E('th',st.number+' · '+st.name);const b=E('button','Remove');b.className='small danger';b.onclick=()=>{s.steps=s.steps.filter(x=>x!==st);editMatrix()};th.append(E('br'),b);head.append(th)}table.append(head);
  const q=$('object-filter').value.toLowerCase();
  const candidates=objects.filter(o=>o.category!=='connector'&&(o.sheet+' '+o.id+' '+(o.tag||'')).toLowerCase().includes(q));
  for(const o of candidates){const tr=E('tr');tr.append(E('td',(o.tag||o.id)+' · '+o.sheet+' / '+o.id));
    for(const st of s.steps){const td=E('td'),a=st.activations.find(a=>objKey(a)===objKey(o));
      if(!a){const b=E('button','Assign');b.className='small';b.onclick=()=>{st.activations.push({sheet:o.sheet,item:o.id,active:false,state:null});editMatrix()};td.append(b)}
      else{td.className=a.active?'cell-on':'cell-off';const active=E('input');active.type='checkbox';active.checked=a.active;active.setAttribute('aria-label','Active '+o.id+' step '+st.number);active.onchange=()=>{a.active=active.checked;editMatrix()};const l=E('label',' Active');l.prepend(active);td.append(l);const sel=E('select');sel.setAttribute('aria-label','Port state '+o.id+' step '+st.number);option(sel,'','Unknown state');for(const st of o.states)option(sel,st,st);sel.value=a.state||'';sel.onchange=()=>{a.state=sel.value||null;editMatrix()};td.append(sel);const condition=E('input');condition.type='text';condition.value=a.condition||'';condition.placeholder='Optional condition';condition.oninput=()=>{a.condition=condition.value||null;markMatrixDirty()};td.append(condition);const command=E('input');command.type='text';command.value=a.command_tag||'';command.placeholder='External command tag';command.oninput=()=>{a.command_tag=command.value||null;markMatrixDirty()};td.append(command);const b=E('button','Clear');b.className='small';b.onclick=()=>{st.activations=st.activations.filter(x=>x!==a);editMatrix()};td.append(b)}
      tr.append(td)}table.append(tr)}
  $('matrix-table').append(table)
}
$('sequence').onchange=()=>{seqIndex=Number($('sequence').value);renderMatrix()};
$('add-sequence').onclick=()=>{const id=$('sequence-id').value.trim(),name=$('sequence-name').value.trim();if(!id||!name||matrix.sequences.some(s=>s.id===id)){status('Enter a unique sequence ID and name.');return}matrix.sequences.push({id,name,step_tag:$('step-tag').value.trim()||null,steps:[]});seqIndex=matrix.sequences.length-1;editMatrix()};
$('add-step').onclick=()=>{const s=current(),n=Number($('step-number').value),name=$('step-name').value.trim();if(!$('step-number').value||!Number.isInteger(n)||!name||s.steps.some(x=>x.number===n)){status('Enter a unique integer step and name.');return}s.steps.push({number:n,name,activations:[]});s.steps.sort((a,b)=>a.number-b.number);editMatrix()};
$('remove-sequence').onclick=()=>{matrix.sequences.splice(seqIndex,1);seqIndex=Math.max(0,seqIndex-1);editMatrix()};$('object-filter').oninput=renderMatrix;
$('export-matrix').onclick=()=>{try{checkMatrix(matrix);download('activation-matrix.json',matrix);status('Matrix exported.')}catch(e){status(e.message)}};
$('save-matrix').onclick=async()=>{try{checkMatrix(matrix);$('save-matrix').disabled=true;const r=await request('/save-matrix',matrix);savedMatrix=true;$('matrix-validation').textContent='Saved '+r.sequences+' sequence(s), '+r.steps+' step(s) for base revision '+D.report.revision+'.';$('matrix-validation').className='notice success'}catch(e){status(e.message);$('save-matrix').disabled=false}};
function stepOptions(id){
  const sel=$(id),old=new Set([...sel.selectedOptions].map(o=>o.value));sel.replaceChildren();
  for(const s of matrix.sequences){const group=E('optgroup');group.label=s.id+' · '+s.name;for(const st of s.steps)option(group,JSON.stringify({sequence:s.id,step:st.number}),st.number+' · '+st.name);sel.append(group)}
  for(const o of sel.options)o.selected=old.has(o.value);
}
function selectedSteps(id){
  const values=[...$(id).selectedOptions].map(o=>JSON.parse(o.value));if(new Set(values.map(v=>v.sequence)).size!==values.length)throw Error('Select at most one step per sequence.');return values;
}
function renderRouteOptions(){for(const id of ['route-step','isolation-step'])stepOptions(id)}
function routePorts(){
  const endMedium=$('end-medium').value;
  $('add-check').disabled=!!endMedium;
  $('select-coverage').disabled=!!endMedium;
  for(const id of ['route-start','route-end']){const sel=$(id),old=sel.value;sel.replaceChildren();for(const p of ports.filter(p=>p.medium===((id==='route-end'&&endMedium)||$('route-medium').value)))option(sel,key(p),label(p));if([...sel.options].some(o=>o.value===old))sel.value=old}renderRouteOptions()}
let lastRoute=null,checkIndex=0,lastLogs=null,routeEpoch=0;
function invalidateRoute(){routeEpoch++;lastRoute=null;$('route-result').textContent='Trace the current selection to calculate coverage.';$('route-result').className='notice';$('route-path').replaceChildren();$('route-variant').replaceChildren();option($('route-variant'),'','All available routes');if(!$('route-page').hidden){overview(D.links,'route-overview',new Set());drawSheets($('route-drawings'),D.links)}}

function showRoute(r){
  lastRoute=r;const coverage=r.route_edges||r.path||[],complete=r.route_list_complete!==false;
  $('route-result').textContent=r.found?'Connected: '+(r.route_count??(complete?(r.routes?.length??1):'at least '+(r.routes_listed??0)))+' route(s), '+coverage.length+' physical edges. '+(r.has_alternatives?'Parallel routes detected. ':'')+(complete?'':'Individual listing limited; edge coverage complete. ')+'Not actual flow.':'No connected source-to-destination path.';
  $('route-result').className='notice'+(r.found&&r.status!=='fail'?' success':'');if(r.rule_id)$('route-result').textContent='Forbidden connection · '+r.status.toUpperCase()+' · '+r.name;
  $('route-variant').replaceChildren();option($('route-variant'),'','All available routes');
  for(const [i,p] of (r.routes||[]).entries())option($('route-variant'),String(i),'Route '+(i+1)+' · '+p.length+' segments');
  paintRoute();
}
function paintRoute(){
  if(!lastRoute)return;
  const r=lastRoute,v=$('route-variant').value,coverage=r.route_edges||r.path||[];
  const path=v===''?coverage:r.routes[Number(v)];
  const outside=$('show-outside').checked?(r.reachable_outside_route||[]):[];
  overview(D.links,'route-overview',new Set(path.filter(e=>e.kind==='offpage').map(e=>e.id)));
  const groups=v===''?(r.route_internal_groups||[]):path.filter(e=>e.kind==='internal').map(e=>({sheet:e.sheet,item:e.item,ports:[e.from.port,e.to.port]}));
  drawSheets($('route-drawings'),D.links,path,outside,groups,r.active_objects||[],Boolean(r.rule_id&&r.found));
  $('route-path').replaceChildren();
  $('route-path').append(E('p',r.rule_id?'Red: forbidden connected corridor. Not measured flow.':'Green: selected route coverage. Orange dashed: reachable outside destination routes. Blue: expected active object.'));
  for(const s of r.selected_steps||[])$('route-path').append(E('p','Selected: '+s.sequence+' / '+s.step));
  for(const a of r.active_objects||[])$('route-path').append(E('p','Active: '+a.sheet+' / '+a.item+' · '+(a.state??'Unknown state')));
  for(const e of path)$('route-path').append(E('p',e.kind+' · '+label(e.from)+' → '+label(e.to)+' · '+(e.id||e.item||'')));
  if(outside.length)$('route-path').append(E('p',outside.length+' reachable physical edge(s) outside destination routes.'));
  for(const w of r.warnings||[])$('route-path').append(E('p',w.code+' · '+w.sheet+' / '+w.item));
}
$('route-variant').onchange=paintRoute;$('show-outside').onchange=paintRoute;
$('trace').onclick=async()=>{if(!D.session){status('Start serve-project to calculate routes.');return}try{const start=ports.find(p=>key(p)===$('route-start').value),end=ports.find(p=>key(p)===$('route-end').value),steps=selectedSteps('route-step');const epoch=++routeEpoch;const r=await request('/route',{start:ref(start),end:ref(end),medium:$('route-medium').value,end_medium:$('end-medium').value||undefined,matrix:steps.length?matrix:null,selected:steps});if(epoch===routeEpoch)showRoute(r)}catch(e){status(e.message)}};

function edgeRef(e){return e.kind==='pipe'?{kind:'pipe',sheet:e.sheet,id:e.id}:{kind:'offpage',id:e.id}}
function edgeKey(e){return JSON.stringify(e.kind==='pipe'?['pipe',e.sheet,e.id]:['offpage',e.id])}
function checks(){return matrix.route_checks||(matrix.route_checks=[])}
function currentCheck(){return checks()[checkIndex]}
function reviewChanged(kind){$(kind==='isolation'?'isolation-results':'check-results').replaceChildren();$('matrix-validation').textContent='Unsaved review changes. Export or save explicitly.';$('matrix-validation').className='notice'}
function renderChecks(){
  $('check-select').replaceChildren();for(const [i,c] of checks().entries())option($('check-select'),String(i),c.name);$('check-select').value=String(checkIndex);
  const c=currentCheck();$('check-config').hidden=!c;$('remove-check').disabled=!c;
  if(!c)return;
  $('check-endpoints').textContent=label(c.start)+' → '+label(c.end)+' · '+c.medium;
  const pool=D.sheets.flatMap(s=>s.edges.filter(e=>e.medium===c.medium).map(e=>({kind:'pipe',sheet:s.id,id:e.id}))).concat(D.links.filter(l=>ports.some(p=>key(p)===key(l.out)&&p.medium===c.medium)).map(l=>({kind:'offpage',id:l.id})));
  $('check-edges').replaceChildren();for(const e of pool)option($('check-edges'),JSON.stringify(e),e.kind==='pipe'?e.sheet+' / '+e.id:'Link '+e.id);
  $('check-legs').replaceChildren();$('check-legs').append(E('p','Common edges: '+(c.common_edges||[]).map(e=>e.id).join(', ')));
  for(const l of c.legs){const row=E('div');row.className='row';row.append(E('span',l.name+': '+l.edges.map(e=>e.id).join(', ')));const b=E('button','Remove');b.className='small danger';b.onclick=()=>{c.legs=c.legs.filter(x=>x!==l);c.cases=c.cases.filter(x=>!x.expected_legs.includes(l.id));reviewChanged('route');renderChecks()};row.append(b);$('check-legs').append(row)}
  stepOptions('case-step');
  $('case-legs').replaceChildren();for(const l of c.legs)option($('case-legs'),l.id,l.name);
  $('check-cases').replaceChildren();for(const ca of c.cases){const row=E('div');row.className='row';row.append(E('span',ca.id+' · '+ca.selected_steps.map(x=>x.sequence+'/'+x.step).join(', ')+' · '+(ca.expected_legs.join(', ')||'Blocked')));const b=E('button','Remove');b.className='small danger';b.onclick=()=>{c.cases=c.cases.filter(x=>x!==ca);reviewChanged('route');renderChecks()};row.append(b);$('check-cases').append(row)}
}
function chosenEdges(){return [...$('check-edges').selectedOptions].map(o=>JSON.parse(o.value))}
$('add-check').onclick=()=>{try{const name=$('check-name').value.trim(),a=ports.find(p=>key(p)===$('route-start').value),b=ports.find(p=>key(p)===$('route-end').value);if(!name||!a||!b||key(a)===key(b))throw Error('Enter a check name and distinct start/end ports.');checks().push({id:'check-'+Date.now()+'-'+(++serial),name,start:ref(a),end:ref(b),medium:$('route-medium').value,common_edges:[],legs:[],cases:[]});checkIndex=checks().length-1;reviewChanged('route');renderChecks();status('Draft check created. Review and assign expected edges.')}catch(e){status(e.message)}};
$('check-select').onchange=()=>{checkIndex=Number($('check-select').value);renderChecks()};$('remove-check').onclick=()=>{checks().splice(checkIndex,1);checkIndex=Math.max(0,checkIndex-1);reviewChanged('route');renderChecks()};
$('select-coverage').onclick=()=>{if(!lastRoute?.start||!lastRoute?.end||lastRoute.rule_id||!currentCheck()||key(lastRoute.start)!==key(currentCheck().start)||key(lastRoute.end)!==key(currentCheck().end)||lastRoute.medium!==currentCheck().medium){status('Trace the selected check endpoints and medium first.');return}const selected=new Set((lastRoute.route_edges||lastRoute.path||[]).filter(e=>e.kind==='pipe'||e.kind==='offpage').map(edgeKey));for(const o of $('check-edges').options)o.selected=selected.has(edgeKey(JSON.parse(o.value)));status('Coverage selected for manual review; not saved automatically.')};
$('save-common').onclick=()=>{const c=currentCheck(),edges=chosenEdges(),reserved=new Set(c.legs.flatMap(l=>l.edges.map(edgeKey)));if(edges.some(e=>reserved.has(edgeKey(e)))){status('Common edges cannot overlap named legs.');return}c.common_edges=edges;reviewChanged('route');renderChecks()};
$('add-leg').onclick=()=>{const c=currentCheck(),name=$('leg-name').value.trim(),edges=chosenEdges(),reserved=new Set([...c.common_edges,...c.legs.flatMap(l=>l.edges)].map(edgeKey));if(!name||!edges.length||edges.some(e=>reserved.has(edgeKey(e)))||c.legs.some(l=>l.name===name)){status('Enter a unique leg name and non-overlapping exclusive edges.');return}c.legs.push({id:'leg-'+(++serial)+'-'+Date.now(),name,edges});reviewChanged('route');renderChecks()};
$('add-case').onclick=()=>{try{const c=currentCheck(),id=$('case-id').value.trim(),steps=selectedSteps('case-step');if(!id||!steps.length||c.cases.some(x=>x.id===id))throw Error('Enter a unique case ID and select one or more sequence steps.');c.cases.push({id,selected_steps:steps,expected_legs:[...$('case-legs').selectedOptions].map(o=>o.value)});reviewChanged('route');renderChecks()}catch(e){status(e.message)}};
$('export-check-matrix').onclick=()=>$('export-matrix').click();
$('run-checks').onclick=async()=>{if(!D.session){status('Start serve-project to run checks.');return}try{checkMatrix(matrix);const signature=JSON.stringify(matrix),r=await request('/route-checks',matrix);if(signature!==JSON.stringify(matrix))return;$('check-results').replaceChildren();$('check-results').append(E('p',r.cases+' cases · '+JSON.stringify(r.counts)));for(const c of r.results){const row=E('div');row.className='candidate';row.append(E('span',c.name+' / '+c.case_id+' · '+c.status.toUpperCase()+' · '+c.missing_edges.length+' missing, '+c.unexpected_edges.length+' unexpected'));const b=E('button','Show coverage');b.onclick=()=>showRoute({...c,path:[],routes:[],route_list_complete:c.route_count!==null});row.append(b);$('check-results').append(row)}}catch(e){status(e.message)}};

function binaryDownload(name,raw,type){const bytes=Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),url=URL.createObjectURL(new Blob([bytes],{type})),a=E('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function localRequired(){if(!D.session)throw Error('Start serve-project to use this feature.')}
$('export-workbook').onclick=async()=>{try{localRequired();checkMatrix(matrix);const r=await request('/workbook-export',matrix);binaryDownload('activation-matrix.xlsx',r.workbook,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');status('Workbook exported; Review and Project sheets must remain intact.')}catch(e){status(e.message)}};
$('import-workbook').onclick=()=>{try{localRequired();$('workbook-file').click()}catch(e){status(e.message)}};
$('workbook-file').onchange=async()=>{try{localRequired();const f=$('workbook-file').files[0];if(!f)return;if(!f.name.toLowerCase().endsWith('.xlsx')||f.size>2*1024*1024)throw Error('Choose an XLSX workbook up to 2 MiB.');const bytes=new Uint8Array(await f.arrayBuffer());let raw='';for(let i=0;i<bytes.length;i+=32768)raw+=String.fromCharCode(...bytes.subarray(i,i+32768));const r=await request('/workbook-import',{workbook:btoa(raw)});checkMatrix(r.matrix);matrix=r.matrix;seqIndex=0;editMatrix();status('Workbook imported into the unsaved draft. Review and save explicitly.')}catch(e){status(e.message)}finally{$('workbook-file').value=''}};
function feedbackMappings(){return matrix.feedback_mappings||(matrix.feedback_mappings=[])}
function feedbackObjects(){return objects.filter(o=>o.states.some(x=>x!=='always'&&x!=='altijd'))}
function renderFeedbackFields(){
  const o=feedbackObjects().find(o=>objKey(o)===$('feedback-object').value),box=$('feedback-fields');box.replaceChildren();$('save-feedback').disabled=!o;$('remove-feedback').disabled=!o;if(!o)return;
  const m=feedbackMappings().find(m=>objKey(m)===objKey(o));for(const state of o.states.filter(x=>x!=='always'&&x!=='altijd')){const l=E('label',state+' feedback '),i=E('input');i.dataset.state=state;i.placeholder='Boolean feedback tag';i.value=m?.states[state]||'';l.append(i);box.append(l)}
}
function renderFeedback(){
  const sel=$('feedback-object'),old=sel.value;sel.replaceChildren();for(const o of feedbackObjects())option(sel,objKey(o),o.sheet+' / '+(o.tag||o.id));if([...sel.options].some(o=>o.value===old))sel.value=old;
  renderFeedbackFields();$('feedback-list').replaceChildren();for(const m of feedbackMappings())$('feedback-list').append(E('p',m.sheet+' / '+m.item+' · '+Object.entries(m.states).map(([s,t])=>s+': '+t).join(' · ')));
}
$('feedback-object').onchange=renderFeedbackFields;
$('save-feedback').onclick=()=>{try{const o=feedbackObjects().find(o=>objKey(o)===$('feedback-object').value);if(!o)throw Error('Select an object.');const stateRows=[...$('feedback-fields').querySelectorAll('input')].map(i=>[i.dataset.state,i.value.trim()]);if(stateRows.some(([,v])=>!v)||new Set(stateRows.map(([,v])=>v)).size!==stateRows.length)throw Error('Enter one distinct feedback tag for every state.');const next={sheet:o.sheet,item:o.id,states:Object.fromEntries(stateRows)};const duplicateTags=new Set(feedbackMappings().filter(m=>objKey(m)!==objKey(o)).flatMap(m=>Object.values(m.states)));for(const s of matrix.sequences){duplicateTags.add(s.step_tag);for(const st of s.steps)for(const a of st.activations)duplicateTags.add(a.command_tag)}if(stateRows.some(([,v])=>duplicateTags.has(v)))throw Error('Feedback cannot reuse another feedback, step or command tag.');matrix.feedback_mappings=feedbackMappings().filter(m=>objKey(m)!==objKey(o)).concat(next);editMatrix();status('Draft feedback mapping updated.')}catch(e){status(e.message)}};
$('remove-feedback').onclick=()=>{matrix.feedback_mappings=feedbackMappings().filter(m=>objKey(m)!==$('feedback-object').value);editMatrix()};
function isolationRules(){return matrix.isolation_checks||(matrix.isolation_checks=[])}
function renderIsolation(){
  const box=$('isolation-list');box.replaceChildren();for(const rule of isolationRules()){const row=E('div');row.className='candidate';row.append(E('span',rule.name+' · '+label(rule.start)+' ↔ '+label(rule.end)));const remove=E('button','Remove rule');remove.className='danger small';remove.onclick=()=>{matrix.isolation_checks=isolationRules().filter(r=>r!==rule);reviewChanged('isolation');renderIsolation()};row.append(remove);box.append(row);for(const c of rule.cases){const cr=E('div');cr.className='row';cr.append(E('span',c.selected_steps.map(s=>s.sequence+'/'+s.step).join(' + ')));const b=E('button','Remove case');b.className='small';b.onclick=()=>{rule.cases=rule.cases.filter(x=>x!==c);if(!rule.cases.length)matrix.isolation_checks=isolationRules().filter(r=>r!==rule);reviewChanged('isolation');renderIsolation()};cr.append(b);box.append(cr)}}
}
$('add-isolation').onclick=()=>{try{const name=$('isolation-name').value.trim(),a=ports.find(p=>key(p)===$('isolation-start').value),b=ports.find(p=>key(p)===$('isolation-end').value),steps=selectedSteps('isolation-step');if(!name||!a||!b||key(a)===key(b)||!steps.length)throw Error('Enter a rule name, two distinct endpoints and selected steps.');let rule=isolationRules().find(r=>r.name===name&&key(r.start)===key(a)&&key(r.end)===key(b));if(!rule){rule={id:'isolation-'+Date.now()+'-'+(++serial),name,start:ref(a),end:ref(b),cases:[]};isolationRules().push(rule)}const signature=JSON.stringify(steps);if(rule.cases.some(c=>JSON.stringify(c.selected_steps)===signature))throw Error('This operating case already exists.');rule.cases.push({id:'case-'+(++serial)+'-'+Date.now(),selected_steps:steps});reviewChanged('isolation');renderIsolation();status('Forbidden connection check added to the draft.')}catch(e){status(e.message)}};
$('run-isolation').onclick=async()=>{try{localRequired();checkMatrix(matrix);const signature=JSON.stringify(matrix),r=await request('/isolation-checks',matrix);if(signature!==JSON.stringify(matrix))return;const box=$('isolation-results');box.replaceChildren(E('p',r.cases+' cases · '+JSON.stringify(r.counts)+' · Not a safety assessment.'));for(const c of r.results){const row=E('div');row.className='candidate';row.append(E('span',c.name+' · '+c.selected_steps.map(s=>s.sequence+'/'+s.step).join(' + ')+' · '+c.status.toUpperCase()));const b=E('button','Show evidence');b.onclick=()=>showRoute({...c,routes:[],routes_listed:0});row.append(b);box.append(row)}}catch(e){status(e.message)}};
for(const id of ['isolation-start','isolation-end'])for(const p of ports.filter(p=>p.medium!=='signal'))option($(id),key(p),label(p)+' · '+p.medium);
let replayReport=null,historyMode='history',replayEpoch=0;
function clearReplay(){replayEpoch++;replayReport=null;$('replay-controls').hidden=true;$('replay-details').replaceChildren();$('replay-status').textContent='No current offline report. Load a snapshot or history.'}
function replayPorts(){for(const id of ['replay-start','replay-end']){const sel=$(id),old=sel.value;sel.replaceChildren();for(const p of ports.filter(p=>p.medium===$('replay-medium').value))option(sel,key(p),label(p));if([...sel.options].some(o=>o.value===old))sel.value=old}clearReplay()}
for(const m of colors.keys())if(m!=='signal')option($('replay-medium'),m,m);
$('replay-medium').onchange=replayPorts;$('replay-start').onchange=clearReplay;$('replay-end').onchange=clearReplay;
function comparisonDetails(frame){
  const box=$('replay-details');box.replaceChildren();box.append(E('p','Step selection: '+(frame.selected_steps||[]).map(s=>s.sequence+'/'+s.step).join(' + ')));
  for(const f of frame.findings||[])box.append(E('p',f.code+' · '+(f.sequence||'')+' '+(f.tag||'')));
  const table=E('table'),head=E('tr');for(const h of ['Drawing / item','Expected state','Feedback state','Feedback status','Command status'])head.append(E('th',h));table.append(head);
  const rows=frame.feedback||[],commands=frame.assignments||[];for(const r of rows){const a=commands.filter(a=>a.sheet===r.sheet&&a.item===r.item);const tr=E('tr');for(const v of [r.sheet+' / '+r.item,r.expected_state??'Unknown',r.observed_state??'Unknown',r.status,a.map(x=>x.status).join(', ')||'—'])tr.append(E('td',v));table.append(tr)}
  for(const a of commands.filter(a=>!rows.some(r=>r.sheet===a.sheet&&r.item===a.item))){const tr=E('tr');for(const v of [a.sheet+' / '+a.item,a.expected_port_state??'Unknown','Unknown','Not mapped',a.status])tr.append(E('td',v));table.append(tr)}box.append(table);
}
function displayFrame(){
  if(!replayReport?.frames)return;const idx=Number($('replay-frame').value),f=replayReport.frames[idx],mode=$('replay-mode').value,r=f[mode];if(!f||!r)return;
  $('frame-status').textContent=(idx+1)+' / '+replayReport.samples+' · '+f.timestamp+' · route '+f.route_status.toUpperCase()+' · '+(r.found?'Connected':'Not connected')+' · '+(mode==='expected_route'?'Expected':'Feedback indicated')+' · '+(r.warnings.length?'Uncertainty present':'No state warnings');
  $('previous-frame').disabled=idx===0;$('next-frame').disabled=idx===replayReport.frames.length-1;
  drawSheets($('replay-drawings'),D.links,r.route_edges||[],r.reachable_outside_route||[],r.route_internal_groups||[],r.active_objects||[]);
  comparisonDetails(f);for(const w of r.warnings||[])$('replay-details').append(E('p',w.code+' · '+(w.sheet||'')+' / '+(w.item||'')));
}
$('replay-frame').oninput=displayFrame;$('replay-mode').onchange=displayFrame;
$('previous-frame').onclick=()=>{$('replay-frame').value=Number($('replay-frame').value)-1;displayFrame()};$('next-frame').onclick=()=>{$('replay-frame').value=Number($('replay-frame').value)+1;displayFrame()};
for(const [id,mode] of [['import-snapshot','snapshot'],['import-history','history']])$(id).onclick=()=>{try{localRequired();historyMode=mode;$('history-file').accept=mode==='snapshot'?'.json':'.csv,.json';$('history-file').click()}catch(e){status(e.message)}};
$('history-file').onchange=async()=>{try{
  localRequired();const f=$('history-file').files[0];if(!f)return;if(f.size>2*1024*1024)throw Error('Choose data up to 2 MiB.');const raw=await f.text(),body={matrix},mode=historyMode;clearReplay();const epoch=replayEpoch;checkMatrix(matrix);
  if(mode==='snapshot'){body.snapshot=JSON.parse(raw);const result=await request('/feedback-compare',body);if(epoch!==replayEpoch)return;replayReport=result;$('replay-status').textContent='Command '+JSON.stringify(replayReport.counts)+' · Feedback '+JSON.stringify(replayReport.feedback_counts);comparisonDetails(replayReport)}
  else{const start=ports.find(p=>key(p)===$('replay-start').value),end=ports.find(p=>key(p)===$('replay-end').value);if(!start||!end||key(start)===key(end))throw Error('Choose distinct replay endpoints.');Object.assign(body,{start:ref(start),end:ref(end),medium:$('replay-medium').value});if(f.name.toLowerCase().endsWith('.csv'))body.csv=raw;else body.history=JSON.parse(raw);const result=await request('/replay',body);if(epoch!==replayEpoch)return;replayReport=result;$('replay-status').textContent=replayReport.samples+' samples · '+JSON.stringify(replayReport.counts);$('replay-frame').max=replayReport.samples-1;$('replay-frame').value=0;$('replay-controls').hidden=false;displayFrame()}
}catch(e){status(e.message)}finally{$('history-file').value=''}};
$('export-replay').onclick=()=>{if(replayReport)download('offline-plc-report.json',replayReport);else status('Load offline data first.')};

$('refresh-logs').onclick=async()=>{if(!D.session){status('Start serve-project to view local logs.');return}try{lastLogs=await request('/logs',{kind:$('log-kind').value,level:$('log-level').value||null,limit:500});$('log-table').replaceChildren();const t=E('table'),h=E('tr');for(const n of ['Timestamp (UTC)','Level','Event','Action','Details'])h.append(E('th',n));t.append(h);for(const r of lastLogs.records){const tr=E('tr');for(const v of [r.timestamp,r.level,r.event,r.action||r.tool||'',JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k])=>!['timestamp','level','event','action','session','stream'].includes(k))))])tr.append(E('td',v));t.append(tr)}$('log-table').append(t);$('log-status').textContent=lastLogs.records.length+' events'+(lastLogs.limited?' · limited recent results':'')+(lastLogs.skipped_invalid_lines?' · invalid lines skipped':'')}catch(e){status(e.message)}};
$('export-logs').onclick=()=>{if(lastLogs)download('dexpi-logs.json',lastLogs);else status('Refresh logs first.')};
$('export-logs-csv').onclick=()=>{if(!lastLogs){status('Refresh logs first.');return}const fields=[...new Set(lastLogs.records.flatMap(Object.keys))],esc=v=>'"'+String(v??'').replace(/^[=+@\-\t\r]/,"'$&").replaceAll('"','""')+'"';const csv=[fields.join(','),...lastLogs.records.map(r=>fields.map(k=>esc(r[k])).join(','))].join('\n');const u=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));const a=E('a');a.href=u;a.download='dexpi-logs.csv';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};

for(const m of colors.keys())if(!['signal','unknown'].includes(m))option($('end-medium'),m,'End: '+m);
$('end-medium').onchange=()=>{routePorts();invalidateRoute()};
for(const m of colors.keys())if(m!=='signal')option($('route-medium'),m,m);$('route-medium').onchange=()=>{routePorts();invalidateRoute()};for(const id of ['route-start','route-end','route-step'])$(id).onchange=invalidateRoute;
for(const kind of ['links','matrix'])$('import-'+kind).onclick=()=>{importKind=kind;$('file').click()};
$('file').onchange=async()=>{try{const p=JSON.parse(await $('file').files[0].text());if(importKind==='links'){if(p.format!==D.patch_format||p.schema_version!==1||p.base_sha256!==D.report.sha256||!Array.isArray(p.actions))throw Error('Proposal does not match project revision.');checkLinks(p.actions);actions=p.actions;renderLinks()}else if(importKind==='sheet'){if(savedProject||actions.length)throw Error('Reopen the project before applying a sheet proposal.');if(!window.confirm('Apply this drawing proposal to a fresh project revision? Existing matrices require review.'))return;const r=await request('/apply-sheet-review',p);savedProject=true;$('apply-links').disabled=true;$('import-sheet-review').disabled=true;status('Project revision '+r.revision+' saved. Reopen it before further review.');return}else{checkMatrix(p);matrix=p;seqIndex=0;editMatrix()}status('Imported '+importKind+' successfully.')}catch(e){status(e.message)}finally{$('file').value=''}};
for(const n of ['links','matrix','route','replay','logs'])$('show-'+n).onclick=()=>{for(const t of ['links','matrix','route','replay','logs']){$(t+'-page').hidden=t!==n;$('show-'+t).classList.toggle('active',t===n)}if(n==='matrix')renderFeedback();if(n==='logs')$('refresh-logs').click();if(n==='route'){renderChecks();routePorts();if(lastRoute)paintRoute();else{overview(D.links,'route-overview',new Set());drawSheets($('route-drawings'),D.links)}}};
$('title').textContent=D.report.project_id+' · Revision '+D.report.revision+' · Draft only';
function renderFindings(){
  const box=$('findings'),filter=$('drawing-filter').value;box.replaceChildren();
  for(const f of D.report.findings){if(filter&&f.sheet&&f.sheet!==filter)continue;const a=E('div',f.code.replaceAll('_',' ')+' · '+(f.sheet||'')+' '+(f.item||f.edge||f.link||f.tag||''));a.className='finding';box.append(a)}
  for(const s of D.sheets){if(filter&&s.id!==filter)continue;for(const f of s.import_findings||[]){const a=E('div','Import evidence · '+s.id+' · '+f.code.replaceAll('_',' ')+' · '+(f.detail||''));a.className='finding';box.append(a)}}
}
renderFindings();
fillSelects();renderLinks();renderMatrix();routePorts();renderFeedback();renderIsolation();replayPorts();

if(location.hash==='#cad' && !$('open-cad').disabled) $('open-cad').click();
