export function makeAddressCopy(value, caption, fieldLabel) {
  const panel = document.createElement('span');
  panel.className = 'source-brief';
  const copy = document.createElement('button');
  copy.className = 'btn small';
  copy.type = 'button';
  copy.textContent = caption;
  const address = document.createElement('input');
  address.className = 'discovery-address';
  address.setAttribute('aria-label', fieldLabel);
  address.readOnly = true;
  address.hidden = true;
  address.value = value;
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  panel.append(copy, status, address);

  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(address.value);
      address.hidden = true;
      status.textContent = label('Dirección copiada.', 'Address copied.');
    } catch {
      address.hidden = false;
      address.focus();
      address.select();
      status.textContent = label('Dirección seleccionada para copiar.', 'Address selected for copying.');
    }
  });
  return panel;
}

export function makeSourceBrief(sourceId) {
  return makeMarkdownBrief('darwin_discovery_brief', { source_id: sourceId }, label('Copiar ficha Markdown', 'Copy Markdown brief'));
}

export function makeMarkdownBrief(tool, args, caption) {
  const panel = document.createElement('span');
  panel.className = 'source-brief';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small';
  button.textContent = caption;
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
      const { markdown } = await call(tool, { ...args, language: label('es', 'en') });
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
