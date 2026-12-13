"""An integration may be real but cover a different proposal."""
import pytest

from darwin_hoard import query, views
from darwin_hoard.errors import DarwinError
from darwin_hoard.functional_checks import attribute, record
from darwin_hoard.store import Store


def add(s, n=2, **changes):
    sid = s.upsert_source(repo=f"test/{n}")
    pid = s.upsert_proposal(key=f"p{n}", source_id=sid, target="one", state="aceptada")
    data = dict(key=f"d{n}", source_id=sid, proposal_id=pid, target="one", repo="One", commit_sha="a"*40,
                agora_task=3, agora_space="shared", implementation="integrada", verification="documentada")
    return s.upsert_delivery(**{**data, **changes})


@pytest.fixture
def db(tmp_path):
    s = Store(tmp_path / "test.db")
    add(s, 1, repo="One's Hoard", commit_sha="aaaaaaa")
    yield s
    s.close()


def current(s, n=1):
    return query.genealogy(s, source_id=n)["deliveries"][0]


def check(s, **values):
    params = dict(delivery_id=1, revision=current(s)["check_revision"], scenario="Read the text", observed="Hello",
                  environment="aislado", result="correcta", evidence_ref="", by="ui")
    return record(s, **{**params, **values})


def change(s, action="retirar", **values):
    params = dict(delivery_id=1, proposal_id=1, revision=current(s)["check_revision"],
                  action=action, note="Reviewed scope", by="user")
    return attribute(s, **{**params, **values})


def test_new_sibling_invalidates_form_and_requires_confirmation(db):
    old = current(db)
    add(db)
    new = current(db)
    assert new["check_revision"] != old["check_revision"]
    assert new["shared_receipts"][0]["overlap"] == ["a"*40]
    assert "note" not in new["shared_receipts"][0]
    for fields in (dict(revision=old["check_revision"]), {}, dict(proposal_id=2)):
        with pytest.raises(DarwinError):
            check(db, **fields)
    with pytest.raises(DarwinError):
        db.set_state("deliveries", 1, "verification", "probada")
    result = check(db, proposal_id=1)
    assert result["verification"] == "probada"
    assert result["check_revision"] == current(db)["check_revision"]
    assert current(db, 2)["verification"] == "documentada"
    assert not current(db, 2)["checks"]


@pytest.mark.parametrize("changes", [dict(repo="Other"), dict(target="two"), dict(agora_space="other"),
                                     dict(agora_task=4), dict(agora_task=None), dict(repo="")])
def test_unrelated_receipts_are_independent(db, changes):
    old = current(db)
    add(db, **changes)
    assert current(db)["check_revision"] == old["check_revision"]
    assert not current(db)["shared_receipts"]
    assert check(db)["verification"] == "probada"


def test_overlapping_lists_and_ambiguous_abbreviations(db):
    add(db, commit_sha="b"*40, declared={"commits": ["a"*40, "b"*40]})
    assert current(db)["shared_receipts"][0]["overlap"] == ["a"*40]
    add(db, 3, commit_sha="aaaaaaa"+"c"*33)
    assert all(not link["overlap"] for link in current(db)["shared_receipts"])
    with pytest.raises(DarwinError):
        check(db)


def test_wrong_attribution_reopens_only_one_proposal(db):
    add(db)
    check(db, proposal_id=1)
    rev = current(db)["check_revision"]
    result = change(db)
    d = current(db)
    assert d["implementation"] == "sustituida" and d["verification"] == "recomprobar"
    assert d["checks"][0]["previous_reference"]
    assert d["attributions"][0]["note"] == "Reviewed scope"
    assert result["check_revision"] == d["check_revision"] != rev
    assert query.genealogy(db, source_id=1)["follow_up"]["open_ids"] == [1]
    assert [p["id"] for p in views.proposals(db, work="implementar")["items"]] == [1]
    assert current(db, 2)["implementation"] == "integrada"
    with pytest.raises(DarwinError):
        db.set_state("deliveries", 1, "implementation", "integrada")
    assert not db.set_state("deliveries", 1, "implementation", "integrada", by="ancestry")
    with pytest.raises(DarwinError):
        change(db, "restaurar", revision=rev)
    with pytest.raises(DarwinError):
        check(db, proposal_id=1)
    change(db, "restaurar")
    assert current(db)["implementation"] == "integrada"
    assert current(db)["verification"] == "recomprobar"
    assert len(current(db)["attributions"]) == 2
    assert len(current(db)["checks"]) == 1
    assert len(views.proposals(db, work="verificar")["items"]) == 2


def test_restore_never_promotes_partial_or_changed_reference(db):
    db.set_state("deliveries", 1, "implementation", "parcial")
    change(db)
    assert change(db, "restaurar")["implementation"] == "parcial"
    db.set_state("deliveries", 1, "implementation", "integrada")
    change(db)
    rev = current(db)["check_revision"]
    with db.tx() as c:
        c.execute("UPDATE deliveries SET commit_sha='ccccccc' WHERE id=1")
    with pytest.raises(DarwinError):
        change(db, "restaurar", revision=rev)
    assert change(db, "restaurar")["implementation"] == "parcial"


@pytest.mark.parametrize("values", [dict(proposal_id=2), dict(note=" "), dict(action="restaurar"), dict(action="x")])
def test_rejects_mistakes(db, values):
    with pytest.raises(DarwinError):
        change(db, **values)
    assert current(db)["implementation"] == "integrada"
    assert not current(db)["attributions"]


