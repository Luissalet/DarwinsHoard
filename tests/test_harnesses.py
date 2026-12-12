from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from darwin_hoard import harnesses as h
from darwin_hoard.agent_tools import call_tool
from darwin_hoard.config import Config
from darwin_hoard.errors import DarwinError
from darwin_hoard.main import create_app
from darwin_hoard.services import Services


def feed(*repos):
    return {"meta": {"name": "best-of-Agent-Harnesses", "project_count": len(repos)},
            "projects": [{"github_id": repo, "url": "https://github.com/" + repo, "archived": None,
                          "category_title": "Memory" if i % 2 else "Tracing"} for i, repo in enumerate(repos)]}


@pytest.fixture
def svc(tmp_path, monkeypatch):
    s = Services(Config(data_dir=tmp_path))
    monkeypatch.setattr(h, "download", lambda: feed("Org/Alpha", "org/Beta", "Org/Gamma"))
    yield s
    s.stop()
    s.store.close()


def test_catalogue_is_not_a_queue(svc, monkeypatch):
    store = svc.store
    sid = store.upsert_source(repo="org/Alpha")
    store.add_alias(sid, "repo:org/beta")
    store.record_review(sid, "sin_accion", "old decision", 0, 0, "agent")
    first = call_tool(svc, "darwin_harness_refresh", {})
    assert first["counts"] == {"all": 3, "new": 0, "known": 2, "unseen": 1}
    assert [i["source_id"] for i in h.listing(store, scope="known")["items"]] == [sid, sid]
    assert h.listing(store, scope="unseen", q="Tracing")["total"] == 1
    assert h.listing(store, q="org/", offset=1, limit=1)["items"][0]["repo"] == "org/Beta"
    assert not h.select(store, svc.harness_lock, "ORG/beta", first["revision"])["created"]
    assert store.source(sid)["captures"] == 0
    assert store.source(sid)["meta"]["review"]["verdict"] == "sin_accion"
    monkeypatch.setattr(h, "download", lambda: feed("org/ALPHA", "org/Beta", "org/new"))
    for _ in range(2):
        second = h.refresh(store, svc.harness_lock)
        assert second["counts"]["new"] == 1
    with pytest.raises(DarwinError):
        h.select(store, svc.harness_lock, "org/new", first["revision"])
    with pytest.raises(DarwinError):
        h.select(store, svc.harness_lock, "Org/Gamma", second["revision"])
    assert not store.q("SELECT * FROM captures")
    args = {"repo": "org/NEW", "revision": second["revision"]}
    result = call_tool(svc, "darwin_harness_save", args)
    assert result["created"]
    assert not call_tool(svc, "darwin_harness_save", args)["created"]
    assert h.listing(store, scope="new")["total"] == 0
    assert store.source(result["source_id"])["captures"] == 1
    assert len(store.q("SELECT * FROM captures")) == 1


def test_returning_project_keeps_baseline_identity(svc, monkeypatch):
    for repos, expected in [
        (("Org/A", "Org/B"), []),
        (("Org/B", "Org/C"), ["Org/C"]),
        (("org/a.git", "Org/B", "Org/C"), ["Org/C"]),
    ]:
        monkeypatch.setattr(h, "download", lambda: feed(*repos))
        h.refresh(svc.store, svc.harness_lock)
        assert [r["repo"] for r in h.listing(svc.store, scope="new")["items"]] == expected


def test_weekly_is_opt_in_and_retains_good_snapshot(svc, monkeypatch):
    t = [1_000_000]
    monkeypatch.setattr(h, "time", type("Clock", (), {"time": lambda: t[0]}))
    svc._refresh_harnesses_if_due()
    assert h.listing(svc.store)["updated"] is None
    call_tool(svc, "darwin_harness_weekly", {"enabled": True})
    svc._refresh_harnesses_if_due()
    old = h.listing(svc.store)
    assert old["updated"] == t[0]
    t[0] += h.WEEK - 10
    assert not h.due(svc.store, t[0])
    t[0] += 10
    monkeypatch.setattr(h, "download", lambda: {"projects": []})
    with pytest.raises(DarwinError):
        svc._refresh_harnesses_if_due()
    new = h.listing(svc.store)
    assert new["items"] == old["items"] and new["last_attempt"]["failed"]
    assert not h.due(svc.store, t[0] + 3599)
    assert h.due(svc.store, t[0] + 3600)
    call_tool(svc, "darwin_harness_weekly", {"enabled": False})
    assert not h.due(svc.store, t[0] + 3600)


def test_archive_duplicates_incomplete_and_foreign_urls():
    cards = feed("a/thing.git", "A/Thing/", "a/archive")
    cards["projects"][-1]["archived"] = "2026-03-01"
    assert list(h.normalize(cards)) == ["a/thing"]
    cards["projects"][0]["url"] = "https://example.org/a/thing"
    with pytest.raises(ValueError):
        h.normalize(cards)
    with pytest.raises(ValueError):
        h.normalize(feed("a/.."))
    cards = feed("a/thing")
    cards["meta"]["project_count"] = 6
    with pytest.raises(ValueError):
        h.normalize(cards)


def test_refresh_lock_and_atomic_insert(svc):
    with svc.harness_lock, pytest.raises(DarwinError):
        h.refresh(svc.store, svc.harness_lock)
    with ThreadPoolExecutor(4) as pool:
        items = list(pool.map(lambda _: svc.store.add_catalogue_repo("example/a", h.FEED, "r"), range(6)))
    assert len({x["source_id"] for x in items}) == 1
    assert sum(x["created"] for x in items) == 1
    assert len(svc.store.q("SELECT * FROM captures")) == 1


def test_page_and_tools_share_the_snapshot(svc):
    app = create_app(services=svc, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233") as client:
        call_tool(svc, "darwin_harness_refresh", {})
        endpoint = "/api/radar/harnesses?scope=unseen&q=beta"
        response = client.get(endpoint)
        assert response.status_code == 200 and response.json()["total"] == 1
        args = {"repo": "org/Beta", "revision": response.json()["revision"]}
        result = client.post("/api/ui/call", json={"name": "darwin_harness_save", "arguments": args})
        assert result.status_code == 200 and result.json()["created"]
        assert client.get(endpoint).json()["total"] == 0
