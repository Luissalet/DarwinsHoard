"""darwin_find with knowledge.backend = mopple: Mopple finds, the local rows answer in the local shape, the local answer is the fallback.
knowledge.match = strict (default) must give exactly the local answer; semantic keeps Mopple's ranking.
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
MATCH = "knowledge.match"


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9", hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        for name in ("memory-one", "memory-two", "unrelated"):
            add(c, name)
        yield c


def add(c, name):
    c.post("/api/ui/call", json={"name": "darwin_add", "arguments": {"text": f"https://github.com/acme/{name}", "target": "links"}})


class FakeMopple:
    """Mopple's recall. With match/order/offset it answers the paged way (a slice of ``uris`` plus ``total``), else the classic way."""

    def __init__(self, uris=None, envelope=None, delay=0.0, raises=None, paged=True, total_bias=0):
        self.uris, self.envelope, self.delay, self.raises = uris or [], envelope, delay, raises
        self.paged, self.total_bias = paged, total_bias
        self.calls: list[dict] = []

    def __call__(self, query, limit, timeout_s, **options):
        self.calls.append({"query": query, "limit": limit, "timeout_s": timeout_s, **options})
        if self.delay:
            time.sleep(self.delay)
        if self.raises:
            raise self.raises
        if self.envelope is not None:
            return self.envelope
        hits = lambda uris: [{"uri": u, "kind": u.split("/")[3]} for u in uris]
        if options and self.paged:
            offset = options.get("offset") or 0
            page = self.uris[offset:offset + limit]
            total = len(self.uris) + self.total_bias
            return {"ok": True, "via": "mopple", "result": {"ok": True, "hits": hits(page), "total": total, "has_more": offset + len(page) < total,
                                                            "match": options.get("match"), "order": options.get("order"), "offset": offset}}
        return {"ok": True, "via": "mopple", "result": {"ok": True, "hits": hits(self.uris)}}


def svc_of(client):
    return client.app.state.services


def find(client, query="memory", **extra):
    response = client.post("/api/ui/call", json={"name": "darwin_find", "arguments": {"query": query, **extra}})
    assert response.status_code == 200
    return response.json()


def use(client, fake, backend="mopple", match=None, fresh_s=0):
    svc_of(client).shadow._recall = fake
    svc_of(client).mopple_read.fresh_s = fresh_s           # the fixture's rows are all fresh: only the tests about it keep them
    assert client.put("/api/settings", json={SETTING: backend, **({MATCH: match} if match else {})}).status_code == 200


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


def ids_of(answer):
    return [it["id"] for it in answer["items"]]


# ---------------------------------------------------------------------- strict (default)
def test_strict_gives_the_local_answer_whatever_mopples_order(client):
    local = local_answer(client)
    assert local["total"] == 2
    fake = FakeMopple([source_uri(i) for i in ids_of(local)][::-1])
    use(client, fake)
    assert find(client) == local                                                    # same rows, local order, same total and paging
    assert fake.calls == [{"query": "memory", "limit": 500, "timeout_s": fake.calls[0]["timeout_s"], "offset": 0, "match": "all", "order": "recent"}]
    k = knowledge(client)
    assert k["effective"] == "mopple" and k["match"] == "strict" and k["served_by_mopple"] == 1 and k["fallbacks"] == 0
    assert k["last_mopple_calls"] == 1 and k["routed_local"] == 0
    assert not (svc_of(client).config.data_dir / LOG_NAME).exists()                 # no shadow comparison in this mode


def test_strict_maps_captures_drops_unknown_ids_and_applies_the_local_word_test(client):
    ids = ids_by_repo(client)
    uris = ["hoard://darwin/source/999999", source_uri(ids["unrelated"]), f"hoard://darwin/capture/{capture_of(client, ids['memory-one'])}",
            "hoard://darwin/capture/999999", "hoard://coase/source/1"]
    use(client, FakeMopple(uris))
    answer = find(client)
    assert ids_of(answer) == [ids["memory-one"]] and answer["total"] == 1             # «unrelated» has no «memory»: Mopple's extra drops
    assert knowledge(client)["served_by_mopple"] == 1


