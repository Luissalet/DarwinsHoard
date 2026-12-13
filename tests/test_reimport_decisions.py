from __future__ import annotations

import io
import json

from darwin_hoard.legacy import LegacyImporter
from tests.test_legacy import RADAR, env  # noqa: F401 - fixture

COLUMNS = "id, state, reason, target, agora_space, agora_task, agora_thread"


def _serve(monkeypatch, tasks):
    monkeypatch.setattr("darwin_hoard.legacy.urllib.request.urlopen",
                        lambda *a, **k: io.BytesIO(json.dumps({"tasks": tasks}).encode()))


def test_reimport_never_rewrites_a_decided_proposal(env, monkeypatch):  # noqa: F811
    """A radar, tracker, guide or Ágora replay must not reopen what a reviewer decided, whoever decided it."""
    store, insp, ideas = env
    imp = LegacyImporter(store)
    imp.import_all(inspiration_dir=insp, radar_ideas=ideas, agora=False)
    rows = store.q("SELECT id, state FROM proposals ORDER BY id")
    cycle = ("aceptada", "cubierta", "descartada", "aplazada")
    for i, row in enumerate(rows):
        value = next(v for v in cycle[i % 4:] + cycle if v != row["state"])
        # Triage and older paths change the state without touching the proposal's origin.
        store.set_state("proposals", row["id"], "state", value, by="claude-triage", note=f"duplicate {i}")
    store.set_state("proposals", rows[0]["id"], "state", "pendiente", by="agent", note="needs a fresh comparison")
    with store.tx() as c:
        c.execute("UPDATE proposals SET agora_space='faustus', agora_task=900 WHERE id=?", (rows[1]["id"],))
    snapshot = store.q(f"SELECT {COLUMNS} FROM proposals ORDER BY id")
    # The radar now labels every entry differently, as a later edit of the file would.
    (insp / "RADAR_GITTREND.md").write_text(RADAR.replace(" — ", " · SKIP — "), encoding="utf-8")
    numbers = sorted({r["legacy_radar_no"] for r in store.q("SELECT legacy_radar_no FROM sources") if r["legacy_radar_no"]})
    _serve(monkeypatch, [dict(id=901 + n, title=f"Radar #{no} follow-up", body="", status="dropped", repo="faustus",
                              commits=[]) for n, no in enumerate(numbers)])
    ids = ",".join(str(r["id"]) for r in snapshot)
    for _ in range(2):
        imp.import_all(inspiration_dir=insp, radar_ideas=ideas, agora=False)
        imp.import_agora("http://local", spaces=["faustus"])
        assert store.q(f"SELECT {COLUMNS} FROM proposals WHERE id IN ({ids}) ORDER BY id") == snapshot


def test_reimport_does_not_restore_a_withdrawn_task_link(env, monkeypatch):  # noqa: F811
    store, _, _ = env
    imp = LegacyImporter(store)
    sid = store.upsert_source(repo="org/withdrawn", legacy_radar_no=31)
    pid = store.upsert_proposal(key=store.source(sid)["key"] + "->faustus", source_id=sid, target="faustus",
                                origin="agora", state="aceptada", agora_task=81, agora_space="faustus")
    store.set_state("proposals", pid, "state", "investigando", by="agent", proposal_origin="agent", note="wrong task")
    with store.tx() as c:
        store._write_state(c, "proposals", pid, "agora_task", 81, None, "agent", "wrong task")
    _serve(monkeypatch, [dict(id=81, title=f"Example (Darwin {pid})", body="Radar #31.", status="open",
                              repo="faustus", commits=[])])
    imp.import_agora("http://local", spaces=["faustus"])
    assert store.one("SELECT state, agora_task FROM proposals WHERE id=?", (pid,)) == {
        "state": "investigando", "agora_task": None}


def test_reimport_does_not_add_a_proposal_without_destination_to_a_routed_source(env):  # noqa: F811
    store, insp, ideas = env
    sid = store.upsert_source(repo="redhat-et/ripwire", legacy_radar_no=96, key="repo:redhat-et/ripwire")
    store.upsert_proposal(key="repo:redhat-et/ripwire->faustus", source_id=sid, target="faustus", origin="agent",
                          state="aceptada")
    LegacyImporter(store).import_radar(insp / "RADAR_GITTREND.md")
    assert store.one("SELECT id FROM sources WHERE key='repo:redhat-et/ripwire'")["id"] == sid
    assert [r["target"] for r in store.q("SELECT target FROM proposals WHERE source_id=?", (sid,))] == ["faustus"]
    # A discovery with no proposal yet still gets its first one, even without a destination.
    assert store.q("SELECT 1 FROM proposals WHERE key LIKE 'idea:%->?' OR key LIKE '%voxel%'") or \
        store.q("SELECT 1 FROM proposals WHERE target IS NULL")