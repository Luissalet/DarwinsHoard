"""Deciding discoveries one by one, taking a decision back, and what an agent proposes on a discovery."""

import io
import json
import time

import pytest

from darwin_hoard import decide
from tests.test_app import client, offline_tree_sources  # noqa: F401


def tool(c, name, **args):
    answer = c.post("/api/ui/call", json={"name": name, "arguments": args})
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def asked(monkeypatch):
    """What the app asks the Hub: no test ever reaches a real one."""
    from darwin_hoard.hoard_link import fam_gestures
    calls = []

    def ask_hub(method, path, *, body=None, headers=None, timeout=0):
        calls.append((method, path, json.loads(body)))
        return asked.answer

    asked = type("Asked", (), {"calls": calls, "answer": (0, {}, None)})()
    monkeypatch.setattr(fam_gestures, "ask_hub", ask_hub)
    return asked


@pytest.fixture
def found(client, asked):  # noqa: F811
    def add(text, target=""):
        return tool(client, "darwin_add", text=text, target=target)["sources"][0]["source"]["id"]
    return {"plan": add("https://github.com/lumen/plan-reader", "screenshot-reader"), "voice": add("https://github.com/norte/voices"), "client": client}


def ids(c, **args):
    return [i["id"] for i in tool(c, "darwin_decisions", **args)["items"]]


def test_the_queue_holds_what_is_proposed_or_new_and_empties_as_it_is_decided(found):
    c = found["client"]
    assert set(ids(c)) == {found["plan"], found["voice"]}
    assert ids(c, target="screenshot-reader") == [found["plan"]]
    tool(c, "darwin_decide", source_id=found["plan"], verdict="go", reason="Useful")
    tool(c, "darwin_decide", source_id=found["voice"], verdict="no")
    assert ids(c) == []
    states = {p["target"]: p["state"] for p in tool(c, "darwin_source", id=found["plan"])["proposals"]}
    assert states == {"screenshot-reader": "aceptada"}


def test_a_decision_is_taken_back_whole(found):
    c = found["client"]
    before = tool(c, "darwin_source", id=found["voice"])
    made = tool(c, "darwin_decide", source_id=found["voice"], verdict="covered", apps=["screenshot-reader"], reason="It reads them already")["decision"]
    assert [p["state"] for p in tool(c, "darwin_source", id=found["voice"])["proposals"]] == ["cubierta"]
    assert found["voice"] not in ids(c)
    assert tool(c, "darwin_decide_undo", decision=made["id"])["kept"] == []
    after = tool(c, "darwin_source", id=found["voice"])
    assert after["proposals"] == before["proposals"] == [] and found["voice"] in ids(c)
    tool(c, "darwin_decide", source_id=found["plan"], verdict="no", reason="Not now")
    tool(c, "darwin_decide_undo")
    assert [p["state"] for p in tool(c, "darwin_source", id=found["plan"])["proposals"]] == ["pendiente"]
    assert c.post("/api/ui/call", json={"name": "darwin_decide_undo", "arguments": {}}).status_code == 404


def test_later_comes_back_after_a_month(found, monkeypatch):
    c = found["client"]
    tool(c, "darwin_decide", source_id=found["voice"], verdict="later")
    assert found["voice"] not in ids(c)
    now = time.time()
    monkeypatch.setattr(decide.time, "time", lambda: now + decide.LATER + 60)
    assert [i["why"] for i in tool(c, "darwin_decisions")["items"] if i["id"] == found["voice"]] == ["back"]


def test_going_ahead_needs_an_app_and_the_night_takes_the_study(found, asked, offline_tree_sources):  # noqa: F811
    c = found["client"]
    tool(c, "darwin_tree_refresh")
    refused = c.post("/api/ui/call", json={"name": "darwin_decide", "arguments": {"source_id": found["voice"], "verdict": "go"}})
    assert refused.status_code == 400
    out = tool(c, "darwin_decide", source_id=found["plan"], verdict="go", tonight=True)
    assert out["night"]["queued"] is False and out["night"]["error"]
    tool(c, "darwin_decide_undo")
    asked.answer = (200, {}, io.BytesIO(b'{"ok": true, "mark": {"id": "m_1"}, "next": {"start": "01:30"}}'))
    assert tool(c, "darwin_decide", source_id=found["plan"], verdict="go", tonight=True)["night"] == {"queued": True, "next": {"start": "01:30"}, "job": "m_1"}
    method, path, body = asked.calls[-1]
    assert (method, path, body["uri"]) == ("POST", "/api/night/queue", f"hoard://darwin/source/{found['plan']}")
    brief = body["instruction"]
    assert "github.com/lumen/plan-reader" in brief and f"hoard://darwin/source/{found['plan']}" in brief and "Screenshot Reader" in brief
    asked.answer = (200, {}, io.BytesIO(b'{"ok": true}'))
    assert tool(c, "darwin_decide_undo")["night_cancelled"] is True      # taking the decision back takes the job back
    assert asked.calls[-1][1] == "/api/night/queue/m_1/remove"


