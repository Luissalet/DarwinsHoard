export function makeSourceBrief(sourceId) {
  const panel = document.createElement('span');
  panel.className = 'source-brief';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small';
  button.textContent = label('Copiar ficha Markdown', 'Copy Markdown brief');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  const fallback = document.createElement('textarea');
  fallback.className = 'discovery-address';
  fallback.setAttribute('aria-label', label('Ficha Markdown', 'Markdown brief'));
  fallback.rows = 5;
  fallback.readOnly = true;
  fallback.hidden = true;
  panel.append(button, status, fallback);

  button.addEventListener('click', async () => {
    button.disabled = true;
    fallback.hidden = true;
    status.textContent = label('Preparando ficha…', 'Preparing brief…');
    try {
      const { markdown } = await call('darwin_discovery_brief', { source_id: sourceId, language: label('es', 'en') });
      try {
        await navigator.clipboard.writeText(markdown);
        status.textContent = label('Ficha copiada.', 'Brief copied.');
      } catch {
        fallback.value = markdown;
        fallback.hidden = false;
        fallback.focus();
        fallback.select();
        status.textContent = label('Ficha seleccionada para copiar.', 'Brief selected for copying.');
      }
    } catch {
      status.textContent = label('No se pudo preparar la ficha. Puedes reintentar.', 'Could not prepare the brief. You can retry.');
    } finally {
      button.disabled = false;
    }
  });
  return panel;
}
