"""One test, one delivery, and the reference seen before writing."""
import pytest

from darwin_hoard import query
from darwin_hoard.agent_tools import CheckDeliveryArgs
from darwin_hoard.errors import DarwinError
from darwin_hoard.functional_checks import record
from darwin_hoard.store import Store


@pytest.fixture
def store(tmp_path):
    db = Store(tmp_path / "ledger.db")
    sid = db.upsert_source(repo="sample/demo")
    for scope in ("parcial", "integrada", "sin_implementar", "sustituida"):
        db.upsert_delivery(key=scope, source_id=sid, target="one", repo="One", commit_sha="1234567",
                           implementation=scope, verification="documentada")
    return db


def receipt(s, i=1):
    return next(d for d in query.genealogy(s, source_id=1)["deliveries"] if d["id"] == i)


def submit(db, i=1, **change):
    fields = dict(delivery_id=i, revision=receipt(db, i)["check_revision"] if i < 5 else "0" * 64,
                  scenario="Example", observed="Result", result="correcta", environment="aislado",
                  evidence_ref="view.log", by="ui")
    return record(db, **{**fields, **change})


@pytest.mark.parametrize("i", [1, 2])
def test_pass_preserves_scope_and_retry(store, i):
    before = receipt(store, i)
    passed = submit(store, i)
    assert not passed["existing"]
    after = receipt(store, i)
    assert after["verification"] == "probada"
    assert after["implementation"] == before["implementation"]
    assert passed["check_revision"] == after["check_revision"] != before["check_revision"]
    assert after["checks"][0]["history_id"] == after["history"][-1]["id"]
    assert after["checks"][0]["evidence_ref"] == "view.log"
    assert not after["checks"][0]["previous_reference"]
    assert submit(store, i, revision=before["check_revision"])["existing"]
    for kw in (dict(by="agent"), dict(observed="other")):
        with pytest.raises(DarwinError, match="changed"):
            submit(store, i, revision=before["check_revision"], **kw)
    assert len(receipt(store, i)["checks"]) == 1
    assert submit(store, i)["check_id"] != passed["check_id"]
    assert len(receipt(store, i)["checks"]) == 2
    assert receipt(store, 3-i)["verification"] == "documentada"


@pytest.mark.parametrize("result", ["fallida", "bloqueada"])
def test_negative_outcome_and_recovery(store, result):
    submit(store)
    submit(store, result=result, environment="habitual")
    assert receipt(store)["verification"] == "recomprobar"
    submit(store, environment="habitual")
    now = receipt(store)
    assert [c["result"] for c in now["checks"]] == ["correcta", result, "correcta"]
    assert now["verification"] == "probada"


@pytest.mark.parametrize("i", [3, 4, 5])
def test_ineligible(store, i):
    with pytest.raises(DarwinError):
        submit(store, i)
    assert not store.q("SELECT * FROM delivery_checks")


@pytest.mark.parametrize("field", ["observed", "scenario", "environment", "result"])
def test_invalid(store, field):
    with pytest.raises(DarwinError):
        submit(store, **{field: "  "})
    assert not receipt(store)["history"]


def test_correction_then_reversal_requires_new_test(store):
    submit(store)
    before = receipt(store)
    with store.tx() as c:
        for sha in ("2222222", "1234567"):
            c.execute("UPDATE deliveries SET commit_sha=? WHERE id=1", (sha,))
    after = receipt(store)
    assert after["verification"] == "recomprobar"
    assert after["checks"][0]["previous_reference"]
    assert after["check_revision"] != before["check_revision"]
    with pytest.raises(DarwinError):
        submit(store, revision=before["check_revision"])
    submit(store)
    assert [t["previous_reference"] for t in receipt(store)["checks"]] == [False, True]


def test_note_prevents_stale_write(store):
    old = receipt(store)
    store.set_state("deliveries", 1, "verification", "recomprobar", note="review")
    with pytest.raises(DarwinError):
        submit(store, revision=old["check_revision"])
    submit(store)
    assert receipt(store)["history"][0]["note"] == "review"


def test_rejects_long_evidence():
    with pytest.raises(ValueError):
        CheckDeliveryArgs(delivery_id=1, revision="a"*64, result="correcta", environment="aislado",
                          scenario="run", observed="ok", evidence_ref="a"*351)


def test_queue_tracks_fail_and_recovery(store):
    sid = store.upsert_source(repo="sample/another")
    i = store.upsert_delivery(key="new", source_id=sid, target="one", repo="One", commit_sha="7654321",
                              implementation="integrada", verification="documentada")
    for result in ("correcta", "fallida", "bloqueada", "correcta"):
        d = query.genealogy(store, source_id=sid)["deliveries"][0]
        record(store, delivery_id=i, revision=d["check_revision"], scenario="Export", observed="Result",
               environment="habitual", result=result, evidence_ref="", by="ui")
        actions = query.genealogy(store, source_id=sid)["follow_up"]["actions"]
        assert ("verificar" in actions) == (result != "correcta")
