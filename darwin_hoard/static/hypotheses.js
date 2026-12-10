import '/api/family/uri-links.js';
import { agoraTaskStatus } from '/agora-task-status.js';
import { makeAddressCopy, makeMarkdownBrief } from '/source-brief.js';

function element(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}

function statusLine() {
  const line = element('p');
  line.className = 'meta';
  line.setAttribute('role', 'status');
  return line;
}

function button(text, type = 'button') {
  const control = element('button', text);
  control.className = 'btn small';
  control.type = type;
  return control;
}

function field(parent, caption, tag = 'input') {
  const wrapper = element('label', caption);
  const control = element(tag);
  control.required = true;
  if (tag === 'textarea') control.rows = 2;
  wrapper.append(control);
  parent.append(wrapper);
  return control;
}

function address(ref) {
  return ref.locator ? ref.uri + '#' + encodeURIComponent(ref.locator) : ref.uri;
}

function asRef(value, revision) {
  const [uri, locator] = value.trim().split(/#(.*)/s, 2);
  return { uri, revision: revision.trim(), ...(locator ? { locator: decodeURIComponent(locator) } : {}) };
}

function itemURL(item) {
  return '/?item=idea:' + item.idea_id + '#history';
}

function stepsURL(ideaId, stepId) {
  const params = new URLSearchParams({ hypothesis_steps: ideaId });
  if (stepId !== undefined) params.set('step', stepId);
  return '/?' + params + '#history';
}

function familyLink(ref, title) {
  const links = element('hoard-links');
  links.setAttribute('describe', 'false');
  links.setAttribute('fallback', 'tab');
  const link = element('a', title || address(ref));
  if (ref.uri.startsWith('hoard://')) link.href = address(ref);
  links.append(link);
  return links;
}

function showQuote(quote) {
  const row = element('li');
  row.append(element('blockquote', quote.excerpt), familyLink(quote.source),
    element('span', label(' · Revisión ', ' · Revision ') + quote.source.revision));
  return row;
}

function attribution(ref) {
  const origin = element('p', label('Aportada desde ', 'Received from '));
  origin.append(familyLink(ref), element('span', label(' · Revisión ', ' · Revision ') + ref.revision));
  return origin;
}

function card(item) {
  const view = element('article');
  view.className = 'item hypothesis-card';
  view.dataset.hypothesisId = item.idea_id;
  const heading = element('h3', item.derivation === 'revision'
    ? label('Hipótesis revisada', 'Revised hypothesis') : label('Hipótesis inicial', 'Original hypothesis'));
  const truth = element('p', item.claim);
  const citations = element('ol');
  citations.append(...item.evidence.map(showQuote));
  const open = element('a', label('Abrir hipótesis', 'Open hypothesis'));
  open.href = itemURL(item);
  view.append(heading, truth);
  if (item.origin) view.append(attribution(item.origin));
  if (item.derived_from) {
    const parent = element('p');
    const original = element('a', item.derivation === 'revision'
      ? label('Hipótesis anterior', 'Previous hypothesis') : label('Hipótesis de partida', 'Starting hypothesis'));
    const previousId = item.derived_from.uri.split('/').at(-1);
    original.href = itemURL({ idea_id: previousId });
    parent.append(original, element('span', label(' · Revisión ', ' · Revision ') + item.derived_from.revision));
    view.append(parent);
    if (item.source_step) {
      const basis = element('p');
      showStepOrigin(basis, item.source_step);
      const step = element('a', label('Abrir paso de origen', 'Open source step'));
      step.href = stepsURL(previousId, item.source_step.id);
      basis.append(' · ', step);
      if (item.source_step.evidence) {
        const { source } = item.source_step.evidence;
        basis.append(' · ', familyLink(source, label('Abrir pasaje de origen', 'Open source passage')),
          element('span', label(' · Revisión ', ' · Revision ') + source.revision));
      }
      view.append(basis);
    }
  }
  view.append(element('h4', label('Pasajes citados', 'Quoted passages')), citations);
  const history = item.derivation === 'revision' ? contrastHistory(item.idea_id) : null;
  if (history) view.append(revisionComparison(item.idea_id), history.panel);
  const verdicts = element('section');
  verdicts.className = 'hypothesis-verdicts';
  const revisions = revisionHistory(item.idea_id);
  const editing = revisionForm(item, revisions.refresh);
  const updateVerdicts = values => drawVerdicts(verdicts, values, editing.useProof);
  updateVerdicts(item.verdicts);
  const copy = makeMarkdownBrief('darwin_hypothesis_brief', { idea_id: item.idea_id },
    label('Copiar hipótesis Markdown', 'Copy hypothesis as Markdown'));
  const actions = element('div');
  actions.className = 'inline-form';
  const share = makeAddressCopy(new URL(itemURL(item), location.href).href,
    label('Copiar enlace de hipótesis', 'Copy hypothesis link'), label('Enlace directo a la hipótesis', 'Direct hypothesis link'));
  actions.append(open, share, copy, publishHypothesis(item));
  if (history) actions.append(publishMemoryLink('darwin_publish_revision_link', { idea_id: item.idea_id },
    label('Publicar vínculo con la hipótesis anterior', 'Publish link to the previous hypothesis')));
  const alternatives = comparison(item.idea_id);
  const refresh = () => {
    void alternatives.refresh();
    void history?.refresh();
  };
  view.append(verdicts, actions, workingNote(item), nextSteps(item.idea_id, item.evidence, editing.useStep), memoryLinks(item.idea_id),
    editing.panel, revisions.panel, variantForm(item.idea_id), alternatives.panel,
    caseAction(item, updateVerdicts, refresh));
  return view;
}

function workingNote(item) {
  const panel = element('details');
  panel.className = 'hypothesis-working-note';
  const form = element('form');
  form.className = 'hypothesis-form';
  const note = field(form, label('Nota de trabajo', 'Working note'), 'textarea');
  note.required = false;
  note.rows = 4;
  note.value = item.working_note || '';
  const save = button(label('Guardar nota', 'Save note'), 'submit');
  const status = statusLine();
  form.append(save, status);
  panel.append(element('summary', label('Nota de trabajo', 'Working note')), form);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    const submitted = note.value;
    status.textContent = label('Guardando nota…', 'Saving note…');
    try {
      const updated = await call('darwin_save_hypothesis_note', { idea_id: item.idea_id, working_note: submitted });
      if (note.value === submitted) note.value = updated.working_note;
      status.textContent = updated.working_note ? label('Nota guardada.', 'Note saved.') : label('Nota retirada.', 'Note removed.');
    } catch {
      status.textContent = label('No se pudo guardar la nota. Puedes reintentar.', 'Could not save the note. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  return panel;
}

function nextSteps(ideaId, quotes, onRevise) {
  const panel = element('details');
  panel.className = 'hypothesis-steps';
  const form = element('form');
  form.className = 'inline-form';
  const title = field(form, label('Nuevo paso', 'New step'));
  const add = button(label('Añadir paso', 'Add step'), 'submit');
  const filters = element('div');
  filters.hidden = true;
  const filter = field(filters, label('Mostrar pasos', 'Show steps'), 'select');
  filter.required = false;
  filter.add(new Option(label('Todos los pasos', 'All steps'), 'all'));
  filter.add(new Option(label('Pendientes', 'Pending'), 'pending'));
  filter.add(new Option(label('Hechos', 'Completed'), 'done'));
  const list = element('ul');
  const filterStatus = statusLine();
  const result = statusLine();
  const status = statusLine();
  form.append(add);
  const retry = button(label('Reintentar pasos', 'Retry steps'));
  retry.hidden = true;
  panel.append(element('summary', label('Próximos pasos', 'Next steps')), form, result, filters, list, filterStatus, status, retry);
  let request = 0;

  async function load() {
    if (!panel.open) return;
    const pending = ++request;
    retry.disabled = true;
    status.textContent = label('Cargando próximos pasos…', 'Loading next steps…');
    try {
      const { items } = await call('darwin_hypothesis_steps', { idea_id: ideaId });
      if (request !== pending) return;
      list.replaceChildren(...items.map(stepRow));
      applyFilter();
      if (document.activeElement === retry) title.focus();
      retry.hidden = true;
      status.textContent = items.length ? '' : label('Aún no hay próximos pasos.', 'No next steps yet.');
      focusStep();
    } catch {
      if (request !== pending) return;
      status.textContent = label('No se pudieron cargar los pasos.', 'Could not load the steps.');
      retry.hidden = false;
    } finally {
      if (request === pending) retry.disabled = false;
    }
  }

  function applyFilter() {
    const value = filter.value;
    let visible = 0;
    for (const row of list.children) {
      row.hidden = value !== 'all' && (value === 'done') !== (row.dataset.completed === 'true');
      if (!row.hidden) visible++;
    }
    filters.hidden = !list.childElementCount;
    filterStatus.textContent = filters.hidden || visible ? '' : value === 'pending'
      ? label('No hay pasos pendientes.', 'No pending steps.')
      : label('Aún no hay pasos hechos.', 'No completed steps yet.');
  }

  function showStepState(row, done, restoreFocus) {
    row.dataset.completed = String(done);
    applyFilter();
    if (row.hidden && restoreFocus) filter.focus();
  }

  function focusStep() {
    const target = panel.dataset.stepArrival;
    if (!target || !panel.open) return;
    delete panel.dataset.stepArrival;
    const row = Array.from(list.children).find(entry => entry.dataset.stepId === target);
    if (!row) {
      status.textContent = label('No se encuentra este paso.', 'This step could not be found.');
      title.focus();
      return;
    }
    if (row.hidden) {
      filter.value = 'all';
      applyFilter();
    }
    row.id = 'hypothesis-step-arrival';
    row.tabIndex = -1;
    markItem(row.id);
  }

  function stepRow(item) {
    const row = element('li');
    row.dataset.stepId = item.id;
    row.dataset.completed = String(item.done);
    const caption = element('label');
    const done = element('input');
    done.type = 'checkbox';
    done.checked = item.done;
    const text = element('span', item.title);
    caption.append(done, ' ', text);
    const send = item.task ? null : sendStep(item, done);
    const outcome = element('p');
    const outcomeText = element('span');
    outcomeText.style.whiteSpace = 'pre-wrap';
    outcomeText.style.overflowWrap = 'anywhere';
    outcome.append(element('strong', label('Resultado del paso', 'Step outcome')), ' · ', outcomeText);
    const proof = element('p');
    const revise = button(label('Revisar a partir del paso', 'Revise from this step'));
    revise.addEventListener('click', () => onRevise(item, quotes[item.quote_index]));
    const share = makeAddressCopy(new URL(stepsURL(ideaId, item.id), location.href).href,
      label('Copiar enlace al paso', 'Copy step link'), label('Enlace directo al paso', 'Direct step link'));
    row.append(caption, ' ', editStep(item, text, send, showDetails), ' ', send || taskControls(item, done),
      ' ', share, ' ', revise, outcome, proof);
    showDetails();

    function showDetails() {
      outcomeText.textContent = item.outcome || '';
      outcome.hidden = !item.outcome;
      revise.hidden = !item.outcome;
      const quote = quotes[item.quote_index];
      proof.hidden = !quote;
      proof.replaceChildren();
      if (quote) {
        const excerpt = element('q', quote.excerpt);
        excerpt.style.overflowWrap = 'anywhere';
        proof.append(familyLink(quote.source, label('Abrir pasaje del paso', 'Open step passage')),
          element('span', label(' · Revisión ', ' · Revision ') + quote.source.revision + ' · '), excerpt);
      }
    }
    done.addEventListener('change', async () => {
      const restoreFocus = document.activeElement === done;
      done.disabled = true;
      const checked = done.checked;
      try {
        await call('darwin_set_hypothesis_step_state', { idea_id: ideaId, step_id: item.id, done: checked });
        result.textContent = checked ? label('Paso hecho.', 'Step completed.') : label('Paso pendiente.', 'Step reopened.');
        showStepState(row, checked, restoreFocus);
      } catch {
        done.checked = !checked;
        result.textContent = label('No se pudo actualizar el paso. Puedes reintentar.', 'Could not update the step. You can retry.');
      } finally {
        done.disabled = false;
      }
    });
    return row;
  }

  function editStep(item, text, send, showDetails) {
    const controls = document.createDocumentFragment();
    const editor = element('div');
    const edit = button(label('Editar paso', 'Edit step'));
    const form = element('form');
    form.className = 'inline-form';
    const input = field(form, label('Texto del paso', 'Step text'));
    const outcome = field(form, label('Resultado del paso', 'Step outcome'), 'textarea');
    outcome.required = false;
    const passage = field(form, label('Pasaje del paso', 'Step passage'), 'select');
    passage.required = false;
    passage.style.maxInlineSize = '13rem';
    passage.add(new Option(label('Sin pasaje', 'No passage'), ''));
    quotes.forEach((quote, index) => {
      const excerpt = quote.excerpt.replace(/\s+/g, ' ');
      passage.add(new Option((index + 1) + ' · ' + excerpt, String(index)));
    });
    const save = button(label('Guardar paso', 'Save step'), 'submit');
    const cancel = button(label('Cancelar', 'Cancel'));
    form.append(save, cancel);
    editor.hidden = true;
    editor.append(form);
    controls.append(edit, editor);

    function close() {
      editor.hidden = true;
      edit.hidden = false;
      edit.focus();
    }

    edit.addEventListener('click', () => {
      input.value = text.textContent;
      outcome.value = item.outcome || '';
      passage.value = item.quote_index ?? '';
      editor.hidden = false;
      edit.hidden = true;
      input.focus();
    });
    cancel.addEventListener('click', close);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      save.disabled = cancel.disabled = true;
      result.textContent = label('Guardando paso…', 'Saving step…');
      try {
        const args = { idea_id: ideaId, step_id: item.id, title: input.value };
        if (outcome.value !== (item.outcome || '')) args.outcome = outcome.value;
        if (passage.value !== String(item.quote_index ?? '')) {
          args.quote_index = passage.value === '' ? null : Number(passage.value);
        }
        const saved = await call('darwin_edit_hypothesis_step', args);
        item.title = saved.title;
        item.outcome = saved.outcome;
        item.quote_index = saved.quote_index;
        showDetails();
        text.textContent = saved.title;
        send?.setAttribute('aria-label', sendLabel(saved.title));
        close();
        result.textContent = label('Paso actualizado.', 'Step updated.');
      } catch {
        result.textContent = label('No se pudo guardar el paso. Puedes revisar el texto y reintentar.',
          'Could not save the step. Check the text and retry.');
      } finally {
        save.disabled = cancel.disabled = false;
      }
    });
    return controls;
  }

  function taskControls(item, done) {
    const group = element('span');
    const task = item.task;
    const link = element('a', label('Abrir tarea #' + task.id, 'Open task #' + task.id));
    link.href = task.url;
    link.target = '_blank';
    link.rel = 'noopener';
    const current = element('span', task.status ? agoraTaskStatus(task.status) : '');
    current.className = 'meta';
    const refresh = button(label('Actualizar tarea', 'Refresh task'));
    group.append(link, ' ', current, ' ', refresh);
    refresh.addEventListener('click', async () => {
      if (done.disabled) return;
      const restoreFocus = document.activeElement === refresh;
      refresh.disabled = done.disabled = true;
      result.textContent = label('Consultando tarea…', 'Checking task…');
      try {
        const updated = await call('darwin_refresh_hypothesis_step_task', { idea_id: ideaId, step_id: item.id });
        item.task = updated.task;
        current.textContent = agoraTaskStatus(updated.task.status);
        result.textContent = updated.done && !done.checked
          ? label('La tarea ha terminado. Paso hecho.', 'Task closed. Step completed.')
          : label('Estado de la tarea actualizado.', 'Task status updated.');
        done.checked = updated.done;
        showStepState(done.closest('li'), updated.done, restoreFocus);
      } catch {
        result.textContent = label('No se pudo consultar la tarea. Puedes reintentar.', 'Could not check the task. You can retry.');
      } finally {
        refresh.disabled = done.disabled = false;
      }
    });
    return group;
  }

  function sendLabel(title) {
    return label('Enviar al Ágora ' + title, 'Send to Agora ' + title);
  }

  function sendStep(item, done) {
    const send = button(label('Enviar al Ágora', 'Send to Agora'));
    send.setAttribute('aria-label', sendLabel(item.title));
    send.addEventListener('click', async () => {
      send.disabled = true;
      result.textContent = label('Abriendo tarea…', 'Opening task…');
      try {
        const task = await call('darwin_send_hypothesis_step_to_agora', { idea_id: ideaId, step_id: item.id });
        item.task = task;
        const group = taskControls(item, done);
        send.replaceWith(group);
        group.querySelector('a').focus();
        result.textContent = label('Tarea enlazada al paso.', 'Task linked to the step.');
      } catch {
        result.textContent = label('No se pudo enviar el paso. Puedes reintentar.', 'Could not send the step. You can retry.');
      } finally {
        send.disabled = false;
      }
    });
    return send;
  }

  panel.addEventListener('toggle', load);
  retry.addEventListener('click', load);
  filter.addEventListener('change', applyFilter);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    add.disabled = true;
    const submitted = title.value;
    result.textContent = label('Guardando paso…', 'Saving step…');
    try {
      await call('darwin_add_hypothesis_step', { idea_id: ideaId, title: submitted });
      if (title.value === submitted) title.value = '';
      result.textContent = label('Paso añadido a la hipótesis.', 'Step added to the hypothesis.');
      void load();
    } catch {
      result.textContent = label('No se pudo guardar el paso. Puedes reintentar.', 'Could not save the step. You can retry.');
    } finally {
      add.disabled = false;
    }
  });
  return panel;
}

