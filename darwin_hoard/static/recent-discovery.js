const STORAGE_KEY = 'darwin.last-discovery';
const MAX_RECENT = 4;
const overview = document.getElementById('view-overview');
let panel;
let list;

if (overview && !EMBED) {
  panel = document.createElement('section');
  panel.className = 'card resume-discovery';
  const heading = document.createElement('h3');
  heading.textContent = label('Seguir donde lo dejaste', 'Continue where you left off');
  list = document.createElement('ul');
  list.className = 'recent-discoveries';
  panel.append(heading, list);
  overview.prepend(panel);
  showRecent(readRecent());
  window.addEventListener('storage', event => {
    if (event.key === STORAGE_KEY || event.key === null) showRecent(readRecent());
  });
}

function readRecent() {
  try {
    const saved = JSON.parse(store(STORAGE_KEY) || 'null');
    const entries = Array.isArray(saved) ? saved : [saved];
    return entries.filter(item => Number.isInteger(item?.id)).slice(0, MAX_RECENT);
  } catch {
    return [];
  }
}

function showRecent(recent) {
  list.replaceChildren(...recent.map(item => {
    const row = document.createElement('li');
    const link = document.createElement('a');
    link.className = 'btn';
    link.href = '/?open=' + item.id + '#history';
    link.textContent = item.title || label('Abrir hallazgo', 'Open discovery');
    row.append(link);
    return row;
  }));
  panel.hidden = !recent.length;
}

export function rememberDiscovery(id, heading) {
  if (!panel) return;
  const entry = { id, title: heading.textContent.trim().replace(/^📌 /, '') };
  const recent = [entry, ...readRecent().filter(item => item.id !== id)].slice(0, MAX_RECENT);
  store(STORAGE_KEY, JSON.stringify(recent));
  showRecent(recent);
}