def test_an_agent_proposes_on_a_discovery_and_the_person_keeps_part(found):
    c = found["client"]
    token = c.app.state.config.token_path.read_text(encoding="utf-8").strip()
    head = {"Authorization": f"Bearer {token}", "X-Agent-Session": "n1", "X-Agent-Id": "night"}

    def agent(name, **args):
        answer = c.post("/api/agent/call", json={"name": name, "arguments": args, "mode": "propose"}, headers=head)
        assert answer.status_code == 200, answer.text
        return json.loads(answer.json()["result"]) if isinstance(answer.json().get("result"), str) else answer.json()

    agent("darwin_edit_source", source_id=found["voice"], summary="Tells speakers apart.")
    agent("darwin_propose", source_id=found["voice"], target="screenshot-reader", reason="Name who speaks")
    untouched = tool(c, "darwin_source", id=found["voice"])
    assert untouched["proposals"] == [] and untouched["source"]["summary"] != "Tells speakers apart."
    listed = c.get("/api/family/proposals", params={"uri": f"hoard://darwin/source/{found['voice']}"}).json()["proposals"]
    assert len(listed) == 1 and listed[0]["counts"]["pending"] == 2
    full = c.get(f"/api/family/proposals/{listed[0]['id']}").json()
    full = full.get("proposal", full)
    by_path = {ch["path"].split("/")[0]: ch["n"] for ch in full["changes"]}
    done = c.post(f"/api/family/proposals/{full['id']}/decide", json={"keep": [by_path["proposals"]], "discard": [by_path["summary"]]}).json()
    assert done["ok"] and not done["failed"]
    now = tool(c, "darwin_source", id=found["voice"])
    assert [p["target"] for p in now["proposals"]] == ["screenshot-reader"] and now["source"]["summary"] != "Tells speakers apart."
    c.post(f"/api/family/proposals/{full['id']}/undo", json={"changes": [by_path["proposals"]]})
    assert tool(c, "darwin_source", id=found["voice"])["proposals"] == []


def test_a_proposal_taken_out_comes_back_the_same_one(found):
    c, uri, store = found["client"], f"hoard://darwin/source/{found['plan']}", found["client"].app.state.services.store
    pid = tool(c, "darwin_source", id=found["plan"])["proposals"][0]["id"]
    with store.tx() as db:
        db.execute("UPDATE proposals SET capability_key = 'plans' WHERE id = ?", (pid,))
    store.set_state("proposals", pid, "state", "aceptada", by="me")
    look = lambda: (store.one("SELECT * FROM proposals WHERE target = 'screenshot-reader'"),  # noqa: E731
                    store.one("SELECT COUNT(*) AS n FROM history WHERE entity = 'proposals' AND entity_id = ? AND note IS NOT 'x'", (pid,))["n"])
    before = look()
    assert before[1]

    def take_out():
        opened = c.post("/api/family/proposals", json={"uri": uri, "request": "Fuera", "changes": [{"path": f"proposals/{pid}", "op": "delete"}]}).json()
        ident = opened.get("id") or opened["proposal"]["id"]
        c.post(f"/api/family/proposals/{ident}/ready", json={"summary": "Fuera"})
        assert c.post(f"/api/family/proposals/{ident}/decide", json={"keep": "all"}).json()["kept"]
        assert look()[0] is None
        return ident

    ident = take_out()
    assert c.post(f"/api/family/proposals/{ident}/undo", json={}).json()["ok"]
    assert dict(look()[0]) == dict(before[0]) and look()[1] == before[1]
    ident = take_out()
    tool(c, "darwin_propose", source_id=found["voice"], target="plan-reader", reason="Another one takes the free number")
    assert c.post(f"/api/family/proposals/{ident}/undo", json={}).json()["ok"]
    now = look()[0]
    assert (now["state"], now["capability_key"], now["source_id"]) == ("aceptada", "plans", found["plan"])
    assert [p["target"] for p in tool(c, "darwin_source", id=found["voice"])["proposals"]] == ["plan-reader"]


