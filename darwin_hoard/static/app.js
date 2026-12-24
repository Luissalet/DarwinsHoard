'use strict';
// Darwin's Hoard UI: overview, filterable history with each discovery's genealogy, the capability tree, what changed
// and the gaps. Every action goes through the same tools the agents use (/api/ui/call).

const $ = (id) => document.getElementById(id);
const chosenLang = (() => { try { return localStorage.getItem('darwin.lang'); } catch { return null; } })();
const english = (chosenLang || navigator.language).toLowerCase().startsWith('en');
const label = (es, en) => english ? en : es;
const dateLocale = label('es-ES', navigator.language);
document.documentElement.lang = label('es', 'en');
if (english) globalThis.pageInEnglish?.();
const plain = (s) => String(s ?? '').replace(/\*\*/g, '').replace(/`/g, '');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function webLink(value) {
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' || url.protocol === 'http:') {
      return `<a href="${esc(url.href)}" target="_blank" rel="noopener">${esc(value)}</a>`;
    }
  } catch { /* render invalid addresses as text */ }
  return esc(value);
}
const STATE_LABEL = {
  integrada: label('Integrada', 'Integrated'), mixta: label('En parte', 'In part'), parcial: label('Parcial', 'Partial'),
  aceptada: label('Aceptada', 'Accepted'), investigando: label('En marcha', 'In progress'), debatida: label('Debatida', 'Discussed'),
  pendiente: label('Pendiente', 'Pending'), aplazada: label('Aplazada', 'Deferred'), cubierta: label('Ya cubierta', 'Already covered'),
  descartada: label('Descartada', 'Dismissed'), sin_propuesta: label('Sin propuesta', 'No proposal'),
  sin_implementar: label('Sin implementar', 'Not implemented'), sustituida: label('Sustituida', 'Superseded'),
};
const PROPOSAL_STATES = ['pendiente', 'investigando', 'debatida', 'aceptada', 'aplazada', 'descartada', 'cubierta'];
const CHANNEL_LABEL = { radar: 'Radar', 'radar-ideas': label('Radar (proyecto)', 'Radar (project)'), tracker: label('Seguimiento', 'Tracker'),
  guide: label('Guía', 'Guide'), agora: 'Ágora', whatsapp: 'WhatsApp', links: 'Links', talos: label('Captura', 'Capture'),
  agent: label('Agente', 'Agent'), manual: label('A mano', 'Manual') };
const VERIF_LABEL = { documentada: label('documentada', 'documented'), probada: label('probada', 'tested'),
  recomprobar: label('recomprobar', 'recheck'), desconocida: label('sin comprobar', 'unchecked') };
const RELATION_LABEL = { inspirado_por: label('inspirado por', 'inspired by'), codigo_de: label('código de', 'code from'),
  dependencia: label('dependencia', 'dependency'), desconocida: label('relación sin precisar', 'unspecified relation') };
const SUIT_STATUS = { proposed: [label('Propuesto', 'Proposed'), 'st-pendiente'], partial: [label('Respaldo parcial', 'Partly backed'), 'st-parcial'],
  backed: [label('Respaldado', 'Backed'), 'st-integrada'], evaluated: [label('Evaluado', 'Evaluated'), 'st-aceptada'] };
const OP_STATE = { backed: [label('con prueba', 'Proven'), 'st-integrada'], unproven: [label('existe, sin prueba', 'Unproven'), 'st-parcial'],
  missing: [label('falta', 'Missing'), 'st-aplazada'] };
const EVID_LABEL = { commit: 'commit', test: 'test', qa_file: 'QA' };
const evidenceHtml = (list) => (list || []).map((e) => `<span class="chip" title="${esc(e.note || '')}">${EVID_LABEL[e.kind] || esc(e.kind)}: <code>${esc(e.ref)}</code></span>`).join('');
const LEVEL_LABEL = { root: label('raíz', 'root'), hub: 'hub', app: 'hoard', module: label('módulo', 'module'),
  capability: label('capacidad', 'capability'), tool: label('herramienta', 'tool') };
$('f-commented-label').textContent = label('Solo los que comenté 💬', 'Only discoveries I replied to 💬');
const state = { suit: null, view: 'overview', page: 0, pageSize: 60, selected: null, names: {}, targets: [], treeSel: null };

async function api(path, opts = {}) {
  const init = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  const res = await fetch(path, init);
  const text = await res.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { error: text }; }
  if (!res.ok) { const e = new Error(data.error || `HTTP ${res.status}`); e.hint = data.hint || ''; e.status = res.status; throw e; }
  return data;
}
const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
function toast(text, kind = '') { const el = document.createElement('div'); el.className = `toast ${kind}`; el.textContent = text; $('toasts').appendChild(el); setTimeout(() => el.remove(), kind === 'err' ? 7000 : 3500); }
const fail = (e) => toast(e.hint ? `${e.message} ${e.hint}` : e.message, 'err');
const when = (t) => t ? new Date(t * 1000).toLocaleDateString(dateLocale, { day: '2-digit', month: 'short', year: '2-digit' }) : '—';
const whenFull = (t) => t ? new Date(t * 1000).toLocaleString(dateLocale, { dateStyle: 'short', timeStyle: 'short' }) : '—';
const chip = (st, label) => `<span class="chip st-${esc(st)}">${esc(label || STATE_LABEL[st] || st)}</span>`;
const PROOF = { en_main: ['commit en la rama principal', 'st-integrada'], documentos: ['según documentos', 'st-pendiente'], fuera_de_main: ['commit fuera de la rama principal', 'st-aplazada'] };
const proofChip = (p) => p && PROOF[p] ? `<span class="chip ${PROOF[p][1]}" title="Cómo se sabe que está integrada">${PROOF[p][0]}</span>` : '';
const appName = (id) => state.names[id] || id;
const appChip = (id) => `<span class="chip app" data-app="${esc(id)}" title="Ver en el historial">${esc(appName(id))}</span>`;
function store(key, value) { try { if (value === undefined) return localStorage.getItem(key); localStorage.setItem(key, value); } catch { return null; } return null; }

// ------------------------------------------------------------------ navigation

const VIEW_ALIASES = { resumen: 'overview', historial: 'history', bandeja: 'inbox', arbol: 'tree', 'árbol': 'tree', novedades: 'changes', carencias: 'gaps', trajes: 'suits', suits: 'suits',
  propuestas: 'proposals', investigaciones: 'research', radar: 'research' };
const VIEWS = ['overview', 'history', 'proposals', 'inbox', 'tree', 'changes', 'gaps', 'research', 'suits', 'panel'];
if (english) {
  const tabs = { overview: 'Overview', history: 'Discoveries', proposals: 'Proposals', inbox: 'Inbox',
    tree: 'Capability tree', changes: 'Changes', gaps: 'Gaps', research: 'Research', suits: 'Suits' };
  document.querySelectorAll('.tab').forEach((tab) => {
    if (tabs[tab.dataset.view]) tab.firstChild.textContent = tabs[tab.dataset.view] + ' ';
  });
}
$('page-lang').value = chosenLang || '';
$('page-lang').addEventListener('change', (event) => {
  try { if (event.target.value) localStorage.setItem('darwin.lang', event.target.value); else localStorage.removeItem('darwin.lang'); } catch { /* the browser keeps nothing: the page stays as it is */ }
  location.reload();
});
const PAGE = new URLSearchParams(location.search);
const EMBED = PAGE.get('embed') === 'panel';

function show(view, { load = true } = {}) {
  // #decide: the discoveries that wait for a decision.
  if (view === 'decide' || view === 'decidir') { $('f-queue').value = 'espera'; state.page = 0; view = 'history'; }
  try { view = VIEW_ALIASES[decodeURIComponent(view || '').toLowerCase()] || view; } catch { view = 'overview'; }
  if (!VIEWS.includes(view)) view = 'overview';
  state.view = view;
  $('family-arrival').hidden = true;
  document.querySelectorAll('.tab').forEach((t) => {
    const active = t.dataset.view === view;
    t.classList.toggle('active', active);
    if (active) t.setAttribute('aria-current', 'page');
    else t.removeAttribute('aria-current');
  });
  document.querySelector('.tab.active')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${view}`));
  if (location.hash !== `#${view}`) history.replaceState(null, '', `${location.search}#${view}`);
  if (!load) return;
  return ({ overview: loadOverview, history: loadHistory, proposals: loadProposals, inbox: loadInbox, tree: loadTree, changes: loadChanges, gaps: loadGaps,
    research: loadResearch, suits: loadSuits, panel: loadPanel })[view]?.();
}
document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => show(t.dataset.view)));
window.addEventListener('hashchange', () => { const v = location.hash.slice(1); if (v && v !== state.view) show(v); });
document.addEventListener('click', (ev) => {
  const a = ev.target.closest('[data-app]');
  if (a) { ev.stopPropagation(); $('f-target').value = a.dataset.app; state.page = 0; show('history'); }
});

async function loadNames() {
  const targets = await api('/api/targets');
  state.names = { ...targets.names, faustus: 'Faustus' };
  state.targets = targets.targets;
  for (const sel of [$('f-target'), $('add-target'), $('gap-target'), $('p-target')]) {
    const keep = sel.value;
    sel.querySelectorAll('option:not(:first-child)').forEach((o) => o.remove());
    const ids = [...new Set([...targets.targets.map((t) => t.target), ...Object.keys(state.names)])].sort((a, b) => appName(a).localeCompare(appName(b)));
    for (const id of ids) { const o = document.createElement('option'); o.value = id; o.textContent = appName(id); sel.appendChild(o); }
    sel.value = keep;
  }
}

// ------------------------------------------------------------------ overview

function bars(el, entries, onClick) {
  const max = Math.max(1, ...entries.map((e) => e[1]));
  el.innerHTML = entries.map(([k, n, label]) => `<div class="bar" data-k="${esc(k)}"><span class="lbl">${esc(label || k)}</span><span class="track"><span class="fill" style="width:${(100 * n / max).toFixed(1)}%"></span></span><span class="n">${n}</span></div>`).join('') || '<div class="empty">Nada aún.</div>';
  if (onClick) el.querySelectorAll('.bar').forEach((b) => b.addEventListener('click', () => onClick(b.dataset.k)));
}

// How long the chat has gone unread (Darwin only reads while it runs; at start it catches up on its own).
function waGap(wa) {
  const el = $('wa-gap');
  if (!wa || !wa.stale) { el.hidden = true; return; }
  const d = Math.floor(wa.days_without_sync);
  el.hidden = false;
  el.textContent = `Llevas ${d} ${d === 1 ? 'día' : 'días'} sin sincronizar el chat${wa.chat ? ` «${wa.chat}»` : ''}. Pulsa «Sincronizar» para recuperar lo que falta.`;
}
async function loadOverview() {
  loadAccounts(); postsStatus();
  try {
    const ov = await api('/api/overview');
    const storage = ov.storage;
    $('storage-status').hidden = storage?.backend !== 'mopple';
    if (storage?.backend === 'mopple') {
      const index = storage.indexed === storage.revision
        ? label('Índice al día', 'Index up to date')
        : label('Actualización del índice pendiente', 'Index update pending');
      $('storage-status').textContent = 'Mopple · ' + label('Revisión ', 'Revision ') + storage.revision + ' · ' + index;
    }
    const c = ov.counts;
    waGap(ov.whatsapp);
    $('kpis').innerHTML = [
      [c.sources, 'descubrimientos'], [c.captures, 'apariciones'], [c.proposals, 'propuestas'], [c.deliveries, 'entregas'],
      [c.capabilities, 'nodos del árbol'], [c.gaps, 'carencias'], [ov.captures_last_7_days, 'nuevas esta semana (sin el histórico)'],
    ].map(([n, l]) => `<div class="kpi"><b>${(n ?? 0).toLocaleString('es-ES')}</b><span>${l}</span></div>`).join('');
    const order = ['integrada', 'mixta', 'parcial', 'aceptada', 'investigando', 'debatida', 'pendiente', 'aplazada', 'cubierta', 'descartada', 'sin_propuesta'];
    bars($('ov-states'), order.filter((k) => ov.sources_by_state[k]).map((k) => [k, ov.sources_by_state[k], STATE_LABEL[k]]),
      (k) => { $('f-state').value = k; state.page = 0; show('history'); });
    bars($('ov-targets'), ov.targets.slice(0, 14).map((t) => [t.target, t.proposals, appName(t.target)]),
      (k) => { $('f-target').value = k; state.page = 0; show('history'); });
    bars($('ov-channels'), Object.entries(ov.captures_by_channel).sort((a, b) => b[1] - a[1]).map(([k, n]) => [k, n, CHANNEL_LABEL[k] || k]),
      (k) => { $('f-channel').value = k; state.page = 0; show('history'); });
    const ANC = { en_main: 'Commit en la rama principal', equivalente: 'Equivalente en la rama principal (patch-id o Ágora)', importada: 'Importada sin historia', fuera_de_main: 'Commit fuera de la rama principal', commit_no_encontrado: 'Commit no encontrado', sin_comprobar: 'Sin poder comprobar' };
    const dv = [...Object.entries(ov.deliveries_by_implementation).map(([k, n]) => [k, n, `Declarada ${(STATE_LABEL[k] || k).toLowerCase()}`]),
      ...['en_main', 'equivalente', 'importada', 'fuera_de_main', 'commit_no_encontrado', 'sin_comprobar'].filter((k) => ov.deliveries_by_ancestry?.[k]).map((k) => [`a:${k}`, ov.deliveries_by_ancestry[k], ANC[k]])];
    bars($('ov-deliveries'), dv);
    $('ov-deliveries').insertAdjacentHTML('beforeend', `<p class="hint">${ov.deliveries_verified_at ? `Commits comprobados contra la rama principal el ${whenFull(ov.deliveries_verified_at)}.` : 'Aún no se han comprobado los commits: pulsa «Comprobar entregas».'} Un commit en la rama principal es evidencia de código, no una prueba de que funcione.</p>`);
    $('ov-imports').innerHTML = ov.imports.length ? `<table><thead><tr><th>Qué</th><th>Fichero</th><th>Entradas</th><th>Nuevas</th><th>Cuándo</th></tr></thead><tbody>${ov.imports.map((i) => `<tr><td>${esc(CHANNEL_LABEL[i.name] || i.name)}</td><td class="mono" title="sha256 ${esc(i.sha256)}">${esc(i.file)}</td><td>${i.counts?.entries ?? ''}</td><td>${i.counts?.new_captures ?? ''}</td><td>${whenFull(i.at)}</td></tr>`).join('')}</tbody></table>` : '<div class="empty">Todavía no se ha importado nada. Pulsa «Importar histórico».</div>';
    const miss = ov.radar_missing || [];
    $('ov-missing').textContent = ov.radar?.n ? `Radar: ${ov.radar.n} números distintos, el más alto el ${ov.radar.max}.${miss.length ? ` Sin entrada en ninguna fuente: ${miss.join(', ')}.` : ''}` : '';
  } catch (e) { fail(e); }
}
$('btn-import').addEventListener('click', async () => {
  const b = $('btn-import'); b.disabled = true; b.textContent = 'Importando…';
  try { const r = await call('darwin_import_legacy', {}); toast(`Importado: ${r.counts.sources} descubrimientos, ${r.counts.captures} apariciones.`); await loadNames(); loadOverview(); }
  catch (e) { fail(e); } finally { b.disabled = false; b.textContent = 'Importar histórico'; }
});
$('btn-verify').addEventListener('click', async () => {
  const b = $('btn-verify'); b.disabled = true; b.textContent = 'Comprobando…';
  try {
    const r = await call('darwin_verify_deliveries'); const s = r.summary;
    const sum = (pre) => Object.entries(s).filter(([k]) => k === pre || k.startsWith(`${pre}:`)).reduce((n, [, v]) => n + v, 0);
    const direct = s.integrated || 0, eq = sum('integrated') - direct, imp = s.imported || 0, out = s.not_in_main || 0;
    toast(`Entregas: ${direct} en la rama principal, ${eq} por equivalencia o por el Ágora, ${imp} importadas sin historia, ${out} fuera de la rama principal, ${r.checked - direct - eq - imp - out} sin poder comprobar.`);
    loadOverview(); if (!$('repomap-table').hidden && $('repomap-table').innerHTML) loadRepoMap();
  }
  catch (e) { fail(e); } finally { b.disabled = false; b.textContent = 'Comprobar entregas'; }
});
async function loadRepoMap() {
  try {
    const r = await api('/api/repo-aliases');
    const sel = $('rm-repo'), keep = sel.value;
    sel.innerHTML = '<option value="">Repositorio de hoy…</option>' + r.repositories.map((n) => `<option>${esc(n)}</option>`).join('');
    sel.value = keep;
    $('repomap-unresolved').textContent = r.unresolved.length
      ? `Sin resolver: ${r.unresolved.map((u) => `${u.name} (${u.deliveries})`).join(', ')}. Añade un alias abajo.`
      : 'Todos los nombres de repositorio de las entregas se resuelven.';
    const dest = (a) => a.search ? 'todos los repositorios' : `${esc(a.resolved_name || a.repo || a.space || a.path)}${a.subdir ? `/<span class="mono">${esc(a.subdir)}</span>` : ''}`;
    $('repomap-table').innerHTML = `<table><thead><tr><th>Nombre antiguo</th><th>Hoy</th><th>Entregas</th><th>Origen</th><th></th></tr></thead><tbody>${r.aliases.map((a) => `<tr>
      <td>${esc(a.name)}</td><td title="${esc(a.resolved_path)}">${a.ok ? '' : '⚠ '}${dest(a)}${a.source_commit ? ` <span class="meta">copiado de ${esc(a.source_commit.slice(0, 10))}</span>` : ''}</td>
      <td>${a.deliveries || ''}</td><td class="meta">${a.origin === 'settings' ? 'tuyo' : 'integrado'}</td>
      <td>${a.origin === 'settings' ? `<button class="btn" type="button" data-rm-del="${esc(a.name)}">Quitar</button>` : ''}</td></tr>`).join('')}</tbody></table>`;
  } catch (e) { fail(e); }
}
$('repomap-load').addEventListener('click', loadRepoMap);
$('repomap-table').addEventListener('click', async (ev) => {
  const name = ev.target.closest('[data-rm-del]')?.dataset.rmDel;
  if (!name) return;
  try { await call('darwin_repo_alias_set', { name, remove: true }); toast(`Alias «${name}» quitado.`); loadRepoMap(); } catch (e) { fail(e); }
});
$('repomap-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const body = { name: $('rm-name').value.trim(), repo: $('rm-repo').value, subdir: $('rm-subdir').value.trim(), search: $('rm-search').checked };
  try { await call('darwin_repo_alias_set', body); toast(`Alias «${body.name}» guardado. Pulsa «Comprobar entregas» para usarlo.`); $('repomap-form').reset(); loadRepoMap(); }
  catch (e) { fail(e); }
});
async function loadWaSettings() {
  try {
    const st = await api('/api/settings');
    if (st.whatsapp_chat && ![...$('wa-chat').options].some((o) => o.value === st.whatsapp_chat)) { const o = document.createElement('option'); o.value = st.whatsapp_chat; o.textContent = st.whatsapp_chat_name || st.whatsapp_chat; $('wa-chat').appendChild(o); }
    $('wa-chat').value = st.whatsapp_chat || '';
    $('owner-name').value = st.owner_name || '';
    $('wa-account').value = st.whatsapp_account || '';
  } catch { /* ignore */ }
}
$('wa-find').addEventListener('click', async () => {
  try {
    const r = await call('darwin_whatsapp_chats', { query: '' });
    const sel = $('wa-chat'); sel.querySelectorAll('option:not(:first-child)').forEach((o) => o.remove());
    for (const c of r.chats) { const id = c.jid || c.id; const o = document.createElement('option'); o.value = id; o.textContent = `${c.name || c.chat_name || id}`; sel.appendChild(o); }
    const g = r.chats.find((c) => /gittrend/i.test(c.name || c.chat_name || ''));
    if (g) sel.value = g.jid || g.id;
    $('wa-status').textContent = `${r.chats.length} chats en el puente.${g ? ' Gittrend encontrado.' : ''}`;
  } catch (e) { $('wa-status').textContent = /not running|ConnectError|503/.test(e.message) ? 'El puente de WhatsApp de Faustus está parado. Arráncalo en Faustus (Herramientas → WhatsApp) y vincúlalo escaneando el QR con el móvil; después pulsa «Buscar chats».' : `No se pudo leer el puente de WhatsApp: ${e.message}`; }
});
$('owner-name-label').textContent = label('Nombre para la autoría', 'Attribution name');
$('wa-account-label').textContent = label('Cuenta de WhatsApp', 'WhatsApp account');
$('attribution-save').textContent = label('Guardar', 'Save');
$('attribution-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    await api('/api/settings', { method: 'PUT', body: { owner_name: $('owner-name').value.trim(), whatsapp_account: $('wa-account').value.trim() } });
    toast(label('Autoría guardada', 'Attribution saved'));
  } catch (error) { fail(error); }
});
$('wa-chat').addEventListener('change', async () => { try { await api('/api/settings', { method: 'PUT', body: { whatsapp_chat: $('wa-chat').value, whatsapp_chat_name: $('wa-chat').selectedOptions[0]?.textContent || '' } }); toast('Chat guardado.'); } catch (e) { fail(e); } });
$('wa-sync').addEventListener('click', async () => {
  const b = $('wa-sync'); b.disabled = true; b.textContent = 'Sincronizando…';
  try { const r = await call('darwin_sync_whatsapp', {}); $('wa-status').textContent = r.busy ? 'Ya hay una sincronización en marcha.' : `${r.created} mensajes nuevos, ${r.existing} ya guardados, ${r.sources} enlaces o repos. Cubre lo que guarda el puente, no todo el historial del teléfono.`; loadInbox(); loadOverview(); }
  catch (e) { $('wa-status').textContent = e.hint ? `${e.message} ${e.hint}` : e.message; } finally { b.disabled = false; b.textContent = 'Sincronizar'; }
});

