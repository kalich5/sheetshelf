'use strict';
/* Notovník – webová aplikace (PWA) pro iPad a iPhone. Bez frameworku. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const app = $('#app');
const rotVer = {};                         // id stránky -> verze (po otočení se obrázek načte znovu)
const imgUrl = (id, thumb) => `/files/${thumb ? 'thumb' : 'page'}/${id}.jpg${rotVer[id] ? '?v=' + rotVer[id] : ''}`;
const fmtDate = iso => iso ? new Date(iso).toLocaleDateString(LOCALE, { day: 'numeric', month: 'numeric', year: 'numeric' }) : '';
const plural = (n, a, b, c) => `${n} ${LANG === 'cs' ? (n === 1 ? a : n >= 2 && n <= 4 ? b : c) : t(n === 1 ? a : c)}`;

// ------------------------------------------------------------------ API
async function api(path, opts = {}) {
  const o = { credentials: 'same-origin', redirect: 'manual', ...opts };
  if (o.json !== undefined) {
    o.body = JSON.stringify(o.json);
    o.headers = { ...(o.headers || {}), 'Content-Type': 'application/json' };
    delete o.json;
  }
  let r;
  try { r = await fetch(path, o); }
  catch (e) { if (navigator.onLine) toast(t('Server není dostupný – jsi online?')); throw e; }  // offline to řeší obrazovka V zařízení
  // Cloudflare Access při vypršelém přihlášení přesměruje na svou přihlašovací stránku
  if (r.status === 401 || r.type === 'opaqueredirect') { if (r.type === 'opaqueredirect') me.cloudflare = true, me.password_login = false; showLogin(); throw new Error('Nepřihlášeno'); }
  if (!r.ok) {
    let m = r.statusText;
    try { m = (await r.json()).detail || m; } catch (e) { /* nic */ }
    toast(t('Chyba: ') + t(m));
    throw new Error(m);
  }
  return (r.headers.get('content-type') || '').includes('json') ? r.json() : r;
}

let toastTimer;
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg; el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
}

let me = { password_login: true, cloudflare: false };
function showLogin() {
  const box = $('#login');
  box.hidden = false;
  const pw = me.password_login || !me.cloudflare;
  $('.pw', box).hidden = !pw; $('.cf', box).hidden = pw;
  const form = $('form', box);
  form.onsubmit = async e => {
    e.preventDefault();
    const r = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: form.token.value }) });
    if (r.ok) { box.hidden = true; route(); refreshBadges(); }
    else { $('.err', box).hidden = false; $('.err', box).textContent = t('Špatné heslo.'); }
  };
}

// ------------------------------------------------------------------ sestava (košík)
const SET_KEY = 'notovnik.sestava';
const getSet = () => JSON.parse(localStorage.getItem(SET_KEY) || '[]');
// rozpracovaná sestava je v zařízení (funguje offline); id/název = odkud byla otevřena ze serveru (E-04)
const SET_ID_KEY = 'notovnik.sestava.id', SET_NAME_KEY = 'notovnik.sestava.nazev';
function saveSet(items) { localStorage.setItem(SET_KEY, JSON.stringify(items)); refreshBadges(); }
function addToSet(item) {
  const s = getSet();
  if (s.some(x => x.k === item.k)) { toast(t('Už je v sestavě')); return; }
  s.push(item); saveSet(s); toast(t('Přidáno do sestavy ({n})', { n: s.length }));
}

async function refreshBadges() {
  const n = getSet().length;
  const bs = $('#badge-set'); bs.hidden = !n; bs.textContent = n;
  try {
    const st = await fetch('/api/stats', { credentials: 'same-origin' }).then(r => r.ok ? r.json() : null);
    if (st) { const br = $('#badge-rev'); br.hidden = !st.review; br.textContent = st.review; }
  } catch (e) { /* offline */ }
}