def test_strict_pages_are_the_local_pages_without_overlap_or_gaps(client):
    for n in range(3, 9):
        add(client, f"memory-{n}")
    local = local_answer(client, limit=500)
    every = ids_of(local)
    assert local["total"] == len(every) == 8
    caps = [f"hoard://darwin/capture/{capture_of(client, i)}" for i in every]
    uris = [source_uri(i) for i in every[::2]] + caps[::-1]                          # any order, sources and their captures mixed
    fake = FakeMopple(uris)
    use(client, fake)
    svc_of(client).mopple_read.page = 3                                             # several Mopple calls per search
    seen = []
    for offset in range(0, 10, 3):
        page = find(client, limit=3, offset=offset)
        assert page == local_answer(client, limit=3, offset=offset)
        use(client, fake)
        assert page["total"] == 8 and (page["offset"], page["limit"]) == (offset, 3)
        seen += ids_of(page)
    assert seen == every                                                            # consecutive pages: no overlap, no gap
    assert sorted({c["offset"] for c in fake.calls}) == list(range(0, len(uris), 3))
    assert knowledge(client)["last_mopple_calls"] == -(-len(uris) // 3)


def test_strict_several_words_ask_for_any_content_word_and_keep_the_local_and(client):
    local = local_answer(client, query="acme memory")
    fake = FakeMopple([source_uri(i) for i in ids_by_repo(client).values()])
    use(client, fake)
    assert find(client, query="acme memory") == local and local["total"] == 2
    assert fake.calls[0]["match"] == "text" and fake.calls[0]["query"] == "acme memory"


def test_strict_adds_fresh_rows_mopple_has_not_imported_yet(client):
    local = local_answer(client)
    use(client, FakeMopple([]), fresh_s=3600)
    assert find(client) == local
    k = knowledge(client)
    assert k["served_by_mopple"] == 1 and k["fallbacks"] == 0


def test_strict_asks_for_every_word_that_contains_a_query_word(client):
    add(client, "memorybank")
    local = local_answer(client, query="memor")
    assert local["total"] == 3
    fake = FakeMopple([source_uri(i) for i in ids_by_repo(client).values()])
    use(client, fake)
    assert find(client, query="memor") == local
    asked = fake.calls[0]["query"].split()
    assert asked[0] == "memor" and {"memory", "memorybank"} <= set(asked) and fake.calls[0]["match"] == "text"
    assert all("memor" in word for word in asked) and knowledge(client)["last_terms"] == len(asked)


@pytest.mark.parametrize("text,reason,max_terms", [("memory,", "punctuation", 64), ("on", "stopword_variant", 64),
                                                   ("acme memory", "too_many_variants", 1)])
def test_strict_routes_what_mopple_cannot_ask_for_to_the_local_search(client, text, reason, max_terms):
    local = local_answer(client, query=text)
    fake = FakeMopple([source_uri(1)])
    use(client, fake)
    svc_of(client).mopple_read.max_terms = max_terms
    assert find(client, query=text) == local and fake.calls == []
    k = knowledge(client)
    assert k["local_only"] == 1 and k["routed_local"] == 1 and k["last_local_reason"] == reason and k["served_by_mopple"] == 0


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
    (FakeMopple([source_uri(1)], paged=False), "error: no_total"),                  # an older Mopple without paged recall
    (FakeMopple([source_uri(1)], total_bias=5), "incomplete"),
])
def test_fallbacks_serve_the_local_answer(client, fake, reason):
    local = local_answer(client)
    use(client, fake)
    assert find(client) == local
    k = knowledge(client)
    assert k["fallbacks"] == 1 and k["last_fallback_reason"] == reason and k["served_by_mopple"] == 0


def test_a_list_longer_than_the_window_is_answered_locally(client):
    local = local_answer(client)
    fake = FakeMopple([source_uri(i) for i in ids_by_repo(client).values()])
    use(client, fake)
    svc_of(client).mopple_read.max_items = 2
    assert find(client) == local and len(fake.calls) == 1
    assert knowledge(client)["last_fallback_reason"] == "over_window"


@pytest.mark.parametrize("match", ["strict", "semantic"])
def test_a_slow_mopple_falls_back_within_the_threshold(client, match):
    local = local_answer(client)
    gate = threading.Event()
    fake = FakeMopple([source_uri(1)])
    slow = lambda q, limit, timeout_s, **o: (gate.wait(5), fake(q, limit, timeout_s, **o))[1]
    use(client, slow, match=match)
    svc_of(client).mopple_read.timeout_s = 0.2
    try:
        assert find(client) == local
        k = knowledge(client)
    finally:
        gate.set()
    assert k["fallbacks"] == 1 and k["last_fallback_reason"] == "timeout" and k["timeout_s"] == 0.2


@pytest.mark.parametrize("extra", [{"query": ""}, {"order": "title"}, {"query": "#12"}, {"query": "acme/memory-one"},
                                   {"query": "https://github.com/acme/memory-one"}])
def test_exact_lookups_and_explicit_orders_stay_local(client, extra):
    local = local_answer(client, **extra)
    fake = FakeMopple([source_uri(1)])
    use(client, fake)
    assert find(client, **extra) == local and fake.calls == []
    k = knowledge(client)
    assert k["local_only"] == 1 and k["fallbacks"] == 0 and k["served_by_mopple"] == 0 and k["routed_local"] == 0


def test_the_match_setting_is_validated(client):
    assert client.put("/api/settings", json={MATCH: "fuzzy"}).status_code == 400
    assert client.put("/api/settings", json={MATCH: "semantic"}).status_code == 200
    assert knowledge(client)["match"] == "semantic"


