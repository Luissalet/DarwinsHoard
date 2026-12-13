"""darwin_source on a large discovery keeps every delivery's check_revision; agents close owner decisions through the tool."""

import re

import pytest

from darwin_hoard.agent_tools import call_tool
from darwin_hoard.config import Config
from darwin_hoard.errors import DarwinError
from darwin_hoard.services import Services


@pytest.fixture
def svc(tmp_path):
    s = Services(Config(data_dir=tmp_path))
    yield s
    s.stop()
    s.store.close()


def test_large_source_keeps_control_fields_of_every_delivery(svc):
    store = svc.store
    sid = store.upsert_source(repo="org/huge", summary="x" * 3000)
    expected = set()
    for n in range(14):
        pid = store.upsert_proposal(key=f"huge->{n}", source_id=sid, target=f"app{n}", origin="agent",
                                    state="aceptada", reason="r" * 1500)
        did = store.upsert_delivery(key=f"huge->{n}@{n:07x}", source_id=sid, target=f"app{n}", proposal_id=pid,
                                    repo="Repo", commit_sha=f"{n:07x}", implementation="integrada",
                                    verification="documentada", evidence={"notes": "e" * 2500},
                                    declared={"what": "w" * 2500, "commits": [f"{n:07x}"]})
        for state in ("parcial", "integrada", "parcial", "integrada"):
            store.set_state("deliveries", did, "implementation", state, by="agent", note="n" * 400)
        expected.add(did)
    out = call_tool(svc, "darwin_source", {"id": sid})
    deliveries = {d["id"]: d for d in out["deliveries"]}
    assert set(deliveries) == expected
    assert all(re.fullmatch(r"[a-f0-9]{64}", d["check_revision"]) for d in deliveries.values())
    assert all(d["commit_sha"] and d["proposal_id"] and d["implementation"] for d in deliveries.values())
    assert len(out["proposals"]) == 14 and out["compacted"]["steps"]


def test_agent_tool_closes_owner_decision_and_explains_a_refusal(svc):
    store = svc.store
    sid = store.upsert_source(repo="org/owned")
    pid = store.upsert_proposal(key="owned->vulcan", source_id=sid, target="vulcan", origin="owner:someone",
                                state="aplazada")
    args = {"entity": "proposals", "id": pid, "field": "state"}
    with pytest.raises(DarwinError):
        call_tool(svc, "darwin_set_state", {**args, "value": "pendiente", "note": "reopen for a new look"})
    out = call_tool(svc, "darwin_set_state", {**args, "value": "descartada",
                                              "note": "Research method only; covered by the existing image-to-3D tool"})
    assert out["changed"] and out["history"][-1]["by"] == "agent"
    assert store.one("SELECT state FROM proposals WHERE id=?", (pid,))["state"] == "descartada"