// ------------------------------------------------------------------ router
const routes = [
  [/^#\/?$/, viewLibrary, 'lib'],
  [/^#\/skladba\/(\d+)$/, viewPiece, 'lib'],
  [/^#\/nahrat$/, viewUpload, 'up'],
  [/^#\/kontrola$/, viewReview, 'rev'],
  [/^#\/sestava$/, viewSet, 'set'],
  [/^#\/stitky$/, viewTags, 'tags'],
  [/^#\/kos$/, viewTrash, 'lib'],
  [/^#\/offline$/, viewOffline, 'lib'],
];
let pollTimer = null;
function route() {
  clearTimeout(pollTimer);
  const h = location.hash || '#/';
  for (const [re, fn, tab] of routes) {
    const m = h.match(re);
    if (m) {
      $$('.tabbar a').forEach(a => a.classList.toggle('active', a.dataset.tab === tab));
      fn(...m.slice(1)).catch(err => {
        if (!navigator.onLine && fn !== viewOffline) return viewOffline();  // bez sítě ukázat, co je v zařízení
        if (err.message !== 'Nepřihlášeno') console.error(err);
      });
      return;
    }
  }
  location.hash = '#/';
}
window.addEventListener('hashchange', route);

// ------------------------------------------------------------------ společné kousky
let allTags = [];
async function loadTags() { allTags = await api('/api/tags'); return allTags; }

function cardHtml(p) {
  const snip = p.snippet ? esc(p.snippet).replace(/«/g, '<mark>').replace(/»/g, '</mark>').replace(/\n/g, ' · ') : '';
  return `<a class="card" href="#/skladba/${p.id}">
    ${p.needs_review ? `<span class="flag">${t('nové')}</span>` : ''}
    ${p.favorite ? `<span class="fav" aria-label="${t('Oblíbená')}">★</span>` : ''}
    ${p.first_page ? `<img loading="lazy" src="${imgUrl(p.first_page, true)}" alt="">` : '<img alt="">'}
    <div class="meta"><b>${esc(p.title || t('Bez názvu'))}</b>
      <small>${esc(p.composer)}${p.composer ? ' · ' : ''}${plural(p.page_count, 'stránka', 'stránky', 'stránek')}</small>
      ${p.tags.length ? `<div class="tags">${p.tags.map(t => `<span>${esc(t)}</span>`).join('')}</div>` : ''}
      ${snip ? `<div class="snip">${snip}</div>` : ''}
    </div></a>`;
}

// K-08: zapsat hraní (bez připojení se tiše nezapíše)
const markPlayed = ids => ids.filter(Boolean).forEach(id => fetch(`/api/pieces/${id}/played`, { method: 'POST', credentials: 'same-origin' }).catch(() => {}));

// ------------------------------------------------------------------ knihovna
const lib = { q: '', tags: new Set(), key: '', instr: '', fav: false, review: false, items: [], total: 0, sort: localStorage.getItem('notovnik.sort') || 'new' };

async function viewLibrary() {
  app.innerHTML = `
    <div class="searchbar">
      <input type="search" id="q" placeholder="${t('Hledat název, skladatele, text písně…')}" value="${esc(lib.q)}" autocomplete="off">
    </div>
    <div class="chips" id="tagchips"></div>
    <div class="row" id="facets" style="gap:8px;margin:4px 0"></div>
    <div class="row" style="justify-content:space-between;margin:4px 0 12px">
      <small id="count"></small>
      <select id="sort" style="width:auto;padding:6px 10px" aria-label="${t('Řazení')}">
        ${[['new', t('Naposledy nahrané')], ['played', t('Naposledy hrané')], ['title', t('Podle názvu')], ['composer', t('Podle skladatele')]].map(([v, l]) =>
          `<option value="${v}" ${lib.sort === v ? 'selected' : ''}>${l}</option>`).join('')}
      </select>
    </div>
    <div class="grid" id="results"></div>
    <div class="more" id="more"></div>
    <div class="more"><a class="btn small" href="/api/backup.zip" download
      title="${t('PDF všech skladeb, MusicXML a seznam s názvy, štítky a texty')}">⤓ ${t('Záloha celé knihovny (ZIP)')}</a></div>
    <div class="more" id="off-link"></div>
    <div class="more" id="trash-link"></div>`;
  let timer;
  $('#q').addEventListener('input', e => {
    clearTimeout(timer);
    timer = setTimeout(() => { lib.q = e.target.value; loadLibrary(); }, 250);
  });
  $('#sort').onchange = e => { lib.sort = e.target.value; localStorage.setItem('notovnik.sort', lib.sort); loadLibrary(); };
  await loadTags();
  renderTagChips();
  renderFacets(await api('/api/facets'));
  await loadLibrary();
  const nOff = Object.keys(getOffline()).length;
  if (nOff && $('#off-link')) $('#off-link').innerHTML = `<a class="btn small" href="#/offline">📴 ${t('V zařízení ({n})', { n: nOff })}</a>`;
  const st = await api('/api/stats');
  if (st.trash && $('#trash-link')) $('#trash-link').innerHTML = `<a class="btn small" href="#/kos">🗑 ${t('Koš ({n})', { n: st.trash })}</a>`;
}

// K-09: filtry podle tóniny a obsazení (jen když nějaké skladby ty údaje mají)
function renderFacets(fc) {
  const sel = (id, label, list, cur) => list.length || cur ? `
    <select id="${id}" style="width:auto;padding:6px 10px" aria-label="${label}">
      <option value="">${label}: ${t('vše')}</option>
      ${list.map(f => `<option value="${esc(f.value)}" ${cur.toLowerCase() === f.value.toLowerCase() ? 'selected' : ''}>${esc(f.value)} (${f.count})</option>`).join('')}
    </select>` : '';
  $('#facets').innerHTML = sel('f-key', t('Tónina'), fc.music_key, lib.key) + sel('f-instr', t('Obsazení'), fc.instrumentation, lib.instr);
  if ($('#f-key')) $('#f-key').onchange = e => { lib.key = e.target.value; loadLibrary(); };
  if ($('#f-instr')) $('#f-instr').onchange = e => { lib.instr = e.target.value; loadLibrary(); };
}

function renderTagChips() {
  const used = allTags.filter(t => t.count > 0 || lib.tags.has(t.id)).sort((a, b) => b.count - a.count);
  $('#tagchips').innerHTML = `<button class="chip ${lib.fav ? 'on' : ''}" id="fav-chip" aria-pressed="${lib.fav}">★ ${t('Oblíbené')}</button>` + used.map(t =>
    `<button class="chip ${lib.tags.has(t.id) ? 'on' : ''}" data-id="${t.id}">${esc(t.name)} <small>${t.count}</small></button>`).join('');
  $$('#tagchips .chip').forEach(b => b.onclick = () => {
    const id = +b.dataset.id;
    lib.tags.has(id) ? lib.tags.delete(id) : lib.tags.add(id);
    renderTagChips(); loadLibrary();
  });
  $('#fav-chip').onclick = () => { lib.fav = !lib.fav; renderTagChips(); loadLibrary(); };
}

async function loadLibrary(append = false) {
  const params = new URLSearchParams({ q: lib.q, tags: [...lib.tags].join(','), key: lib.key, instr: lib.instr, fav: lib.fav ? 1 : 0, sort: lib.sort, limit: 60, offset: append ? lib.items.length : 0 });
  const res = await api('/api/pieces?' + params);
  lib.items = append ? lib.items.concat(res.items) : res.items;
  lib.total = res.total;
  const box = $('#results');
  if (!box) return;
  box.innerHTML = lib.items.map(cardHtml).join('') ||
    `<div class="empty" style="grid-column:1/-1">${lib.q || lib.tags.size || lib.key || lib.instr || lib.fav ? t('Nic nenalezeno.') : t('Zatím tu nic není. Začni tím, že nahraješ noty. ♫')}</div>`;
  $('#count').textContent = lib.total ? plural(lib.total, 'skladba', 'skladby', 'skladeb') : '';
  $('#sort').disabled = !!lib.q;  // při hledání se řadí podle shody
  $('#more').innerHTML = lib.items.length < lib.total ? `<button class="btn">${t('Načíst další')}</button>` : '';
  const mb = $('#more button'); if (mb) mb.onclick = () => loadLibrary(true);
}

// ------------------------------------------------------------------ detail skladby
async function viewPiece(id) {
  const [p] = await Promise.all([api('/api/pieces/' + id), loadTags()]);
  const idx = p.siblings.findIndex(s => s.id === p.id);
  const prev = idx > 0 ? p.siblings[idx - 1] : null;
  const pageIds = p.pages.map(pg => pg.id);
  app.innerHTML = `
    <a class="back" href="javascript:history.back()">‹ ${t('Zpět')}</a>
    <input class="title-input" id="f-title" type="text" value="${esc(p.title)}" placeholder="${t('Název skladby')}">
    <input class="composer-input" id="f-composer" type="text" value="${esc(p.composer)}" placeholder="${t('Skladatel / autor')}">
    <div class="row" style="gap:4px;flex-wrap:nowrap">
      <input class="composer-input" id="f-key" type="text" value="${esc(p.music_key || '')}" placeholder="${t('Tónina')}" aria-label="${t('Tónina')}">
      <input class="composer-input" id="f-instr" type="text" value="${esc(p.instrumentation || '')}" placeholder="${t('Obsazení')}" aria-label="${t('Obsazení')}">
    </div>
    <div class="tag-editor" id="tag-editor"></div>
    <div class="row actions">
      <button class="btn primary" id="a-play">▶ ${t('Hrát')}</button>
      <button class="btn" id="a-fav" aria-pressed="${!!p.favorite}">${p.favorite ? '★' : '☆'} ${t('Oblíbená')}</button>
      <button class="btn" id="a-set">＋ ${t('Do sestavy')}</button>
      <button class="btn" id="a-pdf">🖨 ${t('Tisk / PDF')}</button>
      <button class="btn" id="a-offline">⤓ ${t('Uložit do zařízení')}</button>
      ${p.ai ? `<button class="btn" id="a-ai" title="${t('AI znovu přečte stránky a doplní název, skladatele, text a štítky')}">🤖 ${t('Rozpoznat znovu')}</button>` : ''}
      ${p.needs_review ? `<button class="btn" id="a-ok">✓ ${t('Zkontrolováno')}</button>` : ''}
    </div>
    ${p.needs_review ? p.same_pages.map(s => `<div class="info">⚠ ${t('Stránka {n} vypadá stejně jako stránka {m} ve skladbě', { n: s.position, m: s.other_position })}
      <a href="#/skladba/${s.other_piece}">${esc(s.other_title || t('Bez názvu'))}</a>.</div>`).join('') : ''}
    <textarea id="f-notes" placeholder="${t('Poznámky – tónina, obsazení, pro koho, odkud to je…')}">${esc(p.notes)}</textarea>
    <details ${p.lyrics ? 'open' : ''} style="margin-top:10px"><summary>${t('Text písně')}${p.lyrics ? '' : ' ' + t('(zatím žádný)')}</summary>
      <textarea id="f-lyrics" style="min-height:120px;margin-top:8px" placeholder="${t('Text písně – doplní ho AI, nebo ho můžeš napsat/opravit sama')}">${esc(p.lyrics)}</textarea>
    </details>
    <div id="omr"></div>
    <details id="hist" style="margin-top:10px"><summary>${t('Historie změn')}</summary><div id="hist-list"></div></details>

    <h2>${t('Stránky ({n})', { n: p.pages.length })}</h2>
    <div class="pages">${p.pages.map((pg, i) => `
      <div class="pg" data-id="${pg.id}">
        <img loading="lazy" src="${imgUrl(pg.id, true)}" data-i="${i}" alt="${t('Stránka {n}', { n: i + 1 })}">
        <div class="cap">${t('Str.')} ${i + 1}${pg.source_page ? ' · ' + t('v souboru {n}', { n: pg.source_page }) : ''}${pg.ocr_status === 'error' ? ' · ' + t('OCR selhalo') : ''}</div>
        <div class="tools">
          <button data-act="rot" title="${t('Otočit')}">↻</button>
          <button data-act="split" title="${t('Odsud začíná jiná skladba')}" ${i === 0 ? 'disabled style="opacity:.25"' : ''}>✂</button>
          <button data-act="move" title="${t('Přesunout stránku')}">⇄</button>
          <button data-act="add" title="${t('Přidat stránku do sestavy')}">＋</button>
          <button data-act="del" title="${t('Smazat stránku')}">🗑</button>
        </div>
      </div>`).join('')}
    </div>
    <div class="info" id="move-panel" hidden></div>

    <div class="info">
      ${p.upload ? `${t('Nahráno {date} ze souboru', { date: fmtDate(p.upload.uploaded_at) })} <a href="/api/uploads/${p.upload.id}/original">${esc(p.upload.filename)}</a>` : ''}
      ${p.siblings.length > 1 ? `<div style="margin-top:8px">${t('Ze stejného souboru:')} ${p.siblings.map(s =>
        s.id === p.id ? `<b>${esc(s.title || t('Bez názvu'))}</b>` : `<a href="#/skladba/${s.id}">${esc(s.title || t('Bez názvu'))}</a>`).join(' · ')}</div>` : ''}
      ${prev ? `<div style="margin-top:10px"><button class="btn small" id="a-merge">⇡ ${t('Tohle patří k „{title}“ – spojit', { title: esc(prev.title || t('předchozí')) })}</button></div>` : ''}
    </div>

    <details><summary>${t('Rozpoznaný text (OCR)')}</summary>
      ${p.pages.map((pg, i) => `<p><small>${t('Stránka {n}', { n: i + 1 })}</small></p><pre class="ocr">${esc(pg.ocr_text || '—')}</pre>`).join('')}
    </details>
    <div class="row" style="margin-top:28px"><button class="btn danger" id="a-del">${t('Smazat celou skladbu')}</button></div>`;

  // --- ukládání polí
  const save = async patch => { await api('/api/pieces/' + id, { method: 'PATCH', json: patch }); toast(t('Uloženo')); };
  for (const [sel, key] of [['#f-title', 'title'], ['#f-composer', 'composer'], ['#f-key', 'music_key'], ['#f-instr', 'instrumentation'], ['#f-notes', 'notes'], ['#f-lyrics', 'lyrics']]) {
    const el = $(sel); let orig = el.value;
    el.addEventListener('change', () => { if (el.value !== orig) { orig = el.value; save({ [key]: el.value }); } });
  }

  // --- štítky
  let tags = p.tags.map(t => ({ name: t.name, source: t.source }));
  const renderTags = () => {
    const ed = $('#tag-editor');
    ed.innerHTML = tags.map((tg, i) => `<span class="chip ${tg.source !== 'user' ? 'sug' : ''}" title="${tg.source === 'ai' ? t('navrhla AI') : tg.source === 'auto' ? t('navrženo automaticky') : ''}">${esc(tg.name)}<span class="x" data-i="${i}">✕</span></span>`).join('') +
      `<input type="text" list="taglist" placeholder="${t('+ štítek')}" id="tag-in" enterkeyhint="done">
       <datalist id="taglist">${allTags.filter(a => !tags.some(t => t.name.toLowerCase() === a.name.toLowerCase())).map(a => `<option value="${esc(a.name)}">`).join('')}</datalist>`;
    $$('.x', ed).forEach(x => x.onclick = () => { tags.splice(+x.dataset.i, 1); commitTags(); });
    const inp = $('#tag-in');
    const add = () => {
      const v = inp.value.replace(/,/g, '').trim();
      if (v && !tags.some(t => t.name.toLowerCase() === v.toLowerCase())) { tags.push({ name: v, source: 'user' }); commitTags(); }
      inp.value = '';
    };
    inp.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); } });
    inp.addEventListener('change', add);
  };
  const commitTags = async () => {
    renderTags();
    const r = await api('/api/pieces/' + id, { method: 'PATCH', json: { tags: tags.map(t => t.name) } });
    tags = r.tags.map(t => ({ name: t.name, source: t.source }));
    await loadTags(); renderTags(); $('#tag-in').focus();
  };
  renderTags();

  // --- akce
  const offPiece = [{ id: p.id, title: p.title, pages: pageIds }];
  $('#a-play').onclick = () => { openViewer(pageIds, 0, p.title); saveOffline(offPiece, true); markPlayed([p.id]); };
  $('#a-fav').onclick = async () => {
    p.favorite = !p.favorite;
    await save({ favorite: p.favorite });
    $('#a-fav').innerHTML = `${p.favorite ? '★' : '☆'} ${t('Oblíbená')}`;
    $('#a-fav').setAttribute('aria-pressed', p.favorite);
  };  // hraná jde i offline (S8)
  $('#a-set').onclick = () => addToSet({ k: 's' + p.id, label: p.title || t('Bez názvu'), sub: plural(p.pages.length, 'stránka', 'stránky', 'stránek'), thumb: pageIds[0] });
  $('#a-pdf').onclick = () => window.open(`/api/export.pdf?items=s${p.id}&name=${encodeURIComponent(p.title || t('noty'))}`, '_blank');
  $('#a-offline').onclick = () => saveOffline(offPiece);
  if ($('#a-ai')) $('#a-ai').onclick = async () => {
    if (!confirm(t('AI znovu přečte všechny stránky a přepíše název, skladatele a navržené štítky. Pokračovat?'))) return;
    await api(`/api/pieces/${id}/ai`, { method: 'POST' });
    toast(t('Rozpoznávám… výsledek se objeví za chvíli')); renderOmr(id, p);
  };
  renderOmr(id, p);
  $('#hist').addEventListener('toggle', () => { if ($('#hist').open) renderHistory(id); });
  if ($('#a-ok')) $('#a-ok').onclick = async () => { await save({ needs_review: false }); refreshBadges(); $('#a-ok').remove(); };
  if ($('#a-merge')) $('#a-merge').onclick = async () => {
    await api(`/api/pieces/${prev.id}/merge`, { method: 'POST', json: { other_id: p.id } });
    toast(t('Spojeno')); location.replace('#/skladba/' + prev.id);
  };
  $('#a-del').onclick = async () => {
    if (!confirm(t('Přesunout „{title}“ do koše? Půjde {n} dní obnovit.', { title: p.title || t('Bez názvu'), n: 30 }))) return;
    await api('/api/pieces/' + id, { method: 'DELETE' }); toast(t('Přesunuto do koše')); refreshBadges(); history.back();
  };
  $$('.pg img').forEach(img => img.onclick = () => openViewer(pageIds, +img.dataset.i, p.title));
  $$('.pg .tools button').forEach(b => b.onclick = async () => {
    const pid = +b.closest('.pg').dataset.id;
    const act = b.dataset.act;
    if (act === 'rot') {
      await api(`/api/pages/${pid}/rotate`, { method: 'POST', json: { deg: 90 } });
      rotVer[pid] = Date.now();
      b.closest('.pg').querySelector('img').src = imgUrl(pid, true);
    } else if (act === 'split') {
      if (!confirm(t('Od této stránky začíná jiná skladba? Stránky odsud dál se přesunou do nové skladby.'))) return;
      const r = await api(`/api/pieces/${id}/split`, { method: 'POST', json: { page_id: pid } });
      toast(t('Rozděleno – pojmenuj novou skladbu')); location.hash = '#/skladba/' + r.new_piece;
    } else if (act === 'move') {
      movePanel(pid);
    } else if (act === 'add') {
      const i = pageIds.indexOf(pid);
      addToSet({ k: 'p' + pid, label: `${p.title || t('Bez názvu')} – ${t('str.')} ${i + 1}`, sub: plural(1, 'stránka', 'stránky', 'stránek'), thumb: pid });
    } else if (act === 'del') {
      if (!confirm(t('Smazat tuto stránku?'))) return;
      await api('/api/pages/' + pid, { method: 'DELETE' });
      if (p.pages.length === 1) { history.back(); } else { viewPiece(id); }
    }
  });
}

// ------------------------------------------------------------------ digitální noty (MusicXML)
let osmdLoaded = null;
function loadOsmd() {
  osmdLoaded = osmdLoaded || new Promise((res, rej) => {
    const sc = document.createElement('script');
    sc.src = '/static/vendor/opensheetmusicdisplay.min.js';
    sc.onload = res; sc.onerror = rej; document.head.appendChild(sc);
  });
  return osmdLoaded;
}

async function renderOmr(id, p) {
  const box = $('#omr');
  if (!box || (!p.omr_enabled && !p.musicxml.length)) return;
  const st = p.omr_status;
  const aiBusy = p.pages.some(pg => pg.ai_status === 'pending') && p.ai;
  let html = `<h2>${t('Digitální noty')} <small>(MusicXML)</small></h2><div class="info">`;
  if (p.musicxml.length) {
    html += `<p style="margin-top:0">${t('Noty jsou převedené do digitální podoby. Soubor otevřeš v MuseScore, Sibeliu, Finale… (přehrát, transponovat, upravit).')} <small>${t('Převod je automatický – u složitých nebo ručně psaných not může obsahovat chyby.')}</small></p>
      <div class="row">${p.musicxml.map(f => `
        <button class="btn small" data-show="${esc(f)}">👁 ${t('Zobrazit')}${p.musicxml.length > 1 ? ' ' + esc(f) : ''}</button>
        <a class="btn small" href="/files/omr/${id}/${encodeURIComponent(f)}" download="${esc((p.title || t('noty')) + (p.musicxml.length > 1 ? '-' + f : '.mxl'))}">⤓ ${t('Stáhnout .mxl')}</a>`).join('')}
        <button class="btn small" id="omr-redo">↻ ${t('Převést znovu')}</button></div>
      <div id="osmd" style="margin-top:12px;background:#fff;overflow-x:auto"></div>`;
  } else if (st === 'error') {
    html += `${t('Noty se nepodařilo převést.')} <small>${esc(p.omr_error || '')}</small>
      <div class="row" style="margin-top:8px"><button class="btn small" id="omr-redo">↻ ${t('Zkusit znovu')}</button></div>`;
  } else if (st === 'pending' || st === 'running') {
    html += `⏳ ${aiBusy ? t('AI čte stránky, pak se noty převedou do digitální podoby…') : st === 'running' ? t('Převádím noty do digitální podoby (může trvat i pár minut)…') : t('Čeká na převod do digitální podoby…')}`;
  } else {
    html += t('Převod do digitální podoby je vypnutý.');
  }
  box.innerHTML = html + '</div>';
  $$('[data-show]', box).forEach(b => b.onclick = async () => {
    const div = $('#osmd'); div.innerHTML = `<p class="muted" style="padding:10px">${t('Vykresluji noty…')}</p>`;
    try {
      await loadOsmd();
      const osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay(div, { autoResize: true, backend: 'svg', drawTitle: false, drawPartNames: false, drawCredits: false });
      const blob = await fetch(`/files/omr/${id}/${encodeURIComponent(b.dataset.show)}`, { credentials: 'same-origin' }).then(r => r.blob());
      div.innerHTML = '';
      await osmd.load(blob);
      osmd.render();
    } catch (e) { div.innerHTML = `<p class="err" style="padding:10px">${t('Noty se nepodařilo zobrazit.')}</p>`; console.error(e); }
  });
  if ($('#omr-redo')) $('#omr-redo').onclick = async () => {
    await api(`/api/pieces/${id}/omr`, { method: 'POST' }); p.omr_status = 'pending'; p.musicxml = []; renderOmr(id, p);
  };
  // průběžně sledovat stav, dokud se převádí / rozpoznává
  if (st === 'pending' || st === 'running' || aiBusy) {
    pollTimer = setTimeout(async () => {
      if (location.hash !== '#/skladba/' + id) return;
      const fresh = await api('/api/pieces/' + id);
      if (aiBusy && !fresh.pages.some(pg => pg.ai_status === 'pending')) { viewPiece(id); return; }  // AI doplnila údaje
      renderOmr(id, fresh);
    }, 5000);
  }
}

// ------------------------------------------------------------------ offline (H-07)
// stránky i údaje skladby jdou rovnou do cache, ze které čte service worker (názvy jako v sw.js)
const OFF_KEY = 'notovnik.offline', OFF_AUTO_MAX = 20;
const FILES_CACHE = 'notovnik-files-v1', API_CACHE = 'notovnik-api-v1';
const getOffline = () => JSON.parse(localStorage.getItem(OFF_KEY) || '{}');
const setOffline = off => localStorage.setItem(OFF_KEY, JSON.stringify(off));

// pieces: [{id, title, pages}] (id chybí u samostatné stránky ze sestavy);
// auto = naposledy hraná: bez hlášek a drží se jen OFF_AUTO_MAX nejnovějších
// přesun stránky (D-07): pořadí ve skladbě nebo do jiné skladby (na konec)
function movePanel(pid) {
  const id = +location.hash.split('/').pop();
  const ids = $$('.pages .pg').map(el => +el.dataset.id), i = ids.indexOf(pid);
  const panel = $('#move-panel');
  const move = (piece_id, position) => api(`/api/pages/${pid}/move`, { method: 'POST', json: { piece_id, position } });
  panel.hidden = false;
  panel.innerHTML = `<b>${t('Přesunout stránku {n}', { n: i + 1 })}</b>
    <div class="row" style="margin:8px 0">
      <button class="btn small" data-to="${i - 1}" ${i === 0 ? 'disabled' : ''}>← ${t('Dřív')}</button>
      <button class="btn small" data-to="${i + 1}" ${i === ids.length - 1 ? 'disabled' : ''}>${t('Později')} →</button>
      <button class="btn small" id="mv-cancel">${t('Zavřít')}</button>
    </div>
    <input type="search" id="mv-q" placeholder="${t('Do jiné skladby – hledej název…')}" autocomplete="off">
    <div class="list" id="mv-res"></div>`;
  panel.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  $$('[data-to]', panel).forEach(b => b.onclick = async () => { await move(id, +b.dataset.to); viewPiece(id); });
  $('#mv-cancel').onclick = () => { panel.hidden = true; };
  let timer;
  $('#mv-q').oninput = e => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = e.target.value.trim();
      const res = q ? (await api('/api/pieces?limit=8&q=' + encodeURIComponent(q))).items.filter(x => x.id !== id) : [];
      $('#mv-res').innerHTML = res.map(x => `
        <div class="li" data-target="${x.id}" style="cursor:pointer">
          ${x.first_page ? `<img src="${imgUrl(x.first_page, true)}" alt="">` : ''}
          <div class="grow"><b>${esc(x.title || t('Bez názvu'))}</b><small>${esc(x.composer || '')} ${plural(x.page_count, 'stránka', 'stránky', 'stránek')}</small></div>
          <span>→</span>
        </div>`).join('') || (q ? `<div class="li muted">${t('Nic nenalezeno.')}</div>` : '');
      $$('[data-target]', panel).forEach(r => r.onclick = async () => {
        const target = +r.dataset.target, title = r.querySelector('b').textContent;
        if (!confirm(t('Přesunout stránku {n} na konec skladby „{title}“?', { n: i + 1, title }))) return;
        const out = await move(target, null);
        toast(t('Stránka přesunuta'));
        if (out.source_exists) viewPiece(id); else location.hash = '#/skladba/' + target;
      });
    }, 250);
  };
}

async function saveOffline(pieces, auto = false) {
  if (!('caches' in window) || (auto && !navigator.onLine)) return;
  if (!auto) toast(t('Ukládám…'));
  if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});  // ať iOS cache nesmaže
  const [files, apiCache] = await Promise.all([caches.open(FILES_CACHE), caches.open(API_CACHE)]);
  const add = (c, u) => c.add(u).then(() => true, () => false);
  await Promise.all(['/api/me', '/api/tags'].map(u => add(apiCache, u)));  // potřebuje start a detail skladby
  const off = getOffline();
  let ok = 0;
  for (const p of pieces) {
    for (const pg of p.pages) {
      if (await add(files, imgUrl(pg))) ok++;
      await add(files, imgUrl(pg, true));
      await add(apiCache, `/api/pages/${pg}/annotations`);  // poznámky přes noty
    }
    if (!p.id) continue;
    await add(apiCache, '/api/pieces/' + p.id);
    off[p.id] = { title: p.title, pages: p.pages, at: new Date().toISOString(), auto: auto && (!off[p.id] || off[p.id].auto) };
  }
  const autos = Object.entries(off).filter(([, e]) => e.auto).sort((a, b) => b[1].at.localeCompare(a[1].at));
  for (const [id] of autos.slice(OFF_AUTO_MAX)) await removeOffline(id, off);
  setOffline(off);
  if (!auto) toast(t('Uloženo do zařízení: {n}', { n: plural(ok, 'stránka', 'stránky', 'stránek') }));
}

