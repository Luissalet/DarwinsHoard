"""A settled discovery that is sent again, and a conclusion that names an app nobody proposed it for."""

import time

import pytest

from darwin_hoard import agent_tools, query, returns
from darwin_hoard.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "d.db")
    now = time.time()
    with s.tx() as c:
        for key, app, name, level in (("app:vulcan", "vulcan", "Vulcan's Hoard", "app"), ("app:homehoard", "homehoard", "Home Hoard", "app"),
                                      ("hub", "hoardhub", "Hoard Hub", "hub")):
            c.execute("INSERT INTO capabilities(key, level, name, app_id, seen) VALUES (?,?,?,?,?)", (key, level, name, app, now))
    yield s
    s.close()


def _seen(store, sid, key, at, text="", channel="whatsapp"):
    store.add_capture(capture_key=key, channel=channel, text=text, at=at, source_id=sid)


def test_a_covered_repository_sent_again_comes_back_with_what_is_new(store):
    now = time.time()
    sid = store.upsert_source(repo="kenn-io/atomic-agent", seen_at=now - 900)
    _seen(store, sid, "wa:1", now - 900, "https://github.com/kenn-io/atomic-agent")
    pid = store.upsert_proposal(key="p", source_id=sid, target="vulcan", state="cubierta", reason="ya lo hace", origin="agent", by="agent")
    assert query.find(store, queue="vuelve")["total"] == 0

    _seen(store, sid, "post:1", now + 50, "texto del post", channel="post")      # Darwin's own reading is not a new sighting
    assert query.find(store, queue="vuelve")["total"] == 0

    _seen(store, sid, "wa:2", now + 100, "mira otra vez esto https://github.com/kenn-io/atomic-agent")
    item = query.find(store, queue="vuelve")["items"][0]
    assert item["follow_up"]["stage"] == "vuelve" and "resuelta" not in item["follow_up"]["actions"]
    assert item["follow_up"]["returned"]["count"] == 1
    assert item["follow_up"]["returned"]["captures"][0]["said"] == "mira otra vez esto"
    assert store.one("SELECT state FROM proposals WHERE id=?", (pid,))["state"] == "cubierta"      # the decision stands


def test_reopening_or_keeping_the_decision_takes_it_out_of_the_queue(store):
    past = time.time() - 5000
    ids = []
    for n in (1, 2):
        sid = store.upsert_source(repo=f"o/r{n}", seen_at=past)
        pid = store.upsert_proposal(key=f"p{n}", source_id=sid, target="vulcan", state="descartada", origin="agent", by="agent")
        with store.tx() as c:
            c.execute("UPDATE proposals SET created=?, updated=? WHERE id=?", (past, past, pid))
        _seen(store, sid, f"wa:{n}", past + 100)
        ids.append((sid, pid))
    assert query.find(store, queue="vuelve")["total"] == 2
    store.set_state("proposals", ids[0][1], "state", "pendiente", by="agent", note="Vuelve a aparecer")
    src = store.source(ids[1][0])
    store.record_review(ids[1][0], "revisada", "Se mantiene", src["captures"], 0, "agent")
    assert query.find(store, queue="vuelve")["total"] == 0
    assert query.find(store, queue="decidir")["total"] == 1


def test_a_reviewed_discovery_sent_again_is_in_both_queues(store):
    past = time.time() - 5000
    sid = store.upsert_source(repo="o/reviewed", seen_at=past)
    store.upsert_proposal(key="p", source_id=sid, target="vulcan", state="cubierta", origin="agent", by="agent")
    store.record_review(sid, "revisada", "Ya lo hace", store.source(sid)["captures"], 0, "agent")
    _seen(store, sid, "wa:9", time.time() + 60)
    for queue in ("revisar", "vuelve"):
        assert [i["id"] for i in query.find(store, queue=queue)["items"]] == [sid]


def test_a_conclusion_that_names_an_app_becomes_its_proposal_once(store):
    sid = store.upsert_source(repo="o/rooms")
    src = store.source(sid)
    store.record_review(sid, "revisada", "Revisión documental · Vulcan + Home · Adaptar. Tratar cada habitación como entidad. Evidencia en ficha 9.",
                        src["captures"], 0, "agent")
    kept = store.upsert_source(repo="o/reference")
    store.record_review(kept, "revisada", "Revisión documental · Ágora · Conservar. Ya hay canales.", 0, 0, "agent")
    found = returns.routes(store)
    assert [(r["source_id"], r["targets"], r["reason"]) for r in found] == [(sid, ["vulcan", "homehoard"], "Tratar cada habitación como entidad.")]

    class S:                                                    # the tool only needs the store and who calls
        owner_id = "owner"
    s = S()
    s.store = store
    made = agent_tools._review_routes(s, agent_tools.ReviewRoutesArgs(apply=True, target="vulcan"))["created"]
    assert [(p["target"], p["state"]) for p in made] == [("vulcan", "pendiente")]
    agent_tools._review_routes(s, agent_tools.ReviewRoutesArgs(apply=True))
    assert returns.routes(store) == []
    assert store.one("SELECT COUNT(*) AS n FROM proposals")["n"] == 2


def test_the_tool_that_opens_a_window_says_so_and_health_reads_nothing():
    tools = {t["name"]: t for t in agent_tools.tool_catalog()}
    assert [n for n, t in tools.items() if t["annotations"].get("opensWindow")] == ["darwin_account_login"]
    assert agent_tools.call_tool(None, "darwin_link_health", {})["ok"] is True


def test_a_review_can_create_its_proposals_when_it_is_written(store):
    sid = store.upsert_source(repo="o/x")

    class S:
        owner_id = "owner"
    s = S()
    s.store = store
    out = agent_tools._review_source(s, agent_tools.ReviewArgs(source_id=sid, verdict="revisada", note="Encaja en el taller", captures=0, revision=0,
                                                               propose=[{"target": "vulcan"}]))
    assert out["proposals"][0]["reason"] == "Encaja en el taller" and out["proposals"][0]["state"] == "pendiente"
