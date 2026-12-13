"""Gittrend cards in direct messages, pasted links and screenshot OCR."""

import json
import time

import pytest

from darwin_hoard import ocr
from darwin_hoard.canon import canonical_url, extract_refs, repo_of, source_key
from darwin_hoard.store import Store
from darwin_ingest import ingest_batch


@pytest.mark.parametrize("route", [
    "gittrend.io/repo/Example/Desk-app",
    "https://gittrend.io/repo/Example/Desk-app?utm_medium=copy#overview",
    "HTTP://WWW.GITTREND.IO/REPO/Example/Desk-app/",
    "gittrend. io/repo/Example/Desk-app",
    "gittrend . io / repo / Example / Desk-app",
])
def test_direct_card_and_github_link_share_one_identity(route):
    assert canonical_url(route) == "https://github.com/Example/Desk-app"
    assert repo_of(route) == "Example/Desk-app"
    assert source_key(url=route) == "repo:example/desk-app"
    refs = extract_refs(f"Story ({route}) · https://github.com/example/DESK-APP/tree/main")
    assert [r["key"] for r in refs] == ["repo:example/desk-app"]


@pytest.mark.parametrize("raw", [
    "gittrend.io/repo/Example/Desk...", "gittrend.io/repo/Example/Desk…",
    "gittrend.io/repo/Example/", "gittrend.io/repo/Example/Desk-app/page",
    "mygittrend.io/repo/Example/Desk-app", "https://other.invalid/gittrend.io/repo/Example/Desk-app",
    "https://other.invalid/?url=https://gittrend.io/repo/Example/Desk-app",
    "contact@gittrend.io/repo/Example/Desk-app", "gittrend.io/repo/Example/.",
    "https://gittrend.io/repo/Example/Desk...#top",
])
def test_partial_or_unrelated_paths_do_not_claim_a_repository(raw):
    assert not repo_of(raw)
    assert not [r for r in extract_refs(raw) if r["key"].startswith("repo:")]


def test_ingestion_replays_without_losing_original_and_other_links(tmp_path):
    store = Store(tmp_path / "test.db")
    text = "gittrend.io/repo/acme/My.UI · https://example.org/article"
    records = [{"capture_key": "w:a", "text": text},
               {"capture_key": "w:b", "text": "https://github.com/ACME/my.ui"}]
    results = [ingest_batch(store, records, channel="whatsapp") for _ in range(2)]
    assert [r["created"] for r in results] == [2, 0]
    assert len(results[1]["sources"]) == 2
    assert store.one("select text from captures where capture_key='w:a'")["text"] == text
    assert store.one("select count(*) n from capture_sources")["n"] == 3
    assert store.one("select captures from sources where key='repo:acme/my.ui'")["captures"] == 2


def test_screenshot_preserves_ocr_and_checks_each_card_once(tmp_path):
    store = Store(tmp_path / "test.db")
    image = tmp_path / "test-card.jpg"
    image.write_bytes(b"fixture")
    cid, _ = store.add_capture(capture_key="w:shot", channel="whatsapp", text="",
                               attachment=json.dumps(image.name), at=time.time())
    raw = ("gittrend. io/repo/example/desk-app\nhttps://github.com/example/desk-app\n"
           "gittrend.io/repo/example/widgets\ngittrend.io/repo/example/missing")
    checked = []

    def verify(name):
        checked.append(name)
        return name != "example/missing"

    def run():
        return ocr.read_inbox(store, tmp_path, lambda _: {"ok": True, "text": raw, "backend": "test"},
                              repo_check=verify, repo_list=lambda _: [])

    assert set(run()["found"]) == {"https://github.com/example/desk-app", "https://github.com/example/widgets"}
    assert sorted(checked) == ["example/desk-app", "example/missing", "example/widgets"]
    assert store.one("select declared from captures where id=?", (cid,))["declared"]["ocr"]["text"] == raw
    assert run()["read"] == 0


def test_incomplete_card_does_not_consume_the_next_url():
    refs = extract_refs("gittrend.io/repo/Example/ https://github.com/Other/Widget")
    assert [r["key"] for r in refs] == ["repo:other/widget"]


@pytest.mark.parametrize("cut", ["...", "…", " ..."])
def test_cut_card_only_completes_a_unique_prefix(cut):
    text = "gittrend. io / repo / Example / Desk" + cut
    assert not extract_refs(text)
    fixed, found = ocr.complete_truncated(text, lambda owner: ["Desktop", "Laptop"])
    assert found == ["Example/Desktop"]
    assert extract_refs(fixed)[0]["key"] == "repo:example/desktop"
    ambiguous, found = ocr.complete_truncated(text, lambda owner: ["Desktop", "DeskApp"])
    assert not found
    assert not extract_refs(ambiguous)
