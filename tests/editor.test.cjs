const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
const dir='src/dexpi_engineering/';
const data={format:'dexpi-connection-review',schema_version:1,sheet:'TEST',source_id:'fixture',base_sha256:'fixture',
  items:{},instruments:{},geometry:[],findings:[],summary:{mapped_partial:2},
  edges:[{id:'A',medium:'product',editable:true,points:[[0,0],[10,0]],from:{item:'TA1',port:'P'},to:{item:'OPEN:X',port:null}},
    {id:'B',medium:'product',editable:true,points:[[20,0],[30,0]],from:{item:'OPEN:Y',port:null},to:{item:'TA2',port:'P'}},
    {id:'C',medium:'product',editable:true,points:[[0,20],[30,20]],from:{item:'TA3',port:'P'},to:{item:'TA4',port:'P'}}],
  opens:[{id:'A|to',edge:'A',side:'to',medium:'product',editable:true,xy:[10,0]},
    {id:'B|from',edge:'B',side:'from',medium:'product',editable:true,xy:[20,0]}],
  ports:[{item:'TA5',port:'P',medium:'product',used:0,xy:[10,10]},{item:'TA6',port:'P',medium:'steam',used:0,xy:[10,11]},
    {item:'TA7',port:'P',medium:'product',used:1,xy:[10,12]}]};
function setup(session=false,fixture=data){
  const page=fs.readFileSync(dir+'editor.html','utf8').replace('__DATA__',JSON.stringify({...fixture,...(session?{session:{token:'test-token'}}:{})})).replace('__SCRIPT__',fs.readFileSync(dir+'editor.js','utf8'));
  const requests=[];const dom=new JSDOM(page,{runScripts:'dangerously',beforeParse(w){w.fetch=async(path,options)=>{requests.push({path,body:JSON.parse(options.body),token:options.headers['X-Review-Token']});return {ok:true,json:async()=>({result:{roundtrip:{pipes_checked:3},remaining_open_ends:[],findings:[],dexpi_validation:[]}})}}}});
  const w=dom.window,d=w.document,q=s=>d.querySelector(s);
  return {w,d,q,requests,close:()=>dom.window.close()};
}
test('select open end, filter candidates, add, undo and intentional review',()=>{
  const {q,d,close}=setup();
  try{
    assert.equal(d.querySelectorAll('.issue').length,2);
    q('.issue').click();
    assert.match(q('#details').textContent,/A\|to/);
    const candidates=[...d.querySelectorAll('.candidate')];
    assert(candidates.some(b=>b.textContent.includes('TA5')));
    assert(!candidates.some(b=>b.textContent.includes('TA6')||b.textContent.includes('TA7')));
    candidates.find(b=>b.textContent.includes('TA5')).click();
    q('#intentional').click();assert.match(q('#status').textContent,/reason required/);
    q('#note').value='Fictional review';q('#connect').click();
    assert.equal(d.querySelectorAll('.issue.done').length,1);assert.equal(d.querySelectorAll('.proposal').length,1);
    q('#undo').click();assert.equal(d.querySelectorAll('.issue.done').length,0);
    q('.issue').click();q('#note').value='Fictional drain';q('#intentional').click();assert.equal(d.querySelectorAll('.issue.done').length,1);
  }finally{close()}
});
test('import rejects a stale or incompatible proposal and accepts valid one',async()=>{
  const {q,d,close}=setup();
  try{
    const proposal={...Object.fromEntries(['format','schema_version','sheet','source_id','base_sha256'].map(k=>[k,data[k]])),status:'proposed',
      actions:[{id:'a',kind:'connect',source:'A|to',note:'Fictional join',target:{kind:'open',id:'B|from'},waypoints:[]}]};
    const load=async p=>{Object.defineProperty(q('#file'),'files',{value:[{text:async()=>JSON.stringify(p)}],configurable:true});await q('#file').onchange()};
    await load({...proposal,base_sha256:'wrong'});assert.match(q('#status').textContent,/another source revision/);
    await load({...proposal,actions:[{...proposal.actions[0],target:{kind:'port',item:'TA6',port:'P'}}]});assert.match(q('#status').textContent,/incompatible/);
    await load(proposal);assert.equal(d.querySelectorAll('.issue.done').length,2);assert.match(q('#validation').textContent,/Strict DEXPI validation is still required/);
  }finally{close()}
});