function memoryLinks(ideaId) {
  const panel = element('details');
  const status = statusLine();
  const list = element('ul');
  const retry = button(label('Reintentar vínculos', 'Retry links'));
  retry.hidden = true;
  panel.append(element('summary', label('Vínculos en la memoria', 'Links in central memory')), status, retry, list);

  async function load() {
    if (!panel.open) return;
    retry.disabled = true;
    status.textContent = label('Cargando vínculos…', 'Loading links…');
    try {
      const { items } = await call('darwin_hypothesis_links', { idea_id: ideaId });
      list.replaceChildren(...items.map(item => {
        const row = element('li');
        row.append(familyLink(item, item.title));
        if (item.relation === 'revises') {
          const caption = item.direction === 'outgoing'
            ? label('Hipótesis anterior', 'Previous hypothesis')
            : label('Revisión de esta hipótesis', 'Revision of this hypothesis');
          row.append(element('span', ' · ' + caption));
        }
        return row;
      }));
      status.textContent = items.length ? '' : label('Aún no hay vínculos publicados.', 'No published links yet.');
      if (document.activeElement === retry) panel.querySelector('summary').focus();
      retry.hidden = true;
    } catch {
      status.textContent = label('No se pudieron cargar los vínculos.', 'Could not load links.');
      retry.hidden = false;
    } finally {
      retry.disabled = false;
    }
  }

  panel.addEventListener('toggle', load);
  retry.addEventListener('click', load);
  return panel;
}