@pytest.mark.parametrize("text, expected", [
    ("Radar #534 (Project). Report. Radar 524-547.", [534]),
    ("(Radar #524). Radar 524–547.", [524]),
    ("Radar #535 (Alpha, MIT) y #536 (Beta). #10", [535, 536]),
    ("Radar #537, #538, #539. Radar 524 - 547.", [537, 538, 539]),
    ("Radar #524 a #547. Radar #241. Task #30", [241]),
    ("radar 30, #32–34", [30]),
    ("Radar #7 - item. Radar #7. radar 1234", [7]),
    ("Radar 25 ... 39. Task #30", []),
    ("worker-radar22. (radar 23)", [23]),
    ("agent/radar22, @radar23, team.radar24", []),
    ("- radar #22. See worker-radar22", [22]),
])
def test_radar_lists_and_context(text, expected):
    from darwin_hoard.legacy import radar_refs
    assert radar_refs(text) == expected


@pytest.mark.parametrize("origin", ["agora", "agent", "owner"])
def test_import_pointer(db, origin):
    with db.tx() as c:
        c.execute("UPDATE proposals SET agora_task=3, agora_space='shared', origin=? WHERE id=1", (origin,))
    change(db)
    p = db.one("SELECT * FROM proposals WHERE id=1")
    assert p["agora_task"] == (None if origin == "agora" else 3)
    change(db, "restaurar")
    assert db.one("SELECT * FROM proposals WHERE id=1")["agora_task"] == 3
    if origin == "agora":
        change(db)
        with db.tx() as c:
            c.execute("UPDATE proposals SET agora_task=4 WHERE id=1")
        change(db, "restaurar")
        assert db.one("SELECT * FROM proposals WHERE id=1")["agora_task"] == 4


def tracker(db):
    with db.tx() as c:
        c.execute("UPDATE proposals SET agora_task=3, agora_space='shared', origin='tracker' WHERE id=1")


@pytest.mark.parametrize("origin", ["agora", "tracker"])
@pytest.mark.parametrize("changed", [True, False])
def test_unimplemented_attribution_never_awards_credit(db, origin, changed):
    with db.tx() as c:
        c.execute("UPDATE deliveries SET implementation='sin_implementar',commit_sha=NULL WHERE id=1")
        c.execute("UPDATE proposals SET agora_task=3, agora_space='shared', origin=? WHERE id=1", (origin,))
    old = current(db)["check_revision"]
    change(db, unlink_task=3 if origin == "tracker" else None)
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] is None
    assert current(db)["attributions"][0]["before_scope"] == "sin_implementar"
    with pytest.raises(DarwinError):
        change(db, "restaurar", revision=old)
    db.upsert_delivery(key="d1", source_id=1, proposal_id=1, target="one", repo="One's Hoard",
                       commit_sha="b"*40 if changed else None, implementation="integrada")
    assert current(db)["implementation"] == "sustituida"
    change(db, "restaurar")
    assert current(db)["implementation"] == "sin_implementar"
    assert current(db)["verification"] == "recomprobar"
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] == (None if changed else 3)
    with pytest.raises(DarwinError):
        check(db)


def test_tracker_link_is_opt_in(db):
    tracker(db)
    assert current(db)["unlinkable_task"] == 3
    change(db)
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] == 3
    with pytest.raises(DarwinError):
        change(db, "restaurar", unlink_task=3)


def test_tracker_only_detaches_the_confirmed_task(db):
    tracker(db)
    db.upsert_delivery(key="other", source_id=1, proposal_id=1, target="one",
                       implementation="integrada", verification="probada")
    row = next(d for d in query.genealogy(db, source_id=1)["deliveries"] if d["id"] == 1)
    change(db, unlink_task=3, revision=row["check_revision"])
    p = db.one("SELECT * FROM proposals WHERE id=1")
    assert p["agora_task"] is None and p["state"] == "aceptada"
    assert db.one("SELECT verification FROM deliveries WHERE key='other'")["verification"] == "probada"
    rev = next(d for d in query.genealogy(db, source_id=1)["deliveries"] if d["id"] == 1)["check_revision"]
    change(db, "restaurar", revision=rev)
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] == 3


@pytest.mark.parametrize("event", ["new", "pending", "thread", "other-task", "manual", "bad-id"])
def test_tracker_link_confirmation_is_atomic(db, event):
    tracker(db)
    rev = current(db)["check_revision"]
    if event in ("new", "pending"):
        db.upsert_delivery(key="second", source_id=1, proposal_id=1, target="one", agora_space="shared",
                           agora_task=3, implementation="parcial" if event == "new" else "sin_implementar")
    elif event != "bad-id":
        with db.tx() as c:
            patch = {"thread": "agora_thread=9", "other-task": "agora_task=4", "manual": "origin='owner'"}[event]
            c.execute("UPDATE proposals SET " + patch + " WHERE id=1")
    with pytest.raises(DarwinError):
        change(db, revision=rev, unlink_task=4 if event == "bad-id" else 3)
    assert db.one("SELECT implementation FROM deliveries WHERE id=1")["implementation"] == "integrada"
    assert not db.q("SELECT * FROM attribution_changes")
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] == (4 if event == "other-task" else 3)


def test_restore_never_replaces_new_tracker_task(db):
    tracker(db)
    change(db, unlink_task=3)
    with db.tx() as c:
        c.execute("UPDATE proposals SET agora_task=5 WHERE id=1")
    change(db, "restaurar")
    assert db.one("SELECT agora_task FROM proposals WHERE id=1")["agora_task"] == 5
