"""Agents close the backlog the owner accepted or deferred, with a reason; they never reopen or overturn a rejection."""

import pytest

from darwin_hoard.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "d.db")
    s.configure_attribution("owner", ["owner"])
    s.upsert_source(repo="org/one")
    yield s
    s.close()


def _owner(store, key, state, note=""):
    pid = store.upsert_proposal(key=key, source_id=1, target="vulcan", origin="manual")
    store.set_state("proposals", pid, "state", state, by="owner", note=note, proposal_origin="owner:owner")
    return pid


def _agent(store, pid, value, note="Delivered in receipt 12, commit abc1234 on main"):
    return store.set_state("proposals", pid, "state", value, by="agent", note=note, proposal_origin="agent")


@pytest.mark.parametrize("decided", ["aceptada", "aplazada"])
@pytest.mark.parametrize("closing", ["cubierta", "descartada"])
def test_agent_closes_an_owner_decision_with_evidence(store, decided, closing):
    pid = _owner(store, f"{decided}-{closing}", decided)
    assert _agent(store, pid, closing)
    assert store.one("SELECT state FROM proposals WHERE id=?", (pid,))["state"] == closing
    last = store.history_of("proposals", pid)[-1]
    assert last["by"] == "agent" and last["old"] == decided and "abc1234" in last["note"]
    assert "decidida por el dueño" in last["note"]


def test_agent_needs_a_reason_and_cannot_reopen(store):
    pid = _owner(store, "accepted", "aceptada")
    assert not _agent(store, pid, "cubierta", note="")
    for value in ("pendiente", "investigando", "aplazada"):
        assert not _agent(store, pid, value)
    assert store.one("SELECT state FROM proposals WHERE id=?", (pid,))["state"] == "aceptada"


def test_owner_rejection_and_veto_stay(store):
    rejected = _owner(store, "rejected", "descartada")
    vetoed = _owner(store, "vetoed", "aplazada", note="Veto: not for this app")
    for pid in (rejected, vetoed):
        for value in ("cubierta", "descartada", "pendiente"):
            assert not _agent(store, pid, value)
    assert store.one("SELECT state FROM proposals WHERE id=?", (rejected,))["state"] == "descartada"
    assert store.one("SELECT state FROM proposals WHERE id=?", (vetoed,))["state"] == "aplazada"