function publishHypothesis(item) {
  const panel = element('span');
  panel.className = 'source-brief';
  const hasOutcome = !!item.source_step?.outcome;
  const publish = button(hasOutcome
    ? label('Publicar revisión y resultado en la memoria', 'Publish revision and outcome to central memory')
    : label('Publicar hipótesis en la memoria', 'Publish hypothesis to central memory'));
  const status = statusLine();
  panel.append(publish, status);
  publish.addEventListener('click', async () => {
    publish.disabled = true;
    status.textContent = label('Publicando hipótesis…', 'Publishing hypothesis…');
    try {
      const result = await call('darwin_publish_hypothesis', { idea_id: item.idea_id });
      const published = hasOutcome
        ? label('Revisión y resultado publicados en la memoria.', 'Revision and outcome published to central memory.')
        : label('Hipótesis publicada en la memoria.', 'Hypothesis published to central memory.');
      status.textContent = result.status === 'published' ? published
        : label('Publicación en cola. Puedes reintentar.', 'Publication queued. You can retry.');
    } catch {
      status.textContent = label('No se pudo publicar la hipótesis. Puedes reintentar.', 'Could not publish the hypothesis. You can retry.');
    } finally {
      publish.disabled = false;
    }
  });
  return panel;
}

function publishMemoryLink(tool, args, caption) {
  const panel = element('span');
  panel.className = 'source-brief';
  const publish = button(caption);
  const status = statusLine();
  panel.append(publish, status);
  const failure = label('No se pudo publicar el vínculo. Puedes reintentar.', 'Could not publish the link. You can retry.');
  publish.addEventListener('click', async () => {
    publish.disabled = true;
    status.textContent = label('Publicando vínculo…', 'Publishing link…');
    try {
      const result = await call(tool, args);
      const messages = {
        linked: label('Vínculo publicado en la memoria.', 'Link published to central memory.'),
        queued: label('Publicación en cola. Puedes reintentar.', 'Publication queued. You can retry.'),
        failed: failure,
      };
      status.textContent = messages[result.status] || failure;
    } catch {
      status.textContent = failure;
    } finally {
      publish.disabled = false;
    }
  });
  return panel;
}

function verdictLabel(value) {
  const labels = {
    support: label('Respaldada', 'Supported'),
    refute: label('Refutada', 'Refuted'),
    inconclusive: label('Sin concluir', 'Inconclusive'),
  };
  return labels[value] || value;
}

function drawVerdicts(container, values, useProof) {
  container.replaceChildren();
  if (!values.length) return;
  container.append(element('h4', label('Veredictos recibidos', 'Received verdicts')));
  for (const verdict of values) {
    const row = element('div');
    row.className = 'item';
    row.append(element('p', verdictLabel(verdict.verdict)));
    if (verdict.rationale) row.append(element('p', verdict.rationale));
    row.append(familyLink(verdict.origin, label('Abrir veredicto de origen', 'Open original verdict')));
    if (verdict.stale) row.append(element('p', label('El expediente cambió después de la evaluación.', 'The case changed after assessment.')));
    if (verdict.proof) {
      row.append(element('blockquote', verdict.proof.excerpt),
        familyLink(verdict.proof.source, label('Abrir prueba', 'Open proof')),
        element('span', label(' · Revisión ', ' · Revision ') + verdict.proof.source.revision));
      if (useProof && !verdict.stale) {
        const add = button(label('Añadir prueba a la revisión', 'Add proof to revision'));
        add.addEventListener('click', () => useProof(verdict.proof));
        row.append(' ', add);
      }
    } else {
      row.append(element('p', label('Pasaje exacto no disponible.', 'Exact passage unavailable.')));
    }
    container.append(row);
  }
}

function verdictDetails(values) {
  if (!values.length) return element('p', label('Sin veredicto recibido', 'No verdict received'));
  const panel = element('details');
  const outcomes = [...new Set(values.map(review => verdictLabel(review.verdict)))];
  const verdicts = element('div');
  drawVerdicts(verdicts, values);
  panel.append(element('summary', outcomes.join(' · ')), verdicts);
  return panel;
}

