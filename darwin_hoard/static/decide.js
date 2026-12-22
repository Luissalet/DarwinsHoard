'use strict';
// Decide: one discovery at a time with what is needed to decide it, and one key for each answer.

const dc = { items: [], total: 0, id: null, item: null, apps: new Set(), last: null, request: 0 };
const WHY = { again: label('Vuelve a aparecer', 'Seen again'), back: label('Aplazado', 'Put off'), proposal: '', new: label('Sin app', 'No app yet') };
const DONE = { go: label('adelante', 'go ahead'), later: label('dentro de un mes', 'in a month'), no: label('no interesa', 'dismissed'), covered: label('ya se hace', 'already done') };
const ACTIONS = [
  ['go', '1', label('Adelante', 'Go ahead'), true], ['tonight', '2', label('Que lo estudie esta noche', 'Study it tonight')],
  ['later', '3', label('Más tarde', 'Later')], ['covered', '4', label('Ya se hace', 'Already done')], ['no', '5', label('No interesa', 'Dismiss')],
];

$('dc-bar').innerHTML = `<input id="dc-reason" class="h-campo" maxlength="1500" placeholder="${label('Motivo, si quieres', 'Reason, if you like')}" aria-label="${label('Motivo', 'Reason')}">
  <div class="dc-acts">${ACTIONS.map(([id, key, text, main]) => `<button type="button" class="h-btn${main ? ' h-btn-1' : ''}" data-decide="${id}">${text}<kbd class="h-tecl">${key}</kbd></button>`).join('')}</div>
  <p id="dc-said" role="status" hidden><span></span><button type="button" class="h-btn h-btn-0 h-btn-s" id="dc-undo">${label('Deshacer', 'Undo')}</button></p>`;

// On a phone the reason goes at the end of what is read, so that the answers stay in reach of the thumb.
const dcReason = $('dc-reason');
const phone = matchMedia('(max-width: 760px)');
// What the family knows goes beside the discovery, or after it where there is no room.
const narrow = matchMedia('(max-width: 1240px)');
const dcKnows = () => { const d = dc.known.data; return !d || ['names', 'facts', 'links', 'notes', 'mentions', 'differs', 'ahead'].some((k) => d[k]?.length); };
const dcPlace = () => {
  if (dc.known) { const home = narrow.matches || !dcKnows() ? $('dc-one') : $('dc-known'); if (dc.known.parentElement !== home) home.append(dc.known); }
  if (phone.matches && dc.item) $('dc-one').append(dcReason); else $('dc-bar').prepend(dcReason);
};
phone.addEventListener('change', dcPlace);
narrow.addEventListener('change', dcPlace);
$('dc').addEventListener('hoard-known-state', dcPlace);

async function dcQueue() {
  const got = await call('darwin_decisions', { target: $('dc-target').value, limit: 500 });
  dc.items = got.items;
  dc.total = got.total;
  if (!$('dc-target').value) { $('decide-badge').hidden = !dc.total; $('decide-badge').textContent = dc.total; }
}

window.loadDecide = async function loadDecide(wanted) {
  if ($('dc-target').options.length === 1) for (const id of Object.keys(state.names).sort((a, b) => appName(a).localeCompare(appName(b)))) $('dc-target').add(new Option(appName(id), id));
  try {
    await dcQueue();
    const next = wanted ?? (dc.items.some((i) => i.id === dc.id) ? dc.id : dc.items[0]?.id);
    dcList();
    await dcOpen(next ?? null);
  } catch (e) { fail(e); }
};
window.openDecision = (id) => { show('decide', { load: false }); window.loadDecide(id); };

function dcList() {
  $('dc-items').innerHTML = dc.items.map((i) => `<li><button type="button" class="h-fila" data-id="${i.id}" aria-current="${i.id === dc.id}" data-hoard-thing="${i.uri}" data-hoard-title="${esc(i.title)}">
    <span class="h-crece">${esc(i.title)}</span><small>${esc(i.targets.map(appName).join(', ') || WHY[i.why])}</small></button></li>`).join('');
}
$('dc-items').addEventListener('click', (event) => { const row = event.target.closest('[data-id]'); if (row) dcOpen(+row.dataset.id); });
$('dc-target').addEventListener('change', () => { dc.id = null; window.loadDecide(); });

