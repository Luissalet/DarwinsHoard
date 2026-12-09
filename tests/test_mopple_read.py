"""darwin_find with knowledge.backend = mopple: Mopple ranks, the local rows answer in the local shape, the local answer is the fallback.
Mopple is never contacted: every recall is a fake."""
from __future__ import annotations

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.main import create_app
from darwin_hoard.mopple_shadow import LOG_NAME

SETTING = "knowledge.backend"


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9", hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        for name in ("memory-one", "memory-two", "unrelated"):
            c.post("/api/ui/call", json={"name": "darwin_add", "arguments": {"text": f"https://github.com/acme/{name}", "target": "links"}})
        yield c


class FakeMopple:
    def __init__(self, uris=None, envelope=None, delay=0.0, raises=None):
        self.uris, self.envelope, self.delay, self.raises = uris or [], envelope, delay, raises
        self.calls: list[dict] = []

    def __call__(self, query, limit, timeout_s):
        self.calls.append({"query": query, "limit": limit, "timeout_s": timeout_s})
        if self.delay:
            time.sleep(self.delay)
        if self.raises:
            raise self.raises
        if self.envelope is not None:
            return self.envelope
        return {"ok": True, "via": "mopple", "result": {"ok": True, "hits": [{"uri": u, "kind": u.split("/")[3]} for u in self.uris]}}


def svc_of(client):
    return client.app.state.services


def find(client, query="memory", **extra):
    response = client.post("/api/ui/call", json={"name": "darwin_find", "arguments": {"query": query, **extra}})
    assert response.status_code == 200
    return response.json()


def use(client, fake, backend="mopple"):
    svc_of(client).shadow._recall = fake
    assert client.put("/api/settings", json={SETTING: backend}).status_code == 200


def knowledge(client):
    return client.get("/api/health").json()["knowledge"]


def ids_by_repo(client):
    return {r["repo"].split("/")[-1]: r["id"] for r in svc_of(client).store.q("SELECT id, repo FROM sources")}


def source_uri(i):
    return f"hoard://darwin/source/{int(i)}"


def capture_of(client, source_id):
    return svc_of(client).store.q("SELECT id FROM captures WHERE source_id=? ORDER BY id LIMIT 1", [source_id])[0]["id"]


def local_answer(client, **extra):
    client.put("/api/settings", json={SETTING: "local"})
    return find(client, **extra)


def test_the_answer_has_the_local_shape_in_mopple_order(client):
    local = local_answer(client)
    assert local["total"] == 2
    by_id = {it["id"]: it for it in local["items"]}
    reversed_ids = [it["id"] for it in local["items"]][::-1]
    fake = FakeMopple([source_uri(i) for i in reversed_ids])
    use(client, fake)
    answer = find(client)
    assert set(answer) == set(local) and answer["total"] == 2 and answer["offset"] == local["offset"] and answer["limit"] == local["limit"]
    assert [it["id"] for it in answer["items"]] == reversed_ids                     # Mopple's order, not the local one
    assert all(it == by_id[it["id"]] for it in answer["items"])                     # hydrated: the very same rows
    assert len(fake.calls) == 1 and fake.calls[0]["query"] == "memory" and fake.calls[0]["timeout_s"] > 0
    k = knowledge(client)
    assert k["effective"] == "mopple" and k["served_by_mopple"] == 1 and k["fallbacks"] == 0 and k["last_fallback_reason"] == ""
    assert not (svc_of(client).config.data_dir / LOG_NAME).exists()                 # no shadow comparison in this mode


def test_captures_map_to_their_sources_and_unknown_ids_drop(client):
    ids = ids_by_repo(client)
    uris = ["hoard://darwin/source/999999", source_uri(ids["unrelated"]), f"hoard://darwin/capture/{capture_of(client, ids['memory-one'])}",
            "hoard://darwin/capture/999999", "hoard://coase/source/1", source_uri(ids["unrelated"])]
    use(client, FakeMopple(uris))
    answer = find(client)
    assert [it["id"] for it in answer["items"]] == [ids["unrelated"], ids["memory-one"]] and answer["total"] == 2
    assert knowledge(client)["served_by_mopple"] == 1


