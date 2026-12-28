const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
const dir='src/dexpi_engineering/';
const a={sheet:'A',item:'OPC',port:'P',direction:'out',medium:'product',code:'DEMO',usable:true};
const b={...a,sheet:'B',direction:'in'};
const data={report:{project_id:'FICTIONAL',revision:1,sha256:'demo',sheets:2,items:3,physical_edges:2,connectors:[a,b],findings:[]},
  sheets:[{id:'A',items:[{id:'OPC',category:'connector',ports:[{port:'P',medium:'product',xy:[20,0]}],states:[]},
    {id:'VALVE',tag:'YV100100',category:'component',ports:[{port:'L',medium:'product',xy:[0,0]}],states:['open','closed']}],
    edges:[{id:'A1',medium:'product',points:[[0,0],[20,0]]},{id:'A2',medium:'product',points:[[0,0],[10,10],[20,0]]},{id:'SIDE',medium:'product',points:[[0,0],[-10,0]]}]},{id:'B',items:[{id:'OPC',category:'connector',ports:[{port:'P',medium:'product',xy:[0,0]}],states:[]}],edges:[]}],
  candidates:[{out:a,in:b,code:'DEMO',medium:'product',ambiguous:false}],links:[],
  matrix:{format:'dexpi-activation-matrix',schema_version:1,project_sha256:'demo',sequences:[]},patch_format:'dexpi-project-link-review'};
function setup(session=false,sheets=data.sheets){
  const payload={...data,sheets,...(session?{session:{token:'test-token'}}:{})};
  const page=fs.readFileSync(dir+'project_editor.html','utf8').replace('__DATA__',JSON.stringify(payload)).replace('__SCRIPT__',fs.readFileSync(dir+'project_editor.js','utf8'));
  const requests=[];const dom=new JSDOM(page,{runScripts:'dangerously',beforeParse(w){w.fetch=async(path,opt)=>{requests.push({path,body:JSON.parse(opt.body)});return {ok:true,json:async()=>({result:path==='/route'?{found:true,path:[{kind:'pipe',sheet:'A',id:'A1',from:a,to:b}],route_edges:[{kind:'pipe',sheet:'A',id:'A1',from:a,to:b},{kind:'pipe',sheet:'A',id:'A2',from:a,to:b}],routes:[[{kind:'pipe',sheet:'A',id:'A1',from:a,to:b}],[{kind:'pipe',sheet:'A',id:'A2',from:a,to:b}]],route_count:2,route_list_complete:true,has_alternatives:true,reachable_outside_route:[{kind:'pipe',sheet:'A',id:'SIDE',from:a,to:b}],warnings:[]}:path==='/logs'?{records:[{timestamp:'2026-01-01T00:00:00Z',level:'ERROR',event:'fictional_error',action:'route'}]}:path==='/route-checks'?{cases:1,counts:{pass:1},results:[]}:path==='/isolation-checks'?{cases:1,counts:{fail:1},results:[]}:path==='/replay'?{samples:2,counts:{match:1,mismatch:1},frames:[{timestamp:'2026-01-01T00:00:00Z',selected_steps:[],route_status:'match',feedback:[],expected_route:{found:true,route_edges:[{kind:'pipe',sheet:'A',id:'A1'}],warnings:[]},feedback_route:{found:false,route_edges:[],warnings:[]}},{timestamp:'2026-01-01T00:00:01Z',selected_steps:[],route_status:'mismatch',feedback:[],expected_route:{found:true,route_edges:[{kind:'pipe',sheet:'A',id:'A2'}],warnings:[]},feedback_route:{found:false,route_edges:[],warnings:[]}}]}:{revision:2,links:1,sequences:1,steps:1}})}}}});
  const d=dom.window.document;return {q:s=>d.querySelector(s),d,requests,close:()=>dom.window.close()}
}
test('candidate review, reason required, undo, local save',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  assert.equal(d.querySelectorAll('.sheet').length,2);
  q('.candidate button').click();q('#add-link').click();assert.match(q('#status').textContent,/reason required/);
  q('#note').value='Reviewed fictional link';q('#add-link').click();assert.match(q('#link-list').textContent,/proposed/);
  q('#undo-link').click();assert.equal(q('#link-list').children.length,0);
  q('#add-link').click();assert(q('#apply-links').disabled);await new Promise(resolve=>setImmediate(resolve));assert(!q('#apply-links').disabled);await q('#apply-links').onclick();assert(requests.some(r=>r.path==='/validate-links'));assert.equal(requests.at(-1).path,'/apply-links');assert.match(q('#link-validation').textContent,/revision 2 saved/);
 }finally{close()}
});
test('matrix sequence, step, explicit activation and backend save',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  q('#show-matrix').click();q('#sequence-id').value='FILL';q('#sequence-name').value='Filling';q('#step-tag').value='Demo.Step';q('#add-sequence').click();
  q('#step-number').value='20';q('#step-name').value='Transfer';q('#add-step').click();
  [...d.querySelectorAll('#matrix-table button')].find(x=>x.textContent==='Assign').click();
  q('#matrix-table input[type=checkbox]').checked=true;q('#matrix-table input[type=checkbox]').onchange();
  q('#matrix-table select').value='open';q('#matrix-table select').onchange();
  assert(q('.cell-on'));await q('#save-matrix').onclick();
  const r=requests.find(x=>x.path==='/save-matrix');assert.equal(r.body.sequences[0].steps[0].activations[0].state,'open');assert.equal(r.body.sequences[0].step_tag,'Demo.Step');
 }finally{close()}
});
test('route response highlights a pipe and stale import is refused',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  q('#show-route').click();await q('#trace').onclick();assert.equal(requests[0].path,'/route');assert(q('#route-drawings .highlight'));
  q('#show-links').click();q('#import-links').click();Object.defineProperty(q('#file'),'files',{value:[{text:async()=>JSON.stringify({format:data.patch_format,schema_version:1,base_sha256:'wrong',actions:[]})}],configurable:true});
  await q('#file').onchange();assert.match(q('#status').textContent,/does not match project revision/);
 }finally{close()}
});