async function dcOpen(id) {
  const request = ++dc.request;
  dc.id = id;
  dc.item = null;
  document.querySelectorAll('#dc-items [data-id]').forEach((row) => { const on = +row.dataset.id === id; row.setAttribute('aria-current', String(on)); if (on) row.scrollIntoView({ block: 'nearest' }); });
  $('dc').toggleAttribute('data-empty', !id);
  dc.known?.remove();
  dc.known = null;
  dcPlace();
  const at = dc.items.findIndex((i) => i.id === id);
  $('dc-count').textContent = !dc.total ? '' : phone.matches && at >= 0 ? `${at + 1} ${label('de', 'of')} ${dc.total}` : `${dc.total} ${label('por decidir', 'to decide')}`;
  $('dc-prev').disabled = at < 1;
  $('dc-next').disabled = at >= dc.items.length - 1;
  if (!id) {
    $('dc-one').innerHTML = `<div class="h-vacio"><b>${label('Nada por decidir', 'Nothing to decide')}</b><a href="#history">${label('Ver todos los descubrimientos', 'See every discovery')}</a></div>`;
    return;
  }
  const d = await call('darwin_decision', { source_id: id });
  if (request !== dc.request) return;
  dc.item = d;
  const open = d.proposals.filter((p) => !['descartada', 'cubierta'].includes(p.state));
  dc.apps = new Set(open.map((p) => p.app));
  dcPaint();
  const known = document.createElement('hoard-known');
  known.setAttribute('uri', d.uri);
  known.setAttribute('item-title', d.title);
  known.setAttribute('text-from', '#dc-one');
  known.setAttribute('lang', english ? 'en' : 'es');
  dc.known = known;
  dcPlace();
  dcReason.value = '';
}

function dcPaint() {
  const d = dc.item;
  const site = d.url ? d.url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '') : '';
  const data = [d.stars ? `${esc(d.stars)} ${label('estrellas', 'stars')}` : '', d.license ? esc(d.license) : '', d.captures > 1 ? label(`visto ${d.captures} veces`, `seen ${d.captures} times`) : '', when(d.first_seen)].filter(Boolean);
  const offered = [...d.proposals.map((p) => ({ app: p.app, name: p.name, reason: p.reason, was: ['descartada', 'cubierta', 'aplazada', 'aceptada', 'investigando'].includes(p.state) ? STATE_LABEL[p.state] : '' })),
    ...[...dc.apps].filter((app) => !d.proposals.some((p) => p.app === app)).map((app) => ({ app, name: appName(app), reason: '', was: '' }))];
  $('dc-one').innerHTML = `
    <header><h1 data-proposal-path="title">${esc(d.title)}</h1><p class="dc-of">${site ? `${webLink(d.url).replace(`>${esc(d.url)}<`, `>${esc(site)}<`)} ` : ''}<span>${data.join(', ')}</span></p></header>
    ${d.summary ? `<p class="dc-what" data-proposal-path="summary" data-look="content">${esc(plain(d.summary))}</p>` : ''}
    <hoard-proposal uri="${d.uri}" lang="${english ? 'en' : 'es'}"></hoard-proposal>
    ${d.returned ? `<p class="dc-again">${label('Se decidió el', 'It was decided on')} ${when(d.returned.decided_at)} ${label('y ha vuelto a llegar.', 'and it has arrived again.')}</p>` : ''}
    ${d.comments.map((c) => `<blockquote data-look="content">${esc(c.text)}<cite>${esc(c.who)}${c.at ? `, ${when(c.at)}` : ''}</cite></blockquote>`).join('')}
    <section><h2>${label('Para', 'For')}</h2>
      <div class="dc-apps" data-proposal-path="proposals">${offered.map((p) => `<label class="dc-app"><input type="checkbox" class="h-cas" value="${esc(p.app)}" ${dc.apps.has(p.app) ? 'checked' : ''}>
        <span><b>${esc(p.name)}</b>${p.reason ? ` ${esc(p.reason)}` : ''}</span>${p.was ? `<small>${esc(p.was)}</small>` : ''}</label>`).join('')}
        <select class="h-sel" id="dc-more" aria-label="${label('Otra app', 'Another app')}"><option value="">${label('Otra app…', 'Another app…')}</option>${d.apps.filter((a) => !offered.some((o) => o.app === a.id)).map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('')}</select></div></section>
    ${d.gap ? `<section><h2>${label('Cubre algo que falta', 'It fills a gap')}</h2><p><a href="/?item=gap:${d.gap.id}#gaps">${esc(d.gap.title)}</a>${d.gap.detail ? ` ${esc(d.gap.detail)}` : ''}</p></section>` : ''}
    ${d.covered.apps.length ? `<section><h2>${d.covered.verdict === 'covered' ? label('Ya lo hace', 'Already done by') : label('Hace algo parecido', 'Something like it is done by')}</h2>
      ${d.covered.apps.map((a) => `<p><b>${esc(a.name)}</b> ${esc(a.does.join(', '))}</p>`).join('')}</section>` : ''}
    <p class="dc-links"><a href="/?open=${d.id}#history">${label('Abrir la ficha entera', 'Open the whole record')}</a></p>`;
  dcPlace();
}
$('dc-one').addEventListener('change', (event) => {
  if (event.target.id === 'dc-more') { if (event.target.value) { dc.apps.add(event.target.value); dcPaint(); } return; }
  if (event.target.matches('.dc-app input')) { if (event.target.checked) dc.apps.add(event.target.value); else dc.apps.delete(event.target.value); }
});

// The Hub says why in both languages, «es / en».
const dcWhy = (error) => error === 'The Hub does not answer.' ? label('el Hub no responde.', 'the Hub does not answer.') : error.includes(' / ') ? error.split(' / ')[english ? 1 : 0] : error;