async function removeOffline(id, off) {
  const own = !off;
  off = off || getOffline();
  const e = off[id];
  if (!e) return;
  const [files, apiCache] = await Promise.all([caches.open(FILES_CACHE), caches.open(API_CACHE)]);
  for (const pg of e.pages) { await files.delete(imgUrl(pg)); await files.delete(imgUrl(pg, true)); }
  await apiCache.delete('/api/pieces/' + id);
  delete off[id];
  if (own) setOffline(off);
}

async function viewOffline() {
  const list = Object.entries(getOffline()).sort((a, b) => b[1].at.localeCompare(a[1].at));
  app.innerHTML = `
    <a class="back" href="#/">‹ ${t('Zpět')}</a>
    <h1>${t('V zařízení')}</h1>
    ${navigator.onLine ? '' : `<div class="info">📴 ${t('Jsi offline – tyhle skladby jdou otevřít i tak.')}</div>`}
    <p class="muted">${t('Skladby uložené tlačítkem „⤓ Uložit do zařízení“ a naposledy hrané. Jdou otevřít i bez internetu.')}</p>
    ${list.length ? `<div class="list">${list.map(([id, e]) => `
      <div class="li" data-oid="${id}">
        <img src="${imgUrl(e.pages[0], true)}" alt="">
        <div class="grow" data-a="open" style="cursor:pointer"><b>${esc(e.title || t('Bez názvu'))}</b>
          <small>${plural(e.pages.length, 'stránka', 'stránky', 'stránek')}${e.auto ? ' · ' + t('naposledy hraná') : ''}</small></div>
        <button class="btn small" data-a="play" title="${t('Hrát')}">▶</button>
        <button class="btn small danger" data-a="rm" title="${t('Odebrat ze zařízení')}">✕</button>
      </div>`).join('')}</div>`
    : `<div class="empty">${t('Zatím tu nic není. V detailu skladby klepni na „⤓ Uložit do zařízení“.')}</div>`}`;
  $$('.li[data-oid] [data-a]').forEach(b => b.onclick = async () => {
    const id = b.closest('.li').dataset.oid, e = getOffline()[id];
    if (b.dataset.a === 'open') location.hash = '#/skladba/' + id;
    else if (b.dataset.a === 'play') openViewer(e.pages, 0, e.title);
    else { await removeOffline(id); toast(t('Odebráno ze zařízení')); viewOffline(); }
  });
}

