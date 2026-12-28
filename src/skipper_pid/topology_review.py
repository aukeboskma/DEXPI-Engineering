"""Generate an offline, private engineering review of supplied DXF geometry."""
import json
from pathlib import Path


def write_review(path, model, shell, geometry, ledger, context=None):
    if not isinstance(geometry,list):
        raise ValueError("Geometry must be a list")
    payload=json.dumps({"model":model,"shell":shell,"geometry":geometry,"ledger":ledger,
                        "context":context or {}},ensure_ascii=False,allow_nan=False)
    payload=payload.replace("&","\\u0026").replace("<","\\u003c").replace(">","\\u003e")
    page=r"""<!doctype html><html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>P&amp;ID — conversiecontrole</title>
<style>
:root{font:14px system-ui,sans-serif;color:#233649;background:#f3f5f8}*{box-sizing:border-box}body{margin:0}header{background:#fff;border-bottom:1px solid #d5dee7;padding:15px 20px;display:flex;gap:12px;align-items:center;justify-content:space-between}h1{font-size:20px;margin:0}h2{font-size:16px;margin:0 0 12px}.draft{background:#fff0d6;color:#805000;padding:6px 10px;border-radius:4px;font-weight:600}.stats{display:flex;flex-wrap:wrap;gap:10px;padding:14px 20px}.stat{background:#fff;border:1px solid #dbe3eb;border-radius:6px;padding:10px 15px;min-width:120px}.stat b{display:block;font-size:23px}.stat span{font-size:12px;color:#5a6c7d}.layout{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:12px;padding:0 20px 20px}.panel{background:#fff;border:1px solid #dbe3eb;border-radius:8px;min-width:0}.toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:12px;border-bottom:1px solid #dbe3eb}button,select,input{font:inherit;background:#fff;border:1px solid #b8c5d3;border-radius:5px;padding:7px 10px;color:inherit}button{cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid #1973aa;outline-offset:2px}.view{height:clamp(420px,68vh,880px);overflow:hidden;background:#fafbfd}.view svg{width:100%;height:100%;display:block;touch-action:none;cursor:grab}.view svg:active{cursor:grabbing}.aside{padding:15px;overflow:auto;max-height:calc(68vh + 76px)}.legend{display:flex;flex-wrap:wrap;gap:10px;padding:10px 12px;font-size:12px}.legend i{display:inline-block;width:12px;height:7px;margin-right:5px;border-radius:2px}table{width:100%;border-collapse:collapse;font-size:12px}th,td{text-align:left;padding:7px;border-bottom:1px solid #e3e8ee;overflow-wrap:anywhere}th{background:#f1f4f7}code{overflow-wrap:anywhere;font-size:12px}p{line-height:1.55}.muted{color:#657687;font-size:12px}.findings{margin:0 20px 20px;padding:15px}.object-hit{cursor:pointer;fill:transparent;stroke:none}.object-hit:hover,.object-hit.selected{fill:#2174a429;stroke:#2174a4;stroke-width:.7}.tag{font-size:2.1px;fill:#223649;paint-order:stroke;stroke:white;stroke-width:.45;pointer-events:none}.partial{stroke-dasharray:3 2}.path{cursor:pointer;stroke-linecap:round;stroke-linejoin:round}.path:hover{stroke-width:2.5}.view circle{pointer-events:none}@media(max-width:850px){.layout{grid-template-columns:1fr}.aside{max-height:500px}.stats{gap:6px}.stat{min-width:95px}.view{height:55vh}}
</style>
<header><h1 id="title"></h1><span class="draft">Concept · Niet goedgekeurd</span></header>
<div id="stats" class="stats"></div>
<main class="layout"><section class="panel"><div class="toolbar"><label for="medium">Medium</label><select id="medium"><option value="">Alles</option></select><label><input id="tags" type="checkbox" checked> Tags</label><label><input id="background" type="checkbox" checked> CAD</label><label><input id="partial" type="checkbox"> Alleen open/partieel</label><button id="plus">+</button><button id="minus">−</button><button id="reset">Passend</button><input id="search" placeholder="Zoek tag" aria-label="Zoek tag"><button id="find">Zoek</button></div><div class="view"><svg id="drawing" xmlns="http://www.w3.org/2000/svg" aria-label="Geometrie en leidingtopologie"></svg></div><div class="legend" id="legend"></div></section>
<aside class="panel aside"><h2>Object of leiding</h2><p id="empty">Selecteer een object of leiding op de tekening. Sleep om te verschuiven en zoom met het muiswiel.</p><div id="detail"></div></aside></main>
<section class="panel findings"><h2>Vertaalcontrole</h2><p class="muted">De grijze CAD-geometrie is bronmateriaal. Gekleurde leidingen zijn overgenomen verbindingen; kleur toont het medium, niet de actuele stroming. Gestreepte leidingen hebben een open of niet vertaalbaar uiteinde. De XML bevat geen SCADA-diagram, PLC-besturing of goedgekeurde doorlaatlogica.</p><div id="checks"></div></section>
<script id="data" type="application/json">__DATA__</script>
<script>
'use strict';
const D=JSON.parse(document.getElementById('data').textContent), M=D.model,S=D.shell,L=D.ledger;
const $=id=>document.getElementById(id), E=(tag,text)=>{const a=document.createElement(tag);if(text!==undefined)a.textContent=String(text);return a}, NS='http://www.w3.org/2000/svg';
function V(tag,attrs){const a=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))a.setAttribute(k,String(v));return a}
function table(container,headers,rows){const t=E('table'),h=E('tr');headers.forEach(x=>h.append(E('th',x)));t.append(h);rows.forEach(row=>{const tr=E('tr');row.forEach(x=>tr.append(E('td',x??'—')));t.append(tr)});container.append(t)}
const title=[M.sheet,M.title].filter(Boolean).join(' · ');$('title').textContent=title;
const metrics=[['Onderdelen',L.summary.source_objects],['Instrumenten',L.summary.source_instruments],['Fysieke leidingen',L.summary.physical_connections],['Volledig gekoppeld',L.summary.mapped_full],['Partieel',L.summary.mapped_partial],['Validatiewaarschuwingen',L.roundtrip.other_validation_issues]];
metrics.forEach(([n,v])=>{const a=E('div');a.className='stat';a.append(E('b',v),E('span',n));$('stats').append(a)});
const palette=['#1976a4','#079c80','#a867bd','#c46b24','#4a72d0','#b54457','#6c8b3c','#71523f','#7d858d'];
const media=[...new Set(M.conns.map(c=>c.svc))].sort(), colors=new Map(media.map((x,i)=>[x,palette[i%palette.length]]));
for(const [medium,color] of colors){const o=E('option',medium);o.value=medium;$('medium').append(o);const label=E('span');const i=E('i');i.style.background=color;label.append(i,document.createTextNode(medium));$('legend').append(label)}
const svg=$('drawing'),cad=V('g',{}),links=V('g',{}),hit=V('g',{}),text=V('g',{});svg.append(cad,links,hit,text);
const geompoint=p=>[p[0],-p[1]], poly=pts=>pts.map(p=>geompoint(p).join(',')).join(' ');
const objects=Object.entries(M.items).filter(([_,o])=>Array.isArray(o.bb));
const bounds=objects.flatMap(([_,o])=>[[o.bb[0],-o.bb[1]],[o.bb[2],-o.bb[3]]]).concat(M.conns.flatMap(c=>(c.geom||[]).map(geompoint)));
const xs=bounds.map(p=>p[0]),ys=bounds.map(p=>p[1]),minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
const initial=[minX-15,minY-15,maxX-minX+30,maxY-minY+30];let vb=initial.slice();
function update(){svg.setAttribute('viewBox',vb.join(' '))}update();
for(const g of D.geometry)if((g.pts||[]).length>1)cad.append(V('polyline',{points:poly(g.pts),fill:'none',stroke:'#9ba7b0','stroke-width':.35}));
const linkLedger=new Map(L.connections.map(r=>[r.id,r]));
const allPaths=[];
function details(title,rows){$('empty').hidden=true;$('detail').replaceChildren();$('detail').append(E('h2',title));table($('detail'),['Eigenschap','Waarde'],rows)}
function showConnection(c){const r=linkLedger.get(c.id);details(c.id,[['Medium',c.svc],['Van',c.from.item+' / '+(c.from.port??'—')],['Naar',c.to.item+' / '+(c.to.port??'—')],['Richting',c.dir??'onbekend'],['Herkomst richting',c.dir_bron??'—'],['DEXPI',r?.status??'—'],['Lijnnummer',c.line_no??'—'],['DN',c.dn??'—']]);if(r?.dexpi_id)$('detail').append(E('p',r.dexpi_id))}
for(const c of M.conns){if(!c.geom||c.geom.length<2)continue;const r=linkLedger.get(c.id),p=V('polyline',{points:poly(c.geom),fill:'none',stroke:colors.get(c.svc)||'#777','stroke-width':1.1,class:'path'+(r?.status==='partial_open'?' partial':'')});const t=V('title',{});t.textContent=c.id+' · '+c.svc;p.append(t);p.addEventListener('click',()=>showConnection(c));links.append(p);allPaths.push([p,c,r]);}
const hitByID=new Map();
function showObject(id,o){const p=S.items[id], d=L.objects[id];details(id,[['Type',o.kind],['CAD-block',o.block],['DEXPI-klasse',d?.class??'Niet vertaald'],['DEXPI-id',d?.dexpi_id??'—'],['Opmerking',p?.opmerking??'—']]);if(p){$('detail').append(E('h3','Poorten'));table($('detail'),['Poort','Medium','XY'],p.poorten.map(x=>[x.naam,x.medium,x.xy?.join(', ')]));$('detail').append(E('h3','Doorlaten (bronmodel, te controleren)'));table($('detail'),['Stand','Poortgroepen'],Object.entries(p.standen||{}).map(([k,v])=>[k,v.map(x=>x.join(' ↔ ')).join(' | ')||'Geen']));if(p.kanalen){$('detail').append(E('h3','Kanalen'));table($('detail'),['Sectie','Medium','Poorten'],p.kanalen.map(x=>[x.sectie,x.medium,x.poorten.join(' ↔ ')]))}}
const found=Object.values(D.context).filter(x=>x&&Array.isArray(x.xfers)).flatMap(x=>x.xfers.filter(t=>t.van===id||t.naar===id));if(found.length){$('detail').append(E('h3','PLC-transfers (bronpakket)'));table($('detail'),['Bron','Bestemming','FB','Status'],found.map(t=>[t.van,t.naar,t.fb,t.status]))}}
for(const [id,o] of objects){const [x0,y0,x1,y1]=o.bb,a=V('rect',{x:x0,y:-y1,width:Math.max(x1-x0,2),height:Math.max(y1-y0,2),class:'object-hit',tabindex:'0','aria-label':id});const select=()=>{hitByID.forEach(x=>x.classList.remove('selected'));a.classList.add('selected');showObject(id,o)};a.addEventListener('click',select);a.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select()}});hit.append(a);hitByID.set(id,a);if(o.tag){const t=V('text',{x:(x0+x1)/2,y:-y1-1,'text-anchor':'middle',class:'tag'});t.textContent=o.tag;text.append(t)}}
for(const [id,o] of Object.entries(M.instruments)){if(!o.bb)continue;const [x0,y0,x1,y1]=o.bb,a=V('rect',{x:x0,y:-y1,width:Math.max(x1-x0,2),height:Math.max(y1-y0,2),class:'object-hit'});a.addEventListener('click',()=>details(id,[['Functies',o.funcs?.join(', ')],['Meetlocatie (afgeleid)',o.measures?.item],['Locatie',o.location],['DEXPI-id',L.objects[id]?.dexpi_id]]));hit.append(a);hitByID.set(id,a);if(!id.includes('UNTAGGED')){const t=V('text',{x:(x0+x1)/2,y:-y1-1,'text-anchor':'middle',class:'tag'});t.textContent=id;text.append(t)}}
for(const [n,p] of M.unresolved||[]){const c=V('circle',{cx:p[0],cy:-p[1],r:2.5,fill:'#fff',stroke:'#c44b22','stroke-width':1.2});const t=V('title',{});t.textContent=n;c.append(t);text.append(c)}
function filter(){for(const [p,c,r] of allPaths)p.style.display=(!$('medium').value||$('medium').value===c.svc)&&(!$('partial').checked||r?.status==='partial_open')?'':'none';text.style.display=$('tags').checked?'':'none';cad.style.display=$('background').checked?'':'none'}
['medium','partial','tags','background'].forEach(id=>$(id).addEventListener('change',filter));
function zoom(f){const [x,y,w,h]=vb;vb=[x+w*(1-f)/2,y+h*(1-f)/2,w*f,h*f];update()}
$('plus').onclick=()=>zoom(.75);$('minus').onclick=()=>zoom(1.33);$('reset').onclick=()=>{vb=initial.slice();update()};
svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.85:1.18)},{passive:false});
let drag=null;svg.addEventListener('pointerdown',e=>{if(e.target.classList.contains('object-hit')||e.target.classList.contains('path'))return;drag=[e.clientX,e.clientY,...vb];svg.setPointerCapture(e.pointerId)});
svg.addEventListener('pointermove',e=>{if(!drag)return;const r=svg.getBoundingClientRect(),scale=Math.min(r.width/drag[4],r.height/drag[5]);vb=[drag[2]-(e.clientX-drag[0])/scale,drag[3]-(e.clientY-drag[1])/scale,drag[4],drag[5]];update()});svg.addEventListener('pointerup',()=>drag=null);svg.addEventListener('pointercancel',()=>drag=null);
function find(){const q=$('search').value.trim().toUpperCase(),id=[...hitByID.keys()].find(k=>k.toUpperCase()===q)||[...hitByID.keys()].find(k=>q&&k.toUpperCase().includes(q));if(!id){details('Geen object gevonden',[['Zoekterm',q]]);return}const a=hitByID.get(id),b=a.getBBox();vb=[b.x-30,b.y-20,b.width+60,b.height+40];update();a.dispatchEvent(new Event('click'))}
$('find').onclick=find;$('search').addEventListener('keydown',e=>{if(e.key==='Enter')find()});
const counts=new Map();for(const f of L.findings)counts.set(f.code,(counts.get(f.code)||0)+1);table($('checks'),['Bevinding','Aantal'],[...counts]);
$('checks').append(E('h3','Open of gedeeltelijk vertaalde verbindingen'));table($('checks'),['Verbinding','Uiteinde','Oorspronkelijk object'],L.findings.filter(f=>f.code==='unmapped_physical_endpoint').map(f=>[f.connection,f.side,f.endpoint.item]));
$('checks').append(E('h3','DEXPI-regelvalidatie'));table($('checks'),['Niveau','Regel','Melding'],L.dexpi_validation.map(f=>[f.level,f.rule,f.message]));
</script></html>"""
    Path(path).write_text(page.replace("__DATA__",payload),encoding="utf-8")
