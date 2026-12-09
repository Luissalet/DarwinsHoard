from darwin_hoard.hoard_link import fam_know
from tests.test_app import client


def test_publish_discovery_uses_the_canonical_memory_address(client, monkeypatch):
    store = client.app.state.services.store
    source_id = store.upsert_source(title="Tidal calendar", summary="Compare forecasts", url="https://example.test/tides")
    receipts = []

    def remember(item, *, idempotency_key, timeout_s):
        receipts.append((item, idempotency_key))
        return {"ok": len(receipts) == 2, "queued": len(receipts) == 1}

    monkeypatch.setattr(fam_know, "remember", remember)
    payload = {"name": "darwin_publish_source", "arguments": {"source_id": source_id}}
    first = client.post("/api/ui/call", json=payload).raise_for_status().json()
    second = client.post("/api/ui/call", json=payload).raise_for_status().json()
    uri = f"hoard://darwin/source/{source_id}"
    assert first == {"uri": uri, "status": "queued"}
    assert second == {"uri": uri, "status": "published"}
    assert receipts[0] == receipts[1]
    item = receipts[0][0]
    assert (item["uri"], item["title"], item["text"]) == (uri, "Tidal calendar", "Compare forecasts\nhttps://example.test/tides")