test('all parallel legs highlighted, variant selection and outside branch',async()=>{
 const {q,d,close}=setup(true);
 try{
  q('#show-route').click();await q('#trace').onclick();
  assert.equal(d.querySelectorAll('#route-drawings .highlight').length,2);
  assert.equal(d.querySelectorAll('#route-drawings .outside').length,1);
  q('#route-variant').value='0';q('#route-variant').onchange();
  assert.equal(d.querySelectorAll('#route-drawings .highlight').length,1);
  q('#show-outside').checked=false;q('#show-outside').onchange();
  assert.equal(d.querySelectorAll('#route-drawings .outside').length,0);
 }finally{close()}
});
test('route-check authoring and log viewer',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  q('#show-matrix').click();q('#sequence-id').value='FILL';q('#sequence-name').value='Filling';q('#add-sequence').click();
  q('#step-number').value='20';q('#step-name').value='Transfer';q('#add-step').click();
  q('#show-route').click();q('#route-end').selectedIndex=1;q('#check-name').value='Transfer paths';q('#add-check').click();
  q('#leg-name').value='Leg 1';q('#check-edges').options[0].selected=true;q('#add-leg').click();
  q('#case-id').value='20';q('#case-step').options[0].selected=true;q('#case-legs').options[0].selected=true;q('#add-case').click();
  await q('#run-checks').onclick();const r=requests.find(x=>x.path==='/route-checks');assert.equal(r.body.route_checks[0].legs[0].name,'Leg 1');assert.equal(r.body.route_checks[0].cases[0].selected_steps[0].step,20);
  q('#show-logs').click();await q('#refresh-logs').onclick();assert.match(q('#log-table').textContent,/fictional_error/);
 }finally{close()}
});
test('simultaneous sequence route and forbidden case selection',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  q('#show-matrix').click();
  for(const [id,n] of [['PROD',10],['CLEAN',20]]){
   q('#sequence-id').value=id;q('#sequence-name').value=id;q('#add-sequence').click();
   q('#step-number').value=String(n);q('#step-name').value='Transfer';q('#add-step').click();
  }
  q('#show-route').click();
  for(const o of q('#route-step').options)o.selected=true;
  await q('#trace').onclick();
  assert.equal(requests.find(r=>r.path==='/route').body.selected.length,2);
  q('#isolation-name').value='Product and CIP';q('#isolation-end').selectedIndex=1;
  for(const o of q('#isolation-step').options)o.selected=true;
  q('#add-isolation').click();await q('#run-isolation').onclick();
  const r=requests.find(r=>r.path==='/isolation-checks');
  assert.equal(r.body.isolation_checks[0].cases[0].selected_steps.length,2);
  assert.match(q('#isolation-results').textContent,/fail/);
 }finally{close()}
});
test('independent feedback mapping and history timeline switches coverage',async()=>{
 const {q,d,requests,close}=setup(true);
 try{
  q('#show-matrix').click();const fields=[...d.querySelectorAll('#feedback-fields input')];
  for(const i of fields)i.value='Demo.Feedback.'+i.dataset.state;
  q('#save-feedback').click();assert.match(q('#feedback-list').textContent,/Demo.Feedback.open/);
  q('#show-replay').click();q('#replay-end').selectedIndex=1;
  q('#import-history').click();Object.defineProperty(q('#history-file'),'files',{value:[{name:'history.csv',size:50,text:async()=> 'timestamp,Demo.Feedback.open'}],configurable:true});
  await q('#history-file').onchange();assert.equal(requests.at(-1).path,'/replay');
  assert.equal(requests.at(-1).body.matrix.feedback_mappings[0].states.open,'Demo.Feedback.open');
  assert.match(q('#frame-status').textContent,/1 \/ 2/);assert.equal(d.querySelectorAll('#replay-drawings .highlight').length,1);
  q('#next-frame').click();assert.match(q('#frame-status').textContent,/MISMATCH/);
  q('#replay-mode').value='feedback_route';q('#replay-mode').onchange();
  assert.equal(d.querySelectorAll('#replay-drawings .highlight').length,0);
 }finally{close()}
});
test('changing route selection invalidates old highlighted coverage',async()=>{
 const {q,d,close}=setup(true);
 try{
  q('#show-route').click();await q('#trace').onclick();assert.equal(d.querySelectorAll('#route-drawings .highlight').length,2);
  q('#route-end').selectedIndex=1;q('#route-end').onchange();
  assert.equal(d.querySelectorAll('#route-drawings .highlight').length,0);
  assert.match(q('#route-result').textContent,/Trace the current selection/);
 }finally{close()}
});

