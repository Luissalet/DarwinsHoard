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