$('btn-tree-refresh').addEventListener('click', async () => {
  try { const r = await call('darwin_tree_refresh'); toast(`Árbol: ${r.nodes} nodos (${r.created} nuevos).`); await loadNames(); loadOverview(); } catch (e) { fail(e); }
});

// ------------------------------------------------------------------ history

const reviewLabels = {
  vuelve: label('Vuelve a aparecer', 'Seen again'),
  sin_revision: label('Sin revisión acreditada', 'No review evidence'), revisar: label('Volver a revisar', 'Review again'),
  faltan_datos: label('Faltan datos', 'Missing evidence'), con_decision: label('Con decisión previa', 'Prior decision'),
  revisada: label('Revisada', 'Reviewed'), decidir: label('Por decidir', 'Decide'),
  implementar: label('Por implementar', 'Implement'), verificar: label('Por verificar', 'Verify'),
  aplazada: label('Aplazada', 'Deferred'), resuelta: label('Sin trabajo abierto', 'No open work'),
  sin_accion: label('Sin actuación', 'No action'), reabrir: label('Reabrir', 'Reopen'),
};
function reviewLine(f) {
  if (!f) return '';
  const badges = [f.stage, ...f.actions].map(k => esc(reviewLabels[k] || k));
  return `<div class="review-line">${badges.join(' · ')}</div>`;
}
function returnedBox(g) {
  const r = g.follow_up.returned;
  if (!r) return '';
  const closed = g.proposals.filter(p => p.target && ['cubierta', 'descartada', 'aplazada'].includes(p.state));
  return `<div class="returned-box"><b>${label('Vuelve a aparecer', 'Seen again')}</b>
    <p>${label('Decidido el', 'Decided on')} ${when(r.decided_at)}. ${r.count === 1 ? label('Desde entonces ha llegado una vez más.', 'It has arrived once more since.') : `${label('Desde entonces ha llegado', 'It has arrived')} ${r.count} ${label('veces más.', 'more times since.')}`}</p>
    <ul>${r.captures.map(c => `<li>${when(c.at)} · ${esc(CHANNEL_LABEL[c.channel] || c.channel)}${c.said ? `: ${esc(c.said)}` : ''}</li>`).join('')}</ul>
    <div class="inline-form">${closed.map(p => `<button class="btn small" type="button" data-reopen="${p.id}">${label('Reabrir para', 'Reopen for')} ${esc(appName(p.target))}</button>`).join('')}
      <button class="btn small ghost" type="button" id="keep-decision">${label('Mantener la decisión', 'Keep the decision')}</button></div></div>`;
}
function routeBox(route) {
  if (!route) return '';
  return `<div class="returned-box"><b>${label('Esta conclusión pide trabajo', 'This conclusion asks for work')}</b>
    <p>${esc(route.reason)}</p><div class="inline-form">${route.targets.map(appChip).join('')}
      <button class="btn small" type="button" id="route-review">${route.targets.length > 1 ? label('Crear las propuestas', 'Create the proposals') : label('Crear la propuesta', 'Create the proposal')}</button></div></div>`;
}
function bindReturned(el, id, g) {
  const then = async (work, done) => { try { await work(); toast(done); if (state.selected === id) await openDetail(id, { preserveDrafts: true }); loadHistory(); } catch (e) { fail(e); } };
  const news = () => (g.follow_up.returned?.captures || []).map(c => `${when(c.at)} ${CHANNEL_LABEL[c.channel] || c.channel}${c.said ? `: ${c.said}` : ''}`).join(' · ').slice(0, 900);
  el.querySelectorAll('[data-reopen]').forEach(b => b.addEventListener('click', () => then(() => call('darwin_set_state', { entity: 'proposals', id: +b.dataset.reopen, field: 'state', value: 'pendiente', note: `${label('Vuelve a aparecer', 'Seen again')}: ${news()}` }), label('Propuesta reabierta.', 'Proposal reopened.'))));
  $('keep-decision')?.addEventListener('click', () => then(() => call('darwin_review_source', { source_id: id, captures: g.source.captures, revision: g.follow_up.record.revision || 0, verdict: 'revisada', note: `${label('Se mantiene la decisión tras volver a aparecer', 'Decision kept after being seen again')}: ${news()}` }), label('Decisión mantenida.', 'Decision kept.')));
  $('route-review')?.addEventListener('click', () => then(() => call('darwin_review_routes', { source_ids: [id], apply: true }), label('Propuestas creadas.', 'Proposals created.')));
}
function reviewPanel(g) {
  const f = g.follow_up;
  if (!f) return '';
  const h = g.reviews || [];
  const options = ['revisada','sin_accion','faltan_datos','reabrir'].map(k => `<option value="${k}">${esc(reviewLabels[k])}</option>`);
  return `<section class="review-box">
    ${reviewLine(f)}
    ${f.pending_targets.length ? `<div>${label('Trabajo abierto en', 'Open work in')} ${f.pending_targets.map(appChip).join('')}</div>` : ''}
    ${f.record.at ? `<p>${esc(reviewLabels[f.record.verdict])} · ${whenFull(f.record.at)}<br>${esc(f.record.note)}</p>` : ''}
    ${f.record.at && f.record.captures !== g.source.captures ? `<p>${label('Han cambiado las apariciones desde la última revisión.', 'Captures have changed since the last review.')}</p>` : ''}
    ${returnedBox(g)}
    ${routeBox(g.review_route)}
    <div class="meta">${label('La revisión conserva las decisiones por app y las entregas. Sin actuación retira solo el pendiente genérico del radar.', 'Reviews keep app decisions and deliveries. No action retires only a generic pending radar item.')}</div>
    <form class="inline-form" id="review-form">
      <select aria-label="${label('Resultado', 'Outcome')}" id="review-verdict">${options.join('')}</select>
      <input id="review-note" required maxlength="1500" aria-label="${label('Conclusión', 'Conclusion')}" placeholder="${label('Conclusión y evidencia', 'Conclusion and evidence')}">
      <button class="btn small" type="submit">${label('Guardar revisión', 'Save review')}</button>
    </form>
    ${h.length ? `<details><summary>${label('Historial de revisión', 'Review history')} (${h.length})</summary>${h.map(r => `<p class="hist">${whenFull(r.at)} · ${esc(reviewLabels[r.new] || r.new)} · ${esc(r.note)}</p>`).join('')}</details>` : ''}
  </section>`;
}
// ------------------------------------------------------------------ one decision per discovery

const DECISIONS = [['go', label('Adelante', 'Go ahead')], ['tonight', label('Que lo estudie esta noche', 'Study it tonight')], ['later', label('Más tarde', 'Later')],
  ['covered', label('Ya se hace', 'Already done')], ['no', label('No interesa', 'Dismiss')]];