// ------------------------------------------------------------------ prohlížeč (hraní)
// half = půlstránkový režim (pamatuje se v zařízení), split = právě je vidět půl další stránky
const viewer = { ids: [], i: 0, title: '', lock: null, half: localStorage.getItem('notovnik.pulstrana') === '1', split: false };
const vEl = $('#viewer');

function twoUp() { return window.innerWidth > window.innerHeight && window.innerWidth >= 700; }
function renderViewer() {
  const two = twoUp() && viewer.ids.length > 1;
  const step = two ? 2 : 1;
  if (two && viewer.i % 2) viewer.i -= 1;           // dvojstrana vždy od liché stránky
  if (two) viewer.split = false;                    // na šířku se půlstránky nepoužívají
  const shown = viewer.ids.slice(viewer.i, viewer.i + step);
  const box = $('.v-pages', vEl);
  box.classList.toggle('two', two);
  box.innerHTML = viewer.split
    ? `<div class="v-split"><img src="${imgUrl(shown[0])}" alt=""><img class="v-top" src="${imgUrl(viewer.ids[viewer.i + 1])}" alt=""></div>`
    : shown.map(id => `<img src="${imgUrl(id)}" alt="">`).join('');
  $('.v-title', vEl).textContent = viewer.title;
  const half = $('.v-half', vEl);
  half.hidden = two || viewer.ids.length < 2;
  half.setAttribute('aria-pressed', viewer.half);
  const last = viewer.i + shown.length;
  annPlace();
  $('.v-count', vEl).textContent = viewer.split ? `${viewer.i + 1}½ / ${viewer.ids.length}`
    : shown.length > 1 ? `${viewer.i + 1}–${last} / ${viewer.ids.length}` : `${viewer.i + 1} / ${viewer.ids.length}`;
  // přednačtení dalších stránek
  viewer.ids.slice(last, last + step).forEach(id => { const im = new Image(); im.src = imgUrl(id); });
}
function vStep(dir) {
  const step = twoUp() && viewer.ids.length > 1 ? 2 : 1;
  if (viewer.half && step === 1 && !vEl.classList.contains('drawing')) {
    // dopředu: celá stránka → půl další → celá další; dozadu: z půlky zpět na celou aktuální
    if (dir > 0 && !viewer.split && viewer.i + 1 < viewer.ids.length) { viewer.split = true; renderViewer(); return; }
    if (dir < 0 && viewer.split) { viewer.split = false; renderViewer(); return; }
    if (dir > 0 && viewer.split) { viewer.split = false; viewer.i += 1; renderViewer(); return; }
  }
  const n = viewer.i + dir * step;
  if (n < 0 || n >= viewer.ids.length) return;
  viewer.i = n; renderViewer();
}
async function openViewer(ids, start, title) {
  if (!ids.length) return;
  Object.assign(viewer, { ids, i: start || 0, title: title || '', split: false });
  ann.cache = {};  // poznámky mohly přibýt na jiném zařízení
  vEl.hidden = false; vEl.classList.remove('clean');
  setTimeout(() => vEl.classList.add('clean'), 2000);
  renderViewer();
  try { if ('wakeLock' in navigator) viewer.lock = await navigator.wakeLock.request('screen'); } catch (e) { /* nepodporováno */ }
}
function closeViewer() {
  annMode(false);
  vEl.hidden = true;
  if (viewer.lock) { viewer.lock.release().catch(() => {}); viewer.lock = null; }
}
$('.v-close', vEl).onclick = closeViewer;
$('.v-prev', vEl).onclick = () => vStep(-1);
$('.v-next', vEl).onclick = () => vStep(1);
$('.v-mid', vEl).onclick = () => vEl.classList.toggle('clean');
$('.v-half', vEl).onclick = () => {
  viewer.half = !viewer.half; viewer.split = false;
  localStorage.setItem('notovnik.pulstrana', viewer.half ? '1' : '0');
  toast(viewer.half ? t('Půlstránkové listování zapnuto') : t('Půlstránkové listování vypnuto'));
  renderViewer();
};
let touchX = null;
vEl.addEventListener('touchstart', e => { touchX = e.touches.length === 1 ? e.touches[0].clientX : null; }, { passive: true });
vEl.addEventListener('touchend', e => {
  if (touchX === null || vEl.classList.contains('drawing')) return;  // při kreslení se neotáčí
  const dx = e.changedTouches[0].clientX - touchX;
  if (Math.abs(dx) > 60) vStep(dx < 0 ? 1 : -1);
  touchX = null;
});
// otáčecí pedál (AirTurn, PageFlip…) posílá klávesy šipek / PageDown / mezerník
document.addEventListener('keydown', e => {
  if (vEl.hidden) return;
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(e.key)) { e.preventDefault(); vStep(1); }
  else if (['ArrowLeft', 'ArrowUp', 'PageUp'].includes(e.key)) { e.preventDefault(); vStep(-1); }
  else if (e.key === 'Escape') vEl.classList.contains('drawing') ? annMode(false) : closeViewer();
});
window.addEventListener('resize', () => { if (!vEl.hidden) renderViewer(); });
document.addEventListener('visibilitychange', async () => {
  if (!vEl.hidden && document.visibilityState === 'visible' && 'wakeLock' in navigator) {
    try { viewer.lock = await navigator.wakeLock.request('screen'); } catch (e) { /* nic */ }
  }
});

