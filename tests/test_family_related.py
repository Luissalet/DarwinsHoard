"""«Relacionado en la familia» on a discovery: the shared routes, the scope fixed by the server (personal, whatever the
page asks), Darwin left out of its own answer, and the detail view mounting <hoard-related>. The memory is a fake recall
(no hub); the detail is drawn by the real openDetail with stubbed helpers in node."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.hoard_link import fam_related
from darwin_hoard.main import RELATED_SCOPE, create_app

STATIC = Path(__file__).resolve().parents[1] / "darwin_hoard" / "static"
P = {"sphere": "personal", "project": None, "world": None}


def hit(uri, title, scope=P):
    return {"uri": uri, "title": title, "kind": uri.split("/")[3], "by_app": uri.split("/")[2], "snippet": "Invented",
            "scope": scope, "score": 0.5, "source": {}}


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9",
                 hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def memory(monkeypatch):
    calls = []
    hits = [hit("hoard://darwin/source/2", "Another discovery of this app"),
            hit("hoard://links/link/l1", "Invented article about the tool"),
            hit("hoard://talos/minutes/m1", "Work minutes", {"sphere": "work", "project": None, "world": None}),
            hit("hoard://hypatia/document/s1", "Subject source", {"sphere": "personal", "project": "hypatia:sub1", "world": None}),
            hit("hoard://kafka/document/d1", "Invented bill")]

    def recall(query, scope=None, **kw):
        calls.append({"query": query, "scope": scope, **kw})
        return {"ok": True, "result": {"hits": hits}}

    monkeypatch.setattr(fam_related._know, "recall", recall)
    monkeypatch.setattr(fam_related, "_apps", lambda timeout: {})
    fam_related.forget()
    yield calls
    fam_related.forget()


def test_routes_are_served_before_the_spa(client):
    script = client.get("/api/family/related.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert "customElements.define" in script.text
    body = client.get("/api/family/related").json()           # JSON, not the SPA's index.html
    assert body["ok"] is True and body["reason"] == "no_query"


def test_scope_is_personal_whatever_the_page_asks_and_darwin_is_left_out(client, memory):
    r = client.get("/api/family/related", params={"uri": "hoard://darwin/source/1", "title": "invented/tool",
                                                  "text": "An invented summary of a tool", "scope": "work"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert RELATED_SCOPE == {"sphere": "personal"}
    assert memory[0]["scope"] == {"sphere": "personal"}
    assert len(memory[0]["query"]) <= fam_related.MAX_QUERY_CHARS
    assert [i["uri"] for i in body["items"]] == ["hoard://links/link/l1", "hoard://kafka/document/d1"]


def test_page_loads_the_element_as_a_module():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script type="module" src="/api/family/related.js"></script>' in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_detail_view_mounts_the_element_for_the_discovery():
    source = STATIC / "app.js"
    code = r'''
const fs = require('node:fs'), vm = require('node:vm');
const text = fs.readFileSync(process.argv[1], 'utf8');
const start = text.indexOf('async function openDetail(');
const fn = text.slice(start, text.indexOf('\nconst COVERAGE', start));
const detail = { innerHTML: '', querySelectorAll: () => [], querySelector: () => null };
const stub = { addEventListener() {} };
const ctx = {
  state: { names: {} }, document: { querySelectorAll: () => [] }, $: (id) => (id === 'detail' ? detail : stub),
  api: async () => ({ source: { id: 7, title: 'invented/tool "x"', repo: 'invented/tool', summary: 'An invented summary.', key: 'k', meta: {} },
    state: 'pending', proof: null, aliases: [], fitness: null, comments: [], proposals: [], deliveries: [], captures: [] }),
  esc: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  plain: (s) => s, chip: () => '', proofChip: () => '', whenFull: () => '', appName: (a) => a, appChip: () => '',
  commentCard: () => '', quoteBlock: () => '', ancestry: () => '', fail: (e) => { throw e; },
  CHANNEL_LABEL: {}, STATE_LABEL: {}, RELATION_LABEL: {}, VERIF_LABEL: {}, PROPOSAL_STATES: [],
};
vm.runInNewContext(fn + '\nopenDetail(7).then(() => { result = $("detail").innerHTML; });', ctx);
setTimeout(() => console.log(JSON.stringify({ html: ctx.result })), 50);
'''
    done = subprocess.run(["node", "-e", code, str(source)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    html = json.loads(done.stdout.strip().splitlines()[-1])["html"]
    assert 'id="detail-summary"' in html
    tail = html[html.index("<hoard-related"):]
    assert 'uri="hoard://darwin/source/7"' in tail and 'text-from="#detail-summary"' in tail and 'lang="es"' in tail
    assert 'title="invented/tool &quot;x&quot;"' in tail                  # escaped like the rest of the detail
    assert "scope=" not in tail                                            # the scope is the server's