async function dcDecide(what) {
  const d = dc.item;
  if (!d || dc.busy) return;
  const verdict = what === 'tonight' ? 'go' : what;
  const finding = what === 'tonight' && !d.proposals.length && !dc.apps.size;      // which app it is for is what the night finds out
  if ((verdict === 'go' || verdict === 'covered') && !dc.apps.size && !finding) { toast(label('Marca para qué app.', 'Tick the app it is for.'), 'err'); $('dc-more')?.focus(); return; }
  dc.busy = true;
  try {
    const at = dc.items.findIndex((i) => i.id === d.id);
    const out = await call('darwin_decide', { source_id: d.id, verdict, apps: [...dc.apps], reason: dcReason.value.trim(), tonight: what === 'tonight' });
    if (!out.decision) { toast(`${label('No se ha podido encargar para esta noche', 'It could not be left for tonight')}: ${dcWhy(out.night.error)}`, 'err'); return; }
    dc.last = out.decision.id;
    const names = [...dc.apps].map(appName).join(', ');
    const night = out.night ? (out.night.queued ? label(', y se estudia esta noche', ', and it is studied tonight') : `. ${label('No se ha podido encargar para esta noche', 'It could not be left for tonight')}: ${dcWhy(out.night.error)}`) : '';
    $('dc-said').hidden = false;
    $('dc-said').firstElementChild.textContent = finding ? `${d.title}: ${label('se estudia esta noche y vuelve mañana', 'it is studied tonight and comes back tomorrow')}` : `${d.title}: ${DONE[verdict]}${['go', 'covered'].includes(verdict) && names ? ` ${label('para', 'for')} ${names}` : ''}${night}`;
    window.statusLine?.();
    await dcQueue();
    dcList();
    await dcOpen((dc.items[at] ?? dc.items[at - 1] ?? dc.items[0])?.id ?? null);
  } catch (e) { fail(e); } finally { dc.busy = false; }
}
$('dc-bar').addEventListener('click', (event) => { const button = event.target.closest('[data-decide]'); if (button) dcDecide(button.dataset.decide); });
async function dcUndo() {
  if (!dc.last) return;
  try {
    const { source_id, kept, night_cancelled } = await call('darwin_decide_undo', { decision: dc.last });
    dc.last = null;
    $('dc-said').hidden = true;
    if (kept.length) toast(label(`Se queda como estaba en ${kept.map(appName).join(', ')}: ya había trabajo hecho.`, `Left as it was for ${kept.map(appName).join(', ')}: there is work behind it.`));
    if (night_cancelled === false) toast(label('El encargo de esta noche sigue en pie: el Hub no lo ha quitado.', 'The job for tonight still stands: the Hub did not remove it.'), 'err');
    window.loadDecide(source_id);
  } catch (e) { fail(e); }
}
$('dc-undo').addEventListener('click', dcUndo);

document.addEventListener('keydown', (event) => {
  if (state.view !== 'decide' || event.defaultPrevented || document.querySelector('dialog[open], .h-velo')) return;
  if (event.target.closest?.('input:not([type=checkbox]), textarea, select, [contenteditable]')) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') { event.preventDefault(); dcUndo(); return; }
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const action = ACTIONS.find(([, key]) => key === event.key);
  if (action) { event.preventDefault(); dcDecide(action[0]); return; }
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step || !dc.items.length) return;
  event.preventDefault();
  dcStep(step).then(() => document.querySelector('#dc-items [aria-current=true]')?.focus());
});
function dcStep(by) {
  const at = dc.items.findIndex((i) => i.id === dc.id);
  return dcOpen(dc.items[Math.max(0, Math.min(dc.items.length - 1, at + by))].id).catch(fail);
}
$('dc-prev').addEventListener('click', () => dcStep(-1));
$('dc-next').addEventListener('click', () => dcStep(1));

// A proposed change was kept or undone: the discovery on screen is another one now.
document.addEventListener('hoard-proposal-applied', (event) => {
  const id = +(/^hoard:\/\/darwin\/source\/(\d+)$/.exec(event.detail.uri)?.[1] ?? 0);
  if (!id) return;
  if (state.view === 'decide' && id === dc.id) dcOpen(id);
  if (state.view === 'history' && id === state.selected) { openDetail(id, { preserveDrafts: true }); loadHistory(); }
});
customElements.whenDefined('hoard-proposal').then(() => {
  let on = null;
  const watch = () => {
    const root = state.view === 'decide' ? $('dc-one') : $('detail');
    const id = state.view === 'decide' ? dc.id : state.view === 'history' ? state.selected : null;
    const uri = id ? `hoard://darwin/source/${id}` : '';
    if (on?.root === root && on.uri === uri) return;
    on?.handle.disconnect();
    on = uri ? { root, uri, handle: window.hoardProposals.watch(root, { uri, lang: english ? 'en' : 'es' }) } : null;
  };
  new MutationObserver(watch).observe($('dc-one'), { childList: true });
  new MutationObserver(watch).observe($('detail'), { childList: true });
  watch();
});
if (state.view === 'decide') window.loadDecide(); else dcQueue().catch(() => {});