function variantForm(ideaId) {
  const panel = element('details');
  const heading = element('summary', label('Formular otra hipótesis con las mismas citas', 'Form another hypothesis with the same citations'));
  const form = element('form');
  form.className = 'hypothesis-form';
  const claim = field(form, label('Nueva afirmación', 'New claim'), 'textarea');
  const save = button(label('Guardar nueva hipótesis', 'Save new hypothesis'), 'submit');
  const status = statusLine();
  form.append(save, status);
  panel.append(heading, form);

  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = label('Guardando hipótesis…', 'Saving hypothesis…');
    try {
      const item = await call('darwin_fork_hypothesis', { idea_id: ideaId, claim: claim.value.trim() });
      const link = element('a', label('Abrir nueva hipótesis', 'Open new hypothesis'));
      link.href = itemURL(item);
      status.replaceChildren(link);
      form.reset();
    } catch {
      status.textContent = label('No se pudo guardar la nueva hipótesis. Puedes reintentar.',
        'Could not save the new hypothesis. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  return panel;
}


function comparison(ideaId) {
  const panel = element('details');
  const heading = element('summary', label('Otras hipótesis con las mismas citas', 'Other hypotheses with the same citations'));
  const list = element('ul');
  const status = statusLine();
  panel.append(heading, list, status);
  async function refresh() {
    if (!panel.open) return;
    status.textContent = label('Buscando hipótesis…', 'Looking for hypotheses…');
    try {
      const { items, saved_cases: saved = [] } = await call('darwin_compare_hypotheses', { idea_id: ideaId });
      list.replaceChildren(...items.map(peer => {
        const row = element('li');
        const link = element('a', peer.claim);
        link.href = itemURL(peer);
        row.append(link);
        if (peer.origin) row.append(attribution(peer.origin));
        row.append(verdictDetails(peer.verdicts));
        const quotes = element('ul');
        quotes.append(...peer.shared.map(showQuote));
        row.append(quotes);
        if (saved.length) row.append(savedCaseAction(peer.idea_id, saved));
        return row;
      }));
      status.textContent = items.length ? '' : label('Ninguna otra hipótesis cita esa versión del pasaje.', 'No other hypothesis cites that version of the passage.');
    } catch {
      status.textContent = label('No se pudo comparar. Vuelve a abrir la sección.', 'Could not compare. Reopen this section.');
    }
  }
  panel.addEventListener('toggle', refresh);
  return { panel, refresh };
}

function savedCaseAction(ideaId, savedCases) {
  const panel = element('details');
  const heading = element('summary', label('Enviar a un expediente ya usado', 'Send to a previously used case'));
  panel.append(heading, savedCaseForm(ideaId, savedCases));
  return panel;
}

function previousCaseAction(ideaId, onReceipt) {
  const panel = element('details');
  const status = statusLine();
  const content = element('div');
  panel.append(element('summary', label('Contrastar en un expediente anterior', 'Compare in an earlier case')), status, content);

  panel.addEventListener('toggle', async () => {
    if (!panel.open) return;
    status.textContent = label('Cargando expedientes anteriores…', 'Loading previous cases…');
    try {
      const { items } = await call('darwin_previous_hypothesis_cases', { idea_id: ideaId, include_earlier: true });
      content.replaceChildren();
      if (items.length) {
        content.append(savedCaseForm(ideaId, items, {
          onReceipt, caseLabel: label('Expediente anterior', 'Previous case'),
        }));
        status.textContent = '';
      } else {
        status.textContent = label('Las hipótesis anteriores aún no tienen un envío confirmado reutilizable.',
          'The earlier hypotheses have no reusable confirmed delivery yet.');
      }
    } catch {
      status.textContent = label('No se pudieron cargar los expedientes anteriores. Vuelve a abrir la sección.',
        'Could not load previous cases. Reopen this section.');
    }
  });
  return panel;
}

function savedCaseForm(ideaId, savedCases, {
  onReceipt, caseLabel = label('Expediente de la hipótesis inicial', 'Case of the original hypothesis'),
} = {}) {
  const form = element('form');
  form.className = 'hypothesis-form';
  const cases = field(form, caseLabel, 'select');
  cases.style.inlineSize = '100%';
  cases.style.maxInlineSize = '20rem';
  for (const { case: destination, request_id, from_hypothesis: origin } of savedCases) {
    const details = [address(destination), destination.revision, origin?.claim].filter(Boolean).join(' · ');
    cases.add(new Option(details, request_id));
  }
  const send = button(label('Enviar esta hipótesis', 'Send this hypothesis'), 'submit');
  const status = statusLine();
  form.append(send, status);

  form.addEventListener('submit', async event => {
    event.preventDefault();
    cases.disabled = true;
    send.disabled = true;
    status.textContent = label('Enviando hipótesis…', 'Sending hypothesis…');
    try {
      const receipt = await call('darwin_send_hypothesis_to_saved_case', { idea_id: ideaId, request_id: cases.value });
      const destination = savedCases.find(item => item.request_id === cases.value);
      onReceipt?.(destination.case, receipt);
      if (receipt.status === 'done') {
        status.replaceChildren(label('Hipótesis incorporada al expediente. ', 'Hypothesis added to case. '),
          familyLink(receipt.result, label('Abrir hipótesis en el expediente', 'Open hypothesis in case')));
      } else {
        status.textContent = receipt.status === 'pending'
          ? label('Envío pendiente. Vuelve a pulsar para consultar.', 'Delivery pending. Press again to check.')
          : label('El expediente no confirmó el envío. Puedes reintentar.', 'The case did not confirm delivery. You can retry.');
      }
    } catch {
      status.textContent = label('No se pudo enviar. Puedes reintentar.', 'Could not send. You can retry.');
    } finally {
      cases.disabled = false;
      send.disabled = false;
    }
  });
  return form;
}

function showItems(container, items) {
  container.replaceChildren(...items.map(card));
}

function contrastHistory(ideaId) {
  const panel = element('details');
  const list = element('ol');
  const status = statusLine();
  let request = 0;
  panel.append(element('summary', label('Recorrido del contraste', 'Assessment history')), status, list);

  async function refresh() {
    if (!panel.open) return;
    const pending = ++request;
    status.textContent = label('Cargando recorrido…', 'Loading assessment history…');
    try {
      const { items } = await call('darwin_hypothesis_contrast_history', { idea_id: ideaId });
      if (pending !== request) return;
      list.replaceChildren(...items.map(item => {
        const row = element('li');
        const claim = element('a', item.claim);
        claim.href = itemURL(item);
        if (item.idea_id === ideaId) claim.setAttribute('aria-current', 'page');
        row.append(claim);
        for (const { case: destination, receipt } of item.deliveries) {
          const delivery = element('p');
          delivery.append(familyLink(destination, label('Abrir expediente', 'Open case')), ' · ');
          delivery.append(receipt.status === 'done'
            ? familyLink(receipt.result, label('Abrir hipótesis en el expediente', 'Open hypothesis in case'))
            : label('Envío por completar', 'Delivery incomplete'));
          row.append(delivery);
        }
        row.append(verdictDetails(item.verdicts));
        return row;
      }));
      status.textContent = '';
    } catch {
      if (pending === request) {
        status.textContent = label('No se pudo cargar el recorrido. Vuelve a abrir la sección.',
          'Could not load assessment history. Reopen this section.');
      }
    }
  }

  panel.addEventListener('toggle', refresh);
  return { panel, refresh };
}

function revisionComparison(ideaId) {
  const panel = element('details');
  const content = element('div');
  const status = statusLine();
  const fields = element('div');
  fields.hidden = true;
  const earlier = field(fields, label('Comparar con', 'Compare with'), 'select');
  earlier.required = false;
  earlier.style.maxInlineSize = 'min(100%, 20rem)';
  panel.append(element('summary', label('Comparar revisiones', 'Compare revisions')), fields, status, content);
  let request = 0;

  async function load() {
    if (!panel.open) return;
    const pending = ++request;
    status.textContent = label('Cargando comparación…', 'Loading comparison…');
    try {
      const args = { idea_id: ideaId };
      if (earlier.value) args.against_idea_id = Number(earlier.value);
      else args.include_earlier = true;
      const result = await call('darwin_compare_hypothesis_revision', args);
      if (pending !== request) return;
      if (result.earlier) {
        earlier.replaceChildren(...result.earlier.map((item, index) => new Option(
          (index + 1) + ' · ' + item.claim, String(item.idea_id),
        )));
        earlier.value = String(result.previous.idea_id);
        fields.hidden = earlier.options.length < 2;
      }
      const claims = element('dl');
      const before = element('dd');
      const previous = element('a', result.previous.claim);
      previous.href = itemURL(result.previous);
      before.append(previous);
      const after = element('dd', result.current.claim);
      for (const [summary, item] of [[before, result.previous], [after, result.current]]) {
        if (!item.source_step) continue;
        const origin = element('p');
        showStepOrigin(origin, item.source_step);
        summary.append(origin);
      }
      claims.append(element('dt', label('Afirmación anterior', 'Previous claim')), before,
        element('dt', label('Afirmación revisada', 'Revised claim')), after);
      content.replaceChildren(claims);
      const groups = [
        [label('Pasajes añadidos', 'Added passages'), result.added],
        [label('Pasajes retirados', 'Removed passages'), result.removed],
        [label('Pasajes conservados', 'Kept passages'), result.kept],
      ];
      for (const [title, passages] of groups) {
        if (!passages.length) continue;
        const heading = element('h4', title);
        const list = element('ol');
        list.append(...passages.map(showQuote));
        content.append(heading, list);
      }
      status.textContent = '';
    } catch {
      if (pending === request) {
        status.textContent = label('No se pudo comparar la revisión. Vuelve a abrir la sección.',
          'Could not compare the revision. Reopen this section.');
      }
    }
  }

  panel.addEventListener('toggle', load);
  earlier.addEventListener('change', load);
  return panel;
}

function revisionHistory(ideaId) {
  const panel = element('details');
  const list = element('ul');
  const status = statusLine();
  let request = 0;
  panel.append(element('summary', label('Revisiones de esta hipótesis', 'Revisions of this hypothesis')), status, list);

  async function refresh() {
    if (!panel.open) return;
    const pending = ++request;
    status.textContent = label('Cargando revisiones…', 'Loading revisions…');
    try {
      const { items } = await call('darwin_hypothesis_revisions', { idea_id: ideaId });
      if (pending !== request) return;
      list.replaceChildren(...items.map(item => {
        const row = element('li');
        const link = element('a', item.claim);
        link.href = itemURL(item);
        row.append(link);
        return row;
      }));
      status.textContent = items.length ? '' : label('Aún no hay revisiones.', 'No revisions yet.');
    } catch {
      if (pending === request) {
        status.textContent = label('No se pudieron cargar las revisiones. Vuelve a abrir la sección.',
          'Could not load revisions. Reopen this section.');
      }
    }
  }

  panel.addEventListener('toggle', refresh);
  return { panel, refresh };
}

function showStepOrigin(container, step) {
  container.replaceChildren(element('strong', label('Paso de origen', 'Source step')), ' · ', step.title);
  if (step.outcome) {
    const outcome = element('span', step.outcome);
    outcome.style.overflowWrap = 'anywhere';
    outcome.style.whiteSpace = 'pre-wrap';
    container.append(' · ', outcome);
  }
}

function revisionForm(item, onSaved) {
  const panel = element('details');
  const feedback = statusLine();
  const basis = element('div');
  const details = element('p');
  const remove = button(label('Quitar paso de origen', 'Remove source step'));
  let sourceStepId;
  basis.append(details, remove);
  basis.hidden = true;
  function clearStepOrigin() {
    sourceStepId = undefined;
    basis.hidden = true;
  }
  const { form, claim, includeQuote } = hypothesisForm(null, () => {
    feedback.textContent = '';
    clearStepOrigin();
    void onSaved();
  }, item, () => ({ from_step_id: sourceStepId }));
  remove.addEventListener('click', () => {
    clearStepOrigin();
    claim.focus();
  });
  form.prepend(basis);
  panel.append(element('summary', label('Revisar afirmación y pasajes', 'Revise claim and passages')), form, feedback);
  panel.addEventListener('toggle', () => {
    if (panel.open && !form.contains(document.activeElement)) claim.focus();
  });
  return {
    panel,
    useStep(step, proof) {
      sourceStepId = step.id;
      showStepOrigin(details, step);
      basis.hidden = false;
      if (proof) includeQuote(proof);
      feedback.textContent = '';
      panel.open = true;
      claim.focus();
    },
    useProof(proof) {
      panel.open = true;
      const { control, added } = includeQuote(proof);
      feedback.textContent = added
        ? label('Prueba añadida a la revisión.', 'Proof added to the revision.')
        : label('La prueba ya figura en la revisión.', 'The proof is already in the revision.');
      control.focus();
    },
  };
}

function hypothesisForm(sourceId, onSaved, initial = null, revisionContext = () => ({})) {
  const form = element('form');
  form.className = 'hypothesis-form';
  const claim = field(form, label('Afirmación contrastable', 'Testable claim'), 'textarea');
  const entries = element('div');
  const shortcuts = sourceId ? element('datalist') : null;
  if (shortcuts) shortcuts.id = 'hypothesis-references-' + sourceId;
  const quotes = [];
  function numberQuotes() {
    quotes.forEach(({ legend, remove }, index) => {
      legend.textContent = label('Pasaje', 'Passage') + ' ' + (index + 1);
      remove.hidden = quotes.length === 1;
    });
  }

  function addQuote(seed) {
    const group = element('fieldset');
    const legend = element('legend');
    group.append(legend);
    const ref = field(group, label('Dirección con localizador', 'Address with locator'));
    if (shortcuts) ref.setAttribute('list', shortcuts.id);
    const revision = field(group, label('Revisión del pasaje', 'Passage revision'));
    const excerpt = field(group, label('Texto citado', 'Quoted text'), 'textarea');
    if (seed) {
      ref.value = address(seed.source);
      revision.value = seed.source.revision;
      excerpt.value = seed.excerpt;
    }
    const remove = button(label('Quitar pasaje', 'Remove passage'));
    const entry = { ref, revision, excerpt, legend, remove };
    remove.addEventListener('click', () => {
      quotes.splice(quotes.indexOf(entry), 1);
      group.remove();
      numberQuotes();
      extra.focus();
    });
    group.append(remove);
    quotes.push(entry);
    entries.append(group);
    numberQuotes();
    return ref;
  }

  function reset() {
    claim.value = initial?.claim || '';
    entries.replaceChildren();
    quotes.length = 0;
    (initial?.evidence || [null]).forEach(addQuote);
  }
  reset();
  const extra = button(label('Añadir otro pasaje', 'Add another passage'));
  extra.addEventListener('click', () => addQuote().focus());
  const save = button(initial ? label('Guardar revisión', 'Save revision') : label('Guardar hipótesis', 'Save hypothesis'), 'submit');
  const status = statusLine();
  const actions = element('div');
  actions.className = 'inline-form';
  actions.append(extra, save);
  form.append(entries);
  if (shortcuts) form.append(shortcuts);
  form.append(actions, status);

  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = label('Guardando hipótesis…', 'Saving hypothesis…');
    try {
      const evidence = quotes.map(q => ({ source: asRef(q.ref.value, q.revision.value), excerpt: q.excerpt.value }));
      const tool = initial ? 'darwin_revise_hypothesis' : 'darwin_create_hypothesis';
      const context = initial ? { idea_id: initial.idea_id, ...revisionContext() } : { source_id: sourceId };
      const saved = await call(tool, { ...context, claim: claim.value.trim(), evidence });
      onSaved?.(saved);
      status.replaceChildren(initial ? label('Revisión guardada. ', 'Revision saved. ') : label('Hipótesis guardada. ', 'Hypothesis saved. '));
      const link = element('a', initial
        ? label('Abrir revisión guardada', 'Open saved revision') : label('Abrir guardada', 'Open saved hypothesis'));
      link.href = itemURL(saved);
      status.append(link);
      reset();
    } catch {
      status.textContent = label('No se pudo guardar la hipótesis. Puedes reintentar.', 'Could not save the hypothesis. You can retry.');
    } finally {
      save.disabled = false;
    }
  });
  function includeQuote(quote) {
    const uri = address(quote.source);
    const existing = quotes.find(({ ref, revision, excerpt }) =>
      ref.value.trim() === uri && revision.value.trim() === quote.source.revision && excerpt.value === quote.excerpt);
    return existing ? { control: existing.ref, added: false } : { control: addQuote(quote), added: true };
  }

  return { form, claim, shortcuts, includeQuote };
}

