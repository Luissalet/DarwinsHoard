import { makeSourceBrief } from '/source-brief.js';
import { makeSourceReferences } from '/source-references.js';
import { makeSourceEditor } from '/source-editor.js';
import { rememberDiscovery } from '/recent-discovery.js';

import { makeHypotheses, mountHypothesisArrival } from '/hypotheses.js';

mountHypothesisArrival();

const detail = document.getElementById('detail');

function showDiscoveryActions() {
  const heading = detail.querySelector('h2');
  const sourceId = state.selected;
  if (!heading || !sourceId || detail.querySelector('[data-discovery-actions]')) return;
  rememberDiscovery(sourceId, heading);

  const actions = document.createElement('div');
  actions.className = 'inline-form';
  actions.dataset.discoveryActions = '';
  const publish = document.createElement('button');
  publish.className = 'btn small';
  publish.type = 'button';
  publish.textContent = label('Publicar en la memoria', 'Publish to central memory');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  publish.addEventListener('click', async () => {
    publish.disabled = true;
    status.textContent = label('Publicando…', 'Publishing…');
    try {
      const result = await call('darwin_publish_source', { source_id: sourceId });
      if (result.status === 'queued') {
        status.textContent = label('Pendiente de envío. Puedes reintentar.', 'Queued. You can retry.');
      } else {
        const messages = {
          linked: label('Publicado y vinculado al origen.', 'Published and linked to the original.'),
          queued: label('Publicado. Vínculo pendiente de envío.', 'Published. Link queued.'),
          failed: label('Publicado. No se pudo vincular el origen.', 'Published. Could not link the original.'),
        };
        status.textContent = messages[result.relation] || label('Publicado en la memoria central.', 'Published to central memory.');
      }
    } catch (error) {
      status.textContent = label('No se pudo publicar.', 'Could not publish.');
    } finally {
      publish.disabled = false;
    }
  });
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'btn small';
  copy.textContent = label('Copiar dirección', 'Copy address');
  const address = document.createElement('input');
  address.className = 'discovery-address';
  address.setAttribute('aria-label', label('Dirección del hallazgo', 'Discovery address'));
  address.readOnly = true;
  address.hidden = true;
  address.value = `hoard://darwin/source/${sourceId}`;
  const copied = document.createElement('span');
  copied.className = 'meta';
  copied.setAttribute('role', 'status');
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(address.value);
      address.hidden = true;
      copied.textContent = label('Dirección copiada.', 'Address copied.');
    } catch {
      address.hidden = false;
      address.focus();
      address.select();
      copied.textContent = label('Dirección seleccionada para copiar.', 'Address selected for copying.');
    }
  });
  actions.append(makeBackButton(sourceId), makePinButton(sourceId, heading), publish, copy, makeSourceBrief(sourceId), address, status, copied);
  if (detail.querySelector('.kv a[href^="http"]')) actions.append(makeReadingAction(sourceId));
  const titleRow = heading.closest('.detail-heading') || heading;
  titleRow.after(actions, makeSourceEditor(sourceId), makeSourceReferences(sourceId, heading.textContent.trim().replace(/^📌 /, '')));
  detail.querySelector('.discovery-hypotheses')?.remove();
  detail.append(makeHypotheses(sourceId));
}

