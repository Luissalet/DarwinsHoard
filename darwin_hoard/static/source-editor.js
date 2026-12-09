export function makeSourceEditor(sourceId) {
  const panel = document.createElement('details');
  panel.className = 'source-editor';
  const trigger = document.createElement('summary');
  trigger.textContent = label('Editar hallazgo', 'Edit discovery');
  const form = document.createElement('form');
  const title = document.createElement('input');
  title.setAttribute('aria-label', label('Título', 'Title'));
  const summary = document.createElement('textarea');
  summary.rows = 3;
  title.readOnly = summary.readOnly = true;
  summary.setAttribute('aria-label', label('Resumen', 'Summary'));
  const save = document.createElement('button');
  save.className = 'btn primary';
  save.type = 'submit';
  save.textContent = label('Guardar cambios', 'Save changes');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  form.append(title, summary, save, status);
  panel.append(trigger, form);
  let loaded = false;
  let loading = false;

  panel.addEventListener('toggle', async () => {
    if (!panel.open || loaded || loading) return;
    loading = true;
    save.disabled = true;
    status.textContent = label('Cargando hallazgo…', 'Loading discovery…');
    try {
      const current = await call('darwin_edit_source', { source_id: sourceId });
      title.value = current.title || '';
      summary.value = current.summary || '';
      loaded = true;
      title.readOnly = summary.readOnly = false;
      status.textContent = '';
      if (panel.open) title.focus();
    } catch {
      status.textContent = label('No se pudo cargar. Abre de nuevo para reintentar.', 'Could not load. Reopen to retry.');
    } finally {
      loading = false;
      save.disabled = !loaded;
    }
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = label('Guardando…', 'Saving…');
    try {
      await call('darwin_edit_source', { source_id: sourceId, title: title.value, summary: summary.value });
      if (state.selected === sourceId) await openDetail(sourceId, { preserveDrafts: true });
      void loadHistory();
      toast(label('Hallazgo actualizado.', 'Discovery updated.'));
    } catch {
      status.textContent = label('No se pudo guardar. Puedes reintentar.', 'Could not save. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  return panel;
}
