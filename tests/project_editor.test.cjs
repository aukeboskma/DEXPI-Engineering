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
    edges:[{id:'A1',medium:'product',points:[[0,0],[20,0]]}]},{id:'B',items:[{id:'OPC',category:'connector',ports:[{port:'P',medium:'product',xy:[0,0]}],states:[]}],edges:[]}],
  candidates:[{out:a,in:b,code:'DEMO',medium:'product',ambiguous:false}],links:[],
  matrix:{format:'dexpi-activation-matrix',schema_version:1,project_sha256:'demo',sequences:[]},patch_format:'dexpi-project-link-review'};
function setup(session=false){
  const payload={...data,...(session?{session:{token:'test-token'}}:{})};
  const page=fs.readFileSync(dir+'project_editor.html','utf8').replace('__DATA__',JSON.stringify(payload)).replace('__SCRIPT__',fs.readFileSync(dir+'project_editor.js','utf8'));
  const requests=[];const dom=new JSDOM(page,{runScripts:'dangerously',beforeParse(w){w.fetch=async(path,opt)=>{requests.push({path,body:JSON.parse(opt.body)});return {ok:true,json:async()=>({result:path==='/route'?{found:true,path:[{kind:'pipe',sheet:'A',id:'A1',from:a,to:b}],warnings:[]}:{revision:2,links:1,sequences:1,steps:1}})}}}});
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