def test_paging_slices_mopple_order(client):
    ids = ids_by_repo(client)
    order = [ids["memory-two"], ids["unrelated"], ids["memory-one"]]
    use(client, FakeMopple([source_uri(i) for i in order]))
    first, second = find(client, limit=2), find(client, limit=2, offset=2)
    assert first["total"] == second["total"] == 3
    assert [it["id"] for it in first["items"]] == order[:2] and [it["id"] for it in second["items"]] == order[2:]
    assert (first["offset"], first["limit"], second["offset"], second["limit"]) == (0, 2, 2, 2)


def test_local_filters_apply_to_mopple_hits(client):
    ids = ids_by_repo(client)
    use(client, FakeMopple([source_uri(i) for i in ids.values()]))
    answer = find(client, kind="no-such-kind")
    assert answer["total"] == 0 and answer["items"] == []                            # nothing local either: served, not a fallback
    assert knowledge(client)["fallbacks"] == 0


@pytest.mark.parametrize("fake,reason", [
    (FakeMopple(envelope={"ok": False, "kind": "hub_down", "error": "no hub", "via": "mopple"}), "error: hub_down"),
    (FakeMopple(raises=RuntimeError("boom")), "error: RuntimeError"),
    (FakeMopple(envelope=["not", "a", "dict"]), "error: bad_envelope"),
    (FakeMopple([]), "empty"),
    (FakeMopple(["hoard://darwin/source/999999", "hoard://darwin/capture/999999"]), "empty"),
])
def test_fallbacks_serve_the_local_answer(client, fake, reason):
    local = local_answer(client)
    use(client, fake)
    assert find(client) == local
    k = knowledge(client)
    assert k["fallbacks"] == 1 and k["last_fallback_reason"] == reason and k["served_by_mopple"] == 0


def test_a_slow_mopple_falls_back_within_the_threshold(client):
    local = local_answer(client)
    gate = threading.Event()
    fake = FakeMopple([source_uri(1)])
    slow = lambda q, limit, timeout_s: (gate.wait(5), fake(q, limit, timeout_s))[1]
    use(client, slow)
    svc_of(client).mopple_read.timeout_s = 0.2
    started = time.perf_counter()
    assert find(client) == local
    assert time.perf_counter() - started < 1.5
    gate.set()
    k = knowledge(client)
    assert k["fallbacks"] == 1 and k["last_fallback_reason"] == "timeout" and k["timeout_s"] == 0.2


@pytest.mark.parametrize("extra", [{"query": ""}, {"order": "title"}, {"query": "#12"}, {"query": "acme/memory-one"},
                                   {"query": "https://github.com/acme/memory-one"}])
def test_exact_lookups_and_explicit_orders_stay_local(client, extra):
    local = local_answer(client, **extra)
    fake = FakeMopple([source_uri(1)])
    use(client, fake)
    assert find(client, **extra) == local and fake.calls == []
    k = knowledge(client)
    assert k["local_only"] == 1 and k["fallbacks"] == 0 and k["served_by_mopple"] == 0


def test_local_and_shadow_never_use_the_reader(client):
    fake = FakeMopple([source_uri(1)])
    for backend in ("local", "shadow"):
        use(client, fake, backend=backend)
        find(client)
    assert svc_of(client).shadow.drain()
    k = knowledge(client)
    assert k["served_by_mopple"] == k["fallbacks"] == k["local_only"] == 0
    assert len(fake.calls) == 1                                                     # the one shadow comparison


def test_shadow_maps_captures_to_sources(client):
    ids = ids_by_repo(client)
    use(client, FakeMopple([f"hoard://darwin/capture/{capture_of(client, ids['memory-one'])}", "hoard://darwin/capture/999999"]), backend="shadow")
    find(client)
    assert svc_of(client).shadow.drain()
    (row,) = [json.loads(line) for line in (svc_of(client).config.data_dir / LOG_NAME).read_text(encoding="utf-8").splitlines()]
    assert row["mopple_ids"] == [f"sources:{ids['memory-one']}"] and row["unmapped_mopple_uris"] == ["hoard://darwin/capture/999999"]
    assert knowledge(client)["mean_local_recall"] == 0.5                             # one of the two local hits