test('local mode automatically validates and enables apply only after success',async()=>{
  const {q,requests,close}=setup(true);
  try{
    assert(q('#apply').disabled);
    q('.issue').click();q('#note').value='Fictional reason';q('#intentional').click();
    assert(q('#apply').disabled);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(requests[0].path,'/validate');assert.equal(requests[0].token,'test-token');
    assert.match(q('#validation').textContent,/Strict XML validation passed/);
    assert(!q('#apply').disabled);
    await q('#apply').onclick();assert.equal(requests[1].path,'/apply');assert.equal(q('#apply').textContent,'Draft saved');
  }finally{close()}
});

test('undo waypoint keeps the target, review note and earlier bend',()=>{
  const {w,q,d,close}=setup();
  try{
    const svg=q('#svg'),undo=q('#undo-waypoint');
    svg.createSVGPoint=()=>({matrixTransform(){return this}});
    svg.getScreenCTM=()=>({inverse:()=>({})});
    assert.ok(undo.disabled);
    q('.issue').click();
    [...d.querySelectorAll('.candidate')].find(b=>b.textContent.includes('TA5')).click();
    q('#note').value='Keep first bend';
    q('#waypoint').checked=true;
    for(const x of [12,14])svg.dispatchEvent(new w.MouseEvent('click',{clientX:x,clientY:3}));
    undo.click();
    assert.equal(w.proposal().actions.length,0);
    q('#connect').click();
    const [action]=w.proposal().actions;
    assert.equal(action.target.item,'TA5');
    assert.equal(action.note,'Keep first bend');
    assert.equal(JSON.stringify(action.waypoints),'[[12,-3]]');
    assert.ok(undo.disabled && q('#clear-route').disabled);
  }finally{close()}
});

test('two markers and Add preserve the view and need no note',()=>{
  const {w,q,close}=setup();
  try{
    const view=q('#svg').getAttribute('viewBox');
    for(const id of ['A|to','B|from'])q('circle[aria-label="'+id+'"]').dispatchEvent(new w.MouseEvent('click'));
    q('#connect').click();
    assert.equal(w.proposal().actions[0].target.id,'B|from');
    assert.equal(q('#svg').getAttribute('viewBox'),view);
    assert.ok(q('#controls').hidden);
  }finally{close()}
});

test('aligned gap proposals respect distance, direction and existing actions',()=>{
  const {w,q,close}=setup();
  try{
    q('#bridge').click();
    assert.equal(w.proposal().actions.length,0);
    q('#gap').value='10';
    q('#bridge').click();q('#bridge').click();
    assert.equal(w.proposal().actions.length,1);
    q('#undo').click();
    assert.equal(w.facing({edge:'A',side:'to',xy:[10,0]},{xy:[9,0]}),false);
  }finally{close()}
});

test('one click bridges consecutive five-unit crossings without connecting the crossing pipes',()=>{
  const fixture=structuredClone(data);
  fixture.edges=[];fixture.opens=[];fixture.ports=[];
  for(let i=0;i<8;i++){
    const id='P'+i,points=[[15*i,0],[15*i+10,0]];
    const edge={id,points,medium:'product',editable:true};
    for(const [j,side] of ['from','to'].entries()){
      edge[side]={item:'OPEN:'+id+side,port:null};
      fixture.opens.push({id:id+'|'+side,edge:id,side,medium:'product',editable:true,xy:points[j]});
    }
    fixture.edges.push(edge);
    fixture.edges.push({...data.edges[2],id:'V'+i,points:[[15*i+12.5,-10],[15*i+12.5,10]]});
  }
  const {w,q,close}=setup(false,fixture);
  try{
    q('#bridge').click();q('#bridge').click();
    assert.equal(w.proposal().actions.length,7);
    assert.ok(w.proposal().actions.every(a=>a.target.kind==='open'));
  }finally{close()}
});

test('object selection offers only free compatible ports and shows inferred media',()=>{
  const fixture=structuredClone(data);
  fixture.items.TA5={tag:'Tank',bb:[0,0,20,20]};
  fixture.ports.push({item:'TA5',port:'Q',medium:'unknown',infer_medium:true,used:0,xy:[15,10]});
  const {w,q,d,close}=setup(false,fixture);
  try{
    q('.issue').click();
    q('.tag').dispatchEvent(new w.MouseEvent('click'));
    assert.equal(d.querySelectorAll('.candidate').length,2);
    assert.ok(q('#connect').disabled);
    [...d.querySelectorAll('.candidate')].find(b=>b.textContent.includes('assign product')).click();
    q('#connect').click();
    assert.equal(w.proposal().actions[0].target.assign_medium,'product');
  }finally{close()}
});
