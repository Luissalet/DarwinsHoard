"""A receipt's declared commits and its stored commits; the author of a decision corrects its own note."""

import pytest

from darwin_hoard.errors import DarwinError
from darwin_hoard.store import Store
from darwin_hoard.task_handoff import parent_commits

A = "44b3af9" + "1" * 33
B = "9911c5cd60b65712e719407df7b4ab392ea2d24f"
C = "44b3af0" + "2" * 33
FIXED = ["98018997b541d37e32a8c0146eacb6573eb2cd2e", B, "1098e6bba40613ba7f3b60abcb0153907abc5274",
         "e2a1cd709181382aec4dc5aa8bb49f4715fce8ea"]


def test_abbreviated_declaration_matches_its_full_stored_commit():
    assert parent_commits(["44b3af9"], A) == [A]
    assert parent_commits(["44b3af9", "9911c5c"], f"{A}, {B}") == [A, B]
    assert parent_commits([A], A) == [A]


def test_a_recorded_fix_of_the_receipt_is_the_stored_truth():
    # A rewritten history: the declared ID was mapped to today's commits by darwin_delivery_fix.
    assert parent_commits(["44b3af9"], ",".join(FIXED), corrected_from=["44b3af9"]) == FIXED


def test_ambiguity_and_mismatch_name_the_commits():
    with pytest.raises(DarwinError, match="44b3af.*" + A[:10]) as err:
        parent_commits(["44b3af"], f"{A}, {C}")
    assert C in str(err.value)
    with pytest.raises(DarwinError, match="no match for 44b3af9"):
        parent_commits(["44b3af9"], ",".join(FIXED))


def test_author_corrects_the_note_of_its_own_decision(tmp_path):
    store = Store(tmp_path / "d.db")
    sid = store.upsert_source(repo="org/x")
    pid = store.upsert_proposal(key="x->prospero", source_id=sid, target="prospero", origin="agent")
    store.set_state("proposals", pid, "state", "descartada", by="agent", note="Imprecise reason", proposal_origin="agent")
    assert store.set_state("proposals", pid, "state", "descartada", by="agent", note="Exact reason",
                           proposal_origin="agent")
    last = store.history_of("proposals", pid)[-1]
    assert last["note"].startswith("Exact reason") and last["new"] == "descartada"
    assert not store.set_state("proposals", pid, "state", "descartada", by="agent", note="Exact reason",
                               proposal_origin="agent")
    assert not store.set_state("proposals", pid, "state", "descartada", by="someone-else", note="Other reason",
                               proposal_origin="agent")
    store.close()