// ------------------------------------------------------------------ poznámky přes noty (H-08)
// tah = {c: barva, w: šířka (podíl šířky stránky), p: [[x, y]] (podíl šířky / výšky stránky)}
const SVGNS = 'http://www.w3.org/2000/svg';
const ann = { cache: {}, pen: '#1d4ed8', tool: 'pen', undo: [], timers: {} };
async function annLoad(id) {
  if (!ann.cache[id]) {
    const d = await fetch(`/api/pages/${id}/annotations`, { credentials: 'same-origin' }).then(r => r.ok ? r.json() : null, () => null);
    ann.cache[id] = ann.cache[id] || (d ? d.strokes : []);
  }
  return ann.cache[id];
}
const annPath = (st, H) => 'M' + (st.p.length === 1 ? [st.p[0], st.p[0]] : st.p)
  .map(([x, y]) => `${(x * 1000).toFixed(1)} ${(y * H).toFixed(1)}`).join(' L');
const annEl = (st, H) => `<path d="${annPath(st, H)}" fill="none" stroke="${st.c}" stroke-width="${(st.w * 1000).toFixed(1)}" stroke-linecap="round" stroke-linejoin="round"/>`;
function annDraw(svg) { svg.innerHTML = (ann.cache[svg.dataset.page] || []).map(st => annEl(st, svg._H)).join(''); }

// SVG přesně přes obrázek stránky (img má object-fit: contain, takže se počítá skutečný obdélník)
function annPlace() {
  const box = $('.v-pages', vEl);
  const imgs = $$('img', box);
  const ids = viewer.split ? [viewer.ids[viewer.i], viewer.ids[viewer.i + 1]] : viewer.ids.slice(viewer.i, viewer.i + imgs.length);
  imgs.forEach((img, k) => {
    const place = async () => {
      await annLoad(ids[k]);
      if (!img.isConnected || !img.naturalWidth) return;
      const b = img.getBoundingClientRect(), o = box.getBoundingClientRect();
      const s = Math.min(b.width / img.naturalWidth, b.height / img.naturalHeight);
      const w = img.naturalWidth * s, h = img.naturalHeight * s;
      const svg = document.createElementNS(SVGNS, 'svg');
      svg.classList.add('v-ann');
      svg.dataset.page = ids[k];
      svg._H = 1000 * img.naturalHeight / img.naturalWidth;
      svg.setAttribute('viewBox', `0 0 1000 ${svg._H}`);
      Object.assign(svg.style, { left: `${b.left - o.left + (b.width - w) / 2}px`, top: `${b.top - o.top + (b.height - h) / 2}px`, width: `${w}px`, height: `${h}px` });
      if (viewer.split) svg.style.clipPath = k === 0 ? 'inset(50% 0 0 0)' : 'inset(0 0 50% 0)';  // dole aktuální, nahoře další
      annDraw(svg);
      annBind(svg);
      box.appendChild(svg);
    };
    img.complete ? place() : img.addEventListener('load', place, { once: true });
  });
}

function annBind(svg) {
  const id = +svg.dataset.page;
  let cur = null;
  const pt = e => { const r = svg.getBoundingClientRect(); return [+((e.clientX - r.left) / r.width).toFixed(4), +((e.clientY - r.top) / r.height).toFixed(4)]; };
  svg.addEventListener('pointerdown', e => {
    if (!vEl.classList.contains('drawing')) return;
    e.preventDefault();
    svg.setPointerCapture(e.pointerId);
    if (ann.tool === 'erase') { cur = 'erase'; annErase(svg, pt(e)); return; }
    cur = { c: ann.pen, w: 0.004, p: [pt(e)] };
    ann.cache[id].push(cur);
    ann.undo.push({ id, add: cur });
    svg.insertAdjacentHTML('beforeend', annEl(cur, svg._H));
  });
  svg.addEventListener('pointermove', e => {
    if (!cur) return;
    if (cur === 'erase') { annErase(svg, pt(e)); return; }
    cur.p.push(pt(e));
    svg.lastElementChild.setAttribute('d', annPath(cur, svg._H));
  });
  const end = () => { if (cur) annSave(id); cur = null; };
  svg.addEventListener('pointerup', end);
  svg.addEventListener('pointercancel', end);
}

function annErase(svg, [x, y]) {
  const id = +svg.dataset.page, strokes = ann.cache[id], ry = svg._H / 1000;
  const i = strokes.findIndex(st => st.p.some(([a, b]) => Math.hypot(a - x, (b - y) * ry) < 0.02));
  if (i < 0) return;
  ann.undo.push({ id, del: strokes[i], at: i });
  strokes.splice(i, 1);
  annDraw(svg);
}

function annUndo() {
  const u = ann.undo.pop();
  if (!u || !ann.cache[u.id]) return;
  const strokes = ann.cache[u.id];
  if (u.add) strokes.splice(strokes.indexOf(u.add), 1); else strokes.splice(u.at, 0, u.del);
  $$('.v-ann', vEl).filter(s => +s.dataset.page === u.id).forEach(annDraw);
  annSave(u.id);
}

function annSave(id) {
  const strokes = ann.cache[id];
  clearTimeout(ann.timers[id]);
  ann.timers[id] = setTimeout(() => api(`/api/pages/${id}/annotations`, { method: 'PUT', json: { strokes } }).catch(() => {}), 600);
}

