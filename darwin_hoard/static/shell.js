'use strict';
// The frame of the page: sections, language, theme, the line at the bottom, and Darwin's own orders in the family's palette.

document.body.classList.toggle('embed', EMBED);
$('lang').value = english ? 'en' : 'es';
$('lang').addEventListener('change', () => { store('darwin.lang', $('lang').value); location.reload(); });
$('theme-flip').addEventListener('click', () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
  store('hoard-theme', root.dataset.theme);
});

const frame = document.querySelector('.d-app');
function menu(open) {
  if (open) frame.dataset.ve = 'lateral'; else delete frame.dataset.ve;
  $('dock-more').setAttribute('aria-expanded', String(open));
}
$('dock-more').addEventListener('click', () => menu(frame.dataset.ve !== 'lateral'));
document.querySelectorAll('#dock [data-go]').forEach((button) => button.addEventListener('click', () => show(button.dataset.go)));
window.shellView = (view) => {
  delete $('view-history').dataset.one;
  menu(false);
  document.querySelectorAll('#dock [data-go]').forEach((button) => button.classList.toggle('on', button.dataset.go === view));
};
// Where the list and the record do not fit side by side, the chosen one takes the whole screen.
window.shellDetail = () => { $('view-history').dataset.one = ''; $('view-history').scrollTop = 0; document.querySelector('#view-history > .split').scrollTop = 0; };
window.shellView(state.view);

$('f-toggle').addEventListener('click', () => {
  const open = $('filters').toggleAttribute('data-open');
  $('f-toggle').setAttribute('aria-expanded', String(open));
  $('f-toggle').setAttribute('aria-pressed', String(open));
});
function countFilters() {
  const on = ['f-queue', 'f-channel', 'f-saved'].filter((id) => $(id).value).length + ['f-pinned', 'f-commented'].filter((id) => $(id).checked).length;
  $('f-toggle').textContent = label('Filtros', 'Filters') + (on ? ` ${on}` : '');
  $('f-toggle').classList.toggle('on', !!on);
}
$('filters').addEventListener('change', countFilters);
countFilters();
// A list that arrives filtered (a shared link, a saved search) shows what filters it.
window.showFilters = () => { countFilters(); if ($('f-toggle').classList.contains('on') && !$('filters').hasAttribute('data-open')) $('f-toggle').click(); };

// Rows are reached with the keyboard: arrows move, Enter opens.
document.addEventListener('keydown', (event) => {
  const row = event.target.closest?.('table.list tbody tr[tabindex]');
  if (!row || event.target !== row) return;
  const next = { ArrowDown: row.nextElementSibling, ArrowUp: row.previousElementSibling }[event.key];
  if (event.key === 'Enter') { event.preventDefault(); row.click(); }
  if (next) { event.preventDefault(); next.focus(); if (matchMedia('(min-width: 1001px)').matches && row.closest('#list')) next.click(); }
});

async function statusLine() {
  try {
    const { counts, whatsapp } = await api('/api/overview');
    const parts = [`${counts.sources.toLocaleString(dateLocale)} ${label('descubrimientos', 'discoveries')}`, `${counts.proposals.toLocaleString(dateLocale)} ${label('propuestas', 'proposals')}`,
      `${counts.gaps_open.toLocaleString(dateLocale)} ${label('carencias abiertas', 'open gaps')}`];
    $('status').replaceChildren(...parts.map((text) => Object.assign(document.createElement('span'), { textContent: text })));
    if (whatsapp?.stale) {
      const days = Math.floor(whatsapp.days_without_sync);
      const link = Object.assign(document.createElement('a'), { href: '#overview', textContent: label(`Chat sin leer desde hace ${days} días`, `Chat not read for ${days} days`) });
      $('status').append(link);
    }
  } catch { /* the line stays empty while the app does not answer */ }
}
window.statusLine = statusLine;
statusLine();
setInterval(statusLine, 60000);

window.hoardGestures = Object.assign(window.hoardGestures ?? {}, {
  ctrlK: true,
  open: (thing) => { const id = /^hoard:\/\/darwin\/source\/(\d+)$/.exec(thing.uri)?.[1]; if (!id) return false; show('history'); openDetail(+id); return true; },
  actions: (things) => {
    if (things.length) {
      const id = /^hoard:\/\/darwin\/source\/(\d+)$/.exec(things[0].uri)?.[1];
      return id ? [{ id: 'decide', title: label('Decidir qué hacer con esto', 'Decide what to do with it'), icon: 'check', run: () => window.openDecision(+id) }] : [];
    }
    return [
      { id: 'add', title: label('Añadir un descubrimiento', 'Add a discovery'), icon: 'plus', keywords: 'nuevo repo url guardar new save', run: () => { const field = $('add-text'); if (field.offsetParent) field.focus(); else document.querySelector('.mobile-discovery-add').click(); } },
      { id: 'family', title: label('Buscar en la familia', 'Search the family'), icon: 'search', keywords: 'apps memoria memory', run: () => document.querySelector('.family-search-shortcut')?.click() },
      ...[...document.querySelectorAll('.tab')].map((tab) => ({ id: `go-${tab.dataset.view}`, title: tab.querySelector('.h-crece').textContent, icon: 'open', keywords: 'ir go', run: () => show(tab.dataset.view) })),
    ];
  },
});
