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
  svg.setAttribute('viewBox','0 0 '+w+' '+h);
  const positions=new Map(D.sheets.map((s,i)=>[s.id,[105+(i%3)*215,50+Math.floor(i/3)*110]]));
  for(const l of links){const a=positions.get(l.out.sheet),b=positions.get(l.in.sheet);if(!a||!b)continue;svg.append(V('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:active?(active.has(l.id)?'#16845c':'#b0bec9'):(l.proposed?'#d18a28':'#16845c'),'stroke-width':active&&active.has(l.id)?5:3,'stroke-dasharray':l.proposed?'7 4':''}))}
  for(const s of D.sheets){const [x,y]=positions.get(s.id),r=V('rect',{x:x-83,y:y-30,width:166,height:60,rx:6,fill:'#fff',stroke:'#9eb2c2'});svg.append(r);const t=V('text',{x,y:y-3,'text-anchor':'middle','font-size':14,fill:'#203c52'});t.textContent='P&ID '+s.id;svg.append(t);const sub=V('text',{x,y:y+15,'text-anchor':'middle','font-size':10,fill:'#587387'});sub.textContent=s.items.length+' objects · '+s.edges.length+' connections';svg.append(sub)}
}
function drawSheets(container,links,route=[]){
  container.replaceChildren();const used=new Set(links.flatMap(l=>[key(l.out),key(l.in)])),highlight=new Set(route.filter(r=>r.kind==='pipe').map(r=>JSON.stringify([r.sheet,r.id]))),chosen=new Set(selected().filter(Boolean).map(key));
  for(const s of D.sheets){
    const card=E('div');card.className='sheet';card.append(E('h3','P&ID '+s.id));const svg=V('svg',{'aria-label':'Drawing '+s.id});card.append(svg);container.append(card);
    const pts=s.edges.flatMap(e=>e.points).concat(s.items.flatMap(o=>o.ports.map(p=>p.xy).filter(p=>Array.isArray(p)&&p.length===2)));
    if(!pts.length)continue;
    const minX=Math.min(...pts.map(p=>p[0])),maxX=Math.max(...pts.map(p=>p[0])),minY=Math.min(...pts.map(p=>-p[1])),maxY=Math.max(...pts.map(p=>-p[1]));
    const pad=Math.max(4,Math.max(maxX-minX,maxY-minY)*.08);
    svg.setAttribute('viewBox',[minX-pad,minY-pad,maxX-minX+2*pad,maxY-minY+2*pad].join(' '));
    for(const e of s.edges){if(e.points.length<2)continue;const p=V('polyline',{points:e.points.map(q=>q[0]+','+-q[1]).join(' '),class:'line'+(highlight.has(JSON.stringify([s.id,e.id]))?' highlight':'')});
      if(!highlight.has(JSON.stringify([s.id,e.id])))p.style.stroke=colors.get(e.medium)||'#8596a5';
      const t=V('title',{});t.textContent=e.id+' · '+e.medium;p.append(t);svg.append(p)}
    for(const o of s.items){
      if(o.bb?.length===4){const [x0,y0,x1,y1]=o.bb;svg.append(V('rect',{x:Math.min(x0,x1),y:-Math.max(y0,y1),width:Math.abs(x1-x0),height:Math.abs(y1-y0),fill:'#dbe9ef','fill-opacity':.4,stroke:'#94aab9','stroke-width':.4}));const t=V('text',{x:(x0+x1)/2,y:-Math.max(y0,y1)-1,'text-anchor':'middle',class:'tag'});t.textContent=o.tag||o.id;svg.append(t)}
      const c=connectors.find(c=>c.sheet===s.id&&c.item===o.id);
      if(!c)continue;const p=o.ports.find(p=>p.port===c.port);if(!p?.xy)continue;const marker=V('circle',{cx:p.xy[0],cy:-p.xy[1],r:Math.max(.7,pad*.15),class:'connector'+(used.has(key(c))?' linked':'')+(chosen.has(key(c))?' selected':''),tabindex:'0','aria-label':label(c)});const t=V('title',{});t.textContent=label(c)+' · '+c.direction.toUpperCase();marker.append(t);marker.onclick=()=>selectConnector(c);marker.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectConnector(c)}};svg.append(marker)
    }
  }
}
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
function editMatrix(){renderMatrix();renderRouteOptions();$('matrix-validation').textContent='Unsaved matrix changes. Export or validate in local server mode.';$('matrix-validation').className='notice'}
function renderMatrix(){
  $('sequence').replaceChildren();for(const [i,s] of matrix.sequences.entries())option($('sequence'),String(i),s.id+' · '+s.name);$('sequence').value=String(seqIndex);
  const s=current();$('matrix-table').replaceChildren();$('save-matrix').hidden=!D.session;$('save-matrix').disabled=savedMatrix;
  $('add-step').disabled=!s;$('remove-sequence').disabled=!s;
  if(!s){$('matrix-table').append(E('p','Add a sequence to begin.'));return}
  const info=E('div');info.className='row';info.append(E('span','Step tag:'));const tag=E('input');tag.value=s.step_tag||'';tag.placeholder='External step tag (optional)';tag.oninput=()=>{s.step_tag=tag.value||null};info.append(tag);$('matrix-table').append(info);
  const table=E('table'),head=E('tr');head.append(E('th','Object / drawing'));
  for(const st of s.steps){const th=E('th',st.number+' · '+st.name);const b=E('button','Remove');b.className='small danger';b.onclick=()=>{s.steps=s.steps.filter(x=>x!==st);editMatrix()};th.append(E('br'),b);head.append(th)}table.append(head);
  const q=$('object-filter').value.toLowerCase();
  const candidates=objects.filter(o=>o.category!=='connector'&&(o.sheet+' '+o.id+' '+(o.tag||'')).toLowerCase().includes(q));
  for(const o of candidates){const tr=E('tr');tr.append(E('td',(o.tag||o.id)+' · '+o.sheet+' / '+o.id));
    for(const st of s.steps){const td=E('td'),a=st.activations.find(a=>objKey(a)===objKey(o));
      if(!a){const b=E('button','Assign');b.className='small';b.onclick=()=>{st.activations.push({sheet:o.sheet,item:o.id,active:false,state:null});editMatrix()};td.append(b)}
      else{td.className=a.active?'cell-on':'cell-off';const active=E('input');active.type='checkbox';active.checked=a.active;active.setAttribute('aria-label','Active '+o.id+' step '+st.number);active.onchange=()=>{a.active=active.checked;editMatrix()};const l=E('label',' Active');l.prepend(active);td.append(l);const sel=E('select');sel.setAttribute('aria-label','Port state '+o.id+' step '+st.number);option(sel,'','Unknown state');for(const st of o.states)option(sel,st,st);sel.value=a.state||'';sel.onchange=()=>{a.state=sel.value||null;editMatrix()};td.append(sel);const condition=E('input');condition.type='text';condition.value=a.condition||'';condition.placeholder='Optional condition';condition.oninput=()=>{a.condition=condition.value||null};td.append(condition);const command=E('input');command.type='text';command.value=a.command_tag||'';command.placeholder='External command tag';command.oninput=()=>{a.command_tag=command.value||null};td.append(command);const b=E('button','Clear');b.className='small';b.onclick=()=>{st.activations=st.activations.filter(x=>x!==a);editMatrix()};td.append(b)}
      tr.append(td)}table.append(tr)}
  $('matrix-table').append(table)
}
$('sequence').onchange=()=>{seqIndex=Number($('sequence').value);renderMatrix()};
$('add-sequence').onclick=()=>{const id=$('sequence-id').value.trim(),name=$('sequence-name').value.trim();if(!id||!name||matrix.sequences.some(s=>s.id===id)){status('Enter a unique sequence ID and name.');return}matrix.sequences.push({id,name,step_tag:$('step-tag').value.trim()||null,steps:[]});seqIndex=matrix.sequences.length-1;editMatrix()};
$('add-step').onclick=()=>{const s=current(),n=Number($('step-number').value),name=$('step-name').value.trim();if(!$('step-number').value||!Number.isInteger(n)||!name||s.steps.some(x=>x.number===n)){status('Enter a unique integer step and name.');return}s.steps.push({number:n,name,activations:[]});s.steps.sort((a,b)=>a.number-b.number);editMatrix()};
$('remove-sequence').onclick=()=>{matrix.sequences.splice(seqIndex,1);seqIndex=Math.max(0,seqIndex-1);editMatrix()};$('object-filter').oninput=renderMatrix;
$('export-matrix').onclick=()=>{try{checkMatrix(matrix);download('activation-matrix.json',matrix);status('Matrix exported.')}catch(e){status(e.message)}};
$('save-matrix').onclick=async()=>{try{checkMatrix(matrix);$('save-matrix').disabled=true;const r=await request('/save-matrix',matrix);savedMatrix=true;$('matrix-validation').textContent='Saved '+r.sequences+' sequence(s), '+r.steps+' step(s) for base revision '+D.report.revision+'.';$('matrix-validation').className='notice success'}catch(e){status(e.message);$('save-matrix').disabled=false}};
function renderRouteOptions(){
  const old=$('route-step').value;$('route-step').replaceChildren();option($('route-step'),'','Structural only');
  for(const s of matrix.sequences)for(const st of s.steps)option($('route-step'),JSON.stringify({sequence:s.id,step:st.number}),s.id+' / '+st.number+' · '+st.name);$('route-step').value=old;
}
function routePorts(){for(const id of ['route-start','route-end']){const sel=$(id),old=sel.value;sel.replaceChildren();for(const p of ports.filter(p=>p.medium===$('route-medium').value))option(sel,key(p),label(p));if([...sel.options].some(o=>o.value===old))sel.value=old}renderRouteOptions()}
$('trace').onclick=async()=>{if(!D.session){status('Start serve-project to calculate routes.');return}try{const start=ports.find(p=>key(p)===$('route-start').value),end=ports.find(p=>key(p)===$('route-end').value),step=$('route-step').value;const r=await request('/route',{start:ref(start),end:ref(end),medium:$('route-medium').value,matrix:step?matrix:null,selected:step?[JSON.parse(step)]:[]});$('route-result').textContent=r.found?'Expected connectivity path found: '+r.path.length+' segments. Not actual flow.':'No connected path for these conditions.';$('route-result').className='notice'+(r.found?' success':'');overview(D.links,'route-overview',new Set(r.path.filter(e=>e.kind==='offpage').map(e=>e.id)));drawSheets($('route-drawings'),D.links,r.path);$('route-path').replaceChildren();for(const e of r.path)$('route-path').append(E('p',e.kind+' · '+label(e.from)+' → '+label(e.to)));for(const w of r.warnings)$('route-path').append(E('p',w.code+' · '+w.sheet+' / '+w.item))}catch(e){status(e.message)}};
for(const m of colors.keys())if(m!=='signal')option($('route-medium'),m,m);$('route-medium').onchange=routePorts;
for(const kind of ['links','matrix'])$('import-'+kind).onclick=()=>{importKind=kind;$('file').click()};
$('file').onchange=async()=>{try{const p=JSON.parse(await $('file').files[0].text());if(importKind==='links'){if(p.format!==D.patch_format||p.schema_version!==1||p.base_sha256!==D.report.sha256||!Array.isArray(p.actions))throw Error('Proposal does not match project revision.');checkLinks(p.actions);actions=p.actions;renderLinks()}else{checkMatrix(p);matrix=p;seqIndex=0;editMatrix()}status('Imported '+importKind+' successfully.')}catch(e){status(e.message)}finally{$('file').value=''}};
for(const n of ['links','matrix','route'])$('show-'+n).onclick=()=>{for(const t of ['links','matrix','route']){$(t+'-page').hidden=t!==n;$('show-'+t).classList.toggle('active',t===n)}if(n==='route'){routePorts();overview(D.links,'route-overview',new Set());drawSheets($('route-drawings'),D.links)}};
$('title').textContent=D.report.project_id+' · Revision '+D.report.revision+' · Draft only';
for(const f of D.report.findings){const a=E('div',f.code.replaceAll('_',' ')+' · '+(f.sheet||'')+' '+(f.item||f.edge||f.link||f.tag||''));a.className='finding';$('findings').append(a)}
fillSelects();renderLinks();renderMatrix();routePorts();