function annMode(on) {
  vEl.classList.toggle('drawing', on);
  $('.v-tools', vEl).hidden = !on;
  $('.v-draw', vEl).setAttribute('aria-pressed', on);
  if (!on) { ann.undo = []; return; }
  vEl.classList.remove('clean');
  if (viewer.split) { viewer.split = false; renderViewer(); }  // kreslí se na celé stránky
}
$('.v-draw', vEl).onclick = () => annMode(!vEl.classList.contains('drawing'));
$$('.v-tools button', vEl).forEach(b => b.onclick = () => {
  const tool = b.dataset.tool;
  if (tool === 'undo') return annUndo();
  if (tool === 'done') return annMode(false);
  if (b.dataset.pen) { ann.pen = b.dataset.pen; ann.tool = 'pen'; } else ann.tool = tool;
  $$('.v-tools button', vEl).forEach(x => x.classList.toggle('on', x === b));
});

// ------------------------------------------------------------------ historie úprav (D-08)
const histLabel = f => ({ title: t('Název skladby'), composer: t('Skladatel / autor'), music_key: t('Tónina'),
  instrumentation: t('Obsazení'), notes: t('Poznámky'), lyrics: t('Text písně'), tags: t('Štítky') })[f];
async function renderHistory(id) {
  const rows = await api(`/api/pieces/${id}/history`);
  const show = (f, v) => { const s = f === 'tags' ? JSON.parse(v).join(', ') : v; return esc(s.length > 80 ? s.slice(0, 80) + '…' : s) || '—'; };
  $('#hist-list').innerHTML = rows.length ? rows.map(h => `<div class="row" style="justify-content:space-between;gap:8px;margin:6px 0;flex-wrap:nowrap">
      <small>${fmtDate(h.changed_at)} · <b>${histLabel(h.field)}</b> (${h.source === 'ai' ? 'AI' : t('ručně')}):
        „${show(h.field, h.old_value)}“ → „${show(h.field, h.new_value)}“</small>
      <button class="btn small" data-h="${h.id}">↶ ${t('Vrátit')}</button></div>`).join('')
    : `<small>${t('Zatím žádné změny.')}</small>`;
  $$('[data-h]', $('#hist-list')).forEach(b => b.onclick = async () => {
    const h = rows.find(r => r.id === +b.dataset.h);
    await api('/api/pieces/' + id, { method: 'PATCH', json: { [h.field]: h.field === 'tags' ? JSON.parse(h.old_value) : h.old_value } });
    toast(t('Vráceno'));
    await viewPiece(id);
    $('#hist').open = true;
  });
}

// ------------------------------------------------------------------ fronta nahrávání bez sítě (F-10)
// Soubory čekají v IndexedDB zařízení a odešlou se, až bude server dostupný.
// shortcut: iOS neumí Background Sync, odesílá se jen při otevřené aplikaci (start, návrat do ní, obnovení sítě)
const qdb = () => new Promise((ok, err) => {
  const r = indexedDB.open('notovnik', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('fronta', { keyPath: 'id', autoIncrement: true });
  r.onsuccess = () => ok(r.result); r.onerror = () => err(r.error);
});
const qStore = async (mode, fn) => {
  const d = await qdb();
  return new Promise((ok, err) => {
    const tx = d.transaction('fronta', mode), req = fn(tx.objectStore('fronta'));
    tx.oncomplete = () => ok(req.result); tx.onerror = () => err(tx.error);
  });
};
const queueAll = () => window.indexedDB ? qStore('readonly', s => s.getAll()) : Promise.resolve([]);
const queueAdd = item => qStore('readwrite', s => s.add(item));
const queueDrop = id => qStore('readwrite', s => s.delete(id));

function sendUpload(item, onprogress) {  // → {status, body}; status 0 = síť / server nedostupný
  return new Promise(ok => {
    const fd = new FormData();
    item.files.forEach(f => fd.append('files', f, f.name));
    fd.append('split', item.split); fd.append('merge', item.merge); fd.append('tags', item.tags);
    const xhr = new XMLHttpRequest();
    if (onprogress) xhr.upload.onprogress = e => { if (e.lengthComputable) onprogress(100 * e.loaded / e.total); };
    xhr.onload = () => {
      let body = null;
      try { body = JSON.parse(xhr.responseText); } catch (e) { /* HTML z proxy */ }
      ok({ status: xhr.status === 200 && !body ? 0 : xhr.status, body });  // 200 bez JSON = cizí stránka (přihlášení / proxy)
    };
    xhr.onerror = () => ok({ status: 0 });
    xhr.open('POST', '/api/upload'); xhr.send(fd);
  });
}

let flushing = false;
async function flushQueue() {
  if (flushing || !navigator.onLine) return;
  flushing = true;
  let sent = 0;
  try {
    for (const item of await queueAll()) {
      const r = await sendUpload(item);
      if (r.status === 401) { showLogin(); break; }
      if (r.status !== 200) break;  // pořád nedostupné (nebo chyba) – zůstane ve frontě, jde zrušit ručně
      await queueDrop(item.id); sent++;
    }
  } catch (e) { /* IndexedDB nedostupná */ } finally { flushing = false; }
  if (sent) { toast(t('Odeslány noty, které čekaly v zařízení: {n}', { n: sent })); refreshBadges(); }
  renderQueue();
}
window.addEventListener('online', flushQueue);
document.addEventListener('visibilitychange', () => { if (!document.hidden) flushQueue(); });

async function renderQueue() {
  const box = $('#queue');
  if (!box) return;
  const items = await queueAll().catch(() => []);
  box.innerHTML = items.length ? `<h2>⏳ ${t('Čeká na odeslání ({n})', { n: items.length })}</h2>
    ${items.map(it => `<div class="row" style="justify-content:space-between;gap:8px;margin:4px 0">
      <small>${fmtDate(it.added)} · ${esc(it.files.map(f => f.name).join(', '))}</small>
      <button class="btn small" data-q="${it.id}" aria-label="${t('Zrušit odeslání')}">✕</button></div>`).join('')}
    <button class="btn" id="q-send">${t('Odeslat teď')}</button>` : '';
  $$('[data-q]', box).forEach(b => b.onclick = async () => {
    if (confirm(t('Zrušit odeslání? Soubory se ze zařízení smažou.'))) { await queueDrop(+b.dataset.q); renderQueue(); }
  });
  if ($('#q-send')) $('#q-send').onclick = flushQueue;
}

// ------------------------------------------------------------------ nahrávání
async function viewUpload() {
  await loadTags();
  const chosen = new Set();
  const picked = [];                                  // vybrané soubory a fotky
  const isImg = f => (f.type || '').startsWith('image/') || /\.(jpe?g|png|heic|heif|webp)$/i.test(f.name);
  app.innerHTML = `
    <h1>${t('Nahrát noty')}</h1>
    <div class="row" style="gap:12px">
      <label class="drop" style="flex:1;min-width:150px"><div class="big">📷</div><b>${t('Vyfotit stránku')}</b><br>
        <small>${t('Foť stránky postupně, jednu po druhé')}</small>
        <input type="file" id="cam" accept="image/*" capture="environment"></label>
      <label class="drop" style="flex:1;min-width:150px"><div class="big">📄</div><b>${t('Vybrat soubory')}</b><br>
        <small>${t('PDF nebo fotky z Fotek či Souborů')}</small>
        <input type="file" id="files" multiple accept="application/pdf,.pdf,image/*,.heic"></label>
    </div>
    <div class="picked" id="picked"></div>
    <label class="opt" id="merge-opt" hidden><input type="checkbox" id="merge" checked>
      <span><b>${t('Spojit fotky do jednoho souboru')}</b><br><small>${t('Fotky jsou stránky stejných not (pořadí jako výše).')}</small></span></label>

    <h2>${t('Co je v souboru?')}</h2>
    <label class="opt"><input type="radio" name="split" value="auto" checked><span><b>${t('Rozpoznat automaticky')}</b><br><small>${t('Server najde nadpisy a rozdělí soubor na jednotlivé skladby.')}</small></span></label>
    <label class="opt"><input type="radio" name="split" value="one"><span><b>${t('Jedna skladba')}</b><br><small>${t('Všechny stránky patří k sobě.')}</small></span></label>
    <label class="opt"><input type="radio" name="split" value="each"><span><b>${t('Každá stránka zvlášť')}</b><br><small>${t('Např. sbírka jednostránkových písniček.')}</small></span></label>

    <h2>${t('Štítky')} <small>${t('(nepovinné, server přidá další sám)')}</small></h2>
    <div class="chips wrap" id="up-tags"></div>
    <input type="text" id="up-newtag" placeholder="${t('Jiný štítek… (Enter)')}" style="max-width:280px">

    <div class="row" style="margin-top:22px"><button class="btn primary" id="go" disabled>${t('Nahrát')}</button></div>
    <progress id="prog" value="0" max="100" hidden style="margin-top:12px"></progress>
    <div id="up-result"></div>
    <div id="queue"></div>

    <div class="tip"><b>${t('Fotky:')}</b> ${t('server je sám srovná (perspektiva, náklon), odstraní stín a přečte text. Stačí fotit shora, celý list v záběru, ideálně na tmavším stole.')}<br><br>
      <b>${t('Tip pro iPhone:')}</b> ${t('stažené PDF (z mailu, Safari, WhatsAppu…) jde poslat rovnou přes')}
      <b>${t('Sdílet → „Do Notovníku“')}</b> ${t('(zkratka, viz návod).')}</div>`;
  const renderChips = () => {
    $('#up-tags').innerHTML = allTags.map(t => `<button class="chip ${chosen.has(t.name) ? 'on' : ''}" data-n="${esc(t.name)}">${esc(t.name)}</button>`).join('') +
      [...chosen].filter(n => !allTags.some(t => t.name === n)).map(n => `<button class="chip on" data-n="${esc(n)}">${esc(n)}</button>`).join('');
    $$('#up-tags .chip').forEach(b => b.onclick = () => { const n = b.dataset.n; chosen.has(n) ? chosen.delete(n) : chosen.add(n); renderChips(); });
  };
  renderChips();
  $('#up-newtag').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); const v = e.target.value.trim(); if (v) chosen.add(v); e.target.value = ''; renderChips(); }
  });
  const renderPicked = () => {
    $('#picked').innerHTML = picked.map((f, i) => `<div class="pick">
        ${isImg(f) ? `<img src="${f._url || (f._url = URL.createObjectURL(f))}" alt="">` : '<div class="pdf">PDF</div>'}
        <small>${i + 1}. ${esc(f.name)}</small><button class="btn small" data-i="${i}">✕</button></div>`).join('');
    $$('#picked button').forEach(b => b.onclick = () => { picked.splice(+b.dataset.i, 1); renderPicked(); });
    const imgs = picked.filter(isImg).length;
    $('#merge-opt').hidden = imgs < 2;
    $('#go').disabled = !picked.length;
    $('#go').textContent = picked.length ? t('Nahrát ({n})', { n: picked.length }) : t('Nahrát');
  };
  const addFiles = input => {
    [...input.files].forEach((f, i) => {
      // fotka z fotoaparátu se jmenuje vždy "image.jpg" – přejmenovat podle pořadí
      if (/^image\.(jpe?g|heic)$/i.test(f.name)) f = new File([f], `foto-${picked.length + 1}.${f.name.split('.').pop()}`, { type: f.type });
      picked.push(f);
    });
    input.value = ''; renderPicked();
  };
  $('#cam').onchange = e => addFiles(e.target);
  $('#files').onchange = e => addFiles(e.target);
  $('#go').onclick = async () => {
    const item = { files: [...picked], split: $('input[name=split]:checked').value, merge: $('#merge').checked ? 'auto' : '0',
      tags: [...chosen].join(','), added: new Date().toISOString() };
    const sent = picked.length;
    const prog = $('#prog'); prog.hidden = false; $('#go').disabled = true;
    const r = navigator.onLine ? await sendUpload(item, v => { prog.value = v; }) : { status: 0 };
    prog.hidden = true;
    if (r.status === 0) {  // bez sítě / server nedostupný → počká v zařízení (F-10)
      try { await queueAdd(item); } catch (e) {
        $('#go').disabled = false; return toast(t('Nahrání selhalo – je server dostupný? Případně obnov stránku a přihlas se znovu.'));
      }
      $('#up-result').innerHTML = `<div class="info">⏳ ${t('Server teď není dostupný – noty počkají v zařízení a odešlou se samy, až bude připojení.')}</div>`;
      picked.length = 0; renderPicked(); renderQueue();
      return;
    }
    if (r.status === 401) return showLogin();
    if (r.status !== 200) { toast(t('Nahrání selhalo ({n})', { n: r.status })); $('#go').disabled = false; return; }
    const res = r.body;
    const dup = res.duplicates || [];
    const n = sent - res.skipped.length - dup.length;  // zprávu skládá klient, aby byla v jazyce zařízení
    let msg = !n ? '' : res.uploads.length === 1 && n > 1 ? t('Nahráno: {n} jako jedna skladba.', { n: plural(n, 'fotka', 'fotky', 'fotek') }) : t('Nahráno souborů: {n}.', { n });
    if (res.skipped.length) msg += ' ' + t('Přeskočeno (nepodporovaný formát): {files}', { files: res.skipped.join(', ') });
    if (dup.length) msg += ' ' + t('Už je v knihovně, nenahráno: {files}', { files: dup.map(d => d.file === d.existing ? d.file : `${d.file} (= ${d.existing})`).join(', ') });
    $('#up-result').innerHTML = `<div class="info">${n ? '✓' : '⚠'} ${esc(msg.trim())}${n ? ` ${t('Server teď vše zpracuje – výsledek najdeš v')} <a href="#/kontrola">${t('Ke kontrole')}</a>.` : ''}</div>`;
    picked.length = 0; renderPicked(); refreshBadges();
  };
  renderQueue();
}