test('designer reuses a valve rule when block name casing changes',()=>{
  const sheets=structuredClone(data.sheets);
  sheets[0].cad={labels:{AB:['INSERT','Valve']},frames:{AB:[0,0,1,0,0,1]},
    bounds:[0,0,10,10],svg:'<svg viewBox="0 0 10 10"/>'};
  sheets[0].rules={pipe_layers:{P:'product',W:'water'},blocks:{VALVE:{class:'OperatedValve',ports:{A:[1,0],B:[-1,0]},
    states:{open:[['A','B']]},parts:[{block:'Head',offset:[0,2]}]}}};
  const {q,d,close}=setup(false,sheets);
  try{
    const w=d.defaultView;
    w.structuredClone=structuredClone;
    w.loadCad();
    w.selectCad('AB',false);
    q('#design').onclick();
    assert.equal(d.querySelectorAll('#ports button').length,2);
    assert.match(q('#parts').textContent,/Head/);
    assert.match(q('#states').textContent,/open/);
    const media=q('#ports select');media.value='water';media.onchange();
    q('#state-name').value='closed';
    q('#save-state').onclick();
    q('#save-rule').onclick();
    const blocks=w.library().blocks;
    assert.deepEqual(Object.keys(blocks),['VALVE']);
    assert.equal(blocks.VALVE.port_media.A,'water');
    assert.ok(Object.hasOwn(blocks.VALVE.states,'closed'));
  }finally{close()}
});