def test_family_things_and_what_they_say(found):
    c = found["client"]
    tool(c, "darwin_gap_add", title="Read plans", detail="Nothing measures them")
    things = c.get("/api/family/things").json()["things"]
    assert {t["kind"] for t in things} >= {"source", "gap", "suit"}
    uri = f"hoard://darwin/source/{found['plan']}"
    link = c.get("/api/family/material", params={"uri": uri, "type": "link/url"}).json()
    assert link["url"] == "https://github.com/lumen/plan-reader"
    assert [b["as"] for b in c.get("/api/family/things/preview", params={"uri": uri}).json()["blocks"]] == ["text", "facts", "link"]


def test_studying_it_without_an_app_finds_out_which_one_and_brings_it_back_tomorrow(found, asked, monkeypatch):
    c = found["client"]
    out = tool(c, "darwin_decide", source_id=found["voice"], verdict="go", tonight=True)
    assert out["decision"] is None and out["night"]["queued"] is False      # nobody took the job: it stays where it was
    assert found["voice"] in ids(c)
    asked.answer = (200, {}, io.BytesIO(b'{"ok": true, "next": {"start": "01:30"}}'))
    out = tool(c, "darwin_decide", source_id=found["voice"], verdict="go", tonight=True)
    assert out["night"]["queued"] and out["decision"]["verdict"] == "later"
    assert "la app que mejor encaje" in asked.calls[-1][2]["instruction"]
    assert found["voice"] not in ids(c)
    later = time.time() + decide.TOMORROW + 60
    monkeypatch.setattr(decide.time, "time", lambda: later)
    assert found["voice"] in ids(c)


def test_the_preview_of_a_discovery_says_its_facts(found):
    block = next(b for b in found["client"].get("/api/family/things/preview", params={"uri": f"hoard://darwin/source/{found['plan']}"}).json()["blocks"] if b["as"] == "facts")
    assert {"label": {"es": "Para", "en": "For"}, "value": "screenshot-reader"} in block["items"]


def test_what_an_agent_adds_can_be_taken_back_and_put_again(found):
    c = found["client"]
    token = c.app.state.config.token_path.read_text(encoding="utf-8").strip()
    head = {"Authorization": f"Bearer {token}", "X-Agent-Session": "n9", "X-Agent-Id": "helper"}

    def agent(name, **args):
        answer = c.post("/api/agent/call", json={"name": name, "arguments": args}, headers=head)
        assert answer.status_code == 200, answer.text
        return answer.json().get("result") or answer.json()

    def change(op, **select):
        answer = c.post("/api/agent/changes/apply", json={"op": op, "select": select}, headers=head).json()
        assert answer["ok"], answer
        return answer

    made = agent("darwin_add", text="https://github.com/alba/tide-clock", note="Reads the tides", target="screenshot-reader")["sources"][0]["source"]["id"]
    again = agent("darwin_add", text="https://github.com/lumen/plan-reader")["sources"][0]      # it was here: taking the call back must not take it away
    gap = agent("darwin_gap_add", title="Know the tide tomorrow")["id"]
    before = tool(c, "darwin_source", id=made)
    change("op-1", session="n9")
    assert c.post("/api/ui/call", json={"name": "darwin_source", "arguments": {"id": made}}).status_code == 404
    assert again["existing"] and tool(c, "darwin_source", id=found["plan"])["source"]["id"] == found["plan"]
    assert gap not in [g["id"] for g in tool(c, "darwin_gaps")["gaps"]]
    change("op-2", ids=[x["id"] for x in c.get("/api/agent/changes", headers=head).json()["changes"] if x["what"] == "undo"])
    after = tool(c, "darwin_source", id=made)
    assert after["source"] == before["source"] and [p["reason"] for p in after["proposals"]] == ["Reads the tides"]
    assert gap in [g["id"] for g in tool(c, "darwin_gaps")["gaps"]]


def test_a_discovery_that_arrived_from_a_person_too_is_not_taken_away(found):
    from darwin_hoard import family_proposals as fp
    from darwin_hoard.hoard_link.agentkit import AppError
    store = found["client"].app.state.services.store
    capture, _new = store.add_capture(capture_key="chat:77", channel="whatsapp", text="https://github.com/norte/voices", provenance={"via": "chat"})
    store.link_capture(capture, found["voice"])
    with pytest.raises(AppError):
        fp._whole_source(store, found["voice"], fp.MISSING)
    assert store.source(found["voice"])