const DECIDED = { go: label('adelante', 'go ahead'), later: label('dentro de un mes', 'in a month'), no: label('no interesa', 'dismissed'), covered: label('ya se hace', 'already done') };
let lastDecision = null;
let walk = null;      // the ids that wait for a decision, while they are being decided one after another
function decideBox(g) {
  const open = g.proposals.filter(p => p.target && !['cubierta', 'descartada'].includes(p.state)).map(p => p.target);
  const offered = [...new Set(g.proposals.map(p => p.target).filter(Boolean))];
  const others = Object.keys(state.names).filter(a => !offered.includes(a)).sort((a, b) => appName(a).localeCompare(appName(b)));
  const app = (id, on) => `<label class="chip app"><input type="checkbox" value="${esc(id)}" ${on ? 'checked' : ''}> ${esc(appName(id))}</label>`;
  return `<section class="review-box" id="decide-box" aria-label="${label('Decidir', 'Decide')}">
    ${walk?.includes(g.source.id) ? `<div class="inline-form"><b>${walk.indexOf(g.source.id) + 1} ${label('de', 'of')} ${walk.length} ${label('por decidir', 'to decide')}</b><span class="spacer"></span>
      <button type="button" class="btn small ghost" data-walk="-1" ${walk[0] === g.source.id ? 'disabled' : ''}>${label('Anterior', 'Previous')}</button><button type="button" class="btn small ghost" data-walk="1" ${walk.at(-1) === g.source.id ? 'disabled' : ''}>${label('Siguiente', 'Next')}</button></div>`
      : `<b>${label('Decidir', 'Decide')}</b>`}
    <div id="decide-knows"></div>
    <div class="inline-form"><span id="decide-apps">${offered.map(id => app(id, open.includes(id))).join('')}</span>
      <select id="decide-more" aria-label="${label('Para qué app', 'For which app')}"><option value="">${label('Otra app…', 'Another app…')}</option>${others.map(a => `<option value="${esc(a)}">${esc(appName(a))}</option>`).join('')}</select></div>
    <div class="inline-form"><input id="decide-reason" maxlength="1500" aria-label="${label('Motivo', 'Reason')}" placeholder="${label('Motivo, si quieres', 'Reason, if you like')}">
      ${DECISIONS.map(([id, text]) => `<button type="button" class="btn small" data-decide="${id}" title="${text} (${DECISIONS.findIndex(([other]) => other === id) + 1})">${text}</button>`).join('')}</div>
    ${lastDecision && (lastDecision.source === g.source.id || walk) ? `<div class="inline-form" role="status"><span>${lastDecision.source === g.source.id ? '' : `${esc(lastDecision.title)}. `}${esc(lastDecision.said)}</span><button type="button" class="btn small ghost" id="decide-undo">${label('Deshacer', 'Undo')}</button></div>` : ''}
  </section>`;
}
// With a discovery open, 1 to 5 press its decision buttons in order and Ctrl Z undoes the last one.
document.addEventListener('keydown', (event) => {
  const box = $('decide-box');
  if (!box || !box.offsetParent || event.defaultPrevented || event.repeat || document.querySelector('dialog[open]')) return;
  if (event.target.closest?.('input:not([type=checkbox]), textarea, select, [contenteditable]')) return;
  const undoing = (event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === 'z';
  if (!undoing && (event.ctrlKey || event.metaKey || event.altKey)) return;
  const button = undoing ? $('decide-undo') : box.querySelectorAll('[data-decide]')[Number(event.key) - 1];
  if (!button || button.disabled) return;
  event.preventDefault();
  button.click();
});
/** What helps to decide: the gap it fills and the apps that already do it, or something like it. */
async function decideKnows(id) {
  const d = await call('darwin_decision', { source_id: id }).catch(() => null);
  const place = $('decide-knows');
  if (!d || !place || state.selected !== id) return;
  place.innerHTML = [
    d.returned ? `<p class="t-sub">${label('Se decidió el', 'It was decided on')} ${when(d.returned.decided_at)} ${label('y ha vuelto a llegar.', 'and it has arrived again.')}</p>` : '',
    d.gap ? `<p>${label('Cubre algo que falta', 'It fills a gap')}: <a href="/?item=gap:${d.gap.id}#gaps">${esc(d.gap.title)}</a></p>` : '',
    ...(d.covered?.apps || []).map((a) => `<p>${d.covered.verdict === 'covered' ? label('Ya lo hace', 'Already done by') : label('Hace algo parecido', 'Something like it is done by')} ${appChip(a.app || a.id || a.name)} ${esc(a.does.join(', '))}</p>`),
  ].join('');
}
const openWalk = (id) => openDetail(id).then(() => $('decide-box')?.scrollIntoView({ block: 'nearest' }));
async function startWalk() {
  try {
    const { items } = await call('darwin_decisions', { target: $('f-target').value, limit: 500 });
    if (!items.length) { toast(label('Nada por decidir.', 'Nothing to decide.')); return; }
    walk = items.map((i) => i.id);
    lastDecision = null;
    $('f-queue').value = 'espera';
    state.page = 0;
    loadHistory();
    await openWalk(walk[0]);
  } catch (e) { fail(e); }
}
document.addEventListener('hoard-proposal-applied', () => {
  if (state.view === 'gaps') loadGaps();
  if (state.view === 'history') { loadHistory(); if (state.selected) void openDetail(state.selected, { preserveDrafts: true }); }
});
$('f-walk').addEventListener('click', startWalk);
$('f-queue').addEventListener('change', () => { walk = null; });
function bindDecide(el, id) {
  const box = el.querySelector('#decide-box');
  if (!box) return;
  void decideKnows(id);
  box.querySelectorAll('[data-walk]').forEach((button) => button.addEventListener('click', () => openWalk(walk[walk.indexOf(id) + Number(button.dataset.walk)])));
  const redraw = async () => { if (state.selected === id) await openDetail(id, { preserveDrafts: false }); loadHistory(); };
  box.querySelector('#decide-more').addEventListener('change', (event) => {
    const value = event.target.value;
    if (!value) return;
    box.querySelector('#decide-apps').insertAdjacentHTML('beforeend', `<label class="chip app"><input type="checkbox" value="${esc(value)}" checked> ${esc(appName(value))}</label>`);
    event.target.selectedOptions[0].remove();
    event.target.value = '';
  });
  box.querySelectorAll('[data-decide]').forEach((button) => button.addEventListener('click', async () => {
    const what = button.dataset.decide, verdict = what === 'tonight' ? 'go' : what;
    const apps = [...box.querySelectorAll('#decide-apps input:checked')].map((x) => x.value);
    const finding = what === 'tonight' && !apps.length && !box.querySelector('#decide-apps input');   // which app it is for is what the night finds out
    if ((verdict === 'go' || verdict === 'covered') && !apps.length && !finding) { toast(label('Marca para qué app.', 'Tick the app it is for.'), 'err'); box.querySelector('#decide-more').focus(); return; }
    box.querySelectorAll('button').forEach((b) => { b.disabled = true; });
    try {
      const out = await call('darwin_decide', { source_id: id, verdict, apps, reason: box.querySelector('#decide-reason').value.trim(), tonight: what === 'tonight' });
      const why = out.night && !out.night.queued ? out.night.error : '';
      const failed = why ? `${label('No se ha podido encargar para esta noche', 'It could not be left for tonight')}: ${why === 'The Hub does not answer.' ? label('el Hub no responde.', why) : why}` : '';
      if (!out.decision) { toast(failed, 'err'); return; }
      const names = ['go', 'covered'].includes(verdict) && out.decision.apps.length ? ` ${label('para', 'for')} ${out.decision.apps.map(appName).join(', ')}` : '';
      const said = finding ? label('Se estudia esta noche y vuelve mañana.', 'It is studied tonight and comes back tomorrow.')
        : `${label('Decidido', 'Decided')}: ${DECIDED[verdict]}${names}${out.night?.queued ? label(', y se estudia esta noche', ', and it is studied tonight') : ''}. ${failed}`;
      lastDecision = { id: out.decision.id, source: id, said, title: el.querySelector('h2').textContent.replace(/^📌 /, '') };
      const at = walk ? walk.indexOf(id) : -1;
      if (at < 0) { await redraw(); return; }
      walk = walk.filter((other) => other !== id);
      loadHistory();
      if (walk.length) await openWalk(walk[Math.min(at, walk.length - 1)]);
      else { walk = null; toast(label('Nada más por decidir.', 'Nothing else to decide.')); await redraw(); }
    } catch (e) { fail(e); } finally { box.querySelectorAll('button').forEach((b) => { b.disabled = false; }); }
  }));
  box.querySelector('#decide-undo')?.addEventListener('click', async () => {
    try {
      const { kept, night_cancelled } = await call('darwin_decide_undo', { decision: lastDecision.id });
      const back = lastDecision.source;
      lastDecision = null;
      if (kept.length) toast(label(`Se queda como estaba en ${kept.map(appName).join(', ')}: ya había trabajo hecho.`, `Left as it was for ${kept.map(appName).join(', ')}: there is work behind it.`));
      if (night_cancelled === false) toast(label('El encargo de esta noche sigue en pie: el Hub no lo ha quitado.', 'The job for tonight still stands: the Hub did not remove it.'), 'err');
      if (!walk || back === id) { await redraw(); return; }
      walk.splice(Math.max(0, walk.indexOf(id)), 0, back);
      loadHistory();
      await openWalk(back);
    } catch (e) { fail(e); }
  });
}

function fillStaticFilters() {
  $('f-queue').add(new Option(label('Esperan decisión', 'Waiting for a decision'), 'espera'));
  for (const [k, l] of Object.entries(reviewLabels).filter(([k]) => !['sin_accion','reabrir'].includes(k))) $('f-queue').add(new Option(l, k));
  for (const k of ['integrada', 'mixta', 'parcial', 'aceptada', 'investigando', 'pendiente', 'aplazada', 'cubierta', 'descartada', 'sin_propuesta']) {
    const o = document.createElement('option'); o.value = k; o.textContent = STATE_LABEL[k]; $('f-state').appendChild(o);
  }
  for (const [k, l] of Object.entries(CHANNEL_LABEL)) { for (const sel of [$('f-channel'), $('in-channel')]) { const o = document.createElement('option'); o.value = k; o.textContent = l; sel.appendChild(o); } }
  const saved = JSON.parse(store('darwin.filters') || '{}');
  for (const [id, v] of Object.entries(saved)) { const el = $(id); if (!el) continue; if (el.type === 'checkbox') el.checked = !!v; else el.value = v; }
}
function saveFilters() { store('darwin.filters', JSON.stringify({ 'f-queue': $('f-queue').value, 'f-state': $('f-state').value, 'f-channel': $('f-channel').value, 'f-order': $('f-order').value, 'f-pinned': $('f-pinned').checked, 'f-commented': $('f-commented').checked })); }
for (const k of PROPOSAL_STATES) { const o = document.createElement('option'); o.value = k; o.textContent = STATE_LABEL[k]; $('p-state').appendChild(o); }
for (const [k, l] of [['owner', label('Persona responsable', 'Owner')], ['agent', 'Agente'], ['agora', 'Ágora'], ['radar', 'Radar'], ['tracker', 'Seguimiento'], ['guide', 'Guía']]) { const o = document.createElement('option'); o.value = k; o.textContent = l; $('p-origin').appendChild(o); }

// saved filters (named, kept by Darwin so agents can use them with darwin_find saved=<name>)
const FILTER_FIELDS = { query: 'f-q', queue: 'f-queue', state: 'f-state', target: 'f-target', channel: 'f-channel', order: 'f-order' };
state.filters = {};
async function loadSavedFilters() {
  try {
    const r = await api('/api/filters');
    state.filters = r.filters || {};
    const sel = $('f-saved'); const keep = sel.value;
    sel.querySelectorAll('option:not(:first-child)').forEach((o) => o.remove());
    for (const name of Object.keys(state.filters).sort()) { const o = document.createElement('option'); o.value = name; o.textContent = name; sel.appendChild(o); }
    sel.value = state.filters[keep] ? keep : '';
    $('f-delete').hidden = !sel.value;
  } catch { /* optional */ }
}
$('f-saved').addEventListener('change', () => {
  const f = state.filters[$('f-saved').value];
  $('f-delete').hidden = !f;
  if (!f) return;
  for (const [k, id] of Object.entries(FILTER_FIELDS)) $(id).value = f[k] ?? (k === 'order' ? 'recent' : '');
  $('f-pinned').checked = !!f.pinned; $('f-commented').checked = !!f.commented;
  state.page = 0; saveFilters(); loadHistory();
});
$('f-save').addEventListener('click', async () => {
  const name = (prompt('Nombre del filtro', $('f-saved').value || '') || '').trim();
  if (!name) return;
  const spec = Object.fromEntries(Object.entries(FILTER_FIELDS).map(([k, id]) => [k, $(id).value]).filter(([k, v]) => v && !(k === 'order' && v === 'recent')));
  if ($('f-pinned').checked) spec.pinned = true;
  if ($('f-commented').checked) spec.commented = true;
  try { await api(`/api/filters/${encodeURIComponent(name)}`, { method: 'PUT', body: spec }); toast(`Filtro «${name}» guardado.`); await loadSavedFilters(); $('f-saved').value = name; $('f-delete').hidden = false; }
  catch (e) { fail(e); }
});
$('f-delete').addEventListener('click', async () => {
  const name = $('f-saved').value; if (!name) return;
  try { await api(`/api/filters/${encodeURIComponent(name)}`, { method: 'DELETE' }); toast(`Filtro «${name}» borrado.`); $('f-saved').value = ''; loadSavedFilters(); } catch (e) { fail(e); }
});

let qTimer = 0;
$('f-q').addEventListener('input', () => { clearTimeout(qTimer); qTimer = setTimeout(() => { state.page = 0; loadHistory(); }, 250); });
for (const id of ['f-queue', 'f-state', 'f-target', 'f-channel', 'f-order', 'f-pinned', 'f-commented']) $(id).addEventListener('change', () => { state.page = 0; saveFilters(); loadHistory(); });
$('pg-prev').addEventListener('click', () => { if (state.page > 0) { state.page--; loadHistory(); } });
$('pg-next').addEventListener('click', () => { state.page++; loadHistory(); });

async function loadHistory() {
  const params = new URLSearchParams({ q: $('f-q').value, queue: $('f-queue').value, state: $('f-state').value, target: $('f-target').value, channel: $('f-channel').value,
    order: $('f-order').value, limit: state.pageSize, offset: state.page * state.pageSize });
  if ($('f-pinned').checked) params.set('pinned', 'true');
  if ($('f-commented').checked) params.set('commented', 'true');
  try {
    const r = await api(`/api/discoveries?${params}`);
    const pages = Math.max(1, Math.ceil(r.total / state.pageSize));
    if (state.page >= pages) { state.page = pages - 1; if (r.total) return loadHistory(); }
    $('f-count').textContent = `${r.total.toLocaleString('es-ES')} descubrimientos`;
    $('pg-info').textContent = `Página ${state.page + 1} de ${pages}`;
    $('pg-prev').disabled = state.page === 0; $('pg-next').disabled = state.page + 1 >= pages;
    const tb = $('list').querySelector('tbody');
    tb.innerHTML = r.items.map((i) => `<tr data-id="${i.id}" data-hoard-thing="hoard://darwin/source/${i.id}" data-hoard-title="${esc(i.title || i.repo || i.url)}" class="${state.selected === i.id ? 'sel' : ''}">
      <td class="num">${i.radar_no ?? ''}</td>
      <td><div class="t-title"><button type="button" class="discovery-link">${i.pinned ? '📌 ' : ''}${esc(i.title || i.repo || i.url)}</button></div>${i.own_comment ? `<div class="t-owner" title="${esc(i.own_comment)}">${esc(i.own_comment)}</div>` : ''}<div class="t-sub">${esc(plain(i.summary || i.url || ''))}</div></td>
      <td>${i.own_comments ? `<span class="chip owner" title="${esc(i.own_comment)}">💬 ${label('Cuenta propia', 'Own account')}${i.own_comments > 1 ? ' ×' + i.own_comments : ''}</span>` : ''}${reviewLine(i.follow_up)}${chip(i.state)}${proofChip(i.proof)}${i.fitness ? `<span class="chip fit" title="${esc((i.fitness_reasons || []).join(' · '))}">${i.fitness}</span>` : ''}</td>
      <td>${i.targets.map(appChip).join('')}</td>
      <td class="num">${i.captures}</td><td class="meta">${when(i.last_seen)}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">Nada con esos filtros.</td></tr>';
    tb.querySelectorAll('tr[data-id]').forEach((tr) => tr.addEventListener('click', async (event) => {
      if (await openDetail(+tr.dataset.id) && event.target.closest('.discovery-link')) $('detail').focus();
    }));
  } catch (e) { fail(e); }
}

let detailRequest = 0;
async function openDetail(id, { preserveDrafts = false, reviewCheck = null, reportError = true } = {}) {
  const request = ++detailRequest;
  state.selected = id;
  document.querySelectorAll('#list tr').forEach((tr) => tr.classList.toggle('sel', +tr.dataset.id === id));
  const el = $('detail');
  if (!preserveDrafts) el.innerHTML = `<div class="empty">${label('Cargando…', 'Loading…')}</div>`;
  try {
    const g = await api(`/api/discoveries/${id}`);
    if (request !== detailRequest || state.selected !== id) return false;
    // Read drafts after the request: typing while the refresh was pending must survive too.
    const testDrafts = preserveDrafts ? [...el.querySelectorAll('form[data-check-id]')]
      .filter(f => f.closest('details').open || [...new FormData(f).values()].some(Boolean))
      .map(f => ({id: f.dataset.checkId, revision: f.dataset.revision, values: Object.fromEntries(new FormData(f)),
        open: f.closest('details').open, focus: f.contains(document.activeElement) ? document.activeElement.name : null,
        start: document.activeElement?.selectionStart, end: document.activeElement?.selectionEnd})) : [];
    const drafts = preserveDrafts ? [...el.querySelectorAll('input, select')].filter(field => !field.closest('form[data-check-id]')).filter((field) => field.tagName === 'INPUT' ? field.value !== field.defaultValue : field.value !== ([...field.options].find((option) => option.defaultSelected) || field.options[0])?.value)
      .map((field) => ({ selector: field.id ? `#${field.id}` : field.dataset.note ? `[data-note="${field.dataset.note}"]` : `[data-pid="${field.dataset.pid}"]`, value: field.value, focused: field === document.activeElement, start: field.selectionStart, end: field.selectionEnd })) : [];
    const s = g.source;
    const meta = s.meta && typeof s.meta === 'object' ? s.meta : {};
    const title = s.title || s.repo || label('Descubrimiento', 'Discovery');
    const isPrivate = !!(meta.private || meta.archived);
    const previousPanel = preserveDrafts ? el.querySelector('.related-wrap') : null;
    const keepPanel = previousPanel?.hasAttribute('data-private') === isPrivate &&
      previousPanel.firstElementChild.getAttribute('item-title') === title;
    const content = `
      <div class="detail-heading"><h2>${meta.pinned ? '📌 ' : ''}${esc(title)}</h2><button class="btn small ghost related-jump" type="button" hidden></button></div>
      <div>${chip(g.state)} ${proofChip(g.proof)} ${s.kind ? `<span class="chip">${esc(s.kind)}</span>` : ''} ${s.legacy_radar_no ? `<span class="chip">radar #${s.legacy_radar_no}</span>` : ''}</div>
      <hoard-proposal uri="hoard://darwin/source/${id}" lang="${label('es', 'en')}"></hoard-proposal>
      ${decideBox(g)}
      ${reviewPanel(g)}
      <dl class="kv" style="margin-top:10px">
        ${s.url ? `<dt>${label('Enlace', 'Link')}</dt><dd>${webLink(s.url)}</dd>` : ''}
        ${s.stars ? `<dt>${label('Estrellas', 'Stars')}</dt><dd>${esc(s.stars)}</dd>` : ''}
        <dt>${label('Visto por primera vez', 'First seen')}</dt><dd>${whenFull(s.first_seen)}</dd><dt>${label('Visto por última vez', 'Last seen')}</dt><dd>${whenFull(s.last_seen)}</dd>
        <dt>${label('Clave', 'Key')}</dt><dd class="mono">${esc(s.key)}</dd>${g.aliases.length ? `<dt>Alias</dt><dd class="mono">${g.aliases.map(esc).join(', ')}</dd>` : ''}
      </dl>
      ${s.summary ? `<p class="t-sub" id="detail-summary" style="-webkit-line-clamp:unset">${esc(plain(s.summary))}</p>` : ''}
      ${g.fitness && g.fitness.score ? `<p class="meta">Puntuación ${g.fitness.score}/100: ${esc(g.fitness.reasons.join(' · '))}</p>` : ''}
      <div class="coverage"><button class="btn small" id="cov-btn" type="button" title="Compara sus palabras con el árbol de capacidades">${label('¿Ya lo cubre alguna app?', 'Does an app already cover it?')}</button><div id="cov-out"></div></div>
      ${meta.triage ? `<p class="meta">Triaje automático: ${meta.triage.app ? `propuesto para ${esc(appName(meta.triage.app))}` : (meta.triage.useful === false ? 'parece ruido' : 'ninguna app encaja')} — ${esc(meta.triage.reason || '')}${meta.triage.already_covered ? ` <span class="chip st-parcial" title="${esc(meta.triage.already_covered.join(', '))}">quizá ya cubierto</span>` : ''}</p>` : ''}
      ${g.comments && g.comments.length ? `<h4>Comentarios en el chat (${g.comments.length})</h4>${g.comments.map(commentCard).join('')}` : ''}
      ${g.ideas?.length ? `<h4>Ideas (${g.ideas.length})</h4>${g.ideas.map((idea) => `<div class="item" id="idea-${idea.id}" tabindex="-1"><b>${esc(idea.title || 'Idea')}</b>${idea.benefit ? `<div class="body">${esc(idea.benefit)}</div>` : ''}</div>`).join('')}` : ''}
      <h4>${label('Propuestas', 'Proposals')} (${g.proposals.length})</h4>
      ${g.proposals.map((p) => `<div class="item" id="proposal-${p.id}" tabindex="-1"><div class="head">${p.target ? appChip(p.target) : '<span class="chip">sin app</span>'}${chip(p.state)}
          ${g.follow_up?.superseded_ids.includes(p.id) ? `<span class="meta">${label('Solo histórico · fuera de la cola', 'History only · outside queue')}</span>` : ''}
          <span class="meta">${esc(CHANNEL_LABEL[p.origin] || p.origin || '')}${p.agora_task ? ` · Ágora ${esc(p.agora_space)} #${p.agora_task}` : ''}</span></div>
        ${p.reason ? `<div class="body">${esc(p.reason)}</div>` : ''}
        ${p.history.length ? `<div class="hist">${p.history.map((h) => `${whenFull(h.at)}: ${esc(STATE_LABEL[h.old] || h.old)} → ${esc(STATE_LABEL[h.new] || h.new)}${h.note ? ` (${esc(h.note)})` : ''}`).join('<br>')}</div>` : ''}
        <div class="inline-form"><select data-pid="${p.id}">${PROPOSAL_STATES.map((k) => `<option value="${k}" ${k === p.state ? 'selected' : ''}>${STATE_LABEL[k]}</option>`).join('')}</select>
          <input data-note="${p.id}" placeholder="${label('Motivo del cambio', 'Reason for the change')}"><button class="btn small" data-save="${p.id}">${label('Cambiar','Change')}</button></div>
        ${p.origin === 'agora' && p.agora_task && p.agora_space && !p.agora_thread &&
            !g.deliveries.some(d => d.proposal_id === p.id && d.agora_task === p.agora_task && d.agora_space === p.agora_space)
          ? `<label class="meta"><input type="checkbox" data-unlink-import="${p.id}" value="${p.agora_task}">
            ${label('Quitar la tarea importada', 'Unlink imported task')} #${p.agora_task}
            ${label('al marcar cubierta, descartada o aplazada con motivo', 'when covering, rejecting or deferring with a reason')}</label>` : ''}
        ${p.target && p.agora_task && p.agora_space ? `<details><summary>${label('Recoger entrega', 'Collect delivery')} · #${p.agora_task}</summary>
          <p class="body">${label('Solo se recogerán los commits de', 'Collect only the commits for')} <strong>${esc(appName(p.target))}</strong>.
            ${label('Si participan varias apps, el reparto por repositorio debe coincidir con el cierre.', 'For several apps, repository groups must match the final commit list.')}</p>
          <form class="inline-form" data-collect="${p.id}" data-task="${p.agora_task}">
            <select name="scope" aria-label="${label('Alcance','Scope')}"><option value="parcial">${label('Parcial','Partial')}</option><option value="integrada">${label('Completa','Complete')}</option></select>
            <input name="what" maxlength="1500" required placeholder="${label('Qué se incorporó','What was delivered')}">
            <label>${label('Otra tarea revisada del mismo espacio (opcional)', 'Another reviewed task in this space (optional)')}
              <input type="number" name="parallelTask" min="${p.agora_task + 1}" placeholder="${label('N.º de tarea', 'Task ID')}">
            </label>
            <label><input type="checkbox" name="verify_main"> ${label('Si aún falta el cierre, comprobar la revisión aprobada en la rama principal', 'If still awaiting closure, verify the approved revision on the primary branch')}</label>
            <label><input type="checkbox" name="recover_rewrites"> ${label('Recuperar una tarea cerrada con commits reescritos y comprobar los archivos en la rama principal', 'Recover a closed task with rewritten commits and check the files on the primary branch')}</label>
            <button class="btn small">${label('Recoger commits','Collect commits')}</button>
            <div class="body" role="alert"></div>
          </form></details>` : ''}
        <div class="debate" data-debate="${p.id}">${p.agora_thread ? `<button class="btn small" data-thread="${p.id}">${label('Ver debate', 'View discussion')} (Ágora #${p.agora_thread})</button>` : `<button class="btn small" data-discuss="${p.id}">${label('Debatir en el Ágora', 'Discuss in Ágora')}</button>`}</div></div>`).join('') || `<div class="empty">${label('Sin propuestas.', 'No proposals.')}</div>`}
      <div class="inline-form"><select id="new-target"><option value="">${label('Proponer para…', 'Propose for…')}</option>${Object.keys(state.names).sort((a, b) => appName(a).localeCompare(appName(b))).map((a) => `<option value="${esc(a)}">${esc(appName(a))}</option>`).join('')}</select>
        <input id="new-reason" placeholder="${label('Por qué', 'Why')}"><button class="btn small" id="new-propose">${label('Proponer','Propose')}</button></div>
      <div class="inline-form"><input id="fix-into" inputmode="numeric" aria-label="${label('Número del hallazgo correcto', 'Correct discovery number')}" placeholder="${label('Nº del hallazgo correcto', 'Correct discovery no.')}"><button class="btn small" id="fix-source" type="button" title="Esta fuente es una mala lectura de otra: sus apariciones, propuestas y entregas pasan a la correcta">${label('Es una corrección de…', 'Corrects discovery…')}</button></div>
      ${Array.isArray(meta.corrections) && meta.corrections.length ? `<div class="hist">Corregido: ${meta.corrections.map((c) => `#${c.id} ${esc(c.key)}${c.note ? ` (${esc(c.note)})` : ''}`).join(' · ')}</div>` : ''}
      <h4>${label('Entregas', 'Deliveries')} (${g.deliveries.length})</h4>
      ${g.deliveries.map((d) => `<div class="item" id="delivery-${d.id}" tabindex="-1"><div class="head">${appChip(d.target)}${chip(d.implementation)}<span class="chip">${esc(VERIF_LABEL[d.verification] || d.verification)}</span>
          <span class="meta">${esc(RELATION_LABEL[d.relation] || d.relation)}</span></div>
        <div class="prov">${d.repo ? esc(d.repo) + ' ' : ''}${d.commit_sha ? esc(d.commit_sha) : `${label('sin commit', 'no commit')}`}${d.agora_task ? ` · Ágora ${esc(d.agora_space)} #${d.agora_task}` : ''}</div>
        ${d.declared?.repository_count > 1 ? `<div class="body">${label('Solo', 'Only')} <strong>${esc(d.repo)}</strong> · ${label('1 de', '1 of')} ${esc(d.declared.repository_count)} ${label('repositorios', 'repositories')}</div>` : ''}
        ${ancestry(d)}
        ${Array.isArray(d.declared?.rewrites) ? `<details><summary>${label('Historial de Git recuperado', 'Recovered Git history')}</summary>${d.declared.rewrites.map(r => `<p class="prov">${esc(r.original)} → ${esc(r.mapped)} → ${esc(r.current)}</p>`).join('')}</details>` : ''}
        ${d.declared?.parallel_to ? `<div class="prov">${label('Tarea de origen', 'Original task')} #${esc(d.declared.parallel_to)} · ${label('Entrega paralela', 'Parallel delivery')} #${esc(d.agora_task)}</div>` : ''}
        ${d.declared?.continuation_of ? `<div class="prov">${label('Continúa la entrega', 'Continues delivery')} #${esc(d.declared.continuation_of)}</div>` : ''}
        ${continuationForm(d, g)}
        ${d.declared?.main_sha ? `<div class="prov">${d.declared.agora_status === 'done' ? label('Integración comprobada','Integration checked') : label('Pendiente de cierre al recoger', 'Awaiting closure when recorded')} · r${esc(d.declared.submission_revision)} · ${esc(d.declared.main_branch || 'main')} <code>${esc(d.declared.main_sha)}</code></div>` : ''}
        ${d.declared?.what ? `<div class="body">${esc(d.declared.what)}</div>` : ''}
        ${testRecord(d)}</div>`).join('') || `<div class="empty">${label('Nada entregado todavía.', 'No deliveries yet.')}</div>`}
      <h4>${label('Apariciones', 'Captures')} (${g.captures.length})</h4>
      ${g.captures.map((c) => `<div class="item" id="capture-${c.id}" tabindex="-1"><div class="head"><span class="chip">${esc(CHANNEL_LABEL[c.channel] || c.channel)}</span><span class="meta">${whenFull(c.at)}${c.author ? ' · ' + esc(c.author) : ''}</span></div>
        <div class="body">${esc((c.text || '').slice(0, 600))}</div>${c.reply ? quoteBlock(c.reply) : ''}
        <div class="prov">${c.provenance?.file ? `${esc(c.provenance.file)}:${c.provenance.line}` : ''}${c.provenance?.task ? `Ágora ${esc(c.provenance.space)} #${c.provenance.task}` : ''}${c.provenance?.file_sha256 ? ` · sha256 ${esc(c.provenance.file_sha256.slice(0, 12))}…` : ''}</div></div>`).join('')}
      `;
    if (keepPanel) {
      // Replace the detail above the panel without disconnecting the panel during a refresh.
      while (el.firstChild !== previousPanel) el.firstChild.remove();
      previousPanel.insertAdjacentHTML('beforebegin', content);
      previousPanel.firstElementChild.updateJump?.();
    } else {
      el.innerHTML = content + `<div class="related-wrap" ${isPrivate ? 'data-private' : ''}>
        <darwin-related uri="hoard://darwin/source/${id}" item-title="${esc(title)}" lang="${label('es', 'en')}" limit="6"
          private-label="${label('Elemento privado: no se consulta la memoria.', 'Private item: the memory is not asked.')}"></darwin-related></div>`;
    }
    bindReturned(el, id, g);
    bindDecide(el, id);
    $('review-form')?.addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.currentTarget;
      const button = form.querySelector('button');
      button.disabled = true;
      try {
        await call('darwin_review_source', {source_id: id, captures: s.captures, revision: g.follow_up.record.revision || 0,
          verdict: $('review-verdict').value, note: $('review-note').value.trim()});
        toast(label('Revisión guardada.', 'Review saved.'));
        if (state.selected === id && form.isConnected) {
          form.reset();
          await openDetail(id, {preserveDrafts: true});
        }
        loadHistory();
      } catch (e) { fail(e); } finally { button.disabled = false; }
    });
    bindTests(el, id);
    el.querySelectorAll('[name=parallelTask]').forEach(input => input.addEventListener('input', () => {
      const fields = input.form.elements;
      const parallel = !!input.value;
      fields.verify_main.disabled = fields.recover_rewrites.disabled = parallel;
      if (parallel) {
        fields.verify_main.checked = true;
        fields.recover_rewrites.checked = false;
      }
    }));
    el.querySelectorAll('[data-collect]').forEach(form => form.addEventListener('submit', async e => {
      e.preventDefault();
      const btn = form.querySelector('button');
      btn.disabled = true;
      try {
        form.querySelector('[role=alert]').textContent = '';
        const receipt = await call('darwin_collect_delivery', {
          proposal_id: +form.dataset.collect,
          ...(form.dataset.parent ? {
            continuation_of: +form.dataset.parent, parent_revision: form.dataset.revision,
            task_id: +form.elements.nextTask.value, verify_main: true,
          } : form.elements.parallelTask.value ? {
            parallel_to: +form.dataset.task, task_id: +form.elements.parallelTask.value, verify_main: true,
            recover_rewrites: form.elements.recover_rewrites.checked,
          } : {task_id: +form.dataset.task, verify_main: form.elements.verify_main.checked, recover_rewrites: form.elements.recover_rewrites.checked}), implementation: form.elements.scope.value, what: form.elements.what.value,
        });
        toast(`${label('Entrega', 'Delivery')} #${receipt.id} · ${VERIF_LABEL[receipt.verification]}`);
        if (form.isConnected) { openDetail(id); loadHistory(); }
      } catch (error) {
        const reason = (!english && error.hint) || error.message;
        form.querySelector('[role=alert]').textContent = label('Pendiente de revisión. ', 'Review required. ') + reason;
      } finally { btn.disabled = false; }
    }));
    el.querySelectorAll('[data-discuss]').forEach((btn) => btn.addEventListener('click', () => discussProposal(+btn.dataset.discuss, true)));
    el.querySelectorAll('[data-thread]').forEach((btn) => btn.addEventListener('click', () => discussProposal(+btn.dataset.thread, false)));
    el.querySelectorAll('[data-save]').forEach((b) => b.addEventListener('click', async () => {
      const pid = +b.dataset.save;
      const unlink = el.querySelector(`[data-unlink-import="${pid}"]`);
      try { await call('darwin_set_state', { entity: 'proposals', id: pid, ...(unlink?.checked ? { unlink_imported_task: +unlink.value } : {}), field: 'state', value: el.querySelector(`[data-pid="${pid}"]`).value, note: el.querySelector(`[data-note="${pid}"]`).value }); toast('Estado cambiado.'); openDetail(id); loadHistory(); }
      catch (e) { fail(e); }
    }));
    $('cov-btn').addEventListener('click', async () => {
      $('cov-out').innerHTML = '<span class="meta">Comparando con el árbol…</span>';
      try { $('cov-out').innerHTML = coverageHtml(await call('darwin_coverage', { source_id: id })); } catch (e) { $('cov-out').innerHTML = ''; fail(e); }
    });
    $('new-propose').addEventListener('click', async () => {
      const target = $('new-target').value; if (!target) return toast('Elige la app.', 'err');
      try { await call('darwin_propose', { source_id: id, target, reason: $('new-reason').value }); toast('Propuesta guardada.'); openDetail(id); loadHistory(); } catch (e) { fail(e); }
    });
    $('fix-source').addEventListener('click', async () => {
      const into = parseInt($('fix-into').value, 10);
      if (!into || into === id) return toast('Escribe el número del hallazgo correcto.', 'err');
      if (!confirm(`¿Marcar este hallazgo como una mala lectura del #${into}? Sus apariciones, propuestas y entregas pasarán a ese.`)) return;
      try { await call('darwin_source_correct', { source_id: id, into_id: into }); toast(`Fusionado en el #${into}.`); state.selected = into; loadHistory(); openDetail(into); loadOverview(); } catch (e) { fail(e); }
    });
    for (const draft of testDrafts) {
      const form = el.querySelector(`form[data-check-id="${draft.id}"]`);
      if (!form) {
        const saved = document.createElement('div');
        saved.className = 'recorded-test';
        saved.textContent = label('Borrador sin guardar', 'Unsaved draft') + ' #' + draft.id + ' · ' + Object.values(draft.values).join(' · ');
        el.prepend(saved);
        continue;
      }
      form.closest('details').open = draft.open;
      for (const [key, value] of Object.entries(draft.values)) {
        const input = form.elements.namedItem(key);
        if (!input) continue;
        if (input.type === 'checkbox') input.checked = value === input.value && draft.revision === form.dataset.revision;
        else input.value = value;
      }
      if (form.dataset.revision !== draft.revision && reviewCheck !== draft.id) {
        form.dataset.revision = draft.revision;
        form.querySelector('[role=alert]').textContent = label('La entrega cambió. Revisa la versión actual.', 'Delivery changed. Review the current version.');
        form.querySelector('[data-review-current]').hidden = false;
        form.querySelector('[type=submit]').disabled = true;
      }
      if (draft.focus) {
        const field = form.elements.namedItem(draft.focus);
        field.focus({preventScroll: true});
        if (typeof draft.start === 'number') field.setSelectionRange(draft.start, draft.end);
      }
    }
    for (const draft of drafts) {
      const field = el.querySelector(draft.selector);
      if (!field) continue;
      field.value = draft.value;
      if (draft.focused) { field.focus(); if (typeof draft.start === 'number') field.setSelectionRange(draft.start, draft.end); }
    }
    return true;
  } catch (e) {
    if (request !== detailRequest) return false;
    if (!reportError) throw e;
    fail(e);
    if (!preserveDrafts) el.innerHTML = `<div class="empty">${label('No se pudo cargar.', 'Could not load.')}</div>`;
    return false;
  }
}

const COVERAGE = { covered: ['Ya cubierto', 'st-integrada'], partial: ['Cubierto en parte', 'st-parcial'], gap: ['Nadie lo hace', 'st-aplazada'], unknown: ['Sin datos para comparar', 'st-pendiente'] };
function coverageHtml(r) {
  const [label, cls] = COVERAGE[r.verdict] || [r.verdict, ''];
  return `<div class="item"><div class="head"><span class="chip ${cls}">${esc(label)}</span><span class="meta">${esc(r.reason || '')}</span></div>
    ${(r.apps || []).slice(0, 3).map((a) => `<div class="body">${appChip(a.app_id)} <span class="meta">${a.matched_groups}/${a.of} ideas${a.strong_evidence ? ', con nodos vivos o probados' : ', solo declarado'}</span>
      ${a.nodes.slice(0, 4).map((n) => `<span class="chip" title="${esc(n.key)}">${n.level === 'tool' ? '🔧 ' : ''}${esc(n.name)}</span>`).join('')}</div>`).join('')}
    <div class="meta">Palabras comparadas: ${esc((r.terms || []).join(', '))}</div></div>`;
}

function groupProof(proof) {
  const states = {
    integrated: label('En la rama principal', 'On the primary branch'),
    not_in_main: label('Fuera de la rama principal', 'Off the primary branch'),
    unknown: label('Sin comprobar', 'Unconfirmed'),
  };
  return `<div class="hist">${proof.commits.map(item =>
    `<div><code>${esc((item.commit || "").slice(0, 10))}</code> · ${esc(states[item.status] || item.status)}</div>`
  ).join('')}</div>`;
}

function attributionPanel(d) {
  if (!d.proposal_id) return '';
  const peers = d.shared_receipts || [];
  const changes = d.attributions || [];
  const withdrawn = d.implementation === 'sustituida' && changes[0]?.action === 'retirar';
  const action = withdrawn ? 'restaurar' : 'retirar';
  const pending = withdrawn && changes[0].before_scope === 'sin_implementar';
  const text = pending ? label('Restaurar sin implementar', 'Restore as unimplemented')
    : withdrawn ? label('Restaurar y volver a probar', 'Restore and retest') : label('Retirar atribución', 'Withdraw attribution');
  const summary = label('Propuesta', 'Proposal') + ' #' + d.proposal_id;
  return `<div class="attribution">
    <strong>${summary}</strong>
    ${peers.length ? ` · ${label('Tarea compartida', 'Shared task')}
      <div class="meta">${label('Otras entregas de esta tarea', 'Other deliveries on this task')}</div>
      ${peers.map(p => `<div><a href="/?item=delivery:${p.id}#history" target="_blank" rel="noopener">${label('Entrega', 'Delivery')} #${p.id} · ${label('Propuesta', 'Proposal')} #${p.proposal_id}</a>
        ${p.implementation === 'sustituida' ? chip(p.implementation) : ''}
        ${p.overlap.length ? `<div class="meta">${label('Commits coincidentes', 'Matching commits')} · ${p.overlap.map(v => esc(v.slice(0, 10))).join(', ')}</div>` : ''}</div>`).join('')}` : ''}
    ${changes.length ? `<div class="recorded-test"><strong>${withdrawn ? label('Atribución retirada', 'Attribution withdrawn') : label('Último cambio de atribución', 'Latest attribution change')}</strong>
      <div class="meta">${whenFull(changes[0].at)}</div>${esc(changes[0].note)}</div>` : ''}
    ${d.check_revision && (withdrawn || ['integrada', 'parcial', 'sin_implementar'].includes(d.implementation)) ? `<details>
      <summary>${text}</summary>
      <form data-check-id="attr-${d.id}" data-change="${action}" data-delivery="${d.id}" data-proposal="${d.proposal_id}" data-revision="${esc(d.check_revision)}">
        <div class="meta">${pending
          ? label('Se recuperará el vínculo sin atribuir una implementación.', 'Restore the link without claiming an implementation.')
          : withdrawn
          ? label('La entrega volverá a contar. Una referencia distinta se recupera como parcial. Repite la prueba.', 'This delivery will count again. A different reference returns as partial. Retest it.')
          : label('La entrega dejará de contar para esta propuesta. Se conservan el código, las pruebas y el historial.', 'This delivery will stop counting toward the proposal. Code, tests and history are kept.')}</div>
        <label>${label('Motivo', 'Reason')}<textarea name="note" required maxlength="400" rows="2"></textarea></label>
        ${!withdrawn && d.unlinkable_task ? `<label class="confirm-scope">
          <input type="checkbox" name="unlink_task" value="${esc(d.unlinkable_task)}">
          ${label('Quitar también de la propuesta el enlace de seguimiento a la tarea', 'Also remove the proposal’s tracker link to task')} #${esc(d.unlinkable_task)}
          ${label('(la tarea se conserva en el Ágora)', '(the task stays in the Agora)')}</label>` : ''}
        <label class="confirm-scope"><input type="checkbox" required> ${summary} · ${label('Entrega', 'Delivery')} #${d.id}</label>
        <div role="alert"></div>
        <button type="button" class="btn small" data-review-current hidden>${label('Revisar la versión actual', 'Review current version')}</button>
        <button type="submit" class="btn small">${text}</button>
      </form></details>` : ''}
  </div>`;
}

function continuationForm(d, g) {
  if (d.implementation !== 'parcial' || !d.agora_task || !d.repo || !d.declared?.commits?.length ||
      !d.declared.commits.every?.(sha => /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/i.test(sha)) ||
      !g.proposals.some(p => p.id === d.proposal_id && p.agora_task && p.agora_space === d.agora_space) ||
      g.deliveries.some(other => other.proposal_id === d.proposal_id &&
        (other.implementation === 'integrada' || (other.implementation === 'parcial' && other.id > d.id)))) return '';
  return `<details><summary>${label('Continuar entrega', 'Continue delivery')} #${d.id}</summary>
    <p class="body">${label('La nueva tarea debe citar', 'The next task must cite')} <code>hoard://darwin/proposal/${d.proposal_id}</code>.
    ${label('Se comprobarán la revisión y los commits en la rama principal. Las pruebas se registran aparte.',
      'Review and commits on the primary branch will be checked. Tests are recorded separately.')}</p>
    <form class="inline-form" data-collect="${d.proposal_id}" data-parent="${d.id}" data-revision="${esc(d.check_revision)}">
      <label>${label('Nueva tarea', 'Next task')} <input type="number" name="nextTask" required min="${d.agora_task + 1}"></label>
      <select name="scope" aria-label="${label('Alcance','Scope')}"><option value="parcial">${label('Parcial','Partial')}</option><option value="integrada">${label('Completa','Complete')}</option></select>
      <input name="what" maxlength="1500" required placeholder="${label('Qué añade a esta entrega','What this adds')}">
      <button class="btn small">${label('Comprobar y guardar','Check and save')}</button>
      <div class="body" role="alert"></div>
    </form></details>`;
}

function testRecord(d) {
  const tests = d.checks || [];
  const latest = tests[0]?.previous_reference ? null : tests[0];
  const earlier = latest ? tests.slice(1) : tests;
  const labels = {correcta: label('Superada', 'Passed'), fallida: label('Fallida', 'Failed'), bloqueada: label('Bloqueada', 'Blocked')};
  const item = (c) => `<div class="recorded-test">
    <strong>${esc(labels[c.result])}</strong> · ${c.environment === 'aislado' ? label('Pruebas', 'Test environment') : label('Instancia habitual', 'Usual instance')}
    <div class="meta">${whenFull(c.at)} · ${esc(c.repo || c.target || '')} ${esc(c.commit_sha || '')} ${c.agora_task ? '· #' + c.agora_task : ''}</div>
    ${c.previous_reference ? `<strong>${label('Referencia anterior', 'Earlier reference')}</strong>` : ''}
    <div>${esc(c.scenario)}</div><div>${esc(c.observed)}</div>
    ${c.evidence_ref ? `<div class="prov">${esc(c.evidence_ref)}</div>` : ''}
  </div>`;
  const prior = (d.history || []).filter(h => h.field === 'verification' && h.note && h.by !== 'receipt'
    && !(d.attributions || []).some(t => t.history_id === h.id)
    && !tests.some(t => t.history_id === h.id)).reverse();
  return `<div class="test-record">
    ${attributionPanel(d)}
    ${latest ? item(latest) : ''}
    ${earlier.length || prior.length ? `<details><summary>${label('Pruebas y notas anteriores', 'Earlier tests and notes')} (${earlier.length + prior.length})</summary>
      ${earlier.map(item).join('')}${prior.map(h => `<div class="recorded-test"><div class="meta">${whenFull(h.at)} · ${esc(VERIF_LABEL[h.new] || h.new)}</div>${esc(h.note)}</div>`).join('')}</details>` : ''}
    ${d.check_revision && ['integrada', 'parcial'].includes(d.implementation) ? `<details><summary>${label('Registrar prueba', 'Record test')} · #${d.id}</summary>
      <form data-check-id="${d.id}" data-revision="${esc(d.check_revision)}">
        ${d.shared_receipts?.length ? `<label class="confirm-scope"><input type="checkbox" value="${d.proposal_id}" name="proposal_id" required> ${label('Esta prueba corresponde a la propuesta', 'This test covers proposal')} #${d.proposal_id}</label>` : ''}
        <label>${label('Qué probaste', 'Test scenario')}<textarea name="scenario" required maxlength="400" rows="2"></textarea></label>
        <label>${label('Dónde', 'Environment')}<select name="environment" required>
          <option value="">${label('Elegir entorno', 'Select environment')}</option>
          <option value="aislado">${label('Entorno de pruebas', 'Test environment')}</option>
          <option value="habitual">${label('Instancia habitual', 'Usual instance')}</option>
        </select></label>
        <label>${label('Resultado', 'Result')}<select name="result" required>
          <option value="">${label('Elegir resultado', 'Select result')}</option>
          ${Object.entries(labels).map(([v, text]) => `<option value="${v}">${text}</option>`).join('')}
        </select></label>
        <label>${label('Qué ocurrió', 'Observed result')}<textarea name="observed" required maxlength="700" rows="2"></textarea></label>
        <label>${label('Referencia de la evidencia (opcional)', 'Evidence reference (optional)')}<input name="evidence_ref" maxlength="350"></label>
        <div class="meta">${label('Superada marca la entrega como probada. Fallida o bloqueada pide repetir la prueba. El alcance se conserva.', 'Passing marks this delivery tested. Failure or blockage requests a recheck. Scope stays unchanged.')}</div>
        <div role="alert"></div>
        <button type="button" class="btn small" data-review-current hidden>${label('Revisar la versión actual', 'Review current version')}</button>
        <button type="submit" class="btn primary small">${label('Guardar prueba', 'Save test')}</button>
      </form></details>` : ''}</div>`;
}

function bindTests(el, id) {
  el.querySelectorAll('form[data-check-id]').forEach(form => {
    const refresh = form.querySelector('[data-review-current]');
    refresh.addEventListener('click', async () => {
      if (!await openDetail(id, {preserveDrafts: true, reviewCheck: form.dataset.checkId})) return;
      const fresh = el.querySelector(`form[data-check-id="${form.dataset.checkId}"]`);
      if (fresh) fresh.closest('.item').scrollIntoView({block: 'start'});
    });
    form.addEventListener('submit', async e => {
      e.preventDefault();
      const btn = form.querySelector('[type=submit]');
      const error = form.querySelector('[role=alert]');
      btn.disabled = true;
      error.textContent = '';
      try {
        const change = form.dataset.change;
        const payload = Object.fromEntries(new FormData(form));
        if (payload.proposal_id) payload.proposal_id = +payload.proposal_id;
        if (payload.unlink_task) payload.unlink_task = +payload.unlink_task;
        const receipt = change
          ? await call('darwin_delivery_attribution', {delivery_id: +form.dataset.delivery, action: change,
            proposal_id: +form.dataset.proposal, revision: form.dataset.revision, ...payload})
          : await call('darwin_check_delivery', {delivery_id: +form.dataset.checkId,
            revision: form.dataset.revision, ...payload});
        toast(change ? label('Atribución actualizada', 'Attribution updated') :
          label('Prueba guardada', 'Test saved') + ' · #' + receipt.check_id);
        if (!form.isConnected) return;
        form.reset();
        form.closest('details').open = false;
        if (await openDetail(id, {preserveDrafts: true})) {
          el.querySelector('#delivery-' + receipt.delivery_id)?.scrollIntoView({block: 'nearest'});
        }
        loadHistory();
      } catch (e) {
        error.textContent = (!english && e.hint) || e.message;
        refresh.hidden = false;
      } finally { btn.disabled = false; }
    });
  });
}

function ancestry(d) {
  const a = d.evidence?.commit_ancestry;
  if (!a) return '';
  if (a.commits?.length > 1 && d.declared?.commits) return groupProof(a);
  const sha = (x) => esc((x || '').slice(0, 10));
  const VIA = { commit_map: `historial reescrito desde ${sha(a.equivalent_of)}${a.mapped_commit ? ' y parche equivalente' : ''}`, other_repository: `encontrado en ${esc(a.repository)}`, cherry_pick_trailer: `cherry-pick de ${sha(a.equivalent_of)} (lo dice el propio commit)`, patch_id: `equivalente de ${sha(a.equivalent_of)} (mismo patch-id)`,
    subject_date: `equivalente de ${sha(a.equivalent_of)} (mismo asunto y fecha de autor)`, agora_resolution: `según la resolución de la tarea #${esc(a.agora_task)} del Ágora`,
    agora_submission: `commits de la última entrega de la tarea #${esc(a.agora_task)}`, agora_task: `commits de la tarea #${esc(a.agora_task)}` };
  const where = a.repository ? `${esc(a.repository)} · ` : '';
  const imp = a.import || {};
  const label = { integrated: `en ${where}${esc(a.branch)} (${sha(a.commit)})${a.via && VIA[a.via] ? ` — ${VIA[a.via]}` : ''}${a.commits ? ` · ${a.commits.length} commits` : ''}`,
    imported: `código absorbido en ${esc(a.repository)}/${esc(imp.subdir)} el ${esc(imp.date)} (${sha(imp.commit)}) sin su historia${imp.source_commit ? `; origen ${sha(imp.source_commit)}` : ''}: el commit no se puede comprobar en local`,
    not_in_main: `no está en ${where}${esc(a.branch)}`,
    unknown: esc(({ repository_not_mapped: 'repositorio sin mapear', commit_not_found: 'commit no encontrado', invalid_commit_id: `id de commit no válido (${a.declared_commit || ''})`, no_commit_declared: 'no se declaró commit', main_branch_not_found: 'sin rama principal', repository_unavailable: 'repositorio no disponible', ancestry_failed: 'git no pudo comparar' })[a.reason] || a.reason || 'sin comprobar') }[a.status];
  return `<div class="hist">Comprobación de commit: ${label}${a.agora_refs?.length && a.status === 'unknown' ? ` · tareas del Ágora ${a.agora_refs.map((n) => `#${n}`).join(', ')}` : ''}</div>`;
}

// ------------------------------------------------------------------ comments (quoted replies)
const replySender = (reply) => reply.sender_name || (reply.from_me ? label('Cuenta propia', 'Own account') : label('Otra persona del grupo', 'Other participant'));
function quoteBlock(r) {
  return `<blockquote class="quote"><span class="meta">En respuesta a${r.quoted_from ? ' ' + esc(r.quoted_from === 'me' ? label('un mensaje propio', 'my message') : r.quoted_from) : ''}:</span> ${esc((r.quoted_text || '(mensaje sin texto)').slice(0, 300))}</blockquote>`;
}
function commentCard(c) {
  return `<div class="item comment${c.from_me ? ' owner' : ''}"><div class="head"><span class="chip owner">💬 ${esc(replySender(c))}</span><span class="meta">${whenFull(c.at)}</span></div>
    <div class="body owner-line">${esc(c.text || '(sin texto)')}</div>${quoteBlock(c)}</div>`;
}

// ------------------------------------------------------------------ inbox

async function loadInbox() {
  try {
    const r = await api(`/api/inbox?channel=${encodeURIComponent($('in-channel').value)}&limit=200`);
    $('in-count').textContent = `${r.total} capturas sin fuente`;
    $('inbox-badge').hidden = !r.total; $('inbox-badge').textContent = r.total;
    $('inbox').innerHTML = r.items.map((c) => {
      const ocr = (c.declared && c.declared.ocr) || null;
      const img = c.attachment && /\.(jpe?g|png|webp|gif|bmp)"?$/i.test(c.attachment);
      const read = ocr ? (ocr.error ? `<div class="prov">No se pudo leer: ${esc(ocr.error)}</div>`
        : `<details class="ocr"><summary>Leída: ${ocr.refs && ocr.refs.length ? 'enlaces encontrados' : 'sin repos ni enlaces reconocibles'}${ocr.unverified && ocr.unverified.length ? ` · sin confirmar: ${esc(ocr.unverified.join(', '))}` : ''}</summary><pre>${esc(ocr.text || '(sin texto)')}</pre></details>`)
        : (img ? '<div class="prov">Pendiente de leer</div>' : '');
      return `<div class="card inbox-card"><div class="head"><span class="chip">${esc(CHANNEL_LABEL[c.channel] || c.channel)}</span><span class="meta">${whenFull(c.at)}${c.author ? ' · ' + esc(c.author) : ''}</span></div>
      ${img ? `<a href="/api/captures/${c.id}/media" target="_blank" rel="noopener"><img class="thumb" loading="lazy" src="/api/captures/${c.id}/media" alt="Captura"></a>` : ''}
      ${c.reply ? `<p class="owner-line">${esc(replySender(c.reply))}: ${esc(c.text || '(sin texto)')}</p>${quoteBlock(c.reply)}` : (c.text ? `<p>${esc(c.text)}</p>` : (img ? '' : '<p>(sin texto)</p>'))}${read}
      <div class="inline-form"><input data-cap="${c.id}" placeholder="URL u owner/repo de esta captura"><button class="btn small" data-link="${c.id}">Convertir en descubrimiento</button></div></div>`;
    }).join('') || '<div class="empty">Nada pendiente.</div>';
    $('inbox').querySelectorAll('[data-link]').forEach((b) => b.addEventListener('click', async () => {
      const cap = r.items.find((c) => c.id === +b.dataset.link);
      const ref = $('inbox').querySelector(`[data-cap="${b.dataset.link}"]`).value.trim();
      try { await call('darwin_add', { text: ref ? `${ref}\n${cap.text || ''}` : (cap.text || ''), channel: 'manual', note: `Desde la bandeja (${cap.channel})` }); toast('Convertido en descubrimiento.'); loadInbox(); } catch (e) { fail(e); }
    }));
  } catch (e) { fail(e); }
  ocrStatus();
}

let ocrTimer = null;
function ocrText(j) {
  if (j.running) return j.total ? `Leyendo capturas… ${j.done}/${j.total}` : 'Leyendo capturas…';
  if (j.error) return `OCR detenido: ${j.error}`;
  if (j.finished) return `Última lectura: ${j.read || 0} capturas, ${j.linked || 0} con repos o enlaces${j.missing ? `, ${j.missing} sin imagen` : ''}.`;
  return '';
}
async function ocrStatus() {
  try {
    const j = await api('/api/inbox/ocr');
    $('in-ocr-status').textContent = ocrText(j);
    $('in-ocr').disabled = !!j.running;
    clearTimeout(ocrTimer);
    if (j.running) ocrTimer = setTimeout(async () => { const k = await api('/api/inbox/ocr'); if (!k.running) loadInbox(); else ocrStatus(); }, 2000);
  } catch (e) { /* the inbox still works without it */ }
}
$('in-ocr').addEventListener('click', async () => {
  try { await api('/api/inbox/ocr', { method: 'POST' }); ocrStatus(); } catch (e) { fail(e); }
});
$('in-channel').addEventListener('change', loadInbox);

// ------------------------------------------------------------------ tree

function nodeRow(n) {
  const li = document.createElement('li');
  const kids = n.children_count || 0;
  const disc = n.discoveries ? Object.values(n.discoveries).reduce((a, b) => a + b, 0) : 0;
  li.innerHTML = `<div class="node lv-${n.level}" data-key="${esc(n.key)}"><span class="twisty">${kids ? '▸' : '·'}</span>
    <span class="nm op-${esc(n.operation)}" title="${esc(n.detail || '')}">${esc(n.name)}</span><span class="lvl">${LEVEL_LABEL[n.level] || n.level}</span>
    <span class="ev ${esc(n.evidence)}">${esc(n.evidence)}</span>
    <span class="counts">${kids ? `${kids} ramas` : ''}${disc ? ` · ${disc} propuestas` : ''}</span></div>`;
  const row = li.firstElementChild;
  row.addEventListener('click', () => { toggleNode(li, n); selectNode(n); });
  return li;
}
async function toggleNode(li, n) {
  const sub = li.querySelector(':scope > ul');
  const tw = li.querySelector('.twisty');
  if (sub) { sub.remove(); tw.textContent = '▸'; return; }
  if (!n.children_count) return;
  try {
    const t = await api(`/api/tree?root=${encodeURIComponent(n.key)}&depth=1&tools=${$('t-tools').checked}`);
    const ul = document.createElement('ul');
    (t.tree.children || []).forEach((c) => ul.appendChild(nodeRow(c)));
    li.appendChild(ul); tw.textContent = '▾';
  } catch (e) { fail(e); }
}
async function selectNode(n, { reportError = true } = {}) {
  state.treeSel = n.key;
  document.querySelectorAll('.node').forEach((el) => el.classList.toggle('sel', el.dataset.key === n.key));
  const el = $('node-detail');
  try {
    const t = await api(`/api/tree?root=${encodeURIComponent(n.key)}&depth=1&tools=true`);
    if (state.treeSel !== n.key) return false;
    const node = t.tree;
    const isApp = ['app', 'module', 'hub', 'root'].includes(node.level);
    let disc = '';
    if (node.app_id && isApp) {
      const r = await api(`/api/discoveries?target=${encodeURIComponent(node.app_id)}&limit=40&order=recent`);
      disc = `<h4>Descubrimientos para ${esc(node.name)} (${r.total})</h4>` + (r.items.map((i) => `<div class="item" data-open="${i.id}" data-hoard-thing="hoard://darwin/source/${i.id}" data-hoard-title="${esc(i.title || i.repo || i.url)}" style="cursor:pointer"><div class="head">${chip(i.state)}<b>${esc(i.title || i.repo)}</b>${i.radar_no ? `<span class="meta">#${i.radar_no}</span>` : ''}</div></div>`).join('') || '<div class="empty">Ninguno.</div>');
    }
    const caps = (node.children || []).filter((c) => c.level === 'capability');
    const tools = (node.children || []).filter((c) => c.level === 'tool');
    const mods = (node.children || []).filter((c) => ['app', 'module'].includes(c.level));
    el.innerHTML = `<div class="meta">${t.path.map((p) => esc(p.name)).join(' › ')}</div><h2>${esc(node.name)}</h2>
      <div><span class="chip">${LEVEL_LABEL[node.level]}</span><span class="chip op-${esc(node.operation)}">${esc(node.operation)}</span><span class="chip">evidencia ${esc(node.evidence)}</span></div>
      ${node.detail ? `<p>${esc(node.detail)}</p>` : ''}
      ${node.backed ? `<p><span class="chip st-integrada">implementada, con prueba</span> ${evidenceHtml(node.backing_evidence)}</p>` : (['capability', 'tool'].includes(node.level) ? '<p class="hint">Sin prueba registrada: el nombre no demuestra que funcione.</p>' : '')}
      <dl class="kv"><dt>Visto desde</dt><dd>${whenFull(node.since)}</dd><dt>Última vez</dt><dd>${whenFull(node.seen)}</dd>${node.discoveries && Object.keys(node.discoveries).length ? `<dt>Propuestas</dt><dd>${Object.entries(node.discoveries).map(([k, v]) => `${esc(STATE_LABEL[k] || k)}: ${v}`).join(' · ')}</dd>` : ''}</dl>
      ${mods.length ? `<h4>Hoards y módulos (${mods.length})</h4>${mods.map((c) => `<span class="chip op-${esc(c.operation)}">${esc(c.name)}</span>`).join('')}` : ''}
      ${caps.length ? `<h4>Capacidades (${caps.length})</h4>${caps.map((c) => `<span class="chip" title="${esc(c.detail || '')}">${esc(c.name)}</span>`).join('')}` : ''}
      ${tools.length ? `<h4>Herramientas que ve Faustus (${tools.length})</h4>${tools.map((c) => `<div class="item"><div class="head"><code>${esc(c.name)}</code><span class="ev ${esc(c.evidence)}">${esc(c.evidence)}</span></div>${c.detail ? `<div class="body">${esc(c.detail)}</div>` : ''}</div>`).join('')}` : ''}
      ${disc}`;
    el.querySelectorAll('[data-open]').forEach((d) => d.addEventListener('click', () => { show('history'); openDetail(+d.dataset.open); }));
    return true;
  } catch (e) { if (!reportError) throw e; fail(e); return false; }
}
async function loadTree({ selectDefault = true } = {}) {
  try {
    const t = await api(`/api/tree?root=faustus&depth=1&tools=${$('t-tools').checked}`);
    const ul = $('tree'); ul.innerHTML = '';
    const li = nodeRow(t.tree); ul.appendChild(li);
    const sub = document.createElement('ul'); (t.tree.children || []).forEach((c) => sub.appendChild(nodeRow(c)));
    li.appendChild(sub); li.querySelector('.twisty').textContent = '▾';
    $('tree-meta').textContent = t.refreshed_at ? `Árbol actualizado ${whenFull(t.refreshed_at)}` : '';
    const hub = sub.querySelector('[data-key="hoardhub"]');
    if (hub && selectDefault) hub.click();
  } catch (e) { fail(e); }
}
$('t-tools').addEventListener('change', loadTree);
$('cap-find').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const q = $('cap-q').value.trim(); if (!q) { $('cap-results').innerHTML = ''; return; }
  try {
    const r = await api(`/api/capabilities/find?q=${encodeURIComponent(q)}`);
    $('cap-results').innerHTML = `<div class="meta" style="padding:4px 12px">${r.apps.length} apps para «${esc(q)}» (busca también: ${esc((r.terms || []).join(', '))})</div>` +
      r.apps.map((a) => `<div class="cap-hit"><div class="head"><b class="op-${esc(a.node?.operation || 'desconocida')}">${esc(a.node?.name || a.app_id)}</b> <span class="path">${esc(a.path.join(' › '))}</span>
        <button class="btn small" data-node="${esc(a.node?.key || '')}" style="float:right">Ver</button></div>
        <div>${a.matches.map((m) => `<span class="chip" title="${esc(m.detail)}">${m.level === 'tool' ? '🔧 ' : ''}${esc(m.name)}</span>`).join('')}</div></div>`).join('');
    $('cap-results').querySelectorAll('[data-node]').forEach((b) => b.addEventListener('click', () => selectNode({ key: b.dataset.node })));
  } catch (e) { fail(e); }
});

// ------------------------------------------------------------------ changes

function sinceValue() {
  const v = $('changes-range').value;
  if (v === 'visit') return +(store('darwin.lastVisit') || 0) || (Date.now() / 1000 - 7 * 86400);
  return Date.now() / 1000 - (+v) * 86400;
}
async function loadChanges() {
  const since = sinceValue();
  $('changes-since').textContent = `Desde ${whenFull(since)}`;
  try {
    const r = await api(`/api/changes?since=${since}`);
    const block = (title, rows, fn) => `<div class="card"><h3>${title} (${rows.length})</h3>${rows.map(fn).join('') || '<div class="empty">Nada.</div>'}</div>`;
    $('changes').innerHTML = block('Descubrimientos nuevos', r.new_sources, (s) => `<div class="item" data-open="${s.id}" data-hoard-thing="hoard://darwin/source/${s.id}" data-hoard-title="${esc(s.title)}" style="cursor:pointer"><b>${esc(s.title)}</b> <span class="meta">${s.legacy_radar_no ? '#' + s.legacy_radar_no + ' · ' : ''}${whenFull(s.created)}</span></div>`)
      + block('Cambios de estado', r.state_changes, (h) => `<div class="item" id="history-${h.id}" tabindex="-1"><span class="meta">${whenFull(h.at)}</span> ${esc(h.entity)} ${h.entity_id}: ${esc(STATE_LABEL[h.old] || h.old)} → ${esc(STATE_LABEL[h.new] || h.new)} ${h.note ? `<span class="meta">(${esc(h.note)})</span>` : ''}</div>`)
      + block('Entregas nuevas', r.new_deliveries, (d) => `<div class="item">${appChip(d.target)}${chip(d.implementation)} <span class="mono">${esc(d.commit_sha || '')}</span></div>`)
      + block('Apariciones nuevas', r.new_captures.slice(0, 80), (c) => `<div class="item"><span class="chip">${esc(CHANNEL_LABEL[c.channel] || c.channel)}</span> ${esc(c.text)}</div>`);
    $('changes').querySelectorAll('[data-open]').forEach((d) => d.addEventListener('click', () => { show('history'); openDetail(+d.dataset.open); }));
  } catch (e) { fail(e); }
}
$('changes-range').addEventListener('change', loadChanges);
$('btn-mark-seen').addEventListener('click', () => { store('darwin.lastVisit', String(Date.now() / 1000)); $('changes-badge').hidden = true; loadChanges(); });
async function updateBadge() {
  const last = +(store('darwin.lastVisit') || 0);
  if (!last) return;
  try { const r = await api(`/api/changes?since=${last}`); const n = r.new_sources.length + r.new_deliveries.length; $('changes-badge').hidden = !n; $('changes-badge').textContent = n; } catch { /* ignore */ }
}

// ------------------------------------------------------------------ gaps

// Where a gap that came from a file was read: file, section and line (the line is where the text is today).
function gapOrigin(g) {
  const w = g.watch || {};
  if (!w.file) return '';
  const name = String(w.file).split(/[\\/]/).slice(-2).join('/');
  return ` · <span title="${esc(w.file)}">${esc(name)}${w.section ? ' · ' + esc(String(w.section).slice(0, 70)) : ''}${w.line ? ' · línea ' + w.line : ''}</span>${w.classified === 'heuristic' ? ' · sin revisar por el modelo' : ''}`;
}

async function loadGaps({ reportError = true } = {}) {
  try {
    const r = await call('darwin_gaps');
    const stale = r.gaps.filter((g) => g.possibly_stale && g.state === 'abierta');
    const fromLogs = r.gaps.filter((g) => g.watch?.from === 'objetivos-log' && g.state === 'abierta').length;
    $('gaps-stale').innerHTML = `<div class="card"><div class="card-head"><h3>Carencias de los objetivos</h3>
      <div class="actions"><button class="btn small" id="gaps-import" type="button" title="Lee todos los OBJETIVOS.md; en los diarios largos de Faustus y Writer el modelo local separa lo hecho de lo pendiente">Importar de los objetivos</button>
      <button class="btn small ghost" id="gaps-recheck" type="button">Reconciliar con el árbol</button>
      <button class="btn small ghost" id="gaps-semantic" type="button" title="El modelo local lee cada carencia y decide si una capacidad con prueba ya la cubre">Conciliar por significado</button></div></div>
      <p class="hint" style="margin:0">${r.open} carencias abiertas${fromLogs ? `, ${fromLogs} salidas de los diarios de objetivos` : ''}. Una carencia que el árbol ya cubre queda «posiblemente obsoleta» y no se cierra sola.</p></div>
      ${stale.length ? `<div class="card"><div class="card-head"><h3>Posiblemente obsoletas (${stale.length})</h3></div>
      <p class="hint">Una capacidad con prueba parece cubrir estas carencias, por su nombre o por su significado. Siguen abiertas hasta que las confirmes; no cuentan como pendientes.</p>
      ${stale.map((g) => `<div class="item" id="gap-${g.id}" tabindex="-1"><div class="head"><b>${esc(g.title)}</b><span class="chip st-parcial">posiblemente obsoleta</span>${g.possibly_stale.reason === 'semantic' ? '<span class="chip">por significado</span>' : ''}</div>
        <div class="body">Capacidad: <code>${esc(g.possibly_stale.capability_name)}</code> ${evidenceHtml(g.possibly_stale.evidence)}${g.possibly_stale.matched?.[0] && g.possibly_stale.reason === 'semantic' ? `<div class="meta">${esc(g.possibly_stale.matched[0])}</div>` : ''}</div>
        <div class="actions"><button class="btn small" data-confirm="${g.id}" type="button">Confirmar: ya está resuelta</button><button class="btn small ghost" data-dismiss="${g.id}" type="button">No es lo mismo</button></div></div>`).join('')}</div>` : ''}`;
    $('gaps-recheck')?.addEventListener('click', async () => { try { const x = await call('darwin_gaps_reconcile', {}); toast(`${x.stale_count} posiblemente obsoletas, ${x.open} abiertas.`); loadGaps(); } catch (e) { fail(e); } });
    $('gaps-semantic')?.addEventListener('click', async (ev) => {
      const b = ev.currentTarget; b.disabled = true; b.textContent = 'Preguntando al modelo…';
      try { const x = await call('darwin_gaps_reconcile', { semantic: true, limit: 40 }); const s = x.semantic || {};
        toast(`Por significado: ${s.asked} consultadas, ${s.flagged} marcadas como posiblemente obsoletas${s.model_failed ? `, ${s.model_failed} sin respuesta del modelo` : ''}.`); loadGaps(); }
      catch (e) { fail(e); } finally { b.disabled = false; b.textContent = 'Conciliar por significado'; }
    });
    $('gaps-import')?.addEventListener('click', async (ev) => {
      const b = ev.currentTarget; b.disabled = true; b.textContent = 'Leyendo los objetivos…';
      try { const x = await call('darwin_gaps_import', {});
        toast(`Objetivos: ${x.added} carencias nuevas (${x.log_added} de los diarios), ${x.closed} cerradas${x.log_pending ? `, ${x.log_pending} por clasificar en la próxima pasada` : ''}.`); loadGaps(); }
      catch (e) { fail(e); } finally { b.disabled = false; b.textContent = 'Importar de los objetivos'; }
    });
    document.querySelectorAll('[data-confirm]').forEach((b) => b.addEventListener('click', async () => { try { await call('darwin_gaps_reconcile', { confirm_ids: [+b.dataset.confirm] }); loadGaps(); } catch (e) { fail(e); } }));
    document.querySelectorAll('[data-dismiss]').forEach((b) => b.addEventListener('click', async () => { try { await call('darwin_gaps_reconcile', { dismiss_ids: [+b.dataset.dismiss] }); loadGaps(); } catch (e) { fail(e); } }));
    $('gaps-badge').hidden = !stale.length; $('gaps-badge').textContent = stale.length;
    $('gaps').innerHTML = r.gaps.filter((g) => !(g.possibly_stale && g.state === 'abierta')).map((g) => `<div class="card" id="gap-${g.id}" tabindex="-1"><div class="card-head"><h3 style="text-transform:none;font-size:15px;color:var(--hoard-text)">${esc(g.title)}</h3>${chip(g.state === 'abierta' ? 'pendiente' : 'integrada', g.state)}</div>
      ${g.detail ? `<p>${esc(g.detail)}</p>` : ''}<div class="meta">${g.target ? 'Para ' + esc(appName(g.target)) + ' · ' : ''}${whenFull(g.created)}${g.watch?.condition ? ' · Se podrá cuando: ' + esc(g.watch.condition) : ''}${gapOrigin(g)}</div>
      <hoard-proposal uri="hoard://darwin/gap/${g.id}" lang="${label('es', 'en')}"></hoard-proposal></div>`).join('') || '<div class="empty">No hay carencias apuntadas. Apunta aquí lo que quieres poder hacer y ninguna app hace: el radar buscará contra esto.</div>'
    return true;
  } catch (e) { if (!reportError) throw e; fail(e); return false; }
}
$('gap-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try { await call('darwin_gap_add', { title: $('gap-title').value, detail: $('gap-detail').value, target: $('gap-target').value, watch: $('gap-watch').value }); ev.target.reset(); toast('Carencia guardada.'); loadGaps(); } catch (e) { fail(e); }
});

// ------------------------------------------------------------------ suits (trajes)

async function loadSuits() {
  try {
    const r = await api(`/api/suits?status=${encodeURIComponent($('su-status').value)}`);
    $('su-count').textContent = Object.entries(r.counts).map(([k, n]) => `${SUIT_STATUS[k][0]}: ${n}`).join(' · ');
    $('su-list').querySelector('tbody').innerHTML = r.suits.map((s) => `<tr data-slug="${esc(s.slug)}" class="${state.suit === s.slug ? 'sel' : ''}"><td><b>${esc(s.name)}</b><div class="meta">${esc(s.slug)}</div></td>
      <td>${chip(SUIT_STATUS[s.status][1].replace('st-', ''), SUIT_STATUS[s.status][0])}</td><td class="num">${s.backed}/${s.required}</td>
      <td class="meta">${s.missing.length ? 'sin capacidad: ' + esc(s.missing.join(', ')) : ''}${s.unproven.length ? `${s.missing.length ? ' · ' : ''}sin prueba: ${esc(s.unproven.join(', '))}` : ''}</td></tr>`).join('')
      || '<tr><td colspan="4" class="empty">No hay trajes con ese estado.</td></tr>';
    $('su-list').querySelectorAll('tr[data-slug]').forEach((tr) => tr.addEventListener('click', () => openSuit(tr.dataset.slug)));
  } catch (e) { fail(e); }
}
$('su-status').addEventListener('change', loadSuits);
const list = (items, fn) => (items || []).length ? `<ul class="plain">${items.map((i) => `<li>${fn(i)}</li>`).join('')}</ul>` : '<p class="hint">—</p>';

async function openSuit(slug, { evaluation, reportError = true } = {}) {
  state.suit = slug;
  document.querySelectorAll('#su-list tr[data-slug]').forEach((tr) => tr.classList.toggle('sel', tr.dataset.slug === slug));
  const el = $('su-detail');
  try {
    const s = await api(`/api/suits/${encodeURIComponent(slug)}`);
    if (state.suit !== slug) return false;
    const st = s.state;
    const ev = evaluation ?? s.evaluation;
    const arms = ev?.payload?.aggregate || {};
    el.innerHTML = `<h2>${esc(s.name)}</h2><div>${chip(SUIT_STATUS[s.status][1].replace('st-', ''), SUIT_STATUS[s.status][0])}<span class="chip">${st.backed}/${st.required} operaciones con prueba</span>${s.proposal || s.origin ? `<span class="chip">${esc(s.proposal || s.origin)}</span>` : ''}</div>
      <p>${esc(s.objective)}</p>
      <h4>Operaciones y herramientas</h4>
      ${list(st.operations, (o) => `<b>${esc(o.name)}</b> ${chip(OP_STATE[o.state][1].replace('st-', ''), OP_STATE[o.state][0])}${o.required ? '' : ' <span class="meta">(opcional)</span>'}
        ${o.node ? `<div class="meta">${esc(o.node.name)} · <code>${esc(o.capability_key)}</code> · ${esc(o.node.operation)}</div>` : (o.capability_key ? `<div class="meta">«${esc(o.capability_key)}» no está en el árbol</div>` : '')}
        ${o.evidence?.length ? `<div>${evidenceHtml(o.evidence)}</div>` : ''}${o.missing_reason ? `<div class="meta">${esc(o.missing_reason)}</div>` : ''}${o.note ? `<div class="meta">${esc(o.note)}</div>` : ''}`)}
      <h4>Entradas e identidad</h4>${list(s.inputs, (i) => `<b>${esc(i.name)}</b> <span class="meta">${esc(i.kind || '')} · identificada por: ${esc(i.identity || '—')}</span>`)}
      <h4>Conceptos del dominio</h4>${list(s.concepts, (c) => `<b>${esc(c.term)}</b>: ${esc(c.meaning || '')}`)}
      <h4>Vistas para inspeccionar</h4>${list(s.views, (v) => `<b>${esc(v.name)}</b>: ${esc(v.shows || '')}`)}
      <h4>Criterios de aceptación</h4>${list(s.acceptance, (a) => `<b>${esc(a.id)}</b> <span class="chip">${a.kind === 'judge' ? 'juicio de modelo' : 'ejecutable'}</span> ${esc(a.check || '')}`)}
      <h4>Receta de ejecución</h4>${list(s.recipe, (r) => `${esc(r.step)}${r.op ? ` <span class="meta">(${esc(r.op)})</span>` : ''}`)}
      <h4>Dónde hace falta juicio del modelo</h4>${list(s.judgement, (j) => `<b>${esc(j.point)}</b> <span class="meta">${esc(j.why || '')}</span>`)}
      <section id="suit-evaluation" tabindex="-1"><h4>${label("Evaluación", "Evaluation")}</h4>${ev ? `<p>Importada ${whenFull(ev.imported)} (${esc(ev.eval_id)}). Casos puntuados: ${esc(ev.cases_scored)}. Respaldo al importar: ${esc(ev.backing_at_import?.backing || '—')}${ev.backing_at_import?.missing?.length ? ' (faltaba: ' + esc(ev.backing_at_import.missing.join(', ')) + ')' : ''}.</p>
        ${ev.excluded.length ? `<p class="meta">Excluidos de la puntuación por haberse usado para construir la mejora: ${esc(ev.excluded.map((e) => e.case).join(', '))}.</p>` : ''}
        <div class="table-wrap"><table><thead><tr><th>Brazo</th><th class="num">Casos</th><th class="num">Éxito</th></tr></thead><tbody>${Object.entries(arms).map(([a, v]) => `<tr><td>${esc(a)}</td><td class="num">${esc(v.cases)}</td><td class="num">${v.success_rate == null ? '—' : (100 * v.success_rate).toFixed(0) + ' %'}</td></tr>`).join('')}</tbody></table></div>`
        : '<p class="hint">Sin evaluación. Se define y se ejecuta en Pygmalion\'s Hoard y sus resultados se importan aquí.</p>'}</section>`;
    return true;
  } catch (e) { if (!reportError) throw e; fail(e); return false; }
}

// ------------------------------------------------------------------ add

$('quick-add').addEventListener('submit', (ev) => { ev.preventDefault(); $('add-full').value = $('add-text').value; $('add-result').innerHTML = ''; $('add-dialog').showModal(); });
$('add-save').addEventListener('click', async (ev) => {
  ev.preventDefault();
  const text = $('add-full').value.trim(); if (!text) return;
  try {
    const r = await call('darwin_add', { text, target: $('add-target').value, note: $('add-note').value, channel: 'manual' });
    $('add-result').innerHTML = r.sources.map((s) => `<div class="item"><div class="head">${s.existing ? '<span class="chip st-cubierta">Ya estaba</span>' : '<span class="chip st-aceptada">Nuevo</span>'}${s.candidate ? '<span class="chip">sin verificar</span>' : ''}${chip(s.state)}
      <a href="#" data-open="${s.source.id}">${esc(s.source.title || s.source.repo)}</a></div>${s.existing && s.proposals?.length ? `<div class="body">${s.proposals.map((p) => `${esc(appName(p.target || '?'))}: ${esc(STATE_LABEL[p.state] || p.state)}`).join(' · ')}</div>` : ''}</div>`).join('');
    $('add-result').querySelectorAll('[data-open]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); $('add-dialog').close(); show('history'); openDetail(+a.dataset.open); }));
    $('add-text').value = '';
  } catch (e) { fail(e); }
});

// ------------------------------------------------------------------ start

fillStaticFilters();
loadWaSettings();
api('/api/inbox?limit=1').then((r) => { $('inbox-badge').hidden = !r.total; $('inbox-badge').textContent = r.total; }).catch(() => {});
call('darwin_gaps').then((r) => { const n = r.possibly_stale; $('gaps-badge').hidden = !n; $('gaps-badge').textContent = n; }).catch(() => {});
loadSavedFilters();
if (EMBED) document.body.classList.add('embed');
else api('/api/watches').then((r) => { $('research-badge').hidden = !r.with_news; $('research-badge').textContent = r.with_news; }).catch(() => {});
loadNames().catch(fail).finally(() => {
  if (PAGE.get('app')) { $('f-target').value = PAGE.get('app'); $('p-target').value = PAGE.get('app'); }
  const address = PAGE.get('open') == null ? PAGE.get('item') : `source:${PAGE.get('open')}`;
  if (!EMBED && address) { updateBadge(); focusItem(address); return; }
  show(EMBED ? 'panel' : (location.hash || '#overview').slice(1)); updateBadge();
});

const FAMILY_VIEWS = { source: 'history', capture: 'history', idea: 'history', proposal: 'history',
  delivery: 'history', gap: 'gaps', entity: 'tree', suit: 'suits', 'suit-evaluation': 'suits',
  watch: 'research', history: 'changes', import: 'overview' };
let arrivalTimer;
function markItem(elementId, name) {
  const el = $(elementId);
  if (!el) return false;
  clearTimeout(arrivalTimer);
  document.querySelectorAll('[data-hoard-arrived]').forEach((item) => item.removeAttribute('data-hoard-arrived'));
  el.setAttribute('data-hoard-arrived', '');
  el.focus({ preventScroll: true });
  el.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  const title = name || el.querySelector('h2, h3, b')?.textContent ||
    el.querySelector('.head')?.textContent.trim() || label('Elemento', 'Item');
  $('family-announcement').textContent = label(`Abierto desde la familia: ${title}`, `Opened from the family: ${title}`);
  arrivalTimer = setTimeout(() => el.removeAttribute('data-hoard-arrived'), 4000);
  return true;
}
function familyNotice(view, message, retry) {
  const box = $('family-arrival');
  box.hidden = false;
  $('family-error').textContent = message;
  const button = $('family-back');
  button.textContent = retry ? label('Reintentar', 'Retry') : label('Abrir la lista', 'Open the list');
  button.onclick = retry || (() => {
    const params = new URLSearchParams(location.search);
    params.delete('item'); params.delete('open');
    history.replaceState(null, '', `${location.pathname}${params.size ? '?' + params : ''}#${view}`);
    show(view);
    document.querySelector('.tab.active')?.focus();
  });
  box.focus();
}
function showAddressRecord(view, title, body, date) {
  $('family-record').textContent = [date && whenFull(date), body].filter(Boolean).join(' · ');
  familyNotice(view, title);
  markItem('family-arrival', title);
}
async function focusItem(address) {
  const m = /^([a-z-]+):([1-9][0-9]*)$/.exec(address);
  const kind = m?.[1];
  const id = Number(m?.[2]);
  const known = Object.hasOwn(FAMILY_VIEWS, kind);
  const view = known ? FAMILY_VIEWS[kind] : 'overview';
  const missing = () => familyNotice(view, label('Este elemento ya no está.', 'This item is no longer available.'));
  $('family-record').textContent = '';
  if (!known || !Number.isSafeInteger(id)) {
    show(view);
    missing();
    return;
  }
  show(view, { load: !['gap', 'watch', 'history', 'entity'].includes(kind) });
  if (kind === 'entity') loadTree({ selectDefault: false });
  try {
    if (kind === 'gap') {
      await loadGaps({ reportError: false });
      if (state.view === view && !markItem(`gap-${id}`)) missing();
      return;
    }
    const where = kind === 'source' ? { source_id: id } : await api(`/api/locate/${kind}/${id}`);
    if (state.view !== view) return;
    if (where.source_id) {
      if (await openDetail(where.source_id, { reportError: false }) && state.view === view &&
          !markItem(kind === 'source' ? 'detail' : `${kind}-${id}`)) missing();
    } else if (kind === 'entity') {
      if (await selectNode({ key: where.key }, { reportError: false }) && state.view === view) markItem('node-detail');
    } else if (kind === 'suit' || kind === 'suit-evaluation') {
      if (await openSuit(where.slug, { evaluation: where.evaluation, reportError: false }) && state.view === view) {
        markItem(kind === 'suit' ? 'su-detail' : 'suit-evaluation', where.evaluation?.eval_id);
      }
    } else if (kind === 'watch') {
      loadRadar();
      await loadWatches({ reportError: false });
      if (state.view === view && !markItem(`watch-${id}`, where.question)) missing();
    } else if (kind === 'history') {
      await loadChanges();
      if (state.view !== view) return;
      if (!markItem(`history-${id}`, label('Cambio de estado', 'Status change'))) {
        const transition = [STATE_LABEL[where.old] || where.old, STATE_LABEL[where.new] || where.new].filter(Boolean).join(' → ');
        showAddressRecord(view, label('Cambio de estado', 'Status change'), [transition, where.note].filter(Boolean).join(' · '), where.at);
      }
    } else if (kind === 'import') {
      showAddressRecord(view, where.name || label('Importación', 'Import'), '', where.at);
    } else {
      const row = where.record;
      const titles = { capture: label('Captura', 'Capture'), idea: 'Idea', proposal: label('Propuesta', 'Proposal'), delivery: label('Entrega', 'Delivery') };
      showAddressRecord(view, row.title || titles[kind], row.text || row.benefit || row.reason || row.commit_sha, row.at);
    }
  } catch (error) {
    if (state.view !== view) return;
    if (error.status === 404) missing();
    else familyNotice(view, label('No se ha podido cargar el elemento.', 'The item could not be loaded.'), () => focusItem(address));
  }
}
if (!store('darwin.lastVisit')) store('darwin.lastVisit', String(Date.now() / 1000));


// ------------------------------------------------------------------ ask

function linkCites(text, ids) {
  return esc(text).replace(/\[#(\d+)\]/g, (m, n) => `<a href="#" data-open="${n}">[#${n}]</a>`);
}
$('ask-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const q = $('ask-q').value.trim();
  if (q.length < 3) return;
  const out = $('ask-out');
  $('ask-go').disabled = true;
  out.innerHTML = '<p class="meta">Buscando en el árbol y el historial y preguntando al modelo local…</p>';
  try {
    const r = await call('darwin_ask', { question: q });
    const apps = (r.apps || []).map((a) => `<div class="ask-path">${appChip(a.app_id)} <span class="meta">${esc((a.path || []).join(' › '))}${(a.matches || []).length ? ' · ' + esc(a.matches.slice(0, 4).join(', ')) : ''}</span></div>`).join('');
    const disc = (r.discoveries || []).slice(0, 8).map((d) => `<li><a href="#" data-open="${d.id}">#${d.id} ${esc(d.title || '')}</a> ${chip(d.state)}</li>`).join('');
    out.innerHTML = `${r.answer ? `<div class="ask-answer">${linkCites(r.answer).replace(/\n/g, '<br>')}</div>` : `<p class="meta">${esc(r.note || 'Sin respuesta del modelo.')}</p>`}
      ${apps ? `<div class="ask-row"><span class="meta">Apps que lo cubren:</span> ${apps}</div>` : ''}
      ${disc ? `<details class="ask-row"${r.answer ? '' : ' open'}><summary class="meta">Descubrimientos relacionados (${r.discoveries.length})</summary><ul>${disc}</ul></details>` : ''}
      ${r.model ? `<div class="meta">Modelo: ${esc(r.model)}</div>` : ''}
      <div class="ask-row"><button class="btn small" id="ask-watch" type="button">Avísame cuando haya algo nuevo</button></div>`;
    $('ask-watch').addEventListener('click', async () => { try { await call('darwin_watch_add', { question: q }); toast('Pregunta guardada en Investigaciones.'); } catch (e) { fail(e); } });
    out.querySelectorAll('[data-open]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); show('history'); openDetail(+a.dataset.open); }));
  } catch (e) { out.innerHTML = ''; fail(e); } finally { $('ask-go').disabled = false; }
});


// ------------------------------------------------------------------ triage

let triageTimer = null;
function triageText(j) {
  if (j.running) return j.total ? `Proponiendo apps… ${j.done}/${j.total}` : 'Proponiendo apps…';
  if (j.error) return `Triaje detenido: ${j.error}`;
  if (j.finished) return `Último triaje: ${(j.proposed || []).length} propuestas, ${j.skipped || 0} sin app, ${j.noise || 0} ruido.`;
  return '';
}
async function triageStatus() {
  try {
    const j = await api('/api/triage');
    $('f-triage-status').textContent = triageText(j);
    $('f-triage').disabled = !!j.running;
    clearTimeout(triageTimer);
    if (j.running) triageTimer = setTimeout(async () => { const k = await api('/api/triage'); if (!k.running) { loadHistory(); triageStatus(); } else triageStatus(); }, 3000);
  } catch (e) { /* optional */ }
}
$('f-triage').addEventListener('click', async () => {
  try { await api(`/api/triage?channel=${encodeURIComponent($('f-channel').value)}&limit=100`, { method: 'POST' }); triageStatus(); } catch (e) { fail(e); }
});
triageStatus();


// ------------------------------------------------------------------ debate in the Ágora

function renderThread(box, pid, r) {
  const msgs = (r.messages || []).map((m) => `<div class="msg"><span class="meta">${esc(m.by || '?')} · ${esc(m.kind || '')}${m.at ? ' · ' + whenFull(m.at) : ''}</span><div>${esc(m.body || '').replace(/\n/g, '<br>')}</div></div>`).join('');
  box.innerHTML = `<div class="thread"><div class="meta">Ágora · ${esc(r.thread?.space || 'darwin')} · hilo #${r.thread?.id}${r.thread?.status ? ' · ' + esc(r.thread.status) : ''}${r.error ? ' · ' + esc(r.error) : ''}</div>${msgs || '<div class="meta">Sin mensajes todavía.</div>'}
    <div class="inline-form"><input data-reply="${pid}" placeholder="Tu nota (la publica Darwin en tu nombre)"><button class="btn small" data-send="${pid}">Añadir al debate</button></div></div>`;
  box.querySelector('[data-send]').addEventListener('click', async () => {
    const note = box.querySelector('[data-reply]').value.trim(); if (!note) return;
    try { renderThread(box, pid, await call('darwin_discuss', { proposal_id: pid, note })); toast('Nota añadida al debate.'); } catch (e) { fail(e); }
  });
}
async function discussProposal(pid, open) {
  const box = document.querySelector(`[data-debate="${pid}"]`);
  box.innerHTML = '<span class="meta">Cargando el debate…</span>';
  try { renderThread(box, pid, open ? await call('darwin_discuss', { proposal_id: pid }) : await api(`/api/proposals/${pid}/thread`)); }
  catch (e) { box.innerHTML = ''; fail(e); }
}


// ------------------------------------------------------------------ accounts and posts

const ACC_LABEL = { x: 'X', instagram: 'Instagram', threads: 'Threads', tiktok: 'TikTok', reddit: 'Reddit', facebook: 'Facebook', youtube: 'YouTube' };
let accTimer = null;
async function loadAccounts() {
  const box = $('acc-sites');
  try {
    const r = await api('/api/accounts');
    if (!r.ok) { box.innerHTML = `<p class="meta">Links no responde (${esc(r.error || '')}). Ábrelo desde el Hub.</p>`; return; }
    const active = r.active && r.active.open ? r.active : null;
    box.innerHTML = r.sites.map((s) => `<div class="acc"><span class="acc-name">${esc(ACC_LABEL[s.id] || s.label)}</span>
      ${s.logged_in ? `<span class="chip st-integrada">conectada</span>` : `<span class="chip">sin conectar</span>`}
      ${active && active.site === s.id ? `<span class="meta">${esc(active.detail || 'Ventana abierta')}</span><button class="btn small" data-acc-finish="${s.id}">Ya he entrado</button><button class="btn small" data-acc-cancel="${s.id}">Cancelar</button>`
        : `<button class="btn small" data-acc-login="${s.id}">${s.logged_in ? 'Volver a conectar' : 'Conectar'}</button>`}</div>`).join('');
    box.querySelectorAll('[data-acc-login]').forEach((b) => b.addEventListener('click', () => accAction(b.dataset.accLogin, '')));
    box.querySelectorAll('[data-acc-finish]').forEach((b) => b.addEventListener('click', () => accAction(b.dataset.accFinish, '?finish=true')));
    box.querySelectorAll('[data-acc-cancel]').forEach((b) => b.addEventListener('click', () => accAction(b.dataset.accCancel, '?cancel=true')));
    clearTimeout(accTimer);
    if (active) accTimer = setTimeout(loadAccounts, 3000);
  } catch (e) { box.innerHTML = `<p class="meta">${esc(e.message)}</p>`; }
}
async function accAction(site, q) {
  try { await api(`/api/accounts/${site}/login${q}`, { method: 'POST' }); if (!q) toast(`Se ha abierto una ventana para entrar en ${ACC_LABEL[site]}. Inicia sesión allí.`); loadAccounts(); } catch (e) { fail(e); }
}
let postsTimer = null;
function postsText(j) {
  if (j.running) return j.total ? `Leyendo posts… ${j.done}/${j.total}` : 'Leyendo posts…';
  if (j.login_needed) return `Para seguir, conecta ${ACC_LABEL[j.login_needed] || j.login_needed} (quedan ${j.remaining}).`;
  if (j.error) return `Lectura detenida: ${j.error}`;
  if (j.finished) return `Última lectura: ${j.read || 0} posts, ${j.linked || 0} con repos o enlaces${(j.errors || []).length ? `, ${j.errors.length} con error` : ''}.`;
  return '';
}
async function postsStatus() {
  try {
    const j = await api('/api/posts');
    $('posts-status').textContent = postsText(j);
    $('posts-read').disabled = !!j.running;
    clearTimeout(postsTimer);
    if (j.running) postsTimer = setTimeout(postsStatus, 2500); else if (j.finished && state.view === 'overview') loadAccounts();
  } catch (e) { /* optional */ }
}
$('posts-read').addEventListener('click', async () => { try { await api('/api/posts', { method: 'POST' }); postsStatus(); } catch (e) { fail(e); } });


// ------------------------------------------------------------------ proposals

const ORIGIN_LABEL = { owner: label('Persona responsable', 'Owner'), agent: 'Agente', agora: 'Ágora', radar: 'Radar', 'radar-ideas': 'Radar (proyecto)', tracker: 'Seguimiento', guide: 'Guía', mention: 'Mención' };
state.pPage = 0;
let pTimer = 0;
$('p-q').addEventListener('input', () => { clearTimeout(pTimer); pTimer = setTimeout(() => { state.pPage = 0; loadProposals(); }, 250); });
for (const id of ['p-current', 'p-state', 'p-target', 'p-origin', 'p-check']) $(id).addEventListener('change', () => { state.pPage = 0; loadProposals(); });
$('p-prev').addEventListener('click', () => { if (state.pPage > 0) { state.pPage--; loadProposals(); } });
$('p-next').addEventListener('click', () => { state.pPage++; loadProposals(); });

const workLabels = { '': label('Todos los pasos', 'All steps'), decidir: reviewLabels.decidir,
  implementar: reviewLabels.implementar, verificar: reviewLabels.verificar, aplazada: reviewLabels.aplazada,
  resuelta: reviewLabels.resuelta, historica: label('Solo histórico', 'History only') };
let workFilter = Object.hasOwn(workLabels, PAGE.get('work')) ? PAGE.get('work') : '';
let proposalRequest = 0;
function workButtons(counts) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  $('p-work').innerHTML = Object.entries(workLabels)
    .filter(([k]) => k !== 'historica' || counts[k] || workFilter === k)
    .map(([k, name]) => `<button class="btn ghost" data-work="${k}" aria-pressed="${workFilter === k}">${name} <strong>${k ? counts[k] : total}</strong></button>`).join('');
}
$('p-work').addEventListener('click', (e) => {
  const btn = e.target.closest('button');
  if (!btn) return;
  workFilter = btn.dataset.work;
  state.pPage = 0;
  loadProposals();
});
const checkLabels = {
  '': label('Todas las pruebas', 'All test results'),
  fallida: label('Fallida', 'Failed'), bloqueada: label('Bloqueada', 'Blocked'),
  repetir: label('Repetir', 'Recheck'), sin_prueba: label('Sin prueba', 'Untested'),
  correcta: label('Superada', 'Passed'), sin_detalle: label('Probada sin detalle', 'Tested without details')
};
function checkOptions(counts, active) {
  const select = $('p-check');
  select.setAttribute('aria-label', label('Resultado de la prueba', 'Test result'));
  select.replaceChildren(...Object.entries(checkLabels).map(([k, name]) =>
    new Option(k && counts ? `${name} (${counts[k]})` : name, k, false, active === k)));
}
checkOptions(null, PAGE.get('check') || '');
function workCell(p) {
  const active = $('p-check').value;
  const checks = new Map((p.checks || []).map(c => [c.delivery_id, c]));
  const links = p.receipts.filter(id => !active || checks.get(id)?.status === active).map(id => {
    const c = checks.get(id);
    const status = checkLabels[c?.status] || label('Entrega', 'Delivery');
    const prefix = c?.implementation === 'parcial' ? label('Parcial · ', 'Partial · ') : '';
    const hint = c?.scenario ? ` title="${esc(c.scenario)}"` : '';
    return `<a class="receipt" href="?item=delivery:${id}"${hint}>${prefix}${status} #${id}</a>`;
  });
  return esc(workLabels[p.work]) + links.join('');
}
async function loadProposals() {
  const request = ++proposalRequest;
  if ($('p-current').checked && workFilter === 'historica') workFilter = '';
  const size = 80;
  const params = new URLSearchParams({ check: $('p-check').value, work: workFilter, current: $('p-current').checked, state: $('p-state').value, target: $('p-target').value, origin: $('p-origin').value, q: $('p-q').value, limit: size, offset: state.pPage * size });
  try {
    const r = await api(`/api/proposals?${params}`);
    if (request !== proposalRequest) return;
    if (!r.items.length && state.pPage) { state.pPage = 0; return loadProposals(); }
    checkOptions(r.check_counts, $('p-check').value);
    workButtons(r.work_counts);
    const pages = Math.max(1, Math.ceil(r.total / size));
    $('p-count').textContent = `${r.total.toLocaleString('es-ES')} ${r.total === 1 ? label('propuesta', 'proposal') : label('propuestas', 'proposals')}`;
    $('p-info').textContent = `Página ${state.pPage + 1} de ${pages}`;
    $('p-prev').disabled = state.pPage === 0; $('p-next').disabled = state.pPage + 1 >= pages;
    bars($('p-counts'), PROPOSAL_STATES.filter((k) => r.state_counts[k]).map((k) => [k, r.state_counts[k], STATE_LABEL[k]]), (k) => { $('p-state').value = k; state.pPage = 0; loadProposals(); });
    const tb = $('p-list').querySelector('tbody');
    tb.innerHTML = r.items.map((p) => `<tr data-source="${p.source_id || ''}" ${p.source_id ? `data-hoard-thing="hoard://darwin/source/${p.source_id}" data-hoard-title="${esc(p.title || p.repo || '')}"` : ''}>
      <td><div class="t-title">${esc(p.title || p.repo || ('#' + p.source_id))}</div><div class="t-sub">${p.radar_no ? 'radar #' + p.radar_no + ' · ' : ''}${esc(p.url || '')}</div></td>
      <td>${p.target ? appChip(p.target) : '<span class="chip">sin app</span>'}</td>
      <td><select data-pstate="${p.id}" aria-label="Estado">${PROPOSAL_STATES.map((k) => `<option value="${k}" ${k === p.state ? 'selected' : ''}>${STATE_LABEL[k]}</option>`).join('')}</select></td>
      <td class="next-work">${workCell(p)}</td>
      <td class="meta">${esc(p.origin_actor || ORIGIN_LABEL[p.origin_role || (p.origin || '').split(':')[0]] || p.origin || '')}${p.agora_task ? ` · Ágora #${p.agora_task}` : ''}</td>
      <td class="meta">${esc((p.reason || '').slice(0, 160))}</td><td class="meta">${when(p.updated)}</td></tr>`).join('') || '<tr><td colspan="7" class="empty">Nada con esos filtros.</td></tr>';
    tb.querySelectorAll('.receipt').forEach(a => a.addEventListener('click', e => e.stopPropagation()));
    tb.querySelectorAll('[data-pstate]').forEach((sel) => {
      sel.addEventListener('click', (e) => e.stopPropagation());
      sel.addEventListener('change', async () => {
        try { await call('darwin_set_state', { entity: 'proposals', id: +sel.dataset.pstate, field: 'state', value: sel.value, note: 'Desde la lista de propuestas' }); toast('Estado cambiado.'); loadProposals(); }
        catch (e) { fail(e); }
      });
    });
    tb.querySelectorAll('tr[data-source]').forEach((tr) => tr.addEventListener('click', () => { if (tr.dataset.source) { show('history'); openDetail(+tr.dataset.source); } }));
  } catch (e) { fail(e); }
}


// ------------------------------------------------------------------ research: gap-driven radar and saved questions

const COV_SHORT = { covered: ['quizá ya cubierta', 'st-integrada'], partial: ['cubierta en parte', 'st-parcial'], gap: ['nadie lo hace', 'st-aplazada'], unknown: ['', ''] };
function radarItem(g) {
  const [cl, cc] = COV_SHORT[g.coverage] || ['', ''];
  const gh = g.queries.github ? `https://github.com/search?type=repositories&q=${encodeURIComponent(g.queries.github)}` : '';
  return `<div class="item"><div class="head"><span class="chip fit" title="${esc(g.reasons.join(' · '))}">${g.priority}</span><b>${esc(g.title)}</b>
      ${g.target ? appChip(g.target) : ''}${cl ? `<span class="chip ${cc}" title="${esc((g.coverage_apps || []).join(', '))}">${cl}</span>` : ''}
      <span class="meta">${g.last_searched ? 'buscada ' + when(g.last_searched) : 'nunca buscada'}</span></div>
    <div class="body meta">${esc(g.reasons.join(' · '))}</div>
    <div class="body">${gh ? `<a href="${gh}" target="_blank" rel="noopener" class="mono">${esc(g.queries.github)}</a> · ` : ''}<span class="mono">${esc(g.queries.web)}</span>
      <button class="btn small" data-rsearch="${g.gap_id}" type="button">Buscar esta</button></div>
    ${g.candidates.length ? `<div class="body">Ya en Darwin: ${g.candidates.map((c) => `<a href="#" data-open="${c.id}">#${c.id} ${esc(c.title || '')}</a>`).join(' · ')}</div>` : ''}
    <div data-rresult="${g.gap_id}"></div></div>`;
}
function runResultHtml(res) {
  return (res.results || []).map((r) => `<div class="body"><span class="meta">${esc(r.title)} — ${esc(r.query)}</span><ul class="plain">${r.repos.map((x) => `<li>${x.known ? '<span class="chip st-cubierta">ya estaba</span>' : '<span class="chip st-aceptada">nuevo</span>'}
      ${x.source_id ? `<a href="#" data-open="${x.source_id}">${esc(x.full_name)}</a>` : `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.full_name)}</a>`}
      <span class="meta">★ ${x.stars}${x.license ? ' · ' + esc(x.license) : ''} · ${esc((x.description || '').slice(0, 140))}</span></li>`).join('') || '<li class="meta">Sin resultados.</li>'}${(r.pages || []).map((x) => `<li>${x.known ? '<span class="chip st-cubierta">ya estaba</span>' : '<span class="chip st-aceptada">nuevo</span>'} <span class="chip">web</span>
      ${x.source_id ? `<a href="#" data-open="${x.source_id}">${esc(x.title || x.url)}</a>` : `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.url)}</a>`}
      <span class="meta">${esc((x.snippet || '').slice(0, 140))}</span></li>`).join('')}</ul></div>`).join('')
    + (res.errors || []).map((e) => `<div class="meta">Carencia ${e.gap_id}: ${esc(e.error)}</div>`).join('');
}
function bindOpen(el) { el.querySelectorAll('[data-open]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); show('history'); openDetail(+a.dataset.open); })); }
async function loadRadar() {
  $('rd-status').textContent = 'Calculando el plan…';
  try {
    const p = await api('/api/radar/plan?limit=15');
    $('rd-status').textContent = p.summary;
    $('rd-list').innerHTML = p.gaps.map(radarItem).join('') || '<div class="empty">No hay carencias abiertas. Apúntalas en Carencias.</div>';
    bindOpen($('rd-list'));
    $('rd-list').querySelectorAll('[data-rsearch]').forEach((b) => b.addEventListener('click', async () => {
      const box = $('rd-list').querySelector(`[data-rresult="${b.dataset.rsearch}"]`); box.innerHTML = '<span class="meta">Buscando en GitHub…</span>';
      try { const r = await api('/api/radar/run', { method: 'POST', body: { gap_ids: [+b.dataset.rsearch], add: $('rd-add').checked, web: $('rd-web').checked } }); box.innerHTML = runResultHtml(r); bindOpen(box); }
      catch (e) { box.innerHTML = ''; fail(e); }
    }));
  } catch (e) { $('rd-status').textContent = ''; fail(e); }
}
$('rd-refresh').addEventListener('click', loadRadar);
$('rd-run').addEventListener('click', async () => {
  const b = $('rd-run'); b.disabled = true; $('rd-status').textContent = 'Buscando en GitHub las tres primeras carencias…';
  try {
    const r = await api('/api/radar/run', { method: 'POST', body: { top: 3, add: $('rd-add').checked, web: $('rd-web').checked } });
    $('rd-status').textContent = r.summary + (r.added ? ` ${r.added} guardados como descubrimientos.` : '');
    await loadRadar();
    $('rd-status').textContent = r.summary + (r.added ? ` ${r.added} guardados como descubrimientos.` : '');
    $('rd-list').insertAdjacentHTML('afterbegin', `<div class="card">${runResultHtml(r)}</div>`); bindOpen($('rd-list'));
  } catch (e) { fail(e); } finally { b.disabled = false; }
});

function newsHtml(n) {
  if (!n) return '';
  return [n.discoveries?.length ? `Nuevos: ${n.discoveries.map((d) => `<a href="#" data-open="${d.id}">#${d.id} ${esc(d.title || '')}</a>`).join(' · ')}` : '',
    n.state_changes?.length ? `Cambios: ${n.state_changes.map((c) => `#${c.id} ${esc(STATE_LABEL[c.from] || c.from)} → ${esc(STATE_LABEL[c.to] || c.to)}`).join(' · ')}` : '',
    n.apps?.length ? `Apps: ${n.apps.map(appChip).join(' ')}` : ''].filter(Boolean).map((x) => `<div class="body">${x}</div>`).join('');
}
async function loadWatches({ reportError = true } = {}) {
  try {
    const r = await api('/api/watches');
    $('research-badge').hidden = !r.with_news; $('research-badge').textContent = r.with_news;
    $('wt-list').innerHTML = r.watches.map((w) => `<div class="item" id="watch-${w.id}" tabindex="-1"><div class="head"><b>${esc(w.question)}</b>${w.state === 'pausada' ? '<span class="chip">pausada</span>' : ''}
        ${w.last_news ? `<span class="chip st-aceptada">novedades ${when(w.last_news_at)}</span>` : ''}<span class="meta">${w.last_checked ? 'comprobada ' + whenFull(w.last_checked) : ''}</span></div>
      ${newsHtml(w.last_news)}
      <div class="actions">${w.last_news ? `<button class="btn small" data-wread="${w.id}" type="button">Marcar como vistas</button>` : ''}
        <button class="btn small ghost" data-wtoggle="${w.id}" data-st="${w.state === 'activa' ? 'pausada' : 'activa'}" type="button">${w.state === 'activa' ? 'Pausar' : 'Reanudar'}</button>
        <button class="btn small ghost" data-wdel="${w.id}" type="button">Borrar</button></div></div>`).join('') || '<div class="empty">Ninguna pregunta guardada.</div>';
    bindOpen($('wt-list'));
    const upd = (id, body) => api(`/api/watches/${id}`, { method: 'PATCH', body }).then(loadWatches).catch(fail);
    $('wt-list').querySelectorAll('[data-wread]').forEach((b) => b.addEventListener('click', () => upd(b.dataset.wread, { clear_news: true })));
    $('wt-list').querySelectorAll('[data-wtoggle]').forEach((b) => b.addEventListener('click', () => upd(b.dataset.wtoggle, { state: b.dataset.st })));
    $('wt-list').querySelectorAll('[data-wdel]').forEach((b) => b.addEventListener('click', () => api(`/api/watches/${b.dataset.wdel}`, { method: 'DELETE' }).then(loadWatches).catch(fail)));
    return true;
  } catch (e) { if (!reportError) throw e; fail(e); return false; }
}
$('wt-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const q = $('wt-q').value.trim(); if (q.length < 3) return;
  try { await api('/api/watches', { method: 'POST', body: { question: q } }); $('wt-q').value = ''; toast('Pregunta guardada: avisará cuando haya algo nuevo.'); loadWatches(); } catch (e) { fail(e); }
});
$('wt-check').addEventListener('click', async () => {
  try { const r = await api('/api/watches/check', { method: 'POST' }); toast(r.summary); loadWatches(); } catch (e) { fail(e); }
});
// The directory is a preview. Only an explicit selection adds a discovery.
const catalog = { offset: 0, scope: 'unseen', version: 0, size: 8, busy: false };
const catalogLabels = {
  unseen: label('Sin ficha', 'Unrecorded'), new: label('Novedades', 'New arrivals'),
  known: label('En el historial', 'In history'), all: label('Todos', 'All'),
};
$('hc-title').textContent = label('Herramientas para agentes', 'Agent tools');
$('hc-week-label').textContent = label('Actualizar cada semana', 'Refresh weekly');
$('hc-refresh').textContent = label('Consultar catálogo', 'Refresh catalogue');
$('hc-q').placeholder = label('Filtrar por repositorio o categoría', 'Filter by repository or category');
$('hc-q').setAttribute('aria-label', $('hc-q').placeholder);
$('hc-prev').textContent = label('Anterior', 'Previous');
$('hc-next').textContent = label('Siguiente', 'Next');
$('hc-intro').textContent = label(
  'La primera consulta fija la referencia. Novedades muestra incorporaciones posteriores que siguen sin ficha. Solo se añade al historial lo que guardes.',
  'The first read sets a baseline. New arrivals are later additions still missing from history. Only saved projects enter history.');
function catalogRow(item, revision) {
  const row = document.createElement('div');
  row.className = 'hc-row';
  const info = document.createElement('div');
  const link = document.createElement('a');
  link.href = 'https://github.com/' + item.repo;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.textContent = item.repo;
  const category = document.createElement('div');
  category.className = 'meta';
  category.textContent = (item.new ? label('Nuevo · ', 'New · ') : '') + item.category;
  info.append(link, category);
  const action = document.createElement('button');
  action.className = 'btn';
  action.type = 'button';
  action.textContent = item.source_id ? label('Ver ficha', 'View record') + ' #' + item.source_id : label('Guardar', 'Save');
  action.setAttribute('aria-label', action.textContent + ' ' + item.repo);
  if (item.source_id) action.dataset.open = item.source_id;
  else action.onclick = () => catalogChange('darwin_harness_save', {repo: item.repo, revision});
  row.append(info, action);
  return row;
}
async function loadCatalog() {
  const version = ++catalog.version;
  const params = new URLSearchParams({scope: catalog.scope, q: $('hc-q').value, limit: catalog.size, offset: catalog.offset});
  try {
    const data = await api('/api/radar/harnesses?' + params);
    if (version !== catalog.version) return;
    if (catalog.offset && !data.items.length) { catalog.offset = 0; return loadCatalog(); }
    $('hc-week').checked = data.weekly;
    $('hc-status').textContent = [
      data.updated ? label('Última lectura · ', 'Last read · ') + whenFull(data.updated) : label('Sin consultar', 'Not checked yet'),
      data.last_attempt.failed ? label('Falló la consulta · ', 'Check failed · ') + whenFull(data.last_attempt.at) : ''
    ].filter(Boolean).join(' · ');
    $('hc-browser').hidden = !data.updated;
    $('hc-scopes').replaceChildren(...Object.entries(catalogLabels).map(([key, text]) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn' + (catalog.scope === key ? ' primary' : '');
      button.setAttribute('aria-pressed', String(catalog.scope === key));
      button.textContent = text + ' ' + data.counts[key];
      button.onclick = () => { catalog.scope = key; catalog.offset = 0; loadCatalog(); };
      return button;
    }));
    $('hc-list').replaceChildren(...data.items.map(item => catalogRow(item, data.revision)));
    bindOpen($('hc-list'));
    const end = catalog.offset + data.items.length;
    $('hc-pages').textContent = data.total ? (catalog.offset + 1) + '–' + end + ' / ' + data.total : label('Sin resultados', 'No results');
    $('hc-prev').disabled = !catalog.offset;
    $('hc-next').disabled = end >= data.total;
  } catch (e) { if (version === catalog.version) fail(e); }
}
async function catalogChange(name, args) {
  if (catalog.busy) return;
  catalog.busy = true;
  ++catalog.version;
  $('hc-controls').disabled = true;
  $('hc-status').textContent = label('Actualizando…', 'Updating…');
  try {
    const result = await call(name, args);
    if (result.source_id) toast((result.created ? label('Ficha guardada', 'Record saved') : label('Ya en el historial', 'Already in history')) + ' #' + result.source_id);
    else catalog.offset = 0;
  } catch (e) { fail(e); }
  finally {
    await loadCatalog();
    $('hc-controls').disabled = false;
    catalog.busy = false;
  }
}
$('hc-refresh').onclick = () => catalogChange('darwin_harness_refresh', {});
$('hc-week').onchange = e => catalogChange('darwin_harness_weekly', {enabled: e.target.checked});
$('hc-prev').onclick = () => { catalog.offset = Math.max(0, catalog.offset - catalog.size); loadCatalog(); };
$('hc-next').onclick = () => { catalog.offset += catalog.size; loadCatalog(); };
$('hc-q').oninput = () => { catalog.offset = 0; loadCatalog(); };
function loadResearch() { loadRadar(); loadWatches(); loadCatalog(); }


// ------------------------------------------------------------------ panel shown inside Faustus (?embed=panel&space=…&project=…)

async function loadPanel() {
  const el = $('panel');
  const q = new URLSearchParams({ app: PAGE.get('app') || '', space: PAGE.get('space') || '', project: PAGE.get('project') || '' });
  el.innerHTML = '<div class="empty">Cargando lo que sabe Darwin…</div>';
  try {
    const p = await api(`/api/panel?${q}`);
    const full = (extra) => `${location.origin}/${extra}`;
    const scope = p.app ? `?app=${encodeURIComponent(p.app.app_id)}` : '';
    const counts = Object.entries(p.proposals_by_state).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${chip(k)} <b>${n}</b>`).join(' ') || '<span class="meta">Sin propuestas.</span>';
    el.innerHTML = `<div class="panel-head"><h2>${p.app ? esc(p.app.name) : 'Toda la familia'}</h2>
        <a class="btn small" href="${full(scope + '#history')}" target="_blank" rel="noopener">Abrir Darwin</a></div>
      ${p.unresolved ? `<p class="hint">Darwin no reconoce «${esc(p.asked.project || p.asked.space || p.asked.app)}» como una app: se muestra la familia entera.</p>` : ''}
      <div class="panel-row">${counts}</div>
      <h4>Para mirar (${p.top.length} de ${p.discoveries_total})</h4>
      ${p.top.map((i) => `<div class="item"><div class="head"><span class="chip fit" title="${esc((i.fitness_reasons || []).join(' · '))}">${i.fitness}</span>
        <a href="${full('?open=' + i.id + '#history')}" target="_blank" rel="noopener">${esc(i.title || i.repo)}</a>${chip(i.state)}</div>
        ${i.summary ? `<div class="body meta">${esc(plain(i.summary).slice(0, 180))}</div>` : ''}</div>`).join('') || '<div class="empty">Nada abierto.</div>'}
      <h4>Carencias (${p.gaps.length})</h4>
      ${p.gaps.slice(0, 8).map((g) => `<div class="item"><b>${esc(g.title)}</b>${g.target && !p.app ? ` <span class="meta">${esc(g.target)}</span>` : ''}</div>`).join('') || '<div class="empty">Ninguna.</div>'}
      ${p.radar ? `<h4>Siguientes búsquedas del radar</h4>${p.radar.map((g) => `<div class="item"><span class="chip fit">${g.priority}</span> ${esc(g.title)} <span class="mono meta">${esc(g.queries.github)}</span></div>`).join('')}` : ''}
      <h4>Últimos cambios</h4>
      ${p.recent_proposals.map((r) => `<div class="item">${chip(r.state)} <a href="${full('?open=' + r.source_id + '#history')}" target="_blank" rel="noopener">${esc(r.title || '#' + r.source_id)}</a>${r.target ? ` <span class="meta">${esc(r.target)}</span>` : ''} <span class="meta">${when(r.updated)}</span></div>`).join('') || '<div class="empty">Nada.</div>'}
      ${p.watches_with_news.length ? `<h4>Preguntas con novedades</h4>${p.watches_with_news.map((w) => `<div class="item"><b>${esc(w.question)}</b>${newsHtml(w.last_news)}</div>`).join('')}` : ''}
      <form class="inline-form" id="panel-ask" autocomplete="off"><input id="panel-q" maxlength="500" placeholder="Pregunta a Darwin${p.app ? ' sobre ' + esc(p.app.name) : ''}" aria-label="Pregunta"><button class="btn small" type="submit">Preguntar</button></form>
      <div id="panel-ask-out"></div>`;
    el.querySelectorAll('[data-open]').forEach((a) => { a.setAttribute('href', full('?open=' + a.dataset.open + '#history')); a.setAttribute('target', '_blank'); });
    $('panel-ask').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const text = $('panel-q').value.trim(); if (text.length < 3) return;
      $('panel-ask-out').innerHTML = '<p class="meta">Buscando…</p>';
      try {
        const r = await call('darwin_ask', { question: p.app ? `${text} ${p.app.name}` : text });
        $('panel-ask-out').innerHTML = `${r.answer ? `<div class="ask-answer">${esc(r.answer).replace(/\n/g, '<br>')}</div>` : `<p class="meta">${esc(r.note || '')}</p>`}
          <ul class="plain">${(r.discoveries || []).slice(0, 6).map((d) => `<li><a href="${full('?open=' + d.id + '#history')}" target="_blank" rel="noopener">#${d.id} ${esc(d.title || '')}</a> ${chip(d.state)}</li>`).join('')}</ul>`;
      } catch (e) { $('panel-ask-out').innerHTML = ''; fail(e); }
    });
  } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}


// App Dock: domain navigation stays on the same UI and the same read APIs.
(function installAppDock() {
  const app = window.HoardApp ||= { q: [] };
  const send = (method, ...args) => app[method] ? app[method](...args) : app.q.push([method, ...args]);
  const fold = (value) => String(value || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
  const error = (code, message, candidates) => Object.assign(new Error(message), { code, candidates });
  const point = async (cursor, el) => { if (el) await cursor.to(el); };
  const tool = (name, description, properties, required, handler) => send('registerTool', name, {
    description, inputSchema: { type: 'object', properties, required, additionalProperties: false },
  }, handler);
  tool('darwin_open', 'Open a discovery by id or unique title', {
    id: { type: 'integer', minimum: 1 }, title: { type: 'string', minLength: 1 },
  }, [], async ({ id, title }, { cursor }) => {
    if (!id && !title?.trim()) throw error('bad_args', 'Provide id or title');
    if (!id) {
      const rows = (await api(`/api/discoveries?${new URLSearchParams({ q: title, limit: 200 })}`)).items;
      const exact = rows.filter((item) => fold(item.title || item.repo) === fold(title));
      const matches = exact.length ? exact : rows.filter((item) => fold(item.title || item.repo).includes(fold(title)));
      if (matches.length !== 1) throw error(matches.length ? 'ambiguous' : 'not_found', matches.length ? 'Several discoveries match; use an id' : 'Discovery not found', matches.slice(0, 8).map((item) => ({ id: item.id, label: item.title || item.repo })));
      id = matches[0].id;
    }
    // Validate before changing the person's current view. openDetail also serves manual selection.
    const found = await api(`/api/discoveries/${id}`);
    if (!found.source) throw error('not_found', 'Discovery not found');
    await point(cursor, document.querySelector(`#list tr[data-id="${id}"]`) || document.querySelector('[data-view="history"]'));
    show('history'); await openDetail(id);
    await point(cursor, $('detail').querySelector('h2'));
    return { opened: id, title: found.source.title || found.source.repo };
  });
  tool('darwin_filter', 'Filter discoveries by text, target app, state and channel', {
    q: { type: 'string' }, target: { type: 'string' },
    state: { type: 'string', enum: ['', ...Object.keys(STATE_LABEL)] }, channel: { type: 'string', enum: ['', ...Object.keys(CHANNEL_LABEL)] },
  }, [], async (filter, { cursor }) => {
    for (const key of ['q', 'target', 'state', 'channel']) {
      const el = $(`f-${key}`); const value = filter[key] || '';
      if (el.tagName === 'SELECT' && ![...el.options].some((option) => option.value === value)) throw error('not_found', `Unknown ${key}: ${value}`);
    }
    await point(cursor, $('f-q'));
    for (const key of ['q', 'target', 'state', 'channel']) $(`f-${key}`).value = filter[key] || '';
    state.page = 0; saveFilters(); show('history'); await loadHistory();
    return { view: 'history', filters: filter };
  });
  tool('darwin_view', 'Switch the Darwin section', { view: { type: 'string', enum: VIEWS } }, ['view'], async ({ view }, { cursor }) => {
    await point(cursor, document.querySelector(`[data-view="${view}"]`)); show(view); return { view };
  });
  send('setContext', () => ({ view: state.view,
    focus: state.view === 'history' && state.selected ? { kind: 'discovery', id: String(state.selected), label: $('detail').querySelector('h2')?.textContent || '' }
      : state.view === 'tree' && state.treeSel ? { kind: 'capability', id: state.treeSel, label: $('node-detail').querySelector('h2')?.textContent || '' } : undefined,
    summary: state.view === 'history' ? ['q', 'target', 'state', 'channel'].map((key) => `${key}=${$(`f-${key}`).value}`).join(' · ') : '',
  }));
  send('onChanged', async () => {
    const selected = state.selected;
    await loadNames(); show(state.view);
    if (state.view === 'history' && selected && state.selected === selected) await openDetail(selected, { preserveDrafts: true });
  });
})();