// ------------------------------------------------------------------ ke kontrole
const STATUS = { receiving: 'přijímá se', queued: 'čeká', processing: 'zpracovává se', done: 'hotovo', error: 'chyba' };
async function viewReview() {
  const [ups, rev, st] = await Promise.all([api('/api/uploads?limit=15'), api('/api/pieces?review=1&limit=200'), api('/api/stats')]);
  if (location.hash !== '#/kontrola') return;
  app.innerHTML = `
    <h1>${t('Ke kontrole')}</h1>
    <p class="muted">${t('Nově nahrané skladby. Zkontroluj název a štítky, případně rozděl nebo spoj stránky.')}</p>
    ${rev.items.length ? `<div class="row" style="margin-bottom:12px"><button class="btn small" id="all-ok">✓ ${t('Označit vše jako zkontrolované')}</button></div>` : ''}
    <div class="grid">${rev.items.map(cardHtml).join('') || `<div class="empty" style="grid-column:1/-1">${t('Vše zkontrolováno 👍')}</div>`}</div>
    <h2>${t('Poslední nahrávání')} ${st.ai && st.ai_pending ? `<small>· ${t('AI ještě zpracovává {n}', { n: plural(st.ai_pending, 'stránku', 'stránky', 'stránek') })}</small>` : ''}</h2>
    <div class="list">${ups.map(u => `
      <div class="li"><div class="grow"><b>${esc(u.filename)}</b>
        <small>${fmtDate(u.uploaded_at)} · ${u.page_count ? `${u.pages_done}/${u.page_count} ${t('str.')}` : ''}
        ${u.pieces.length ? ' → ' + u.pieces.map(p => `<a href="#/skladba/${p.id}">${esc(p.title || t('Bez názvu'))}</a>`).join(', ') : ''}
        ${u.error ? `<br><span class="err">${esc(u.error)}</span>` : ''}</small></div>
        <span class="status ${u.status}">${t(STATUS[u.status] || u.status)}${u.status === 'done' && u.ai_pending ? ' · AI…' : ''}</span></div>`).join('') ||
      `<div class="li muted">${t('Zatím nic.')}</div>`}</div>`;
  if ($('#all-ok')) $('#all-ok').onclick = async () => {
    for (const p of rev.items) await api('/api/pieces/' + p.id, { method: 'PATCH', json: { needs_review: false } });
    refreshBadges(); viewReview();
  };
  refreshBadges();
  if (ups.some(u => ['queued', 'processing', 'receiving'].includes(u.status)) || st.ai_pending) {
    pollTimer = setTimeout(() => { if (location.hash === '#/kontrola') viewReview(); }, 4000);
  }
}

// ------------------------------------------------------------------ sestava
async function viewSet() {
  const items = getSet();
  const defName = localStorage.getItem(SET_NAME_KEY) || t('Sestava') + ' ' + new Date().toLocaleDateString(LOCALE, { day: 'numeric', month: 'numeric' });
  app.innerHTML = `
    <h1>${t('Sestava')}</h1>
    <p class="muted">${t('Poskládej skladby a stránky do pořadí – pak je přehraj na iPadu nebo vytiskni jako jedno PDF.')}</p>
    ${items.length ? `
      <div class="list">${items.map((it, i) => `
        <div class="li" data-i="${i}">
          ${it.thumb ? `<img src="${imgUrl(it.thumb, true)}" alt="">` : ''}
          <div class="grow"><b>${i + 1}. ${esc(it.label)}</b><small>${esc(it.sub || '')}</small></div>
          <button class="btn small" data-a="up" ${i === 0 ? 'disabled' : ''}>↑</button>
          <button class="btn small" data-a="down" ${i === items.length - 1 ? 'disabled' : ''}>↓</button>
          <button class="btn small" data-a="rm">✕</button>
        </div>`).join('')}</div>
      <div style="margin:16px 0"><input type="text" id="set-name" value="${esc(defName)}" style="max-width:320px"></div>
      <div class="row">
        <button class="btn primary" id="s-play">▶ ${t('Hrát sestavu')}</button>
        <button class="btn" id="s-pdf">🖨 ${t('Tisk / PDF')}</button>
        <button class="btn" id="s-save">☁ ${t('Uložit na server')}</button>
        <button class="btn" id="s-off">⤓ ${t('Uložit do zařízení')}</button>
        <button class="btn danger" id="s-clear">${t('Vyprázdnit')}</button>
      </div>` : `<div class="empty">${t('Sestava je prázdná. V detailu skladby klepni na „＋ Do sestavy“.')}</div>`}
    <div id="saved-sets"></div>`;
  loadSavedSets();
  $$('.li[data-i] button').forEach(b => b.onclick = () => {
    const i = +b.closest('.li').dataset.i; const s = getSet();
    if (b.dataset.a === 'rm') s.splice(i, 1);
    else { const j = b.dataset.a === 'up' ? i - 1 : i + 1; [s[i], s[j]] = [s[j], s[i]]; }
    saveSet(s); viewSet();
  });
  if (!items.length) return;
  const resolve = async () => {
    const pieces = [];
    for (const it of getSet()) {
      if (it.k[0] === 'p') pieces.push({ pages: [+it.k.slice(1)] });
      else {
        try { const p = await api('/api/pieces/' + it.k.slice(1)); pieces.push({ id: p.id, title: p.title, pages: p.pages.map(x => x.id) }); }
        catch (e) { /* smazaná */ }
      }
    }
    return pieces;
  };
  $('#s-play').onclick = async () => { const ps = await resolve(); openViewer(ps.flatMap(p => p.pages), 0, $('#set-name').value); markPlayed(ps.map(p => p.id)); };
  $('#s-off').onclick = async () => saveOffline(await resolve());
  $('#s-pdf').onclick = () => window.open(`/api/export.pdf?items=${getSet().map(x => x.k).join(',')}&name=${encodeURIComponent($('#set-name').value)}`, '_blank');
  $('#set-name').onchange = () => localStorage.setItem(SET_NAME_KEY, $('#set-name').value);
  $('#s-save').onclick = async () => {
    const id = localStorage.getItem(SET_ID_KEY);
    const json = { name: $('#set-name').value.trim() || defName, items: getSet() };
    let r;
    try { r = await api('/api/setlists' + (id ? '/' + id : ''), { method: id ? 'PUT' : 'POST', json }); }
    catch (e) {
      if (!id) throw e;
      r = await api('/api/setlists', { method: 'POST', json });  // mezitím smazaná na jiném zařízení
    }
    localStorage.setItem(SET_ID_KEY, r.id); localStorage.setItem(SET_NAME_KEY, r.name);
    toast(t('Sestava uložena na server')); loadSavedSets();
  };
  $('#s-clear').onclick = () => {
    if (!confirm(t('Vyprázdnit sestavu?'))) return;
    localStorage.removeItem(SET_ID_KEY); localStorage.removeItem(SET_NAME_KEY); saveSet([]); viewSet();
  };
}

