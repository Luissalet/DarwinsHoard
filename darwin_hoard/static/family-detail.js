import { HoardRelated } from '/api/family/related.js';
import { enhance, parts } from '/api/family/uri-links.js';

const detail = document.getElementById('detail');
const detailLinks = enhance(detail, { fallback: 'tab' });
for (const id of ['ask-out', 'panel', 'node-detail', 'su-detail', 'gaps',
  'gaps-stale', 'changes', 'family-record', 'inbox', 'wt-list', 'rd-list']) {
  const root = document.getElementById(id);
  if (root) enhance(root, { fallback: 'tab' });
}

class DarwinRelated extends HoardRelated {
  disconnectedCallback() {
    clearTimeout(this.slowTimer);
    super.disconnectedCallback();
  }

  _setState(state, data = null) {
    clearTimeout(this.slowTimer);
    super._setState(state, data);
    if (state === 'loading') {
      this.slowTimer = setTimeout(() => {
        const message = this._lang() === 'en' ? 'Still looking…' : 'Sigue buscando…';
        this._say(message);
        this.shadowRoot.querySelector('.live').textContent = message;
      }, 1500);
    }
    if (state === 'unavailable') {
      const stopped = data?.reason === 'memory_unavailable';
      this.shadowRoot.querySelector('.note').textContent = this._lang() === 'en'
        ? (stopped ? 'The central memory is not running.' : 'The central memory could not answer.')
        : (stopped ? 'La memoria central no está en marcha.' : 'La memoria central no ha podido contestar.');
    }
    this.updateJump();
  }

  updateJump() {
    const button = detail.querySelector('.related-jump');
    if (!button) return;
    const count = this._state === 'ready' ? this._data.items.length : 0;
    button.hidden = !count;
    if (!count) return;
    button.textContent = this._lang() === 'en' ? `Related (${count})` : `Relacionado (${count})`;
    button.onclick = () => this.shadowRoot.querySelector('.head')?.focus();
  }

  _groups(items) {
    const groups = super._groups(items);
    for (const group of groups) {
      for (const link of group.querySelectorAll('a')) {
        // Use the shared opener even for modified clicks; the old href only pointed to the app home.
        link.setAttribute('href', '#');
        const openInTab = (event) => {
          if (event.button !== 1 && !event.ctrlKey && !event.metaKey) return;
          event.preventDefault();
          event.stopImmediatePropagation();
          const item = items.find((hit) => hit.uri === link.dataset.uri);
          if (item) this._open(item, link, true);
        };
        link.addEventListener('click', openInTab, { capture: true });
        link.addEventListener('auxclick', openInTab);
      }
    }
    return groups;
  }

  _open(item, link, tab = false) {
    if (!parts(item.uri)) return;
    link.setAttribute('data-hoard-uri', item.uri);
    if (item.locator) link.setAttribute('data-hoard-locator', item.locator);
    return detailLinks.open(link, { tab });
  }
}

customElements.define('darwin-related', DarwinRelated);
