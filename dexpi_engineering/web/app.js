'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const VLAG = {gekoppeld:'#d3efd6', los:'#ffd9a8', geen:'#eceff1', ontbreekt:'#eceff1', kopie:'#eceff1'};  // vlaggen naar andere tekeningen
let KLEUR = {};  // medium -> kleur, komt van het programma
const REP = {onderbreking:'Onderbreking gedicht',hoek:'Hoek dichtgemaakt',t_stuk:'T-stuk aangesloten',onderdeel:'Aangesloten op onderdeel',medium:'Op leiding met ander medium',apparaat:'Apparaat herkend',tekst:'Einde benoemd',dop:'Einde is een dop',monster:'Monsternamepunt aangesloten',sensor:'Sensor gekoppeld',afvoer:'Op afvoer aangesloten',lek:'Lekleiding',stuur:'Stuurleiding',dubbel:'Dubbel stukje weg',legenda:'Los lijntje weg',tekening:'Tekeningen gekoppeld'};
let ST = null, SO = null, T = null, tek = {}, stap = null, tab = 'einden', lijst = [], keuze = null, stand = 'kies', zekerOok = false, tekNr = null, versie = '', achter = false;

// ---------------------------------------------------------------- server
async function api(pad, body, ruw) {
  const r = await fetch('/api/' + pad, body === undefined ? {} : ruw ? {method:'POST', body} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const j = await r.json().catch(() => ({fout:'Geen antwoord van het programma.'}));
  if (!r.ok) throw new Error(j.fout || 'Er ging iets mis.');
  return j;
}
let mt;
function meld(t, fout) { const m = $('#melding'); m.textContent = t; m.className = 'aan' + (fout ? ' fout' : ''); clearTimeout(mt); mt = setTimeout(() => m.className = '', fout ? 6000 : 2600); }
const prob = f => async (...a) => { try { return await f(...a); } catch (e) { meld(e.message, true); } };

let bezig = 0;
async function doe(op, params, na) {
  bezig++;
  try {
    const r = await api('doe', {op, params});
    meld(r.titel);
    await ververs();
    if (na) na(r); 
    return r;
  } catch (e) { meld(e.message, true); } finally { bezig--; }
}
async function status() {
  ST = await api('status');
  const p = ST.project;
  $('#projnaam').textContent = p ? p.naam : 'Geen project';
  $('#ongedaan').disabled = !p?.ongedaan; $('#opnieuw').disabled = !p?.opnieuw;
  $('#bewaard').hidden = !p; $('#versie').textContent = 'v' + ST.versie_app;
  const oud = (p?.tekeningen || []).filter(t => t.app !== ST.versie_app).length; $('#oud').hidden = !oud;
  if (oud) $('#oud').innerHTML = `<b>Verouderd project</b><br>${oud === p.tekeningen.length ? 'Deze tekeningen zijn' : oud + ' tekeningen zijn'} ingelezen met een oudere versie. Laad de DXF's opnieuw in voor de verbeteringen. Je eigen aanpassingen blijven staan. <button class="link" onclick="naarStap('inladen')">Naar inladen</button>`;
  $('#aiknop').textContent = !p ? 'AI-koppeling' : p.ai_schrijven ? 'AI mag aanpassen' : 'AI mag alleen lezen';
  tekenLijst();
}
async function ververs() { await status(); if (tekNr && ST.project?.tekeningen.some(t => t.id === tekNr)) await laadTekening(tekNr, true); else if (stap === 'nakijken') await eerste(); }
async function luister() {
  for (;;) {
    try {
      const r = await (await fetch('/api/versie?v=' + encodeURIComponent(versie))).json();
      if (achter) { achter = false; meld('Weer verbonden'); }
      if (r.v !== versie) { const was = versie; versie = r.v; if (was) { if (r.inladen.bezig) voortgang(r.inladen); else if (!bezig) { await ververs(); if (stap === 'inladen') paginaInladen(); } } }
    } catch { if (!achter) meld('Geen verbinding met het programma. Staat het nog aan?', true); achter = true; await new Promise(r => setTimeout(r, 1500)); }
  }
}

// ---------------------------------------------------------------- stappen
function naarStap(s) {
  stap = s;
  $$('#stappen button').forEach(b => b.classList.toggle('aan', b.dataset.stap === s));
  for (const v of ['inladen','nakijken','exporteren']) $('#v-' + v).hidden = v !== s;
  if (s === 'inladen') paginaInladen();
  if (s === 'exporteren') paginaExport();
  if (s === 'nakijken') { maat(); if (!tekNr) eerste(); else teken(); }
}
async function eerste() {
  const l = ST.project?.tekeningen || [];
  if (!l.length) { tekNr = null; T = null; return naarStap('inladen'); }
  let w; try { w = localStorage.getItem('tek:' + ST.project.naam); } catch {}
  await kiesTekening(l.some(t => t.id === w) ? w : (l.find(t => t.open) || l[0]).id);
}
function voortgang(v) {
  const e = $('#bezig'); if (!e) return paginaInladen(v);
  e.innerHTML = v.fase === 'koppelen' ? '<p>Tekeningen aan elkaar koppelen…</p><progress></progress>' : `<p>Lezen en herstellen: ${v.klaar} van ${v.totaal} tekeningen ${esc(v.naam)}</p><progress max="${v.totaal || 1}" value="${v.klaar}"></progress>`;
}
function paginaInladen(v) {
  v = v || ST.inladen; const p = ST.project, r = v.resultaat || p?.laatste_import;
  const lijstje = (t, l, f) => l?.length ? `<details><summary>${t} (${l.length})</summary><table>${l.map(f).join('')}</table></details>` : '';
  const m = Object.entries(p?.ontbrekend || {});
  $('#v-inladen').innerHTML = `<h1>Tekeningen inladen</h1><p class="zacht">Kies alle DXF-bestanden tegelijk. Staan er meer revisies tussen, dan wordt de nieuwste gebruikt. Wat je eerder hebt aangepast blijft staan.</p>
  ${p ? '' : `<label class="veld" style="max-width:340px">Naam van het nieuwe project<input id="nieuwnaam" value="${ST.projecten.length ? '' : 'Fabriek'}" placeholder="bijv. Fabriek"></label>`}
  <div id="drop"><p>Sleep hier DXF-bestanden of een map naartoe</p><div class="knoppen" style="justify-content:center"><button class="hoofd" id="kiesb">Bestanden kiezen</button><button id="kiesm">Hele map kiezen</button></div></div>
  <div id="bezig"></div>${v.fout ? `<p style="color:var(--rood)">Inladen mislukt: ${esc(v.fout)}</p>` : ''}
  ${r && p && !v.bezig ? `<h2>Laatste keer ingeladen</h2><div class="cijfers"><div><b>${r.tekeningen.length}</b>tekeningen</div><div><b>${r.open_ruw.toLocaleString('nl')}</b>losse einden in de DXF's</div><div><b>${r.reparaties.toLocaleString('nl')}</b>reparaties gedaan</div><div><b>${r.open.toLocaleString('nl')}</b>open einden over</div><div><b>${r.gekoppeld}</b>koppelingen tussen tekeningen</div></div>
  <button class="hoofd" id="verder">Verder naar nakijken</button>
  ${lijstje('Mislukt', r.mislukt, b => `<tr><td>${esc(b.naam)}<td>${esc(b.reden)}`)}${lijstje('Overgeslagen', r.overgeslagen, b => `<tr><td>${esc(b.naam)}<td>${esc(b.reden)}`)}
  ${lijstje('Eerdere aanpassing past niet meer op de nieuwe revisie', r.niet_overgenomen, b => `<tr><td>${esc(b.tekening)}<td>${esc(b.wat)}<td>${esc(b.reden)}`)}` : ''}
  ${m.length ? `<details><summary>Tekeningen waarnaar verwezen wordt, maar die nog niet geladen zijn (${m.length})</summary><p>${m.map(([k, n]) => `${esc(k)} (${n}×)`).join(', ')}</p></details>` : ''}
  ${p?.tekeningen.length ? `<details><summary>Tekeningen in dit project (${p.tekeningen.length})</summary><table>${p.tekeningen.map(t => `<tr><td>${esc(t.id)}<td>${esc(t.titel)}<td>rev ${t.rev}<td><button class="weg" data-weg="${esc(t.id)}">Verwijderen</button>`).join('')}</table></details>` : ''}`;
  if (v.bezig) voortgang(v);
  $('#kiesb').onclick = () => $('#bestanden').click(); $('#kiesm').onclick = () => $('#mapkeuze').click();
  const d = $('#drop'); d.ondragover = e => { e.preventDefault(); d.classList.add('boven'); }; d.ondragleave = () => d.classList.remove('boven');
  d.ondrop = prob(async e => { e.preventDefault(); d.classList.remove('boven'); await stuur(await uitDrop(e.dataTransfer)); });
  if ($('#verder')) $('#verder').onclick = () => { tekNr = null; naarStap('nakijken'); };
  $$('[data-weg]').forEach(b => b.onclick = prob(async () => { if (!confirm(`Tekening ${b.dataset.weg} met alle aanpassingen uit het project halen? Dit kan niet ongedaan worden gemaakt.`)) return; await api('tekening_weg', {sheet:b.dataset.weg}); if (tekNr === b.dataset.weg) tekNr = null; await status(); paginaInladen(); }));
}
async function uitDrop(dt) {
  const uit = [], loop = async e => {
    if (e.isFile) uit.push(await new Promise((a, b) => e.file(a, b)));
    else { const r = e.createReader(); for (;;) { const l = await new Promise((a, b) => r.readEntries(a, b)); if (!l.length) break; for (const x of l) await loop(x); } }
  };
  const l = [...dt.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!l.length) return [...dt.files];
  for (const e of l) await loop(e);
  return uit;
}
async function stuur(files) {
  files = [...files].filter(f => /\.dxf$/i.test(f.name));
  if (!files.length) throw new Error("Hier zitten geen DXF-bestanden bij. Sla DWG's eerst op als DXF.");
  if (!ST.project) { const n = $('#nieuwnaam')?.value.trim(); if (!n) { $('#nieuwnaam')?.focus(); throw new Error('Geef het project eerst een naam.'); } await api('project', {naam:n, nieuw:true}); await status(); }
  const f = new FormData(); files.forEach(b => f.append('bestanden', b, b.name));
  $('#bezig').innerHTML = `<p>${files.length} bestanden openen…</p><progress></progress>`;
  await api('inladen', f, true);
}
async function paginaExport() {
  const v = $('#v-exporteren'), t = ST.project?.tekeningen || [];
  const o = t.reduce((a, x) => a + x.open, 0), n = t.reduce((a, x) => a + x.nakijken, 0);
  v.innerHTML = `<h1>Exporteren</h1><p class="zacht">Maakt een DEXPI 2.0.1-bestand en controleert het meteen. Ook het volledige model (met poorten en standen) en lijsten voor Excel.</p>
  <div class="cijfers"><div><b>${t.length}</b>tekeningen</div><div><b>${o}</b>open einden</div><div><b>${n}</b>nog na te kijken</div></div>
  ${o || n ? '<p>Je kunt nu al exporteren. Open einden komen als open einde in het bestand.</p>' : ''}<button class="hoofd" id="expo" ${t.length ? '' : 'disabled'}>Exporteren</button><div id="expuit"></div>`;
  $('#expo').onclick = prob(async () => {
    const u = $('#expuit'); $('#expo').disabled = true; u.innerHTML = '<p>Bezig met exporteren en controleren…</p><progress></progress>';
    try {
      const r = await api('export', {});
      const N = {'fabriek.dexpi.xml':'DEXPI-bestand','model.json':'Volledig model met poorten en standen','onderdelen.csv':'Onderdelenlijst (Excel)','sensoren.csv':'Sensoren en waar ze meten (Excel)','leidingen.csv':'Leidingen, van en naar (Excel)','open_einden.csv':'Open einden (Excel)','wijzigingen.csv':'Alles wat veranderd is (Excel)','dexpi_controle.md':'Verslag van de DEXPI-controle'};
      u.innerHTML = `<h2 style="margin-top:22px">${r.goed ? '<span style="color:var(--groen)">✓ DEXPI-bestand is geldig</span>' : '<span style="color:var(--rood)">DEXPI-bestand is niet gemaakt</span>'}</h2>${r.goed ? `<p>${r.objecten.toLocaleString('nl')} objecten, ${r.koppelingen} koppelingen tussen tekeningen.</p>` : `<pre>${esc(r.fouten.join('\n'))}</pre>`}
      <table>${r.bestanden.map(b => `<tr><td><a href="/api/download/${encodeURIComponent(b)}">${esc(b)}</a><td>${N[b] || ''}`).join('')}</table><p class="klein zacht">Opgeslagen in ${esc(r.map)}</p>${r.goed ? '<p class="klein zacht">Voor Skipper: kies daar <b>DEXPI importeren</b> en neem fabriek.dexpi.xml.</p>' : ''}`;
    } catch (e) { u.innerHTML = ''; throw e; } finally { $('#expo').disabled = false; }
  });
}

// ---------------------------------------------------------------- tekeningen
function tekenLijst() {
  const w = $('#alleenwerk').checked;
  $('#tekeningen').innerHTML = (ST.project?.tekeningen || []).filter(t => !w || t.open || t.nakijken || t.id === tekNr).map(t => `<button data-t="${esc(t.id)}" class="${t.id === tekNr ? 'aan' : ''}" title="${esc(t.titel)}"><b>${esc(t.id)}</b><span class="t">${esc(t.titel)}</span><span>${t.open ? `<span class="n r" title="open einden">${t.open}</span> ` : ''}${t.nakijken ? `<span class="n o" title="na te kijken">${t.nakijken}</span>` : t.open ? '' : '<span class="n g">✓</span>'}</span></button>`).join('');
}
async function kiesTekening(s, doel) {
  if (s !== tekNr) { keuze = null; T = null; }
  await laadTekening(s, s === tekNr);
  try { localStorage.setItem('tek:' + ST.project.naam, s); } catch {}
  if (doel) selecteer(doel, true);
}
async function laadTekening(s, zelfde) {
  const [m, a] = await Promise.all([api('tekening/' + s), tek[s + ST.project.naam] || api('tekens/' + s)]);
  if (!zelfde || !tek[s + ST.project.naam]) { tek = {[s + ST.project.naam]: a}; achterGrond(a); }
  tekNr = s;
  T = {kop:m.kop, items:new Map(m.items.map(i => [i.id, i])), ports:new Map(), conns:new Map(m.conns.map(c => [c.id, c])), aan:new Map(), naar:m.naar, vlag:m.vlaggen, nieuw:new Map(m.nieuw.map(c => [c.id, c]))};
  const med = new Set(m.conns.map(c => c.medium)); $('#lmedia').innerHTML = Object.entries(SO.media).filter(([k]) => med.has(k)).map(([k, v]) => `<div><i style="background:${KLEUR[k]}"></i>${esc(v)}</div>`).join('');
  for (const p of m.ports) { if (!T.ports.has(p.item)) T.ports.set(p.item, []); T.ports.get(p.item).push(p); }
  for (const l of T.ports.values()) l.sort((a, b) => a.naam < b.naam ? -1 : 1);
  for (const c of m.conns) for (const i of [c.a, c.b]) { if (!T.aan.has(i)) T.aan.set(i, []); T.aan.get(i).push(c.id); }
  if (keuze && !bestaat(keuze)) keuze = null;
  if (!zelfde) { zoomAlles(); }
  tekenLijst(); await laadPaneel(); teken();
}
const bestaat = k => k.soort === 'item' ? T.items.has(k.id) : k.soort === 'conn' ? T.conns.has(k.id) : k.soort === 'rep' ? T.nieuw.has(k.id) : true;
const omtrek = i => i.kop ? [Math.min(i.bb[0], i.kop[0]), Math.min(i.bb[1], i.kop[1]), Math.max(i.bb[2], i.kop[2]), Math.max(i.bb[3], i.kop[3])] : i.bb;
const meetPunt = i => { if (i.meet_xy) return i.meet_xy; const o = T.items.get(i.meet); if (!o) return mid(i); const [x, y] = mid(i), v = omtrek(o); return [Math.max(v[0], Math.min(v[2], x)), Math.max(v[1], Math.min(v[3], y))]; };
const mid = i => [(i.bb[0] + i.bb[2]) / 2, (i.bb[1] + i.bb[3]) / 2];
const KNOOP = t => t === 'knoop' || t === 'eind' || t === 'grens';
const label = i => !i ? '' : i.tag || (i.type === 'verwijzing' ? '→ ' + [i.ref?.tekening, i.ref?.code, i.ref?.naam].filter(Boolean).join(' ') : i.type === 'grens' ? i.opm : SO.types[i.type]?.naam || SO.intern[i.type] || i.type);

// ---------------------------------------------------------------- doek
const doek = $('#doek'), g = doek.getContext('2d');
let Z = {x:0, y:0, k:1}, bg = null, muis = null, hang = null, sleep = null, eerstePunt = null, vraagPunt = null, gepland = false, flits = null;
function maat() { const r = $('#midden').getBoundingClientRect(), d = devicePixelRatio || 1; if (!r.width) return; doek.width = r.width * d; doek.height = r.height * d; teken(); }
new ResizeObserver(maat).observe($('#midden'));
function achterGrond(a) { bg = {}; for (const k in a.paden) bg[k] = new Path2D(a.paden[k]); bg.t = a.teksten; }
const naarW = (x, y) => [(x - Z.x) / Z.k, (y - Z.y) / Z.k];
function zoomVak(b, marge = 1.1) { const r = doek.getBoundingClientRect(); if (!r.width) return; const w = Math.max(b[2] - b[0], 8) * marge, h = Math.max(b[3] - b[1], 8) * marge; const k = Math.min(r.width / w, r.height / h); Z = {k, x:r.width / 2 - k * (b[0] + b[2]) / 2, y:r.height / 2 - k * (b[1] + b[3]) / 2}; teken(); }
function zoomAlles() { if (!T) return; const l = [...T.items.values()]; if (!l.length) return zoomVak(T.kop.extent); zoomVak([Math.min(...l.map(i => i.bb[0])), Math.min(...l.map(i => i.bb[1])), Math.max(...l.map(i => i.bb[2])), Math.max(...l.map(i => i.bb[3]))]); }
function naarPlek(x, y, breed = 130) { zoomVak([x - breed / 2, y - breed / 3, x + breed / 2, y + breed / 3], 1); }
function teken() { if (gepland) return; gepland = true; requestAnimationFrame(() => { gepland = false; if (T && stap === 'nakijken') schets(); }); }
function streng(id) {
  const uit = new Set([id]), st = [id];
  while (st.length) { const c = T.conns.get(st.pop()); for (const i of [c.a, c.b]) if (T.items.get(i)?.type === 'knoop' && T.aan.get(i).length === 2) for (const d of T.aan.get(i)) if (!uit.has(d)) { uit.add(d); st.push(d); } }
  return uit;
}
function lijn(geom) { g.beginPath(); geom.forEach((q, n) => n ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])); }
function rond(x, y, r) { g.beginPath(); g.arc(x, y, r, 0, 7); }
function schets() {
  const d = devicePixelRatio || 1, px = 1 / Z.k, r = doek.getBoundingClientRect();
  const [x0, y0] = naarW(-20, -20), [x1, y1] = naarW(r.width + 20, r.height + 20), zicht = b => b[2] >= x0 && b[0] <= x1 && b[3] >= y0 && b[1] <= y1;
  g.setTransform(d, 0, 0, d, 0, 0); g.fillStyle = '#fff'; g.fillRect(0, 0, r.width, r.height);
  g.setTransform(d * Z.k, 0, 0, d * Z.k, d * Z.x, d * Z.y); g.lineJoin = 'round'; g.lineCap = 'round';
  for (const i of T.items.values()) if (i.type === 'verwijzing' && zicht(i.bb)) { g.fillStyle = VLAG[T.vlag[i.id]?.status] || '#fff'; g.fillRect(i.bb[0], i.bb[1], i.bb[2] - i.bb[0], i.bb[3] - i.bb[1]); }
  g.lineWidth = Math.max(.15, px * .8); g.strokeStyle = '#cfd5da'; if (bg.lijn) g.stroke(bg.lijn);
  g.strokeStyle = '#5b6670'; if (bg.sym) g.stroke(bg.sym);
  const st = keuze?.soort === 'conn' ? streng(keuze.id) : keuze?.soort === 'item' && !KNOOP(T.items.get(keuze.id)?.type) ? new Set() : new Set();
  if (st.size) { g.strokeStyle = '#ffd54f'; g.lineWidth = Math.max(2.4, 9 * px); for (const i of st) { lijn(T.conns.get(i).geom); g.stroke(); } }
  const lw = Math.max(.55, 1.5 * px);
  for (const c of T.conns.values()) {
    g.strokeStyle = KLEUR[c.medium] || '#444'; g.lineWidth = c.medium === 'signaal' ? lw * .7 : lw; lijn(c.geom); g.stroke();
    if (c.bron === 'auto' && Z.k > 1.5) { g.save(); g.strokeStyle = '#fff'; g.setLineDash([1, 1.4]); g.lineWidth = lw * .5; g.stroke(); g.restore(); }
    if (Math.abs(c.dir) === 1 && Z.k > 2.2 && c.medium !== 'signaal') pijl(c);
  }
  if (Z.k > 1.4) { g.fillStyle = '#1c2733'; for (const [x, y, h, rot, s] of bg.t) { if (h * Z.k < 5 || x < x0 - 60 || x > x1 || y < y0 - 60 || y > y1 + 60) continue; g.save(); g.translate(x, y); if (rot) g.rotate(-rot * Math.PI / 180); g.font = `${h * 1.25}px "Segoe UI",Verdana,sans-serif`; g.fillText(s, 0, 0); g.restore(); } }
  if (Z.k > 1.1 || keuze?.soort === 'item') for (const i of T.items.values()) if (i.type === 'instrument' && (i.meet || i.meet_xy)) {
    const kies = keuze?.soort === 'item' && (keuze.id === i.id || keuze.id === i.meet); if (!kies && Z.k <= 1.1) continue;
    const [x, y] = mid(i), [a, b] = meetPunt(i); g.strokeStyle = g.fillStyle = '#8e24aa'; g.globalAlpha = kies ? 1 : .55; g.lineWidth = (kies ? 3 : 1.4) * px; lijn([[x, y], [a, b]]); g.stroke(); rond(a, b, (kies ? 5 : 3) * px); g.fill();
    if (kies) { const m = 2 * px, r = Math.min(i.bb[2] - i.bb[0], i.bb[3] - i.bb[1]) / 2 + m; g.beginPath(); g.roundRect(i.bb[0] - m, i.bb[1] - m, i.bb[2] - i.bb[0] + 2 * m, i.bb[3] - i.bb[1] + 2 * m, r); g.stroke(); } g.globalAlpha = 1;
  }
  for (const i of T.items.values()) {
    if (!zicht(i.bb)) continue; const [x, y] = mid(i), t = i.type;
    if (t === 'eind') { g.strokeStyle = '#c62828'; g.lineWidth = 2.5 * px; rond(x, y, Math.max(.9, 6 * px)); g.stroke(); }
    else if (t === 'knoop') { if (Z.k > 1.2 && T.aan.get(i.id)?.length > 2) { g.fillStyle = '#1c2733'; rond(x, y, Math.max(.45, 1.8 * px)); g.fill(); } }
    else if (t === 'grens') { g.strokeStyle = '#5b6875'; g.lineWidth = 2 * px; const q = Math.max(.7, 4 * px); g.strokeRect(x - q, y - q, 2 * q, 2 * q); }
    else {
      if (t === 'onbekend' || i.eigen || t === 'apparaat') { g.strokeStyle = t === 'onbekend' ? '#b35c00' : '#0b5cad'; g.lineWidth = 1.5 * px; g.strokeRect(i.bb[0], i.bb[1], i.bb[2] - i.bb[0], i.bb[3] - i.bb[1]); if (i.eigen && i.tag && Z.k > 1.4) { g.fillStyle = '#0b5cad'; g.font = `${Math.max(2.5, 11 * px)}px "Segoe UI",Verdana`; g.fillText(i.tag, i.bb[0], i.bb[1] - 1); } }
      if (Z.k > 3.2 || keuze?.id === i.id) for (const p of T.ports.get(i.id) || []) { const q = Math.max(.35, 3 * px); g.fillStyle = p.vrij ? '#fff' : '#0b5cad'; g.strokeStyle = '#0b5cad'; g.lineWidth = 1.2 * px; g.beginPath(); g.rect(p.x - q, p.y - q, 2 * q, 2 * q); g.fill(); g.stroke(); }
    }
  }
  if (keuze) {
    g.strokeStyle = '#0b5cad'; g.lineWidth = 3 * px;
    if (keuze.soort === 'item') { const i = T.items.get(keuze.id); if (i) { if (KNOOP(i.type)) { rond(...mid(i), 13 * px); g.stroke(); } else { const m = 1.5 * px, b = omtrek(i); g.strokeRect(b[0] - m, b[1] - m, b[2] - b[0] + 2 * m, b[3] - b[1] + 2 * m); poortNamen(i, px); } } }
    if (keuze.soort === 'rep' && T.nieuw.get(keuze.id)?.plek) { const [x, y] = T.nieuw.get(keuze.id).plek; g.strokeStyle = '#b35c00'; rond(x, y, Math.max(7, 26 * px)); g.stroke(); }
    if (keuze.soort === 'plek') { g.strokeStyle = '#b35c00'; rond(keuze.x, keuze.y, Math.max(7, 26 * px)); g.stroke(); }
  }
  if (keuze?.kand) keuze.kand.forEach((k, n) => { const [x, y] = mid(T.items.get(keuze.id)); g.strokeStyle = keuze.hover === n ? '#0b5cad' : '#0b5cad77'; g.setLineDash([5 * px, 4 * px]); g.lineWidth = (keuze.hover === n ? 3 : 1.5) * px; lijn([[x, y], [k.x, k.y]]); g.stroke(); g.setLineDash([]); g.fillStyle = '#0b5cad'; rond(k.x, k.y, 9 * px); g.fill(); g.fillStyle = '#fff'; g.font = `600 ${12 * px}px "Segoe UI",Verdana`; g.textAlign = 'center'; g.fillText(n + 1, k.x, k.y + 4.3 * px); g.textAlign = 'start'; });
  if (hang) { g.strokeStyle = '#ff8f00'; g.lineWidth = 3 * px; rond(hang.x, hang.y, 9 * px); g.stroke(); }
  const v = sleep?.van || eerstePunt;
  if (v && muis) { g.strokeStyle = '#ff8f00'; g.lineWidth = 2.5 * px; g.setLineDash([6 * px, 5 * px]); lijn([[v.x, v.y], hang ? [hang.x, hang.y] : muis]); g.stroke(); g.setLineDash([]); }
  if (sleep?.vak) { const [a, b] = sleep.vak; g.strokeStyle = '#0b5cad'; g.lineWidth = 2 * px; g.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]); }
}
function poortNamen(i, px) { const [cx, cy] = mid(i); g.font = `600 ${12 * px}px "Segoe UI",Verdana`; for (const p of T.ports.get(i.id) || []) { const w = g.measureText(p.naam).width, dx = p.x < cx - .01 ? -w - 9 * px : p.x > cx + .01 ? 9 * px : -w / 2, dy = p.x === cx || Math.abs(p.y - cy) > Math.abs(p.x - cx) * 1.5 ? (p.y < cy ? -9 * px : 18 * px) : 4 * px; g.fillStyle = '#ffffffe0'; g.fillRect(p.x + dx - 2 * px, p.y + dy - 12 * px, w + 4 * px, 16 * px); g.fillStyle = '#0b5cad'; g.fillText(p.naam, p.x + dx, p.y + dy); } }
function pijl(c) {
  let best = 0, s = null; for (let n = 1; n < c.geom.length; n++) { const a = c.geom[n - 1], b = c.geom[n], l = Math.hypot(b[0] - a[0], b[1] - a[1]); if (l > best) { best = l; s = [a, b, l]; } }
  if (!s || s[2] < 7) return; let [a, b, l] = s; if (c.dir < 0) [a, b] = [b, a]; const ux = (b[0] - a[0]) / l, uy = (b[1] - a[1]) / l, x = (a[0] + b[0]) / 2, y = (a[1] + b[1]) / 2, z = 1.3;
  g.fillStyle = g.strokeStyle; g.beginPath(); g.moveTo(x + ux * z, y + uy * z); g.lineTo(x - ux * z - uy * z * .8, y - uy * z + ux * z * .8); g.lineTo(x - ux * z + uy * z * .8, y - uy * z - ux * z * .8); g.fill();
}
// wat ligt er onder de muis?
function opLijn(geom, x, y) { let b = [1e9, 0, 0]; for (let n = 1; n < geom.length; n++) { const [ax, ay] = geom[n - 1], [bx, by] = geom[n], dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy, t = l ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l)) : 0, qx = ax + t * dx, qy = ay + t * dy, d = Math.hypot(x - qx, y - qy); if (d < b[0]) b = [d, qx, qy]; } return b; }
const inVak = (b, x, y, m) => x >= b[0] - m && x <= b[2] + m && y >= b[1] - m && y <= b[3] + m;
function raak(x, y, wat = 'alles') {
  const r = 11 / Z.k; let b = null; const beter = (d, o) => { if (d <= r && (!b || d < b.d)) b = {d, ...o}; };
  if (wat !== 'leiding') {
    for (const i of T.items.values()) if (KNOOP(i.type)) { const [a, c] = mid(i); beter(Math.hypot(a - x, c - y) * (i.type === 'knoop' ? 1.6 : .6), {soort:'item', id:i.id, x:a, y:c, type:i.type}); }
    if (Z.k > 3.2 || wat === 'punt' || keuze?.soort === 'item') for (const [i, l] of T.ports) if (Z.k > 3.2 || wat === 'punt' || keuze?.id === i) for (const p of l) beter(Math.hypot(p.x - x, p.y - y) * .8, {soort:'poort', id:i, poort:p.naam, x:p.x, y:p.y});
    if (b && (b.type !== 'knoop' || wat === 'punt')) return b; b = null;
    let kl = 1e9; for (const i of T.items.values()) if (!KNOOP(i.type) && inVak(omtrek(i), x, y, 3 / Z.k)) { const o = (i.bb[2] - i.bb[0]) * (i.bb[3] - i.bb[1]); if (o < kl) { kl = o; b = {soort:'item', id:i.id, x:mid(i)[0], y:mid(i)[1], type:i.type}; } }
    if (b && kl < 4000 && T.items.get(b.id).type !== 'lekbak') return b;  // achter een lekbak lopen leidingen langs
  }
  const vak = b; b = null;
  for (const c of T.conns.values()) { const [d, qx, qy] = opLijn(c.geom, x, y); beter(d, {soort:'conn', id:c.id, x:qx, y:qy}); }
  return b || vak;
}
const alsPunt = h => h.soort === 'conn' ? {leiding:h.id, x:h.x, y:h.y} : {item:h.id, ...(h.poort ? {poort:h.poort} : {})};
function zetStand(s) {
  if (s !== 'nieuw' && !ST.project) return;
  stand = s; eerstePunt = null; vraagPunt = null; $$('#balk [data-stand]').forEach(b => b.classList.toggle('aan', b.dataset.stand === s)); $('#nieuwtype').hidden = s !== 'nieuw';
  tip(); doek.style.cursor = s === 'kies' ? 'default' : 'crosshair'; teken();
}
function tip(t) { $('#tip').textContent = t ?? (vraagPunt ? vraagPunt.tekst : {kies:'', verbind:eerstePunt ? 'Klik op het tweede punt: poort, open einde of leiding' : 'Klik op het eerste punt: poort, open einde of leiding', knip:'Klik op een leiding om hem daar door te knippen', nieuw:'Kies de soort en teken een vak om het onderdeel'}[stand]); }

