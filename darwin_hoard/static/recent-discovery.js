const STORAGE_KEY = 'darwin.last-discovery';
const overview = document.getElementById('view-overview');
let panel;
let link;

if (overview && !EMBED) {
  panel = document.createElement('section');
  panel.className = 'card resume-discovery';
  const heading = document.createElement('h3');
  heading.textContent = label('Seguir donde lo dejaste', 'Continue where you left off');
  link = document.createElement('a');
  link.className = 'btn';
  panel.append(heading, link);
  panel.hidden = true;
  overview.prepend(panel);
  try {
    showRecent(JSON.parse(store(STORAGE_KEY) || 'null'));
  } catch {
    // A previous or corrupted cache has no recent item to show.
  }
}

function showRecent(recent) {
  if (!link || !recent || !Number.isInteger(recent.id)) return;
  link.href = `/?open=${recent.id}#history`;
  link.textContent = recent.title || label('Abrir último hallazgo', 'Open last discovery');
  panel.hidden = false;
}

export function rememberDiscovery(id, heading) {
  if (!panel) return;
  const recent = { id, title: heading.textContent.trim().replace(/^📌 /, '') };
  store(STORAGE_KEY, JSON.stringify(recent));
  showRecent(recent);
}