export function makeHypotheses(sourceId) {
  const panel = element('details');
  panel.className = 'discovery-hypotheses';
  const heading = element('summary', label('Hipótesis', 'Hypotheses'));
  const list = element('div');
  const status = statusLine();
  const { form, shortcuts } = hypothesisForm(sourceId, saved => {
    if (!list.querySelector('[data-hypothesis-id="' + saved.idea_id + '"]')) list.prepend(card(saved));
  });
  panel.append(heading, list, form, status);
  panel.addEventListener('toggle', async () => {
    if (!panel.open) return;
    status.textContent = '';
    try {
      const result = await call('darwin_hypotheses', { source_id: sourceId });
      showItems(list, result.items);
      const { references } = await call('darwin_source_references', { source_id: sourceId });
      shortcuts.replaceChildren(...references.map(ref => new Option(ref.title, ref.address)));
    } catch {
      status.textContent = label('No se pudieron cargar las hipótesis.', 'Could not load hypotheses.');
    }
  });
  return panel;
}

function mountHypothesisIndex() {
  const panel = element('details');
  panel.className = 'card hypothesis-index';
  const heading = element('summary', label('Hipótesis de trabajo', 'Working hypotheses'));
  const list = element('ul');
  const status = statusLine();
  const retry = button(label('Reintentar', 'Retry'));
  retry.hidden = true;
  const filters = element('div');
  filters.className = 'inline-form';
  const query = field(filters, label('Buscar hipótesis', 'Search hypotheses'));
  query.type = 'search';
  query.required = false;
  query.placeholder = label('Afirmación actual o anterior, o hallazgo', 'Current or previous claim, or discovery');
  const state = field(filters, label('Estado de hipótesis', 'Hypothesis status'), 'select');
  const states = {
    all: label('Todas', 'All'),
    unsent: label('Sin enviar', 'Not sent'),
    incomplete: label('Envío por completar', 'Delivery incomplete'),
    sent: label('En expediente', 'In case'),
    waiting: label('En espera de veredicto', 'Awaiting verdict'),
    verdict: label('Con veredicto', 'With verdict'),
    pending: label('Con pasos pendientes', 'With pending steps'),
  };
  Object.entries(states).forEach(([value, name]) => state.add(new Option(name, value)));
  const association = field(filters, label('Vínculo con hallazgo', 'Discovery link'), 'select');
  const associations = {
    all: label('Todos los vínculos', 'Any link'),
    linked: label('Con hallazgo', 'Linked to a discovery'),
    unlinked: label('Sin hallazgo', 'No linked discovery'),
  };
  Object.entries(associations).forEach(([value, name]) => association.add(new Option(name, value)));
  const create = element('details');
  const { form, claim } = hypothesisForm(null, () => { void loadEntries(); });
  create.append(element('summary', label('Nueva hipótesis', 'New hypothesis')), form);
  create.addEventListener('toggle', () => { if (create.open) claim.focus(); });
  panel.append(heading, create, filters, status, retry, list);
  document.getElementById('ask-form').before(panel);
  let entries;
  let loadRevision = 0;
  let loading = false;
  let loadFailed = false;
  const filterKey = 'darwin.hypothesis-index';
  try {
    const saved = JSON.parse(sessionStorage.getItem(filterKey));
    query.value = saved?.query || '';
    if (Object.hasOwn(states, saved?.state)) state.value = saved.state;
    if (Object.hasOwn(associations, saved?.association)) association.value = saved.association;
  } catch {
    // The index still works when storage is disabled.
  }

  function changeFilters() {
    try {
      sessionStorage.setItem(filterKey, JSON.stringify({ query: query.value, state: state.value, association: association.value }));
    } catch {
      // The current filters remain usable.
    }
    render();
  }

  function render() {
    if (!entries) return;
    const words = normalize(query.value.trim()).split(/\s+/);
    const visible = entries.filter(item => {
      const haystack = normalize([item.claim, item.previous_claim, item.discovery_title].filter(Boolean).join(' '));
      const link = item.source_id ? 'linked' : 'unlinked';
      const matchesState = state.value === 'pending' ? item.pending_steps > 0
        : state.value === 'all' || hypothesisStates(item).includes(state.value);
      return matchesState && (association.value === 'all' || association.value === link) &&
        words.every(word => haystack.includes(word));
    });
    list.replaceChildren(...visible.map(item => {
      const row = element('li');
      const link = element('a', item.claim);
      link.href = itemURL(item);
      let preceding;
      if (item.previous_claim) {
        const caption = item.derivation === 'revision' ? label('Revisión de ', 'Revision of ') : label('Alternativa a ', 'Alternative to ');
        preceding = caption + item.previous_claim;
      }
      const badges = hypothesisStates(item).filter(value => value !== 'sent' || !item.waiting).map(value => states[value]);
      const metadata = [preceding, item.discovery_title, ...badges].filter(Boolean);
      const hint = element('span', ' · ' + metadata.join(' · '));
      hint.className = 'meta';
      row.append(link, hint);
      if (item.has_note) {
        const note = element('a', label('Abrir nota', 'Open note'));
        note.href = '/?hypothesis_note=' + item.idea_id + '#history';
        note.setAttribute('aria-label', label('Abrir nota de ' + item.claim, 'Open note for ' + item.claim));
        row.append(' · ', note);
      }
      if (item.sent || item.incomplete) {
        const assessment = element('a', label('Abrir contraste', 'Open assessment'));
        assessment.href = '/?hypothesis_case=' + item.idea_id + '#history';
        assessment.setAttribute('aria-label', label('Abrir contraste de ' + item.claim, 'Open assessment for ' + item.claim));
        row.append(' · ', assessment);
      }
      if (item.pending_steps) {
        const count = item.pending_steps;
        const caption = count === 1 ? label('1 paso pendiente', '1 pending step')
          : label(count + ' pasos pendientes', count + ' pending steps');
        const steps = element('a', caption);
        steps.href = stepsURL(item.idea_id);
        steps.setAttribute('aria-label', caption + label(' de ', ' for ') + item.claim);
        row.append(' · ', steps);
      }
      return row;
    }));
    if (loading || loadFailed) return;
    status.textContent = !entries.length
      ? label('Aún no hay hipótesis.', 'No hypotheses yet.')
      : !visible.length
        ? label('No hay hipótesis con esos filtros.', 'No hypotheses match these filters.')
        : label(visible.length + ' hipótesis', visible.length + (visible.length === 1 ? ' hypothesis' : ' hypotheses'));
  }

  query.addEventListener('input', changeFilters);
  state.addEventListener('change', changeFilters);
  association.addEventListener('change', changeFilters);
  async function loadEntries() {
    if (!panel.open) return;
    const revision = ++loadRevision;
    loading = true;
    retry.disabled = true;
    status.textContent = entries
      ? label('Actualizando hipótesis…', 'Refreshing hypotheses…')
      : label('Cargando hipótesis…', 'Loading hypotheses…');
    try {
      const { items } = await call('darwin_hypothesis_index', {});
      if (revision !== loadRevision) return;
      entries = items;
      loadFailed = false;
      if (document.activeElement === retry) query.focus({ preventScroll: true });
      retry.hidden = true;
    } catch {
      if (revision !== loadRevision) return;
      loadFailed = true;
      status.textContent = entries
        ? label('No se pudieron actualizar las hipótesis. Se muestran los últimos datos cargados.',
          'Could not refresh hypotheses. Showing the last loaded data.')
        : label('No se pudieron cargar las hipótesis.', 'Could not load hypotheses.');
      retry.hidden = false;
    } finally {
      if (revision === loadRevision) {
        loading = false;
        retry.disabled = false;
        render();
      }
    }
  }
  retry.addEventListener('click', loadEntries);
  panel.addEventListener('toggle', loadEntries);
  if (PAGE.get('hypotheses') === '1') {
    panel.open = true;
    requestAnimationFrame(() => heading.focus());
  }
}

