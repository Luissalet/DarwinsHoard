const historyFilters = document.getElementById('filters');
const flags = { pinned: 'f-pinned', commented: 'f-commented' };

if (historyFilters && !EMBED) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small';
  button.textContent = label('Copiar enlace de búsqueda', 'Copy search link');
  const fallback = document.createElement('input');
  fallback.className = 'discovery-address';
  fallback.readOnly = true;
  fallback.hidden = true;
  fallback.setAttribute('aria-label', label('Enlace de búsqueda', 'Search link'));
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  const reset = document.createElement('button');
  reset.type = 'button';
  reset.className = 'btn small';
  reset.textContent = label('Limpiar filtros', 'Clear filters');
  (document.getElementById('f-more') || historyFilters).append(reset, button, fallback, status);

  reset.addEventListener('click', () => {
    clearTimeout(qTimer);
    for (const [field, id] of Object.entries(FILTER_FIELDS)) {
      document.getElementById(id).value = field === 'order' ? 'recent' : '';
    }
    for (const id of Object.values(flags)) document.getElementById(id).checked = false;
    document.getElementById('f-saved').value = '';
    document.getElementById('f-delete').hidden = true;
    fallback.hidden = true;
    state.page = 0;
    saveFilters();
    const url = new URL(location.href);
    if (url.searchParams.get('history') === '1') {
      for (const field of ['history', ...Object.keys(FILTER_FIELDS), ...Object.keys(flags)]) {
        url.searchParams.delete(field);
      }
      history.replaceState(history.state, '', url.href);
    }
    status.textContent = label('Filtros eliminados de la búsqueda actual.', 'Current filters cleared.');
    void loadHistory();
  });

  button.addEventListener('click', async () => {
    const url = new URL('/', location.origin);
    url.hash = 'history';
    url.searchParams.set('history', '1');
    for (const [field, id] of Object.entries(FILTER_FIELDS)) {
      const value = document.getElementById(id).value;
      if (value) url.searchParams.set(field, value);
    }
    for (const [field, id] of Object.entries(flags)) {
      if (document.getElementById(id).checked) url.searchParams.set(field, '1');
    }
    try {
      await navigator.clipboard.writeText(url.href);
      fallback.hidden = true;
      status.textContent = label('Enlace copiado.', 'Link copied.');
    } catch {
      fallback.value = url.href;
      fallback.hidden = false;
      fallback.focus();
      fallback.select();
      status.textContent = label('Enlace seleccionado para copiar.', 'Link selected for copying.');
    }
  });

  if (PAGE.get('history') === '1' && location.hash === '#history') {
    for (const [field, id] of Object.entries(FILTER_FIELDS)) {
      const control = document.getElementById(id);
      const value = PAGE.get(field) || (field === 'order' ? 'recent' : '');
      if (field === 'target' && value && !Array.from(control.options).some(option => option.value === value)) {
        control.add(new Option(appName(value), value));
      }
      control.value = value;
    }
    for (const [field, id] of Object.entries(flags)) {
      document.getElementById(id).checked = PAGE.get(field) === '1';
    }
    state.page = 0;
    window.showFilters?.();
    show('history');
  }
}