doek.addEventListener('wheel', e => { e.preventDefault(); const f = Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0016)), k = Math.max(.05, Math.min(80, Z.k * f)); Z.x = e.offsetX - (e.offsetX - Z.x) * k / Z.k; Z.y = e.offsetY - (e.offsetY - Z.y) * k / Z.k; Z.k = k; teken(); }, {passive:false});
doek.addEventListener('contextmenu', e => e.preventDefault());
doek.addEventListener('pointerdown', e => {
  if (!T) return; doek.focus(); doek.setPointerCapture(e.pointerId); const w = naarW(e.offsetX, e.offsetY);
  sleep = {sx:e.offsetX, sy:e.offsetY, z:{...Z}, knop:e.button, weg:false};
  if (e.button) return;
  if (stand === 'nieuw' && !vraagPunt) { sleep.vak = [w, w]; return; }
  if (stand === 'kies' && !vraagPunt) { const h = raak(...w); if (h && (h.soort === 'poort' || h.type === 'eind')) sleep.kan = h; }
});
doek.addEventListener('pointermove', e => {
  if (!T) return; muis = naarW(e.offsetX, e.offsetY);
  if (sleep) {
    if (!sleep.weg && Math.hypot(e.offsetX - sleep.sx, e.offsetY - sleep.sy) > 4) { sleep.weg = true; if (sleep.kan) sleep.van = sleep.kan; }
    if (sleep.vak) sleep.vak[1] = muis;
    else if (sleep.van) { hang = raak(...muis, 'punt'); if (hang && hang.id === sleep.van.id && hang.poort === sleep.van.poort) hang = null; tip('Laat los op een poort, open einde of leiding'); }
    else if (sleep.weg) { Z.x = sleep.z.x + e.offsetX - sleep.sx; Z.y = sleep.z.y + e.offsetY - sleep.sy; }
    return teken();
  }
  const h = stand === 'nieuw' && !vraagPunt ? null : raak(...muis, stand === 'verbind' || vraagPunt && !vraagPunt.vrij && !vraagPunt.doel ? 'punt' : stand === 'knip' ? 'leiding' : 'alles');
  const oud = hang; hang = h && (stand !== 'kies' || vraagPunt || h.soort === 'poort' || h.type === 'eind') ? h : null;
  if (stand === 'kies' && !vraagPunt) doek.style.cursor = h ? 'pointer' : 'default';
  if (oud || hang || eerstePunt) teken();
});
doek.addEventListener('pointerup', async e => {
  const s = sleep; sleep = null; if (!s || !T) return; const w = naarW(e.offsetX, e.offsetY);
  if (s.vak) { const [a, b] = s.vak, bb = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]; let [bw, bh] = [bb[2] - bb[0], bb[3] - bb[1]]; if (!s.weg) { bw = bh = 5; } if (Math.min(bw, bh) < .5) return teken(); const cx = s.weg ? (bb[0] + bb[2]) / 2 : w[0], cy = s.weg ? (bb[1] + bb[3]) / 2 : w[1]; await doe('nieuw_onderdeel', {sheet:tekNr, type:$('#nieuwtype').value, x:cx, y:cy, b:bw, h:bh}, r => { zetStand('kies'); selecteer({soort:'item', id:r.item}); $('#f-tag')?.focus(); }); return; }
  if (s.van) { const h = hang; hang = null; tip(); if (h) await verbind(alsPunt(s.van), alsPunt(h)); return teken(); }
  if (s.weg || s.knop) return;
  if (vraagPunt) { const v = vraagPunt; const h = v.vrij ? {x:w[0], y:w[1]} : raak(...w, v.doel ? 'alles' : 'punt'); if (!h) return; vraagPunt = null; hang = null; tip(); await v.klaar(h); return teken(); }
  if (stand === 'verbind') { const h = raak(...w, 'punt'); if (!h) return meld('Hier zit geen poort, einde of leiding.', true); if (!eerstePunt) { eerstePunt = h; tip(); return teken(); } const a = eerstePunt; eerstePunt = null; hang = null; await verbind(alsPunt(a), alsPunt(h)); tip(); return; }
  if (stand === 'knip') { const h = raak(...w, 'leiding'); if (h?.soort === 'conn') await doe('knip', {leiding:h.id, x:h.x, y:h.y}); return; }
  const h = raak(...w); if (!h) { keuze = null; laadPaneel(); return teken(); }
  selecteer({soort:h.soort === 'poort' ? 'item' : h.soort, id:h.id});
});
doek.addEventListener('dblclick', () => { if (keuze?.soort === 'item' && T.naar[keuze.id]) springNaar(T.naar[keuze.id][0]); });
const springNaar = n => kiesTekening(n.sheet, {soort:'item', id:n.item});
async function verbind(van, naar) { const na = keuze; await doe('verbind', {van, naar}, () => { if (tab === 'einden' && na?.uitLijst) volgende(na.uitLijst); }); }