function hypothesisStates(item) {
  const values = ['incomplete', 'sent', 'waiting', 'verdict'].filter(value => item[value]);
  return values.length ? values : ['unsent'];
}

function discoveryAssociation(item) {
  const section = element('section');
  const current = element('div');
  current.className = 'inline-form';
  const unlink = button(label('Desvincular hallazgo', 'Unlink discovery'));
  unlink.addEventListener('click', () => saveLink(null, unlink));
  const panel = element('details');
  const heading = element('summary', label('Vincular a un hallazgo', 'Link to a discovery'));
  const search = element('form');
  search.className = 'inline-form';
  const query = field(search, label('Buscar hallazgo', 'Search discoveries'));
  query.type = 'search';
  query.required = false;
  const find = button(label('Buscar', 'Search'), 'submit');
  search.append(find);
  const results = element('ul');
  const feedback = statusLine();
  const status = statusLine();
  panel.append(heading, search, feedback, results);
  section.append(current, panel, status);
  showLink(item.source_id);

  function showLink(sourceId) {
    current.replaceChildren();
    if (sourceId) {
      const open = element('a', label('Abrir hallazgo vinculado', 'Open linked discovery'));
      open.href = '/?open=' + sourceId + '#history';
      current.append(open, unlink);
    }
  }

  panel.addEventListener('toggle', () => { if (panel.open) query.focus(); });
  search.addEventListener('submit', async event => {
    event.preventDefault();
    find.disabled = true;
    results.replaceChildren();
    feedback.textContent = label('Buscando hallazgos…', 'Looking for discoveries…');
    try {
      const { items } = await call('darwin_find', { query: query.value.trim(), limit: 12 });
      for (const result of items) {
        const row = element('li');
        const choose = button(label('Vincular', 'Link'));
        choose.setAttribute('aria-label', label('Vincular ' + result.title, 'Link ' + result.title));
        choose.addEventListener('click', () => saveLink(result.id, choose));
        row.append(element('span', result.title), ' ', choose);
        results.append(row);
      }
      feedback.textContent = items.length ? '' : label('No se encontraron hallazgos.', 'No discoveries found.');
    } catch {
      feedback.textContent = label('No se pudo buscar. Puedes reintentar.', 'Could not search. You can retry.');
    } finally {
      find.disabled = false;
    }
  });

  async function saveLink(sourceId, control) {
    control.disabled = true;
    status.textContent = label('Guardando vínculo…', 'Saving link…');
    try {
      const updated = await call('darwin_link_hypothesis', { idea_id: item.idea_id, source_id: sourceId });
      showLink(updated.source_id);
      panel.open = false;
      status.textContent = sourceId
        ? label('Hipótesis vinculada al hallazgo.', 'Hypothesis linked to the discovery.')
        : label('Vínculo retirado.', 'Link removed.');
      (current.querySelector('a') || heading).focus();
    } catch {
      status.textContent = label('No se pudo guardar el vínculo. Puedes reintentar.', 'Could not save the link. You can retry.');
    } finally {
      control.disabled = false;
    }
  }
  return section;
}