function makeReadingAction(sourceId) {
  const panel = document.createElement('span');
  panel.className = 'discovery-reading';
  const save = document.createElement('button');
  save.type = 'button';
  save.className = 'btn small';
  save.textContent = label('Guardar para leer', 'Save for later');
  const links = document.createElement('hoard-links');
  links.setAttribute('describe', 'false');
  links.setAttribute('fallback', 'tab');
  const status = document.createElement('span');
  status.className = 'meta';
  status.setAttribute('role', 'status');
  panel.append(save, links, status);
  save.addEventListener('click', async () => {
    save.disabled = true;
    status.textContent = label('Guardando en la biblioteca…', 'Saving to the reading library…');
    try {
      const result = await call('darwin_save_source_for_reading', { source_id: sourceId });
      const link = document.createElement('a');
      link.className = 'btn small';
      link.href = result.address;
      link.textContent = label('Abrir en la biblioteca', 'Open in reading library');
      links.replaceChildren(link);
      const references = detail.querySelector(`.source-references[data-source-id="${sourceId}"]`);
      references?.dispatchEvent(new CustomEvent('references-updated', { detail: result.references }));
      const receipt = result.existing ? label('Ya estaba guardado.', 'Already saved.') : label('Enlace guardado.', 'Link saved.');
      const fetchStatus = {
        pending: label('Lectura en preparación.', 'Reading copy in progress.'),
        failed: label('La biblioteca no pudo extraer el contenido.', 'The library could not fetch the content.'),
      };
      status.textContent = [receipt, fetchStatus[result.fetch_status]].filter(Boolean).join(' ');
    } catch {
      status.textContent = label('No se pudo guardar en la biblioteca. Puedes reintentar.', 'Could not save to the reading library. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  return panel;
}

function makeBackButton(sourceId) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small discovery-back';
  button.textContent = label('Volver a resultados', 'Back to results');
  button.addEventListener('click', () => {
    const row = document.querySelector(`#list tr[data-id="${sourceId}"] .discovery-link`);
    const target = row || document.getElementById('f-q');
    target.scrollIntoView({ block: 'center', inline: 'nearest' });
    target.focus({ preventScroll: true });
  });
  return button;
}

function makePinButton(sourceId, heading) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn small';
  let pinned = false;
  function paint(value) {
    pinned = value;
    button.textContent = value ? label('Desfijar', 'Unpin') : label('Fijar', 'Pin');
    button.setAttribute('aria-pressed', String(value));
  }

  paint(false);
  button.disabled = true;
  call('darwin_pin_source', { source_id: sourceId })
    .then(({ pinned }) => paint(pinned))
    .catch(fail)
    .finally(() => { button.disabled = false; });
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      const result = await call('darwin_pin_source', { source_id: sourceId, pinned: !pinned });
      if (result.pinned !== pinned) {
        setPinMarker(heading, result.pinned);
        if (document.getElementById('f-pinned').checked) {
          void loadHistory();
        } else {
          const row = document.querySelector(`#list tr[data-id="${sourceId}"] .discovery-link`);
          setPinMarker(row, result.pinned);
        }
      }
      paint(result.pinned);
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function setPinMarker(element, pinned) {
  if (!element) return;
  if (pinned) element.prepend('📌 ');
  else if (element.firstChild?.nodeType === Node.TEXT_NODE) {
    element.firstChild.data = element.firstChild.data.replace(/^📌 /, '');
  }
}

const executionStatuses = {
  open: label('Abierta', 'Open'),
  claimed: label('Reclamada', 'Claimed'),
  in_progress: label('En curso', 'In progress'),
  review: label('En revisión', 'In review'),
  changes: label('Cambios solicitados', 'Changes requested'),
  approved: label('Aprobada', 'Approved'),
  blocked: label('Bloqueada', 'Blocked'),
  done: label('Terminada', 'Done'),
  dropped: label('Descartada', 'Dropped'),
};

function showExecutionActions() {
  for (const discussion of detail.querySelectorAll('[data-debate]')) {
    if (discussion.parentElement.querySelector('[data-execution-actions]')) continue;
    const actions = document.createElement('div');
    actions.dataset.executionActions = '';
    actions.className = 'inline-form';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn small';
    button.textContent = label('Tarea de ejecución', 'Execution task');
    const status = document.createElement('span');
    status.className = 'meta';
    status.setAttribute('role', 'status');
    let link;
    button.addEventListener('click', async () => {
      button.disabled = true;
      status.textContent = label('Consultando la tarea…', 'Checking the task…');
      try {
        const task = await call('darwin_create_execution_task', { proposal_id: Number(discussion.dataset.debate), with_status: true });
        if (!link) {
          link = document.createElement('a');
          link.className = 'btn small';
          link.target = '_blank';
          link.rel = 'noopener';
          button.before(link);
          button.textContent = label('Actualizar estado', 'Refresh status');
        }
        link.href = task.url;
        link.textContent = label(`Abrir tarea #${task.id}`, `Open task #${task.id}`);
        const taskStatus = executionStatuses[task.status] || task.status || label('Estado no disponible', 'Status unavailable');
        status.textContent = `${task.space} · ${taskStatus}`;
      } catch {
        status.textContent = label('No se pudo obtener la tarea. Reintentar.', 'Could not get the task. Try again.');
      } finally {
        button.disabled = false;
      }
    });
    actions.append(button, status);
    discussion.after(actions);
  }
}

if (detail) {
  const update = () => {
    showDiscoveryActions();
    showExecutionActions();
  };
  new MutationObserver(update).observe(detail, { childList: true });
  update();
}

const quickAdd = document.getElementById('quick-add');
const captureText = document.getElementById('add-full');

function openCapture() {
  quickAdd.requestSubmit();
  captureText.focus();
}

if (quickAdd && captureText && !EMBED) {
  const styles = document.createElement('link');
  styles.rel = 'stylesheet';
  styles.href = '/discovery-actions.css';
  document.head.append(styles);

  const mobileAdd = document.createElement('button');
  mobileAdd.type = 'button';
  mobileAdd.className = 'btn primary mobile-discovery-add';
  mobileAdd.textContent = label('Añadir', 'Add');
  mobileAdd.setAttribute('aria-haspopup', 'dialog');
  mobileAdd.setAttribute('aria-controls', 'add-dialog');
  mobileAdd.addEventListener('click', openCapture);
  const narrow = matchMedia('(max-width: 1000px)');
  const showMobileAdd = () => { mobileAdd.hidden = !narrow.matches; };
  narrow.addEventListener('change', showMobileAdd);
  showMobileAdd();
  document.querySelector('.top .brand').after(mobileAdd);

  const incoming = new URL(location.href);
  const reference = incoming.searchParams.get('capture');
  if (reference?.trim()) {
    document.getElementById('add-text').value = reference;
    openCapture();
    incoming.searchParams.delete('capture');
    history.replaceState(history.state, '', incoming);
  }
}

void import('/family-search.js');
void import('/inbox-actions.js');
void import('/history-link.js');