// ---------------------------------------------------------------- rechterpaneel
function selecteer(k, zoom, uit) {
  keuze = {...k}; if (uit !== undefined) keuze.uitLijst = uit;
  if (zoom) { if (k.soort === 'item') { const i = T.items.get(k.id); if (i) naarPlek(...mid(i), Math.max(130, (i.bb[2] - i.bb[0]) * 2.5)); } else if (k.soort === 'rep') { const p = T.nieuw.get(k.id)?.plek; if (p) naarPlek(...p); } else if (k.soort === 'conn') { const c = T.conns.get(k.id); if (c) naarPlek(...c.geom[c.geom.length >> 1]); } }
  laadPaneel(); teken();
}
const TABS = [['einden','Open einden'],['nakijken','Nakijken'],['controle','Controle'],['logboek','Logboek']];
let lijstVoor = {};
async function laadPaneel() {
  if (!T) return; const s = tekNr, t = ST.project.tekeningen.find(x => x.id === s);
  const [e, n, c] = await Promise.all(['einden','nakijken','controle'].map(w => api(`werk/${w}?sheet=${encodeURIComponent(s)}`)));
  if (s !== tekNr) return;
  lijstVoor = {einden:e, nakijken:n, controle:c, zeker:n.filter(x => x.wie === 'auto' && x.zeker === 'hoog').length};
  const tel = {einden:e.length, nakijken:t?.nakijken ?? 0, controle:c.length};
  $('#tabs').innerHTML = TABS.map(([k, v]) => `<button data-tab="${k}" class="${tab === k ? 'aan' : ''}">${v}${tel[k] ? ` ${tel[k]}` : ''}</button>`).join('');
  paneel();
}
function paneel() {
  const P = $('#paneel'), k = keuze;
  if (k?.soort === 'item') { const i = T.items.get(k.id); if (i) return i.type === 'eind' ? pEind(P, i) : KNOOP(i.type) ? pGrens(P, i) : pOnderdeel(P, i); }
  if (k?.soort === 'conn' && T.conns.has(k.id)) return pLeiding(P, T.conns.get(k.id));
  ({einden:pEinden, nakijken:pNakijken, controle:pControle, logboek:pLog}[tab])(P);
}
const terug = () => '<button class="stil" id="terug" style="margin:-4px 0 6px -10px">← Lijst</button>';
function zetTerug() { const b = $('#terug'); if (b) b.onclick = () => { keuze = null; paneel(); teken(); }; }
function volgende(n) { const l = lijstVoor.einden; if (!l.length) { keuze = null; paneel(); meld('Alle open einden op deze tekening zijn klaar.'); return teken(); } const e = l[Math.min(n, l.length - 1)]; selecteer({soort:'item', id:e.id}, true, Math.min(n, l.length - 1)); }

