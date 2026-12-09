const detail = document.getElementById('detail');

function showDiscoveryActions() {
  const heading = detail.querySelector('h2');
  const sourceId = state.selected;
  if (!heading || !sourceId || detail.querySelector('[data-discovery-actions]')) return;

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
      status.textContent = result.status === 'queued'
        ? label('Pendiente de envío. Puedes reintentar.', 'Queued. You can retry.')
        : label('Publicado en la memoria central.', 'Published to central memory.');
    } catch (error) {
      status.textContent = label('No se pudo publicar.', 'Could not publish.');
    } finally {
      publish.disabled = false;
    }
  });
  actions.append(publish, status);
  const titleRow = heading.closest('.detail-heading') || heading;
  titleRow.after(actions);
}

if (detail) {
  new MutationObserver(showDiscoveryActions).observe(detail, { childList: true });
  showDiscoveryActions();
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
