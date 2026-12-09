const inbox = document.getElementById('inbox');

if (inbox) inbox.addEventListener('click', async event => {
  const button = event.target.closest('button[data-link]');
  if (!button) return;
  event.preventDefault();
  // Keep the existing inbox cards and replace their manual-add dispatch.
  event.stopPropagation();
  const captureId = Number(button.dataset.link);
  const reference = button.parentElement.querySelector('[data-cap]').value.trim();
  const originalLabel = button.textContent;
  button.textContent = label('Vinculando captura…', 'Linking capture…');
  button.disabled = true;
  try {
    const result = await call('darwin_promote_capture', { capture_id: captureId, reference });
    void loadInbox();
    show('history');
    if (await openDetail(result.sources[0].source.id)) document.getElementById('detail').focus();
  } catch (error) {
    fail(error);
  } finally {
    button.textContent = originalLabel;
    button.disabled = false;
  }
}, { capture: true });
