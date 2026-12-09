import '/api/family/uri-links.js';

export function makeSourceReferences(sourceId, sourceTitle) {
  const panel = document.createElement('details');
  panel.className = 'source-references';
  panel.dataset.sourceId = sourceId;
  const heading = document.createElement('summary');
  heading.textContent = label('Referencias de familia', 'Family references');
  const list = document.createElement('hoard-links');
  list.setAttribute('describe', 'false');
  list.setAttribute('fallback', 'tab');
  const form = document.createElement('form');
  form.className = 'inline-form';
  const address = document.createElement('input');
  address.placeholder = label('Dirección de familia', 'Family address');
  address.setAttribute('aria-label', address.placeholder);
  const title = document.createElement('input');
  title.placeholder = label('Nombre opcional', 'Optional name');
  title.setAttribute('aria-label', title.placeholder);
  const add = document.createElement('button');
  add.type = 'submit';
  add.className = 'btn small';
  add.textContent = label('Añadir referencia', 'Add reference');
  add.disabled = true;
  const status = document.createElement('p');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  const search = document.createElement('button');
  search.type = 'button';
  search.className = 'btn small';
  search.textContent = label('Buscar referencias', 'Search for references');
  search.addEventListener('click', async () => {
    const { openReferenceSearch } = await import('/family-search.js');
    openReferenceSearch(sourceId, sourceTitle);
  });
  form.append(address, title, add, search);
  panel.append(heading, list, form, status);
  let loaded = false;
  let pending = false;

  function render(references) {
    list.replaceChildren(...references.map(reference => {
      const row = document.createElement('div');
      row.className = 'inline-form source-reference';
      const link = document.createElement('a');
      link.href = reference.address;
      link.textContent = reference.title || reference.address;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'btn small';
      remove.textContent = label('Quitar de la ficha', 'Remove from discovery');
      remove.addEventListener('click', async () => {
        if (await request({ address: reference.address, remove: true },
          label('Referencia retirada de la ficha.', 'Reference removed from discovery.'))) address.focus();
      });
      const publish = makeReferencePublisher(sourceId, reference.address);
      row.append(link, publish, remove);
      return row;
    }));
  }

  async function request(args, message) {
    if (pending) return false;
    pending = add.disabled = true;
    address.readOnly = title.readOnly = true;
    status.textContent = args.address
      ? label('Guardando…', 'Saving…')
      : label('Cargando referencias…', 'Loading references…');
    try {
      const { references } = await call('darwin_source_references', { source_id: sourceId, ...args });
      loaded = true;
      render(references);
      status.textContent = message || (references.length ? '' : label('Aún no hay referencias.', 'No references yet.'));
      return true;
    } catch {
      status.textContent = args.address
        ? label('No se pudo guardar. Comprueba la dirección y reintenta.', 'Could not save. Check the address and retry.')
        : label('No se pudieron cargar las referencias. Vuelve a abrir la sección.', 'Could not load references. Reopen this section.');
      return false;
    } finally {
      pending = false;
      add.disabled = !loaded;
      address.readOnly = title.readOnly = false;
    }
  }

  panel.addEventListener('references-updated', event => {
    if (!pending) {
      loaded = true;
      add.disabled = false;
      status.textContent = '';
      render(event.detail);
    }
  });
  panel.addEventListener('toggle', () => {
    if (panel.open) void request({});
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const value = address.value.trim();
    if (!value) {
      address.focus();
      return;
    }
    if (await request({ address: value, title: title.value }, label('Referencia guardada.', 'Reference saved.'))) {
      form.reset();
      address.focus();
    }
  });
  return panel;
}


function makeReferencePublisher(sourceId, address) {
  const panel = document.createElement('span');
  panel.className = 'inline-form';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small';
  button.textContent = label('Publicar vínculo', 'Publish relation');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  const messages = {
    linked: label('Vínculo publicado.', 'Relation published.'),
    queued: label('Vínculo pendiente de envío.', 'Relation queued.'),
    source_queued: label('Ficha pendiente de envío. Reintenta el vínculo.', 'Discovery queued. Retry the relation.'),
    failed: label('La memoria no guardó el vínculo. Puedes reintentar.', 'Central memory did not save the relation. You can retry.'),
  };
  button.addEventListener('click', async () => {
    button.disabled = true;
    status.textContent = label('Publicando vínculo…', 'Publishing relation…');
    try {
      const result = await call('darwin_publish_reference', { source_id: sourceId, address });
      status.textContent = messages[result.status];
    } catch {
      status.textContent = messages.failed;
    } finally {
      button.disabled = false;
    }
  });
  panel.append(button, status);
  return panel;
}
