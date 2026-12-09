import { enhance } from '/api/family/uri-links.js';

const spheres = {
  all: label('Todos los ámbitos', 'All scopes'),
  personal: label('Personal', 'Personal'),
  work: label('Trabajo', 'Work'),
  freelance: label('Por cuenta propia', 'Freelance'),
};

const filters = document.getElementById('filters');
if (filters) mountFamilySearch(filters);

function mountFamilySearch(filters) {
  const panel = document.createElement('details');
  panel.className = 'card';
  const heading = document.createElement('summary');
  heading.textContent = label('Buscar en la familia', 'Search the family');
  const form = document.createElement('form');
  form.className = 'inline-form';
  const query = document.createElement('input');
  query.type = 'search';
  query.setAttribute('aria-label', heading.textContent);
  const search = document.createElement('button');
  search.type = 'submit';
  search.className = 'btn';
  search.textContent = label('Buscar', 'Search');
  const status = document.createElement('p');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  const results = document.createElement('div');
  const sphere = document.createElement('select');
  sphere.setAttribute('aria-label', label('Ámbito de búsqueda', 'Search scope'));
  for (const [value, text] of Object.entries(spheres)) sphere.add(new Option(text, value));
  sphere.value = 'personal';
  form.append(query, sphere, search);
  panel.append(heading, form, status, results);
  filters.before(panel);
  if (!EMBED) installFamilyShortcut(panel, query);
  const links = enhance(results, { describe: false, fallback: 'tab' });
  let revision = 0;

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const next = ++revision;
    const text = query.value.trim();
    results.replaceChildren();
    status.textContent = '';
    if (!text) return;
    status.textContent = label('Buscando en la memoria…', 'Searching central memory…');
    try {
      const answer = await call('darwin_search_family', { query: text, sphere: sphere.value });
      if (next !== revision) return;
      for (const item of answer.items) results.append(createResult(item, status));
      links.refresh();
      status.textContent = !answer.items.length
        ? label('No se encontraron resultados.', 'No results found.')
        : answer.cached ? label('Resultados guardados en memoria temporal.', 'Showing cached results.') : '';
    } catch {
      if (next === revision) status.textContent = label('La memoria no respondió. Puedes reintentar.', 'Central memory did not respond. You can retry.');
    }
  });
}

function createResult(item, status) {
  const row = document.createElement('article');
  row.className = 'item';
  const link = document.createElement('a');
  link.href = item.address;
  link.textContent = item.title;
  const app = document.createElement('p');
  app.className = 'meta';
  const scope = item.scope || {};
  app.textContent = [appName(item.app), spheres[scope.sphere] || scope.sphere, scope.project, scope.world].filter(Boolean).join(' · ');
  row.append(link, app);

  if (item.discovery_id) {
    row.append(openDiscoveryLink(item.discovery_id));
  } else if (item.app !== 'darwin') {
    const save = document.createElement('button');
    save.type = 'button';
    save.className = 'btn small';
    save.textContent = label('Guardar en Darwin', 'Save to Darwin');
    save.addEventListener('click', async () => {
      save.disabled = true;
      status.textContent = label('Guardando el hallazgo…', 'Saving discovery…');
      try {
        const result = await call('darwin_add', { text: item.address, channel: 'manual', family_scope: item.scope });
        const source = result.sources[0].source;
        const local = openDiscoveryLink(source.id);
        save.replaceWith(local);
        local.focus({ preventScroll: true });
        await revealDiscovery(source.id);
        status.textContent = label('Hallazgo disponible en Darwin.', 'Discovery available in Darwin.');
      } catch {
        status.textContent = label('No se pudo guardar el hallazgo. Puedes reintentar.', 'Could not save discovery. You can retry.');
      } finally {
        save.disabled = false;
      }
    });
    row.append(save);
  }
  if (item.snippet) {
    const preview = document.createElement('details');
    preview.className = 'family-preview';
    const heading = document.createElement('summary');
    heading.textContent = label('Vista previa', 'Preview');
    heading.setAttribute('aria-label', label(`Vista previa de ${item.title}`, `Preview of ${item.title}`));
    const excerpt = document.createElement('p');
    excerpt.textContent = item.snippet;
    preview.append(heading, excerpt);
    row.append(preview);
  }
  return row;
}


function openDiscoveryLink(sourceId) {
  const link = document.createElement('a');
  link.href = `/?open=${sourceId}#history`;
  link.className = 'btn small';
  link.textContent = label('Abrir en Darwin', 'Open in Darwin');
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    void revealDiscovery(sourceId);
  });
  return link;
}

async function revealDiscovery(sourceId) {
  if (!await openDetail(sourceId)) return;
  const detail = document.getElementById('detail');
  detail.focus({ preventScroll: true });
  detail.scrollIntoView({ block: 'center' });
}

function installFamilyShortcut(panel, query) {
  function focusSearch() {
    if (state.view !== 'history') void show('history');
    panel.open = true;
    query.focus();
  }

  const link = document.createElement('a');
  link.href = '/?family=1#history';
  link.className = 'btn family-search-shortcut';
  link.textContent = label('Buscar en la familia', 'Search the family');
  link.setAttribute('aria-keyshortcuts', 'Control+K Meta+K');
  document.getElementById('ask-form')?.before(link);

  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    focusSearch();
  });
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.repeat || !(event.ctrlKey || event.metaKey) ||
        event.altKey || event.shiftKey || event.key.toLowerCase() !== 'k' || document.querySelector('dialog[open]')) return;
    event.preventDefault();
    focusSearch();
  });
  if (PAGE.get('family') === '1' && location.hash === '#history') focusSearch();
}