export function mountHypothesisArrival() {
  if (!EMBED) mountHypothesisIndex();
  const noteId = PAGE.get('hypothesis_note');
  const stepsId = PAGE.get('hypothesis_steps');
  const caseId = PAGE.get('hypothesis_case');
  const shortcut = noteId ? { id: noteId, panel: '.hypothesis-working-note', field: 'textarea' }
    : stepsId ? { id: stepsId, panel: '.hypothesis-steps', field: 'input', step: PAGE.get('step') }
      : caseId ? { id: caseId, panel: '.hypothesis-case', field: 'summary' } : null;
  const target = shortcut ? 'idea:' + shortcut.id : PAGE.get('item') || '';
  const match = /^idea:([1-9][0-9]*)$/.exec(target);
  if (!match) return;
  call('darwin_hypothesis', { idea_id: Number(match[1]) }).then(item => {
    const view = card(item);
    view.dataset.hypothesisArrival = '';
    if (!EMBED) {
      const back = element('a', label('Volver a hipótesis de trabajo', 'Back to working hypotheses'));
      back.href = '/?hypotheses=1#overview';
      view.prepend(back);
      view.append(discoveryAssociation(item));
    }
    document.getElementById('filters').before(view);
    if (shortcut) {
      const panel = view.querySelector(shortcut.panel);
      if (shortcut.step) panel.dataset.stepArrival = shortcut.step;
      panel.open = true;
      if (!shortcut.step) panel.querySelector(shortcut.field).focus();
    }
  }).catch(error => {
    if (error.status !== 404) fail(error);
  });
}


function deliveriesView(container, deliveries, ideaId, onResume, onReview, onReviewAll) {
  container.replaceChildren(...deliveries.map(({ case: destination, receipt }) => {
    const row = element('div');
    row.className = 'item';
    row.append(familyLink(destination, label('Abrir expediente', 'Open case')));
    if (receipt.status === 'done') {
      row.append(' · ', familyLink(receipt.result, label('Abrir hipótesis en el expediente', 'Open hypothesis in case')),
        element('span', label(' · Revisión ', ' · Revision ') + receipt.result.revision));
      const review = button(label('Consultar veredicto', 'Check verdict'));
      review.addEventListener('click', () => onReview(receipt.request_id, review));
      const reviewAll = button(label('Actualizar veredictos del expediente', 'Refresh case verdicts'));
      reviewAll.addEventListener('click', () => onReviewAll(receipt.request_id, reviewAll));
      const publish = publishMemoryLink('darwin_publish_hypothesis_case_link',
        { idea_id: ideaId, request_id: receipt.request_id },
        label('Publicar vínculo con el expediente', 'Publish link to the case'));
      row.append(' ', review, ' ', reviewAll, ' ', publish);
    } else {
      row.append(' · ', receipt.status === 'pending'
        ? label('Envío pendiente', 'Delivery pending')
        : label('Envío por completar', 'Delivery incomplete'));
      const retry = button(label('Retomar envío', 'Resume delivery'));
      retry.addEventListener('click', () => onResume(receipt.request_id, retry));
      row.append(' ', retry);
    }
    return row;
  }));
}

function normalize(value) {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase();
}

function referenceChooser(tool, copy, caption, onChoose) {
  const panel = element('details');
  const heading = element('summary', copy.heading);
  const query = field(panel, copy.query);
  query.type = 'search';
  query.required = false;
  const selector = field(panel, copy.results, 'select');
  selector.required = false;
  const status = statusLine();
  panel.prepend(heading);
  panel.append(status);
  let entries = [];

  function render() {
    const words = normalize(query.value.trim()).split(/\s+/);
    const matches = entries.filter(item => words.every(word => normalize(item.name).includes(word)));
    selector.replaceChildren(new Option(copy.placeholder, ''),
      ...matches.map(item => new Option([item.name, caption(item)].filter(Boolean).join(' · '), item.ref.uri)));
    selector.disabled = !matches.length;
    status.textContent = matches.length ? '' : copy.empty;
  }

  panel.addEventListener('toggle', async () => {
    if (!panel.open) return;
    selector.disabled = true;
    query.disabled = true;
    status.textContent = copy.loading;
    try {
      const result = await call(tool, {});
      entries = result.items;
      render();
    } catch {
      entries = [];
      selector.replaceChildren();
      status.textContent = copy.error;
    } finally {
      query.disabled = false;
      if (panel.open) query.focus({ preventScroll: true });
    }
  });
  query.addEventListener('input', render);
  query.addEventListener('keydown', event => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    selector.focus();
  });
  selector.addEventListener('change', () => {
    const selected = entries.find(item => item.ref.uri === selector.value);
    if (!selected) return;
    panel.open = false;
    onChoose(selected);
  });
  return panel;
}

