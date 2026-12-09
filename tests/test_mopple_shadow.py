"""darwin_find against Mopple in shadow mode: the local answer never changes, the comparison is ids/counts/timings only.
Mopple is never contacted: every recall is a fake."""
from __future__ import annotations

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.main import create_app
from darwin_hoard.mopple_shadow import LOG_NAME, Shadow, hit_id_of

SETTING = "knowledge.backend"


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9", hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        for name in ("memory-one", "memory-two", "unrelated"):
            c.post("/api/ui/call", json={"name": "darwin_add", "arguments": {"text": f"https://github.com/acme/{name}", "target": "links"}})
        yield c


def expected_uri(source_id) -> str:       # the importer's rule for an integer primary key, written out independently
    return f"hoard://darwin/source/{int(source_id)}"


def find(client, query="memory", **extra):
    return client.post("/api/ui/call", json={"name": "darwin_find", "arguments": {"query": query, **extra}}).json()


def local_ids(result):
    return [f"sources:{i['id']}" for i in result["items"]]


class FakeMopple:
    def __init__(self, hits=None, envelope=None, delay=0.0, raises=None):
        self.hits, self.envelope, self.delay, self.raises = hits, envelope, delay, raises
        self.calls: list[dict] = []
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, query, limit, timeout_s, **options):
        self.calls.append({"query": query, "limit": limit, "timeout_s": timeout_s, **options})
        self.gate.wait(5)
        if self.delay:
            time.sleep(self.delay)
        if self.raises:
            raise self.raises
        return self.envelope if self.envelope is not None else {"ok": True, "via": "mopple", "result": {"ok": True, "hits": self.hits or []}}


def svc_of(client):
    return client.app.state.services


def log_rows_in(directory):
    path = directory / LOG_NAME
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def log_rows(client):
    return log_rows_in(svc_of(client).config.data_dir)


def use(client, fake, backend="shadow"):
    svc_of(client).shadow._recall = fake
    client.put("/api/settings", json={SETTING: backend})


def knowledge(client):
    return client.get("/api/health").json()["knowledge"]


def test_default_is_local_and_touches_nothing(client):
    fake = FakeMopple()
    svc = svc_of(client)
    svc.shadow._recall = fake
    assert svc.settings[SETTING] == "local"
    assert find(client)["total"] == 2
    assert fake.calls == [] and svc.shadow._thread is None and not (svc.config.data_dir / LOG_NAME).exists()
    summary = knowledge(client)
    assert summary["backend"] == "local" and summary["effective"] == "local" and summary["comparisons"] == 0


def test_shadow_returns_exactly_the_local_answer_and_records_a_comparison(client):
    before = find(client)
    ids = local_ids(before)
    fake = FakeMopple(hits=[{"uri": expected_uri(i.split(":")[1]), "kind": "source"} for i in ids])
    use(client, fake)
    assert find(client) == before
    assert svc_of(client).shadow.drain()
    (row,) = log_rows(client)
    assert "query" not in row and "memory" not in json.dumps(row) and len(row["query_sha"]) == 12 and row["query_len"] == 6 and row["local_ids"] == ids and row["mopple_ids"] == ids and row["filtered"] is False
    assert row["overlap_at_k"] == 1.0 and row["missing_in_mopple"] == [] and row["missing_in_local"] == [] and row["error"] == ""
    assert row["unmapped_mopple_uris"] == [] and row["local_ms"] >= 0 and row["mopple_ms"] >= 0
    assert len(fake.calls) == 1 and fake.calls[0]["timeout_s"] > 0 and fake.calls[0]["query"] == "memory"
    assert fake.calls[0]["match"] == "all" and fake.calls[0]["order"] == "recent" and "offset" not in fake.calls[0]
    summary = knowledge(client)
    assert summary["effective"] == "shadow" and summary["comparisons"] == 1 and summary["mean_overlap"] == 1.0
    assert summary["errors"] == 0 and summary["mopple_reachable"] is True


def test_only_first_page_text_searches_are_compared(client):
    fake = FakeMopple()
    use(client, fake)
    find(client, query="")
    find(client, offset=1)
    assert find(client, query="memory", state="nuevo", kind="repo")["total"] >= 0
    assert svc_of(client).shadow.drain()
    rows = log_rows(client)
    assert len(rows) == 1 and rows[0]["filtered"] is True


def test_id_mapping_follows_the_importer_rule(client):
    ids = local_ids(find(client))
    first = ids[0].split(":")[1]
    assert hit_id_of(expected_uri(first)) == ids[0] and hit_id_of(expected_uri(7)) == "sources:7"
    hits = [{"uri": expected_uri(999)}, {"uri": "hoard://darwin/source/abc"}, {"uri": "hoard://darwin/capture/5"},
            {"uri": "hoard://coase/source/1"}, {"uri": expected_uri(first)}, {"uri": expected_uri(first)}]
    use(client, FakeMopple(hits=hits))
    find(client)
    assert svc_of(client).shadow.drain()
    (row,) = log_rows(client)
    assert row["mopple_ids"] == ["sources:999", ids[0]]               # another app's item is ignored, duplicates collapse
    assert row["unmapped_mopple_uris"] == ["hoard://darwin/source/abc", "hoard://darwin/capture/5"]
    assert row["missing_in_local"] == ["sources:999"] and row["missing_in_mopple"] == [i for i in ids if i != ids[0]]
    assert 0 < row["overlap_at_k"] < 1