# ---------------------------------------------------------------------- semantic (the earlier behaviour)
def test_semantic_answers_in_mopple_order_with_one_classic_call(client):
    local = local_answer(client)
    by_id = {it["id"]: it for it in local["items"]}
    reversed_ids = ids_of(local)[::-1]
    fake = FakeMopple([source_uri(i) for i in reversed_ids])
    use(client, fake, match="semantic")
    answer = find(client)
    assert set(answer) == set(local) and answer["total"] == 2 and answer["offset"] == local["offset"] and answer["limit"] == local["limit"]
    assert ids_of(answer) == reversed_ids                                           # Mopple's order, not the local one
    assert all(it == by_id[it["id"]] for it in answer["items"])                     # hydrated: the very same rows
    assert fake.calls == [{"query": "memory", "limit": 100, "timeout_s": fake.calls[0]["timeout_s"]}]   # no paged options
    k = knowledge(client)
    assert k["match"] == "semantic" and k["served_by_mopple"] == 1 and k["fallbacks"] == 0


def test_semantic_keeps_mopples_extras_and_pages_through_its_window(client):
    ids = ids_by_repo(client)
    order = [ids["memory-two"], ids["unrelated"], ids["memory-one"]]
    use(client, FakeMopple([source_uri(i) for i in order]), match="semantic")
    first, second = find(client, limit=2), find(client, limit=2, offset=2)
    assert first["total"] == second["total"] == 3                                   # «unrelated» kept: no local word test
    assert ids_of(first) == order[:2] and ids_of(second) == order[2:]
    assert (first["offset"], first["limit"], second["offset"], second["limit"]) == (0, 2, 2, 2)


def test_semantic_sends_the_query_as_typed(client):
    fake = FakeMopple([source_uri(i) for i in ids_by_repo(client).values()])
    use(client, fake, match="semantic")
    find(client, query="memor")
    find(client, query="on")
    assert [c["query"] for c in fake.calls] == ["memor", "on"] and knowledge(client)["routed_local"] == 0


# ---------------------------------------------------------------------- the other backends
def test_local_and_shadow_never_use_the_reader(client):
    fake = FakeMopple([source_uri(1)])
    for backend in ("local", "shadow"):
        use(client, fake, backend=backend)
        find(client)
    assert svc_of(client).shadow.drain()
    k = knowledge(client)
    assert k["served_by_mopple"] == k["fallbacks"] == k["local_only"] == 0
    assert len(fake.calls) == 1 and "offset" not in fake.calls[0]                   # the one shadow comparison (first page, no paging)


def test_shadow_maps_captures_to_sources(client):
    ids = ids_by_repo(client)
    use(client, FakeMopple([f"hoard://darwin/capture/{capture_of(client, ids['memory-one'])}", "hoard://darwin/capture/999999"]), backend="shadow")
    find(client)
    assert svc_of(client).shadow.drain()
    (row,) = [json.loads(line) for line in (svc_of(client).config.data_dir / LOG_NAME).read_text(encoding="utf-8").splitlines()]
    assert row["mopple_ids"] == [f"sources:{ids['memory-one']}"] and row["unmapped_mopple_uris"] == ["hoard://darwin/capture/999999"]
    assert knowledge(client)["mean_local_recall"] == 0.5                             # one of the two local hits


def test_default_recall_sends_the_paged_options_through_the_public_client(monkeypatch):
    from darwin_hoard import mopple_shadow
    from darwin_hoard.hoard_link import fam_know
    sent = []
    monkeypatch.setattr(fam_know, "_read", lambda *a, **k: (_ for _ in ()).throw(AssertionError("private reader used")))
    monkeypatch.setattr(fam_know, "recall", lambda *a, **k: (sent.append((a, k)), {"ok": True, "result": {"hits": []}})[1])
    mopple_shadow._default_recall("memory", 100, 1.0, match="all", order="recent", offset=200)
    mopple_shadow._default_recall("memory", 50, 1.0)
    mopple_shadow._default_recall("memory", 50, 1.0, match="all", order="recent", order_by="meta.last_seen")
    assert sent[0] == (("memory", {"sphere": "personal"}, ["source", "capture"]),
                       {"limit": 100, "source_app": "darwin", "match": "all", "order": "recent", "offset": 200, "options": None, "timeout_s": 1.0})
    assert sent[1][1] == {"limit": 50, "source_app": "darwin", "options": None, "timeout_s": 1.0}
    assert sent[2][1]["options"] == {"order_by": "meta.last_seen"}


def test_strict_reads_pages_of_500_one_call_for_most_searches():
    from darwin_hoard import mopple_read
    assert mopple_read.PAGE == 500 and mopple_read.MAX_ITEMS == 1000

def test_strict_falls_back_when_results_move_between_pages(client):
    local = local_answer(client)
    source = local["items"][0]["id"]
    backend = svc_of(client).mopple_read
    backend.page = 1

    def recall(query, limit, timeout_s, **options):
        return {"ok": True, "result": {"total": 2, "hits": [{"uri": source_uri(source)}]}}

    use(client, recall)
    assert find(client) == local
    assert knowledge(client)["last_fallback_reason"] == "incomplete"
