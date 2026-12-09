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
  const note = document.createElement('textarea');
  note.rows = 3;
  const noteLabel = document.createElement('label');
  noteLabel.className = 'discovery-note-label';
  noteLabel.append(label('Nota de trabajo', 'Working note'), note);
  title.readOnly = summary.readOnly = note.readOnly = true;
  summary.setAttribute('aria-label', label('Resumen', 'Summary'));
  const save = document.createElement('button');
  save.className = 'btn primary';
  save.type = 'submit';
  save.textContent = label('Guardar cambios', 'Save changes');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  form.append(title, summary, noteLabel, save, status);
  panel.append(trigger, form);
  let current;
  let loading = false;

  panel.addEventListener('toggle', async () => {
    if (!panel.open || current || loading) return;
    loading = true;
    save.disabled = true;
    status.textContent = label('Cargando hallazgo…', 'Loading discovery…');
    try {
      current = await call('darwin_edit_source', { source_id: sourceId });
      title.value = current.title || '';
      summary.value = current.summary || '';
      note.value = current.working_note || '';
      title.readOnly = summary.readOnly = note.readOnly = false;
      status.textContent = '';
      if (panel.open) title.focus();
    } catch {
      status.textContent = label('No se pudo cargar. Abre de nuevo para reintentar.', 'Could not load. Reopen to retry.');
    } finally {
      loading = false;
      save.disabled = !current;
    }
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = label('Guardando…', 'Saving…');
    try {
      const inputs = { title, summary, working_note: note };
      const values = Object.fromEntries(Object.entries(inputs).map(([field, input]) => [field, input.value]));
      const changes = Object.fromEntries(Object.entries(values).filter(([field, value]) => value !== (current[field] ?? '')));
      current = await call('darwin_edit_source', { source_id: sourceId, ...changes });
      for (const [field, input] of Object.entries(inputs)) {
        if (input.value === values[field]) input.value = current[field] ?? '';
      }
      if ('title' in changes || 'summary' in changes) {
        if (state.selected === sourceId) await openDetail(sourceId, { preserveDrafts: true });
        void loadHistory();
        toast(label('Hallazgo actualizado.', 'Discovery updated.'));
      } else {
        status.textContent = label('Nota guardada.', 'Note saved.');
      }
    } catch {
      status.textContent = label('No se pudo guardar. Puedes reintentar.', 'Could not save. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  return panel;
}