function caseAction(item, updateVerdicts, refreshComparison) {
  const panel = element('details');
  panel.className = 'hypothesis-case';
  const heading = element('summary', label('Expediente de contraste', 'Case for assessment'));
  const deliveries = element('div');
  let deliveryRows = item.deliveries;
  showDeliveries(deliveryRows);
  const form = element('form');
  form.className = 'hypothesis-form';
  const caseAddress = field(form, label('Dirección del expediente', 'Case address'));
  const caseRevision = field(form, label('Revisión del expediente', 'Case revision'));
  form.prepend(referenceChooser('darwin_case_choices', {
    heading: label('Elegir expediente', 'Choose case'),
    query: label('Buscar expediente por nombre', 'Search case by name'),
    results: label('Expedientes disponibles', 'Available cases'),
    placeholder: label('Selecciona el expediente', 'Select a case'),
    empty: label('No se encontraron expedientes.', 'No cases found.'),
    loading: label('Cargando expedientes…', 'Loading cases…'),
    error: label('No se pudieron cargar los expedientes. Puedes escribir su referencia.',
      'Could not load cases. You can enter the reference.'),
  }, item => item.as_of, ({ ref }) => {
    caseAddress.value = address(ref);
    caseRevision.value = ref.revision;
    caseAddress.focus();
  }));
  const projectAddress = field(form, label('Dirección del proyecto', 'Project address'));
  const projectRevision = field(form, label('Revisión del proyecto', 'Project revision'));
  if (item.project) {
    projectAddress.value = address(item.project);
    projectRevision.value = item.project.revision;
  }
  const scope = field(form, label('Ámbito del envío', 'Delivery scope'), 'select');
  scope.add(new Option(label('Personal', 'Personal'), 'personal'));
  scope.add(new Option(label('Trabajo', 'Work'), 'work'));
  scope.add(new Option(label('Por cuenta propia', 'Freelance'), 'freelance'));
  const sphere = item.scope?.sphere || 'personal';
  const sphereName = sphere => Array.from(scope.options).find(option => option.value === sphere)?.text || sphere;
  function setSphere(value) {
    if (!Array.from(scope.options).some(option => option.value === value)) scope.add(new Option(value, value));
    scope.value = value;
  }
  setSphere(sphere);
  let selectedProject;
  projectAddress.parentElement.before(referenceChooser('darwin_project_choices', {
    heading: label('Elegir proyecto de Atlas', 'Choose Atlas project'),
    query: label('Buscar proyecto por nombre', 'Search project by name'),
    results: label('Proyectos disponibles', 'Available projects'),
    placeholder: label('Selecciona el proyecto', 'Select a project'),
    empty: label('No se encontraron proyectos.', 'No projects found.'),
    loading: label('Cargando proyectos…', 'Loading projects…'),
    error: label('No se pudieron cargar los proyectos. Puedes escribir su referencia.',
      'Could not load projects. You can enter the reference.'),
  }, project => sphereName(project.sphere), project => {
    selectedProject = project;
    projectAddress.value = address(project.ref);
    projectRevision.value = project.ref.revision;
    setSphere(project.sphere);
    projectAddress.focus();
  }));
  const send = button(label('Enviar al expediente', 'Send to case'), 'submit');
  const status = statusLine();
  form.append(send);
  status.tabIndex = -1;
  panel.append(heading, deliveries, status);
  if (item.derivation === 'revision') panel.append(previousCaseAction(item.idea_id, addDelivery));
  panel.append(form);

  function showDeliveries(values) {
    deliveryRows = values;
    deliveriesView(deliveries, values, item.idea_id, resume, review, reviewAll);
  }

  function addDelivery(destination, receipt) {
    const rest = deliveryRows.filter(item => item.receipt.request_id !== receipt.request_id);
    showDeliveries([...rest, { case: destination, receipt }]);
    void refreshComparison();
  }

  async function review(requestId, control) {
    control.disabled = true;
    status.textContent = label('Consultando veredicto…', 'Checking verdict…');
    try {
      const result = await call('darwin_check_case_verdict', { request_id: requestId });
      if (result.status === 'received') {
        const latest = await call('darwin_hypothesis', { idea_id: item.idea_id });
        updateVerdicts(latest.verdicts);
        void refreshComparison();
        status.textContent = label('Veredicto actualizado.', 'Verdict updated.');
      } else {
        status.textContent = result.status === 'awaiting'
          ? label('El expediente aún no tiene veredicto.', 'The case has no verdict yet.')
          : label('No se pudo consultar el expediente.', 'Could not check the case.');
      }
    } catch {
      status.textContent = label('No se pudo consultar el expediente.', 'Could not check the case.');
    } finally {
      control.disabled = false;
    }
  }

  async function reviewAll(requestId, control) {
    control.disabled = true;
    status.textContent = label('Actualizando veredictos…', 'Refreshing verdicts…');
    const unavailable = label('No se pudieron consultar los veredictos. Puedes reintentar.',
      'Could not check the verdicts. You can retry.');
    try {
      const { items } = await call('darwin_check_case_verdicts', { request_id: requestId });
      const received = items.filter(result => result.status === 'received').length;
      if (received) {
        const latest = await call('darwin_hypothesis', { idea_id: item.idea_id });
        updateVerdicts(latest.verdicts);
        void refreshComparison();
        status.textContent = label(received + ' de ' + items.length + ' envíos con veredicto.',
          received + ' of ' + items.length + ' deliveries have verdicts.');
      } else {
        status.textContent = items.some(result => result.status === 'awaiting')
          ? label('El expediente aún no tiene veredictos.', 'The case has no verdicts yet.')
          : unavailable;
      }
    } catch {
      status.textContent = unavailable;
    } finally {
      control.disabled = false;
    }
  }

  function resume(requestId, control) {
    return applyDelivery(control, 'darwin_resume_hypothesis_delivery', () => ({ request_id: requestId }));
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    void applyDelivery(send, 'darwin_send_hypothesis', () => ({
      idea_id: item.idea_id,
      case: asRef(caseAddress.value, caseRevision.value),
      project: asRef(projectAddress.value, projectRevision.value),
      scope: {
        ...(selectedProject?.ref.uri === projectAddress.value.trim()
          ? { project: selectedProject.project_id } : item.scope),
        sphere: scope.value,
      },
    }));
  });

  async function applyDelivery(control, tool, args) {
    control.disabled = true;
    status.textContent = label('Enviando hipótesis…', 'Sending hypothesis…');
    try {
      const result = await call(tool, args());
      const latest = await call('darwin_hypothesis', { idea_id: item.idea_id });
      showDeliveries(latest.deliveries);
      void refreshComparison();
      const messages = {
        done: label('Hipótesis incorporada al expediente.', 'Hypothesis added to case.'),
        pending: label('Envío pendiente. Vuelve a pulsar para consultar.', 'Delivery pending. Press again to check.'),
        failed: label('El expediente no confirmó el envío. Puedes reintentar.', 'The case did not confirm delivery. You can retry.'),
      };
      status.textContent = result.code === 'original_request_unavailable'
        ? label('Vuelve a enviar este expediente con sus referencias.', 'Send this case again with its references.')
        : messages[result.status];
      if (control !== send) status.focus();
    } catch {
      status.textContent = label('No se pudo enviar. Comprueba las referencias y reintenta.', 'Could not send. Check the references and retry.');
    } finally {
      control.disabled = false;
    }
  }
  return panel;
}
