import pytest

from darwin_hoard import query, views
from darwin_hoard.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "reviews.db")
    s.upsert_source(repo="org/example", meta={"pinned": True})
    yield s
    s.close()


def test_exploration_is_independent_and_reappears(store):
    assert query.find(store, queue="sin_revision")["total"] == 1
    store.record_review(1, "revisada", "Scope confirmed", 0, 0, "agent")
    assert query.find(store, queue="decidir")["total"] == 1
    assert query.find(store, queue="revisada")["items"][0]["pinned"]
    with pytest.raises(ValueError):
        store.record_review(1, "sin_accion", "Stale", 0, 0, "agent")
    store.add_capture(capture_key="a", channel="manual", source_id=1)
    assert query.find(store, queue="revisar")["total"] == 1
    with pytest.raises(ValueError):
        store.record_review(1, "sin_accion", "Stale", 0, 1, "agent")
    store.record_review(1, "sin_accion", "Already covered", 1, 1, "agent")
    store.add_capture(capture_key="a", channel="manual", source_id=1)
    assert query.find(store, queue="resuelta")["total"] == 1
    g = query.genealogy(store, source_id=1)
    assert [r["note"] for r in g["reviews"]] == ["Scope confirmed", "Already covered"]
    assert g["state"] == "sin_propuesta" and not g["deliveries"]


def test_generic_placeholder_is_history_only(store):
    generic = store.upsert_proposal(key="generic", source_id=1, origin="radar")
    assert views.proposals(store, current=True)["total"] == 1
    store.upsert_proposal(key="target", source_id=1, target="alpha", state="descartada")
    assert query.find(store, queue="decidir")["total"] == 0
    assert query.find(store, queue="con_decision")["items"][0]["follow_up"]["superseded_ids"] == [generic]
    assert views.proposals(store, current=True)["counts"]["pendiente"] == 0
    assert views.proposals(store, state="pendiente")["total"] == 1
    store.upsert_proposal(key="unrelated", source_id=1, origin="manual")
    assert views.proposals(store, current=True, state="pendiente")["total"] == 1
    assert query.find(store, queue="decidir")["total"] == 1


def test_action_keeps_open_units_and_proof_separate(store):
    a = store.upsert_proposal(key="a", source_id=1, target="one", state="aceptada")
    b = store.upsert_proposal(key="b", source_id=1, target="two", state="aceptada")
    store.upsert_delivery(key="done", source_id=1, target="one", proposal_id=a, implementation="integrada")
    store.record_review(1, "sin_accion", "No more candidates", 0, 0, "agent")
    assert query.find(store, queue="implementar", target="one")["total"] == 0
    assert query.find(store, queue="verificar", target="one")["total"] == 1
    assert query.find(store, queue="implementar", target="two")["total"] == 1
    f = query.find(store)["items"][0]["follow_up"]
    assert f["open_ids"] == [b] and f["pending_targets"] == ["two"]
    assert f["actions"] == ["implementar", "verificar"]


def test_missing_reopen_and_merge(store):
    store.record_review(1, "faltan_datos", "Missing URL", 0, 0, "agent")
    assert query.find(store, queue="faltan_datos")["total"] == 1
    store.record_review(1, "reabrir", "Retry", 0, 1, "agent")
    assert query.find(store, queue="revisar")["total"] == 1
    target = store.upsert_source(repo="org/correct")
    store.correct_source(1, target)
    assert len(query.genealogy(store, source_id=target)["reviews"]) == 2


def test_late_capture_link_reopens_once(store):
    store.record_review(1, "sin_accion", "No change", 0, 0, "agent")
    store.add_capture(capture_key="late", channel="manual")
    for _ in range(2):
        store.add_capture(capture_key="late", channel="manual", source_id=1)
    g = query.genealogy(store, source_id=1)
    assert g["source"]["captures"] == len(g["captures"]) == 1
    assert g["follow_up"]["stage"] == "revisar"


def test_final_receipt_for_same_proposal_supersedes_partial(store):
    p = store.upsert_proposal(key="p", target="app", source_id=1, capability_key="blend", state="aceptada")
    store.upsert_delivery(key="early", source_id=1, proposal_id=p, target="app", implementation="parcial")
    store.upsert_delivery(key="final", source_id=1, proposal_id=p, target="app", capability_key="blend",
                          implementation="integrada", verification="probada")
    assert query.find(store)["items"][0]["follow_up"]["actions"] == ["resuelta"]