def test_mopple_down_never_changes_the_answer_and_is_recorded(client):
    before = find(client)
    use(client, FakeMopple(envelope={"ok": False, "kind": "hub_down", "error": "no hub", "via": "mopple"}))
    assert find(client) == before
    assert svc_of(client).shadow.drain()
    (row,) = log_rows(client)
    assert row["error"] == "hub_down" and row["overlap_at_k"] is None and row["mopple_ids"] == []
    summary = knowledge(client)
    assert summary["errors"] == 1 and summary["last_error"] == "hub_down" and summary["mopple_reachable"] is False
    assert summary["mean_overlap"] is None


def test_a_raising_client_is_recorded_not_raised(client):
    use(client, FakeMopple(raises=RuntimeError("boom")))
    assert find(client)["total"] == 2
    assert svc_of(client).shadow.drain()
    assert "RuntimeError" in log_rows(client)[0]["error"] and knowledge(client)["errors"] == 1


def test_a_slow_mopple_does_not_delay_the_answer(client):
    fake = FakeMopple()
    fake.gate.clear()                                               # Mopple hangs until released
    use(client, fake)
    started = time.perf_counter()
    for _ in range(3):
        assert find(client)["total"] == 2
    assert time.perf_counter() - started < 2.0
    fake.gate.set()
    assert svc_of(client).shadow.drain()
    assert len(log_rows(client)) == 3


def test_the_queue_is_bounded_and_drops_when_full(tmp_path):
    fake = FakeMopple()
    fake.gate.clear()
    shadow = Shadow(tmp_path, fake, queue_size=2)
    started = time.perf_counter()
    accepted = [shadow.submit(f"q{i}", ["sources:1"], 1.0) for i in range(12)]
    assert time.perf_counter() - started < 1.0                       # submit never waits for the worker
    assert 2 <= sum(accepted) <= 3 and accepted.count(False) >= 9
    assert shadow.summary("shadow")["dropped"] == accepted.count(False)
    fake.gate.set()
    assert shadow.drain()
    assert len(log_rows_in(tmp_path)) == sum(accepted)
    shadow.close()


def test_the_log_holds_ids_and_numbers_never_text(client):
    use(client, FakeMopple())
    find(client)
    assert svc_of(client).shadow.drain()
    raw = (svc_of(client).config.data_dir / LOG_NAME).read_text(encoding="utf-8")
    (row,) = log_rows(client)
    assert set(row) == {"ts", "query_sha", "query_len", "filtered", "lane", "local_ids", "mopple_ids", "overlap_at_k", "local_recall", "k",
                        "missing_in_mopple", "missing_in_local", "unmapped_mopple_uris", "local_ms", "mopple_ms", "error"}
    assert row["lane"] == "text"
    assert "acme" not in raw and "github" not in raw and "memory" not in raw


@pytest.mark.parametrize("extra,lane", [({}, "text"), ({"state": "nuevo"}, "filtered"), ({"order": "fitness"}, "ordered"),
                                        ({"query": "https://github.com/acme/memory"}, "lookup")])
def test_each_row_names_its_lane(client, extra, lane):
    use(client, FakeMopple())
    find(client, **extra)
    assert svc_of(client).shadow.drain()
    assert log_rows(client)[-1]["lane"] == lane


def test_local_recall_is_the_share_of_the_local_page_found(client):
    ids = local_ids(find(client))
    assert len(ids) == 2
    use(client, FakeMopple(hits=[{"uri": expected_uri(ids[0].split(":")[1]), "kind": "source"}]))
    find(client)
    assert svc_of(client).shadow.drain()
    use(client, FakeMopple(envelope={"ok": False, "kind": "timeout"}))
    find(client)
    assert svc_of(client).shadow.drain()
    found, failed = log_rows(client)
    assert found["local_recall"] == 0.5 and failed["local_recall"] is None and failed["error"] == "timeout"


def test_the_log_is_capped(tmp_path):
    shadow = Shadow(tmp_path, FakeMopple(), max_lines=5)
    for i in range(260):
        shadow._append({"i": i})
    rows = log_rows_in(tmp_path)
    assert len(rows) <= 205 and rows[-1] == {"i": 259} and len(rows) >= 5


def test_the_backend_setting_is_validated(client):
    assert client.get("/api/settings").json()[SETTING] == "local"
    for value in ("shadow", "mopple", "local"):
        assert client.put("/api/settings", json={SETTING: value}).json()[SETTING] == value
    bad = client.put("/api/settings", json={SETTING: "both"})
    assert bad.status_code == 400
    assert client.get("/api/settings").json()[SETTING] == "local"
    client.put("/api/settings", json={SETTING: "mopple"})
    summary = knowledge(client)
    assert summary["backend"] == "mopple" and summary["effective"] == "mopple" and "answered through Mopple" in summary["note"]


def test_mopple_backend_behaves_as_shadow(client):
    before = find(client)
    fake = FakeMopple()
    use(client, fake, backend="mopple")
    assert find(client) == before
    assert svc_of(client).shadow.drain() and len(fake.calls) == 1