async function loadSavedSets() {
  let sets;
  try { sets = await api('/api/setlists'); } catch (e) { return; }  // offline: jen rozpracovaná sestava
  const box = $('#saved-sets');
  if (!box || !sets.length) { if (box) box.innerHTML = ''; return; }
  const cur = localStorage.getItem(SET_ID_KEY);
  box.innerHTML = `<h2>${t('Uložené sestavy')}</h2>
    <p class="muted">${t('Jsou na serveru – stejné na iPhonu i iPadu.')}</p>
    <div class="list">${sets.map(s => `
      <div class="li" data-sid="${s.id}">
        <div class="grow"><b>${esc(s.name)}${String(s.id) === cur ? ` · <span class="muted">${t('otevřená')}</span>` : ''}</b>
          <small>${t('položek: {n}', { n: s.items.length })} · ${fmtDate(s.updated_at)}</small></div>
        <button class="btn small" data-a="open">${t('Otevřít')}</button>
        <button class="btn small danger" data-a="del" title="${t('Smazat sestavu')}">✕</button>
      </div>`).join('')}</div>`;
  $$('.li[data-sid] button', box).forEach(b => b.onclick = async () => {
    const s = sets.find(x => String(x.id) === b.closest('.li').dataset.sid);
    if (b.dataset.a === 'open') {
      if (getSet().length && String(s.id) !== cur && !confirm(t('Nahradit rozpracovanou sestavu sestavou „{name}“?', { name: s.name }))) return;
      localStorage.setItem(SET_ID_KEY, s.id); localStorage.setItem(SET_NAME_KEY, s.name);
      saveSet(s.items); viewSet();
    } else {
      if (!confirm(t('Smazat uloženou sestavu „{name}“?', { name: s.name }))) return;
      await api('/api/setlists/' + s.id, { method: 'DELETE' });
      if (String(s.id) === cur) localStorage.removeItem(SET_ID_KEY);
      viewSet();
    }
  });
}

// ------------------------------------------------------------------ koš (D-08)
async function viewTrash() {
  const res = await api('/api/pieces?trash=1&limit=500');
  if (location.hash !== '#/kos') return;
  res.items.forEach(p => { p.left = Math.max(0, 30 - Math.floor((Date.now() - new Date(p.deleted_at)) / 864e5)); });
  app.innerHTML = `
    <a class="back" href="#/">‹ ${t('Zpět')}</a>
    <h1>${t('Koš')}</h1>
    <p class="muted">${t('Smazané skladby tu zůstanou 30 dní, pak se smažou natrvalo. Původní nahrané soubory zůstávají na serveru.')}</p>
    ${res.items.length ? `<div class="list">${res.items.map(p => `
      <div class="li" data-id="${p.id}">
        ${p.first_page ? `<img src="${imgUrl(p.first_page, true)}" alt="">` : ''}
        <div class="grow"><b>${esc(p.title || t('Bez názvu'))}</b>
          <small>${plural(p.page_count, 'stránka', 'stránky', 'stránek')} · ${t('smazáno {date}, zbývá {n}', { date: fmtDate(p.deleted_at), n: plural(p.left, 'den', 'dny', 'dní') })}</small></div>
        <button class="btn small" data-a="restore">↺ ${t('Vrátit z koše')}</button>
        <button class="btn small danger" data-a="forever" title="${t('Smazat natrvalo')}">✕</button>
      </div>`).join('')}</div>
      <div class="row" style="margin-top:16px"><button class="btn danger" id="t-empty">${t('Vysypat koš')}</button></div>`
    : `<div class="empty">${t('Koš je prázdný.')}</div>`}`;
  $$('.li[data-id] button').forEach(b => b.onclick = async () => {
    const id = b.closest('.li').dataset.id;
    if (b.dataset.a === 'restore') {
      await api(`/api/pieces/${id}/restore`, { method: 'POST' }); toast(t('Vráceno do knihovny'));
    } else {
      if (!confirm(t('Smazat natrvalo? Tohle už nepůjde vrátit.'))) return;
      await api(`/api/pieces/${id}?forever=1`, { method: 'DELETE' });
    }
    refreshBadges(); viewTrash();
  });
  if ($('#t-empty')) $('#t-empty').onclick = async () => {
    if (!confirm(t('Vysypat koš? Všechny skladby v něm se smažou natrvalo.'))) return;
    await api('/api/trash', { method: 'DELETE' }); viewTrash();
  };
}

// ------------------------------------------------------------------ štítky
async function viewTags() {
  await loadTags();
  const cats = [...new Set(allTags.map(t => t.category || ''))].sort((a, b) => (a === '') - (b === '') || a.localeCompare(b, LANG));
  app.innerHTML = `
    <h1>${t('Štítky')}</h1>
    <p class="muted">${t('Přejmenováním štítku na už existující název se oba štítky sloučí.')}</p>
    <datalist id="cats">${cats.filter(Boolean).map(c => `<option value="${esc(c)}">`).join('')}</datalist>
    ${cats.map(c => `<h2>${esc(c || t('Bez kategorie'))}</h2><div class="list">${allTags.filter(tag => (tag.category || '') === c).map(tag => `
      <div class="li tagrow" data-id="${tag.id}">
        <input class="name" type="text" value="${esc(tag.name)}">
        <input class="cat" type="text" list="cats" value="${esc(tag.category)}" placeholder="${t('kategorie')}">
        <a class="btn small" href="#/" data-filter="${tag.id}">${tag.count}×</a>
        <button class="btn small danger" data-del>✕</button>
      </div>`).join('')}</div>`).join('')}
    <h2>${t('Nový štítek')}</h2>
    <div class="row"><input type="text" id="nt-name" placeholder="${t('Název')}" style="max-width:220px">
      <input type="text" id="nt-cat" list="cats" placeholder="${t('Kategorie')}" style="max-width:180px">
      <button class="btn" id="nt-add">${t('Přidat')}</button></div>`;
  $$('.tagrow').forEach(row => {
    const id = row.dataset.id;
    $('.name', row).onchange = async e => { await api('/api/tags/' + id, { method: 'PATCH', json: { name: e.target.value } }); toast(t('Uloženo')); viewTags(); };
    $('.cat', row).onchange = async e => { await api('/api/tags/' + id, { method: 'PATCH', json: { category: e.target.value } }); toast(t('Uloženo')); viewTags(); };
    $('[data-del]', row).onclick = async () => {
      if (!confirm(t('Smazat štítek „{name}“? Skladby zůstanou, jen bez tohoto štítku.', { name: $('.name', row).value }))) return;
      await api('/api/tags/' + id, { method: 'DELETE' }); viewTags();
    };
    $('[data-filter]', row).onclick = () => { lib.tags = new Set([+id]); lib.q = ''; };
  });
  $('#nt-add').onclick = async () => {
    const name = $('#nt-name').value.trim(); if (!name) return;
    await api('/api/tags', { method: 'POST', json: { name, category: $('#nt-cat').value } }); viewTags();
  };
}

// ------------------------------------------------------------------ start
(async function init() {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  try {
    me = await fetch('/api/me', { credentials: 'same-origin' }).then(r => r.json());
    if (!me.authed) { showLogin(); return; }
  } catch (e) { /* offline – zkusíme z cache */ }
  route();
  refreshBadges();
  flushQueue();  // noty, které čekaly bez sítě
})();