function pEinden(P) {
  const l = lijstVoor.einden;
  P.innerHTML = l.length ? `<h2>${l.length} open einde${l.length > 1 ? 'n' : ''}</h2><p class="klein zacht">Deze kon het programma niet zelf oplossen. Klik er een aan.</p>` + l.map((e, n) => `<button class="kaart" data-n="${n}"><div class="kop"><b><i style="display:inline-block;width:11px;height:11px;border-radius:3px;background:${KLEUR[e.medium]}"></i> ${esc(SO.media[e.medium])}</b></div><p>${e.van ? 'Komt van ' + esc(e.van) : 'Zit nergens aan vast'}</p></button>`).join('')
    : '<h2>Geen open einden</h2><p class="zacht">Op deze tekening is alles aangesloten.</p><button id="volgtek">Volgende tekening met open einden</button>';
  P.querySelectorAll('[data-n]').forEach(b => b.onclick = () => selecteer({soort:'item', id:l[b.dataset.n].id}, true, +b.dataset.n));
  if ($('#volgtek')) $('#volgtek').onclick = prob(() => volgendeTekening('open'));
}
async function volgendeTekening(veld) { const l = ST.project.tekeningen, n = l.findIndex(t => t.id === tekNr), v = [...l.slice(n + 1), ...l.slice(0, n)].find(t => t[veld]); if (!v) return meld('Er zijn geen tekeningen meer met werk. Klaar!'); keuze = null; await kiesTekening(v.id); }
async function pEind(P, i) {
  const k = keuze, e = lijstVoor.einden.find(x => x.id === i.id), c = T.conns.get((T.aan.get(i.id) || [])[0]);
  const n = lijstVoor.einden.indexOf(e); if (k.uitLijst === undefined && n >= 0) k.uitLijst = n;
  P.innerHTML = `${terug()}<div class="groep" style="margin-top:0"><h2>Open einde ${n + 1} van ${lijstVoor.einden.length}</h2><span><button id="vorig" title="Vorige (↑)">↑</button> <button id="volg" title="Volgende (↓)">↓</button></span></div>
  <p>${esc(SO.media[c?.medium])}${e?.van ? `, komt van <b>${esc(e.van)}</b>` : ''}</p><h3>Verbinden met</h3><div id="kand"><p class="zacht">Zoeken…</p></div>
  <button id="zelf">Zelf aanwijzen op de tekening</button><h3>Of: dit einde klopt zo. Het is een</h3><div class="knoppen">${Object.entries(SO.einden).map(([a, b]) => `<button data-e="${a}">${esc(b)}</button>`).join('')}</div>
  <h3>Of</h3><button class="weg" id="wegl">Dit stukje leiding verwijderen</button>`;
  zetTerug(); $('#vorig').onclick = () => volgende(Math.max(0, n - 1)); $('#volg').onclick = () => volgende(n + 1 >= lijstVoor.einden.length ? 0 : n + 1);
  $('#zelf').onclick = () => { vraagPunt = {tekst:'Klik op een poort, open einde of leiding', klaar:h => verbind({item:i.id}, alsPunt(h))}; tip(); };
  P.querySelectorAll('[data-e]').forEach(b => b.onclick = async () => { let t = ''; if (b.dataset.e === 'buiten') { t = prompt('Waar gaat deze leiding naartoe?', '') ?? null; if (t === null) return; } await doe('einde', {eind:i.id, soort:b.dataset.e, tekst:t}, () => volgende(k.uitLijst ?? 0)); });
  $('#wegl').onclick = () => doe('verwijder_leiding', {leiding:c.id}, () => volgende(k.uitLijst ?? 0));
  const l = await api('werk/kandidaten?eind=' + encodeURIComponent(i.id)); if (keuze !== k || !$('#kand')) return;
  k.kand = l; $('#kand').innerHTML = l.length ? l.map((x, m) => `<button class="kand" data-k="${m}"><kbd>${m + 1}</kbd><span>${esc(x.tekst)}</span><small class="zacht">${x.afstand} mm${x.recht ? ', recht' : ''}</small></button>`).join('') : '<p class="zacht">Niets in de buurt gevonden.</p>';
  $$('#kand [data-k]').forEach(b => { b.onclick = () => verbind({item:i.id}, l[b.dataset.k].naar); b.onmouseenter = () => { k.hover = +b.dataset.k; teken(); }; b.onmouseleave = () => { k.hover = null; teken(); }; });
  teken();
}
function pGrens(P, i) {
  const l = T.aan.get(i.id) || [];
  P.innerHTML = `${terug()}<h2>${i.type === 'grens' ? esc(i.opm || 'Einde van de leiding') : 'T-stuk'}</h2><p class="zacht">${i.type === 'grens' ? 'Dit einde is als juist gemarkeerd.' : l.length + ' leidingen komen hier samen.'}</p>${i.type === 'grens' ? '<button id="open">Toch weer openzetten</button>' : ''}`;
  zetTerug(); if ($('#open')) $('#open').onclick = () => doe('heropen_einde', {eind:i.id});
}
// ---- nakijken
function pNakijken(P) {
  const alle = lijstVoor.nakijken, l = alle.filter(c => zekerOok || !(c.wie === 'auto' && c.zeker === 'hoog')), gr = {};
  for (const c of l) (gr[c.wie === 'auto' ? REP[c.op] || c.op : 'Gedaan door ' + c.wie] ||= []).push(c);
  lijst = Object.values(gr).flat();
  P.innerHTML = `<h2>${l.length ? `${l.length} reparatie${l.length > 1 ? 's' : ''} nakijken` : 'Alles nagekeken'}</h2><p class="klein zacht">Dit heeft het programma of de AI gedaan. <kbd>G</kbd> goed, <kbd>F</kbd> fout: terugdraaien.</p>
  <label class="regel" style="padding-left:0"><input type="checkbox" id="zeker" ${zekerOok ? 'checked' : ''}> Ook ${lijstVoor.zeker} zekere reparaties tonen</label>
  ${Object.entries(gr).map(([k, v]) => `<div class="groep"><b>${esc(k)} (${v.length})</b><button data-alles="${esc(k)}">Alles goed</button></div>` + v.map(c => `<div class="kaart ${keuze?.id === c.id ? 'aan' : ''}" data-r="${c.id}" tabindex="0"><div class="kop"><b>${esc(c.titel)}</b>${c.zeker === 'laag' ? '<span class="n r">onzeker</span>' : ''}</div><p>${esc(c.reden)}</p>${keuze?.id === c.id ? `<div class="knoppen"><button class="hoofd" data-goed="${c.id}">Goed</button><button class="weg" data-fout="${c.id}">Fout, terugdraaien</button></div>` : ''}</div>`).join('')).join('')}
  ${l.length ? '' : '<button id="volgtek">Volgende tekening met reparaties</button>'}`;
  $('#zeker').onchange = e => { zekerOok = e.target.checked; paneel(); };
  P.querySelectorAll('[data-r]').forEach(b => b.onclick = e => { if (!e.target.closest('button')) kiesRep(+b.dataset.r); });
  P.querySelectorAll('[data-goed]').forEach(b => b.onclick = () => oordeel(+b.dataset.goed, true)); P.querySelectorAll('[data-fout]').forEach(b => b.onclick = () => oordeel(+b.dataset.fout, false));
  P.querySelectorAll('[data-alles]').forEach(b => b.onclick = prob(async () => { bezig++; try { await api('beoordeel', {ids:gr[b.dataset.alles].map(c => c.id), goed:true}); meld('Goedgekeurd'); keuze = null; await ververs(); } finally { bezig--; } }));
  if ($('#volgtek')) $('#volgtek').onclick = prob(() => volgendeTekening('nakijken'));
  P.querySelector('.kaart.aan')?.scrollIntoView({block:'nearest'});
}
function kiesRep(id) { keuze = {soort:'rep', id}; const p = T.nieuw.get(id)?.plek; if (p) naarPlek(...p); paneel(); teken(); }
const oordeel = prob(async (id, goed) => { const n = lijst.findIndex(c => c.id === id); bezig++; try { const r = await api('beoordeel', {ids:[id], goed}); meld(goed ? 'Goed' : 'Teruggedraaid'); await ververs(); const v = lijst[Math.min(n, lijst.length - 1)]; if (v) kiesRep(v.id); else { keuze = null; paneel(); } } finally { bezig--; } });
// ---- controle en logboek
function pControle(P) {
  const l = lijstVoor.controle, gr = {}; for (const c of l) (gr[c.soort] ||= []).push(c);
  P.innerHTML = `<h2>${l.length ? 'Klopt dit wel?' : 'Niets bijzonders gevonden'}</h2><p class="klein zacht">Geen fouten in de leidingen, wel dingen die opvallen.</p>` + Object.entries(gr).map(([k, v]) => `<div class="groep"><b>${esc(k)} (${v.length})</b></div>` + v.map(c => `<div class="kaart" data-i="${esc(c.item)}"><div class="kop"><b>${esc(c.label)}</b><button class="stil" data-ok="${esc(c.item)}" title="Deze melding is in orde">In orde</button></div><p>${esc(c.tekst)}</p></div>`).join('')).join('');
  P.querySelectorAll('[data-i]').forEach(b => b.onclick = e => { if (!e.target.closest('[data-ok]')) selecteer({soort:'item', id:b.dataset.i}, true); });
  P.querySelectorAll('[data-ok]').forEach(b => b.onclick = prob(async () => { bezig++; try { await api('klopt', {item:b.dataset.ok}); await ververs(); } finally { bezig--; } }));
}
const pLog = prob(async P => {
  const l = await api(`werk/logboek?wie=mensen&sheet=${encodeURIComponent(tekNr)}`); if (tab !== 'logboek' || keuze?.soort === 'item' || keuze?.soort === 'conn') return;
  P.innerHTML = `<h2>Logboek</h2><p class="klein zacht">Wat jij en de AI op deze tekening hebben veranderd. Nieuwste boven.</p>` + (l.map(c => `<div class="kaart" data-l="${c.id}"><div class="kop"><b ${c.status === 'terug' ? 'style="text-decoration:line-through"' : ''}>${esc(c.titel)}</b></div><p>${esc(c.wie)}, ${esc(c.tijd.slice(8, 10) + '-' + c.tijd.slice(5, 7) + ' ' + c.tijd.slice(11, 16))}${c.reden ? '. ' + esc(c.reden) : ''}</p>${c.status !== 'terug' ? `<button data-t="${c.id}">Terugdraaien</button>` : '<p>Teruggedraaid</p>'}</div>`).join('') || '<p>Nog niets.</p>');
  P.querySelectorAll('[data-l]').forEach(b => b.onclick = e => { if (e.target.closest('button')) return; const c = l.find(x => x.id === +b.dataset.l); if (c.plek) { keuze = {soort:'plek', x:c.plek[0], y:c.plek[1]}; naarPlek(...c.plek); } });
  P.querySelectorAll('[data-t]').forEach(b => b.onclick = prob(async () => { bezig++; try { await api('beoordeel', {ids:[+b.dataset.t], goed:false}); meld('Teruggedraaid'); await ververs(); } finally { bezig--; } }));
});
// ---- leiding
function pLeiding(P, c) {
  const st = streng(c.id), n = i => { const it = T.items.get(i); return it ? esc(label(it)) : 'andere tekening'; };
  P.innerHTML = `${terug()}<h2>Leiding</h2><table><tr><th>Van (a)<td>${it(c.a, c.ap)}<td><button data-v="a">Verplaats</button><tr><th>Naar (b)<td>${it(c.b, c.bp)}<td><button data-v="b">Verplaats</button></table>
  <label class="veld">Medium ${c.mlaag ? (c.medium === 'service' ? '' : '(afgeleid uit vlaggen en teksten)') : c.mbron === 'hand' ? '(met de hand gezet)' : ''}<select id="f-med">${Object.entries(SO.media).map(([k, v]) => `<option value="${k}" ${k === c.medium ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>${c.mlaag ? '<p class="klein zacht">Klopt het niet? Kies het goede medium. Aansluitende hulpleidingen zonder eigen vlag nemen het over.</p>' : ''}
  <h3>Stroomrichting ${c.dirbron === 'afgeleid' ? '(uitgerekend)' : c.dirbron === 'aanname' ? '(aanname)' : c.dirbron === 'pijl' ? '(pijl op tekening)' : c.dirbron === 'hand' ? '(door jou gezet)' : ''}</h3><div class="knoppen">${[[1, 'a → b'], [-1, 'b → a'], [2, 'Beide'], [0, 'Onbekend']].map(([v, t]) => `<button data-d="${v}" class="${c.dir === v ? 'hoofd' : ''}">${t}</button>`).join('')}</div>
  <div style="display:flex;gap:8px"><label class="veld" style="flex:1">Diameter<input id="f-dn" value="${esc(c.dn)}" placeholder="bijv. DN65"></label><label class="veld" style="flex:1">Leidingnummer<input id="f-nr" value="${esc(c.lijnnr)}" placeholder="bijv. PL100101"></label></div>
  <p class="klein zacht">Dit geldt voor de hele gele lijn${st.size > 1 ? `, ${st.size} stukken,` : ''} tot het volgende onderdeel of T-stuk.</p>
  <h3>Dit stukje</h3><div class="knoppen"><button id="knip">Doorknippen <kbd>K</kbd></button><button id="wegl" class="weg">Verwijderen <kbd>Del</kbd></button></div>${c.bron === 'auto' ? '<p class="klein zacht">Dit stukje is door het programma toegevoegd.</p>' : c.bron === 'hand' ? '<p class="klein zacht">Dit stukje is later met de hand of door de AI toegevoegd.</p>' : ''}`;
  function it(i, p) { const o = T.items.get(i); return `<button class="link" data-ga="${esc(i)}">${n(i)}${p ? '.' + esc(p) : ''}</button>`; }
  const zet = v => doe('leiding', {leiding:c.id, ...v});
  zetTerug(); ga(P); $('#f-med').onchange = e => zet({medium:e.target.value}); $('#f-dn').onchange = e => zet({dn:e.target.value.trim()}); $('#f-nr').onchange = e => zet({lijnnr:e.target.value.trim()});
  P.querySelectorAll('[data-d]').forEach(b => b.onclick = () => zet({richting:+b.dataset.d}));
  P.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { vraagPunt = {tekst:'Klik op het nieuwe aansluitpunt', klaar:h => doe('aansluiting_verplaatsen', {leiding:c.id, kant:b.dataset.v, naar:alsPunt(h)})}; tip(); });
  $('#knip').onclick = () => zetStand('knip'); $('#wegl').onclick = verwijder;
}
const ga = P => P.querySelectorAll('[data-ga]').forEach(b => b.onclick = () => T.items.has(b.dataset.ga) && selecteer({soort:'item', id:b.dataset.ga}, true));
// ---- onderdeel
function overkant(i, poort) { // eerste onderdelen achter deze poort
  const uit = [], gez = new Set(), st = [];
  for (const id of T.aan.get(i) || []) { const c = T.conns.get(id); if (c.a === i && c.ap === poort) { st.push([c.b, c.bp]); gez.add(id); } else if (c.b === i && c.bp === poort) { st.push([c.a, c.ap]); gez.add(id); } }
  while (st.length && uit.length < 6) { const [j, q] = st.pop(), t = T.items.get(j); if (!t) continue; if (t.type !== 'knoop') { uit.push([j, t.type === 'eind' ? 'open einde' : label(t) + (q && q !== 'aansl' && q !== 'signaal' ? '.' + q : '')]); continue; } for (const id of T.aan.get(j) || []) if (!gez.has(id)) { gez.add(id); const c = T.conns.get(id); st.push(c.a === j ? [c.b, c.bp] : [c.a, c.ap]); } }
  return uit;
}
let standNu = null;
function pSensor(P, i) {
  const o = i.meet && T.items.get(i.meet), los = !o && !i.meet_xy, lijnen = (T.aan.get(i.id) || []).map(c => T.conns.get(c)).map(c => c.a === i.id ? [c.b, c.bp] : [c.a, c.ap]);
  P.innerHTML = `${terug()}<h2>${esc(i.tag || 'Sensor zonder tag')}</h2><p>${esc(i.wat || 'Sensor')}</p>
  <h3>Meet aan</h3><p>${o ? `<button class="link" data-ga="${esc(o.id)}">${esc(label(o))}</button>` : i.meet_xy ? 'Een leiding (paarse stip)' : 'Nog niet gekoppeld'}</p>
  <div class="knoppen"><button class="${los ? 'hoofd' : ''}" id="kop">${los ? 'Koppelen' : 'Anders koppelen'}</button>${los ? '' : '<button class="weg" id="ontk">Loskoppelen</button>'}</div>
  ${lijnen.length ? `<h3>Signaal loopt naar</h3><p>${lijnen.map(([j, q]) => T.items.get(j) ? `<button class="link" data-ga="${esc(j)}">${esc(T.items.get(j).type === 'eind' ? 'open einde' : label(T.items.get(j)))}${q && q !== 'signaal' ? '.' + esc(q) : ''}</button>` : '').join('<br>')}</p>` : ''}
  <label class="veld">Tag<input id="f-tag" value="${esc(i.tag)}" placeholder="bijv. LSHH100105"></label>${i.functies?.length ? `<p class="klein zacht">In het bolletje: ${esc(i.functies.join(', '))}</p>` : ''}`;
  zetTerug(); ga(P); $('#f-tag').onchange = e => doe('wijzig', {item:i.id, tag:e.target.value});
  $('#kop').onclick = () => { vraagPunt = {doel:true, tekst:'Klik op de tank, het onderdeel of de leiding waar deze sensor meet', klaar:h => doe('koppel_sensor', {sensor:i.id, naar:h.soort === 'conn' ? {leiding:h.id, x:h.x, y:h.y} : {item:h.id}})}; tip(); };
  if ($('#ontk')) $('#ontk').onclick = () => doe('koppel_sensor', {sensor:i.id});
}
function pOnderdeel(P, i) {
  const pl = T.ports.get(i.id) || [], t = SO.types[i.type], nr = T.naar[i.id] || [], sens = [...T.items.values()].filter(x => x.type === 'instrument' && x.meet === i.id).sort((a, b) => (a.tag || '~') < (b.tag || '~') ? -1 : 1), zelfde = i.blok ? [...T.items.values()].filter(o => o.blok === i.blok).length : 0;
  if (!t) { // instrument, verwijzing
    if (i.type === 'instrument') return pSensor(P, i);
    P.innerHTML = `${terug()}<h2>${esc(label(i))}</h2><p class="zacht">${esc(SO.intern[i.type])}</p>
    ${i.type === 'verwijzing' ? `<h3>Loopt door naar</h3>${nr.map(n => `<p><button class="link" data-spring="${esc(n.item)}">${esc(n.sheet)}: ${esc(n.naam)}</button> <button class="weg" data-los="${esc(n.id)}">Losmaken</button></p>`).join('') || `<p>${esc(T.vlag[i.id]?.tekst || 'Nog niet gekoppeld.')}</p>${(T.vlag[i.id]?.kand || []).length ? '<h3>Past misschien</h3>' + T.vlag[i.id].kand.map(k => `<button class="kand" data-vk="${esc(k.item)}"><b>${esc(k.sheet)}</b><span>${esc(k.naam)}</span></button>`).join('') : ''}`}<label class="veld">Koppelen aan een vlag op een andere tekening<input id="f-vlag" placeholder="Zoek op code of naam"></label><div id="vlaguit"></div>` : `<label class="veld">Tag<input id="f-tag" value="${esc(i.tag)}"></label>`}`;
    zetTerug(); if ($('#f-tag')) $('#f-tag').onchange = e => doe('wijzig', {item:i.id, tag:e.target.value});
    P.querySelectorAll('[data-vk]').forEach(b => b.onclick = () => doe('verbind', {van:{item:i.id}, naar:{item:b.dataset.vk}}));
    P.querySelectorAll('[data-spring]').forEach(b => b.onclick = prob(() => springNaar(nr.find(n => n.item === b.dataset.spring)))); P.querySelectorAll('[data-los]').forEach(b => b.onclick = () => doe('verwijder_leiding', {leiding:b.dataset.los}));
    if ($('#f-vlag')) $('#f-vlag').oninput = prob(async e => { const q = e.target.value; const l = q.length > 1 ? (await api('werk/zoek?q=' + encodeURIComponent(q))).filter(x => x.soort.startsWith('Verwijzing') && x.sheet !== tekNr) : []; $('#vlaguit').innerHTML = l.slice(0, 15).map(x => `<button class="kand" data-x="${esc(x.id)}"><b>${esc(x.sheet)}</b><span>${esc(x.naam)}</span></button>`).join(''); $$('#vlaguit [data-x]').forEach(b => b.onclick = () => doe('verbind', {van:{item:i.id}, naar:{item:b.dataset.x}})); });
    return;
  }
  P.innerHTML = `${terug()}<h2>${esc(i.tag || t.naam)}</h2>
  <label class="veld">Tag<input id="f-tag" value="${esc(i.tag)}" placeholder="bijv. PV100101"></label>
  <label class="veld">Soort<select id="f-type">${['klep','apparaat','hulpstuk'].map(c => `<optgroup label="${{klep:'Kleppen',apparaat:'Apparaten',hulpstuk:'Hulpstukken'}[c]}">${Object.entries(SO.types).filter(([, v]) => v.cat === c).map(([k, v]) => `<option value="${k}" ${k === i.type ? 'selected' : ''}>${esc(v.naam)}</option>`).join('')}</optgroup>`).join('')}</select></label>
  ${i.blok ? `<label class="regel" style="padding:0"><input type="checkbox" id="f-alle"> Soort wijzigen voor alle blokken '${esc(i.blok)}' (${zelfde} op deze tekening)</label>` : ''}
  <h3>Poorten</h3><table>${pl.map(p => `<tr><td><input value="${esc(p.naam)}" data-pn="${esc(p.naam)}" title="Naam van de poort"><td>${overkant(i.id, p.naam).map(([j, n]) => `<button class="link" data-ga="${esc(j)}">${esc(n)}</button>`).join('<br>') || '<span class="zacht">vrij</span>'}<td>${p.vrij ? `<button data-pw="${esc(p.naam)}" class="weg" title="Poort verwijderen">×</button>` : ''}`).join('')}</table>
  <div class="knoppen"><button id="plus">+ Poort</button></div>
  <h3>Sensoren</h3>${sens.length ? `<table>${sens.map(x => `<tr><td><button class="link" data-ga="${esc(x.id)}">${esc(x.tag || 'zonder tag')}</button><td>${esc(x.wat)}<td><button class="weg" data-sl="${esc(x.id)}" title="Loskoppelen">×</button>`).join('')}</table>` : '<p class="zacht">Geen sensoren gekoppeld.</p>'}<div class="knoppen"><button id="splus">+ Sensor koppelen</button></div>
  ${pl.length > 1 && t.cat !== 'apparaat' || Object.keys(i.standen || {}).length ? '<div id="standen"></div>' : ''}
  <label class="veld">Opmerking<input id="f-opm" value="${esc(i.opm)}"></label>
  <h3>Onderdeel verwijderen</h3><div class="knoppen"><button class="weg" id="wegi">Verwijderen <kbd>Del</kbd></button>${pl.filter(p => !p.vrij && p.medium !== 'signaal').length === 2 ? '<button class="weg" id="wegd">Verwijderen en leiding doortrekken</button>' : ''}</div>`;
  zetTerug(); ga(P);
  $('#f-tag').onchange = e => doe('wijzig', {item:i.id, tag:e.target.value}); $('#f-opm').onchange = e => doe('wijzig', {item:i.id, opm:e.target.value});
  $('#f-type').onchange = e => doe('wijzig', {item:i.id, type:e.target.value, ...($('#f-alle')?.checked ? {alle_zelfde_blok:true} : {})});
  P.querySelectorAll('[data-pn]').forEach(b => b.onchange = () => doe('poort_hernoemen', {item:i.id, oud:b.dataset.pn, nieuw:b.value})); P.querySelectorAll('[data-pw]').forEach(b => b.onclick = () => doe('poort_verwijderen', {item:i.id, naam:b.dataset.pw}));
  $('#plus').onclick = () => { vraagPunt = {vrij:true, tekst:'Klik op de rand van het onderdeel waar de poort moet komen', klaar:h => doe('poort_toevoegen', {item:i.id, x:Math.max(i.bb[0], Math.min(i.bb[2], h.x)), y:Math.max(i.bb[1], Math.min(i.bb[3], h.y))})}; tip(); };
  P.querySelectorAll('[data-sl]').forEach(b => b.onclick = () => doe('koppel_sensor', {sensor:b.dataset.sl}));
  $('#splus').onclick = () => { vraagPunt = {doel:true, tekst:'Klik op de sensor die hieraan meet', klaar:h => T.items.get(h.id)?.type === 'instrument' ? doe('koppel_sensor', {sensor:h.id, naar:{item:i.id}}) : meld('Dat is geen sensor.', true)}; tip(); };
  $('#wegi').onclick = verwijder; if ($('#wegd')) $('#wegd').onclick = () => doe('verwijder_onderdeel', {item:i.id, doorverbinden:true}, () => { keuze = null; paneel(); });
  if ($('#standen')) standen(i, pl);
}
const GK = ['#0b5cad','#b35c00','#1f7a3a','#8e24aa'];
function standen(i, pl) {
  const st = i.standen || {}, nm = Object.keys(st); if (!nm.includes(standNu)) standNu = nm[0];
  const gr = (st[standNu] || []).map(g => [...g]), w = i.bb[2] - i.bb[0] || 5, h = i.bb[3] - i.bb[1] || 5, k = Math.min(200 / w, 90 / h), X = x => 160 + (x - (i.bb[0] + i.bb[2]) / 2) * k, Y = y => 85 + (y - (i.bb[1] + i.bb[3]) / 2) * k;
  const p2 = pl.filter(p => p.medium !== 'signaal' && p.naam !== 'ACT'), van = n => gr.findIndex(x => x.includes(n)), pos = Object.fromEntries(p2.map(p => [p.naam, [X(p.x), Y(p.y)]]));
  $('#standen').innerHTML = `<h3>Welke poorten staan open naar elkaar?</h3><div class="knoppen">${nm.map(n => `<button data-s="${esc(n)}" class="${n === standNu ? 'hoofd' : ''}">${esc(n)}</button>`).join('')}<button id="sn">+ Stand</button></div>
  ${standNu !== undefined ? `<svg viewBox="0 0 320 170"><rect x="${X(i.bb[0])}" y="${Y(i.bb[1])}" width="${w * k}" height="${h * k}" fill="#fff" stroke="#5b6670"/>${gr.map((x, n) => { const q = x.map(a => pos[a]).filter(Boolean), cx = q.reduce((a, b) => a + b[0], 0) / q.length, cy = q.reduce((a, b) => a + b[1], 0) / q.length; return q.map(b => `<line x1="${b[0]}" y1="${b[1]}" x2="${cx}" y2="${cy}" stroke="${GK[n % 4]}" stroke-width="5" stroke-linecap="round"/>`).join(''); }).join('')}
  ${p2.map(p => { const n = van(p.naam), [x, y] = pos[p.naam], l = x < 155, r = x > 165; return `<g class="poort" data-p="${esc(p.naam)}"><circle cx="${x}" cy="${y}" r="9" fill="${n < 0 ? '#fff' : GK[n % 4]}" stroke="${n < 0 ? '#8895a1' : GK[n % 4]}" stroke-width="2"/><text x="${l ? x - 13 : r ? x + 13 : x}" y="${l || r ? y + 5 : y < 85 ? y - 13 : y + 24}" text-anchor="${l ? 'end' : r ? 'start' : 'middle'}" font-size="13">${esc(p.naam)}</text></g>`; }).join('')}</svg>
  <p class="klein zacht">Klik op een poort: gelijke kleur is met elkaar verbonden, wit is dicht.</p><label class="regel" style="padding:0"><input type="checkbox" id="sg"> Ook voor gelijke kleppen (zelfde blok en poorten)</label><div class="knoppen"><button id="sh">Stand hernoemen</button><button id="sw" class="weg">Stand verwijderen</button></div>` : '<p class="zacht">Nog geen standen.</p>'}`;
  const zet = s => doe('standen', {item:i.id, standen:s, ...($('#sg')?.checked ? {alle_zelfde_soort:true} : {})});
  const schoon = s => Object.fromEntries(Object.entries(s).map(([a, b]) => [a, b.filter(x => x.length)]));
  $$('#standen [data-s]').forEach(b => b.onclick = () => { standNu = b.dataset.s; standen(i, pl); });
  $('#sn').onclick = () => { const n = prompt('Naam van de stand, bijv. "open"')?.trim(); if (n) { standNu = n; zet({...st, [n]: []}); } };
  $$('#standen [data-p]').forEach(b => b.onclick = () => { const n = b.dataset.p, o = van(n), g2 = gr.map(x => x.filter(y => y !== n)); let v = o + 1; if (v > g2.length || v > 3 || o >= 0 && gr[o].length === 1) v = -1; if (v >= 0) (g2[v] ||= []).push(n); zet(schoon({...st, [standNu]: g2})); });
  if ($('#sh')) $('#sh').onclick = () => { const n = prompt('Nieuwe naam', standNu)?.trim(); if (n && n !== standNu) { const o = Object.fromEntries(Object.entries(st).map(([a, b]) => [a === standNu ? n : a, b])); standNu = n; zet(o); } };
  if ($('#sw')) $('#sw').onclick = () => { const o = {...st}; delete o[standNu]; zet(o); };
}
async function verwijder() {
  if (keuze?.soort === 'conn') return doe('verwijder_leiding', {leiding:keuze.id}, () => { keuze = null; paneel(); });
  if (keuze?.soort === 'item') { const i = T.items.get(keuze.id); if (i.type === 'instrument') return meld('Een sensor kun je loskoppelen in het paneel rechts.', true); if (i.type === 'eind') return doe('verwijder_leiding', {leiding:T.aan.get(i.id)[0]}, () => volgende(keuze?.uitLijst ?? 0)); if (SO.types[i.type]) return doe('verwijder_onderdeel', {item:i.id}, () => { keuze = null; paneel(); }); }
}

// ---------------------------------------------------------------- kop, zoeken, toetsen
const terugstap = r => prob(async () => { bezig++; try { const c = await api('stap/' + r, {}); meld((r === 'ongedaan' ? 'Ongedaan: ' : 'Opnieuw: ') + c.titel); if (c.sheet && c.sheet !== tekNr && stap === 'nakijken') { await status(); await kiesTekening(c.sheet); } else await ververs(); if (c.plek && stap === 'nakijken') { const [x, y] = c.plek, r = doek.getBoundingClientRect(), sx = x * Z.k + Z.x, sy = y * Z.k + Z.y; if (sx < 0 || sy < 0 || sx > r.width || sy > r.height) naarPlek(x, y); } } finally { bezig--; } })();
$('#ongedaan').onclick = () => terugstap('ongedaan'); $('#opnieuw').onclick = () => terugstap('opnieuw');
$('#passend').onclick = zoomAlles; $('#alleenwerk').onchange = tekenLijst;
$('#stappen').onclick = e => { const s = e.target.dataset.stap; if (s) naarStap(s); };
$('#balk').onclick = e => { const s = e.target.closest('[data-stand]')?.dataset.stand; if (s) zetStand(s); };
$('#tekeningen').onclick = prob(async e => { const b = e.target.closest('[data-t]'); if (b) { keuze = null; await kiesTekening(b.dataset.t); } });
$('#tabs').onclick = e => { const t = e.target.closest('[data-tab]')?.dataset.tab; if (t) { tab = t; keuze = null; laadPaneel(); teken(); } };
$('#bestanden').onchange = $('#mapkeuze').onchange = prob(async e => { const f = [...e.target.files]; e.target.value = ''; await stuur(f); });
let zt; $('#zoek').oninput = e => { clearTimeout(zt); zt = setTimeout(prob(async () => { const q = e.target.value.trim(), u = $('#zoekuit'); if (q.length < 2 || !ST.project) return u.hidden = true; const l = await api('werk/zoek?q=' + encodeURIComponent(q)); u.hidden = false; u.innerHTML = l.map(x => `<button class="rij" data-id="${esc(x.id)}" data-s="${esc(x.sheet)}"><b>${esc(x.naam)}</b> <span class="zacht klein">${esc(x.sheet)}, ${esc(x.soort)}</span></button>`).join('') || '<p class="zacht" style="padding:0 10px">Niets gevonden</p>'; }), 150); };
$('#zoek').onkeydown = e => { if (e.key === 'Enter') $('#zoekuit .rij')?.click(); if (e.key === 'Escape') { e.target.value = ''; $('#zoekuit').hidden = true; doek.focus(); } };
$('#zoekuit').onclick = prob(async e => { const b = e.target.closest('[data-id]'); if (!b) return; $('#zoekuit').hidden = true; if (stap !== 'nakijken') naarStap('nakijken'); await kiesTekening(b.dataset.s, {soort:'item', id:b.dataset.id}); });
document.addEventListener('pointerdown', e => { for (const [m, k] of [['#projmenu','#projknop'],['#aimenu','#aiknop'],['#zoekuit','.zoek']]) if (!e.target.closest(m) && !e.target.closest(k)) $(m).hidden = true; });
$('#projknop').onclick = () => { const m = $('#projmenu'); m.hidden = !m.hidden; m.innerHTML = ST.projecten.map(p => `<button class="rij" data-p="${esc(p.naam)}"><b>${esc(p.naam)}</b>${p.naam === ST.project?.naam ? ' <span class="n g">open</span>' : ''}</button>`).join('') + `<div style="padding:10px"><label class="veld" style="margin-top:0">Nieuw project<input id="np" placeholder="Naam"></label><button id="npk">Maken</button><p class="klein zacht">Projecten staan in ${esc(ST.map)}</p></div>`;
  const open = prob(async (naam, nieuw) => { await api('project', {naam, nieuw}); m.hidden = true; tekNr = null; T = null; keuze = null; await status(); naarStap(nieuw || !ST.project.tekeningen.length ? 'inladen' : 'nakijken'); });
  m.querySelectorAll('[data-p]').forEach(b => b.onclick = () => open(b.dataset.p, false)); $('#npk').onclick = () => open($('#np').value, true); };
$('#aiknop').onclick = prob(async () => { const m = $('#aimenu'); if (!m.hidden) return m.hidden = true; const i = await api('mcp'); m.hidden = false; m.innerHTML = `<h2>AI-koppeling (MCP)</h2><p class="klein">Een lokaal model, bijvoorbeeld Qwen, kan dit project lezen en aanpassen. Wat de AI doet is meteen opgeslagen en staat bij Nakijken onder zijn eigen naam.</p>
  <label class="regel" style="padding:4px 0"><input type="checkbox" id="aim" ${ST.project?.ai_schrijven ? 'checked' : ''} ${ST.project ? '' : 'disabled'}> AI mag aanpassen</label>
  <h3>Adres</h3><pre>${esc(i.url)}</pre>${i.sleutel ? `<p class="klein">Vanaf een andere computer: gebruik de naam van deze computer in plaats van 127.0.0.1, met de header</p><pre>Authorization: Bearer ${esc(i.sleutel)}</pre>` : ''}<h3>LM Studio (mcp.json)</h3><pre>${esc(i.lmstudio)}</pre><details><summary>Qwen Code (settings.json)</summary><pre>${esc(i.qwen)}</pre></details><h3>Voorbeeldopdracht</h3><pre>${esc(i.opdracht.replace('…', tekNr || '…'))}</pre>`;
  $('#aim').onchange = prob(async e => { await api('instelling', {ai_schrijven:e.target.checked}); await status(); }); });
$('#hulp').innerHTML = `<h2>Bediening</h2><table>${[['Scrollen','In- en uitzoomen'],['Slepen op leeg vlak','Tekening verschuiven'],['Slepen vanaf een open einde of poort','Meteen een leiding trekken'],['Klik','Onderdeel of leiding kiezen'],['Dubbelklik op een vlag','Naar de andere tekening'],['V','Verbinden: klik twee punten'],['K','Leiding doorknippen'],['N','Gemist onderdeel toevoegen'],['Delete','Gekozen leiding of onderdeel verwijderen'],['1 tot 4','Open einde verbinden met dat voorstel'],['↓ ↑','Volgende of vorige in de lijst'],['G / F','Reparatie goed / fout, terugdraaien'],['Ctrl+Z / Ctrl+Y','Ongedaan maken / opnieuw'],['Ctrl+F','Zoeken'],['H','Hele tekening'],['Ctrl+S','Reservekopie (opslaan gaat vanzelf)'],['Esc','Stoppen met wat je doet']].map(([a, b]) => `<tr><td><b>${a}</b><td>${b}`).join('')}</table><form method="dialog"><button class="hoofd" style="margin-top:14px">Sluiten</button></form>`;
$('#hulpknop').onclick = () => $('#hulp').showModal();
document.addEventListener('keydown', e => {
  const inv = /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName) && document.activeElement.type !== 'checkbox', k = e.key.toLowerCase();
  if (e.ctrlKey || e.metaKey) {
    if (k === 'f') { e.preventDefault(); $('#zoek').focus(); $('#zoek').select(); }
    if (k === 's') { e.preventDefault(); if (document.activeElement?.blur) document.activeElement.blur(); if (ST.project) prob(async () => { const r = await api('kopie', {}); meld('Alles was al opgeslagen. Reservekopie gemaakt.'); })(); }
    if (!inv && k === 'z') { e.preventDefault(); terugstap(e.shiftKey ? 'opnieuw' : 'ongedaan'); } if (!inv && k === 'y') { e.preventDefault(); terugstap('opnieuw'); }
    return;
  }
  if (inv || $('#hulp').open || e.altKey) { if (e.key === 'Escape') document.activeElement.blur(); return; }
  if (k === '?') return $('#hulp').showModal();
  if (stap !== 'nakijken' || !T || e.repeat && !k.startsWith('arrow')) return;
  if (k === 'escape') { if (stand !== 'kies' || vraagPunt || eerstePunt) zetStand('kies'); else { keuze = null; paneel(); } hang = null; sleep = null; teken(); }
  else if (k === 'v') zetStand('verbind'); else if (k === 'k') zetStand('knip'); else if (k === 'n') zetStand('nieuw'); else if (k === 'h') zoomAlles();
  else if (k === 'delete' || k === 'backspace') { e.preventDefault(); verwijder(); }
  else if (/^[1-4]$/.test(k) && keuze?.kand?.[k - 1]) verbind({item:keuze.id}, keuze.kand[k - 1].naar);
  else if ((k === 'g' || k === 'f') && keuze?.soort === 'rep') oordeel(keuze.id, k === 'g');
  else if (k === 'arrowdown' || k === 'arrowup') { e.preventDefault(); const d = k === 'arrowdown' ? 1 : -1;
    if (tab === 'nakijken' && lijst.length) { const n = lijst.findIndex(c => c.id === keuze?.id); kiesRep(lijst[Math.max(0, Math.min(lijst.length - 1, n + d))].id); }
    else if (tab === 'einden' && lijstVoor.einden?.length) volgende(keuze?.uitLijst === undefined ? 0 : (keuze.uitLijst + d + lijstVoor.einden.length) % lijstVoor.einden.length); }
});
addEventListener('dragover', e => e.preventDefault()); addEventListener('drop', e => e.preventDefault());

prob(async () => {
  SO = await api('soorten'); KLEUR = SO.kleur; await status();
  $('#nieuwtype').innerHTML = Object.entries(SO.types).filter(([k]) => k !== 'onbekend').map(([k, v]) => `<option value="${k}">${esc(v.naam)}</option>`).join('');
  $('#legenda').innerHTML = '<details><summary>Kleuren</summary><div><i class="rond"></i> open einde</div>' + '<div id="lmedia"></div>' + `<div><i style="height:10px;background:${VLAG.gekoppeld}"></i>vlag gekoppeld</div><div><i style="height:10px;background:${VLAG.los}"></i>vlag nog los</div><div><i style="height:10px;background:${VLAG.ontbreekt}"></i>vlag naar iets buiten het project</div>` + '<div><i style="background:#8e24aa"></i>sensor meet hier</div></details>';
  zetStand('kies'); naarStap(ST.project?.tekeningen.length ? 'nakijken' : 'inladen'); luister();
})();
