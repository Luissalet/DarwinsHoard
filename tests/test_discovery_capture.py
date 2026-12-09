from darwin_hoard.hoard_link import fam_know
from tests.test_app import client


def call(client, name, **arguments):
    return client.post("/api/ui/call", json={"name": name, "arguments": arguments}).raise_for_status().json()


def test_add_note_creates_a_proposal_without_resetting_it(client):
    arguments = {"text": "Synthetic tidal calendar", "target": "fixture", "channel": "manual"}
    saved = call(client, "darwin_add", **arguments)
    source = saved["sources"][0]
    proposal = source["proposals"][0]
    assert source["source"]["kind"] == "idea"
    assert (proposal["target"], proposal["state"]) == ("fixture", "pendiente")

    call(client, "darwin_set_state", entity="proposals", id=proposal["id"], field="state", value="aceptada")
    repeated = call(client, "darwin_add", **arguments)
    assert repeated["capture_id"] == saved["capture_id"]
    assert repeated["sources"][0]["existing"]
    proposals = repeated["sources"][0]["proposals"]
    assert [(row["id"], row["state"]) for row in proposals] == [(proposal["id"], "aceptada")]


def test_add_family_address_keeps_the_locator_and_fills_an_unavailable_title(client, monkeypatch):
    uri = "hoard://fixture/document/7"
    calls = []

    def fixture_get(uris, **kwargs):
        calls.append(uris)
        if len(calls) == 1:
            return {"ok": False, "kind": "timeout"}
        return {"ok": True, "result": {"items": [{"uri": uri, "title": "Synthetic document"}]}}

    monkeypatch.setattr(fam_know, "get", fixture_get)
    address = f"{uri}#page:3"
    first = call(client, "darwin_add", text=address, note="Invented context")["sources"][0]["source"]
    assert first["title"] == uri
    assert first["summary"] == f"Invented context\n\n{address}"
    assert first["meta"]["family_uri"] == uri

    repeated = call(client, "darwin_add", text=f"{uri}#page:4")["sources"][0]
    assert repeated["existing"]
    assert repeated["source"]["id"] == first["id"]
    assert repeated["source"]["title"] == "Synthetic document"
    assert repeated["source"]["summary"] == first["summary"]
    assert calls == [[uri], [uri]]


def test_search_saved_family_address_returns_only_its_discovery(client, monkeypatch):
    uri = "hoard://fixture/document/7"
    second = "hoard://fixture/document/8"

    def fixture_get(uris, **kwargs):
        return {"ok": True, "result": {"items": [{"uri": item, "title": f"Invented {number}"} for number, item in enumerate(uris)]}}

    monkeypatch.setattr(fam_know, "get", fixture_get)
    saved = call(client, "darwin_add", text=f"{uri}#page:3 {second}")
    ids = {row["source"]["meta"]["family_uri"]: row["source"]["id"] for row in saved["sources"]}
    assert len(ids) == 2

    found = client.get("/api/discoveries", params={"q": f"{uri}#page:4"}).raise_for_status().json()
    assert [row["id"] for row in found["items"]] == [ids[uri]]
    detail = call(client, "darwin_source", key=uri)
    assert detail["source"]["id"] == ids[uri]
