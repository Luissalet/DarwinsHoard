"""Receipt attribution for legacy tracking rows."""
import pytest

from darwin_hoard.legacy import LegacyImporter, tracker_targets
from darwin_hoard.store import Store


@pytest.mark.parametrize(("status", "what", "expected"), [
    ("✅", "**Prospero’s Hoard:** edit with a dependency on Atlas.", (["prospero"], False)),
    ("✅", "Disk Hoard: measure the cache.", (["diskhoard"], False)),
    ("✅", "HoardLink 0.8.2: shared services.", (["hoardhub"], False)),
    ("✅", "HoardLink 73d3e1e: shared services.", (["hoardhub"], False)),
    ("✅", "Built on the API of Galton and Atlas.", (["faustus"], False)),
    ("✅", "Galton: test. Pygmalion: test.", (["galton", "pygmalion"], True)),
    ("✅", "Galton + Atlas: split.", (["galton", "atlas"], True)),
    ("✅", "Sample's Hoard: test.", ([], True)),
    ("✅ (#123)", "Await a task receipt.", ([], True)),
    ("✅", "Faustus: test.", (["faustus"], False)),
    ("✅ Atlas Hoard", "Galton: test.", (["galton", "atlas"], True)),
    ("➖ se une al #005", "See the related idea.", (["faustus"], False)),
    ("✅ Mopple Hoard", "Just test.", (["mopple"], False)),
    ("✅ Unknown Hoard", "Just test.", ([], True)),
    ("✅ Dantzig Hoard", "Midas: independent.", (["midas", "dantzig"], True)),
    ("✅", "Galton and Midas: X.", (["galton", "midas"], True)),
    ("✅", "Galton: A + Midas: B.", (["galton", "midas"], True)),
    ("✅ **Mopple’s Hoard**", "Galton: B.", (["galton", "mopple"], True)),
    ("✅", "Mopple: evidence.", (["mopple"], False)),
])
def test_explicit_headers(status, what, expected):
    assert tracker_targets(status, what) == expected


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "test.db")
    yield store
    store.close()


def load(store, path, text):
    path = path / "table.md"
    path.write_text(text, encoding="utf-8")
    return LegacyImporter(store).import_tracker(path)


def test_only_attributable_rows_create_receipts(tmp_path, store):
    table = """| 1 | repo/art | ✅ | **Prospero's Hoard**: timing | 123abcd |
| 2 | repo/data | ✅ | Galton: first. Pygmalion: second | 123abcd, 9876543 |
| 3 | repo/graphs | ✅ (#52) | Vitruvius: diagram | — |
| 4 | repo/new | ✅ (#53) | Result | — |
"""
    for _ in range(2):
        report = load(store, tmp_path, table)
        assert len(report.skipped) == 3 and report.deliveries == 1
        assert store.q("SELECT target, commit_sha FROM deliveries") == [{"target": "prospero", "commit_sha": "123abcd"}]
        assert len(store.q("SELECT id FROM captures")) == 4
        proposals = {p["target"]: p["state"] for p in store.q("SELECT target, state FROM proposals")}
        assert proposals == {"prospero": "aceptada", "galton": "pendiente", "pygmalion": "pendiente",
                             "vitruvius": "aceptada", None: "pendiente"}
        assert not store.q("SELECT * FROM history")


def test_decisions_and_withdrawals_survive_reimport(tmp_path, store):
    table = "| 8 | repo/old | ✅ | Midas: historical evidence | 1234aaa |"
    load(store, tmp_path, table)
    store.set_state("deliveries", 1, "implementation", "sustituida", by="agent")
    store.set_state("proposals", 1, "state", "descartada", by="agent")
    previous = store.q("SELECT * FROM history")
    load(store, tmp_path, table)
    assert store.q("SELECT * FROM history") == previous
    assert store.one("SELECT state FROM proposals")["state"] == "descartada"
    assert store.one("SELECT implementation FROM deliveries")["implementation"] == "sustituida"


def test_task_with_existing_receipt_keeps_exactly_one(tmp_path, store):
    table = "| 6 | repo/report | ✅ (#526) | Midas: report | — |"
    load(store, tmp_path, table)
    store.upsert_delivery(key="other", source_id=1, target="midas", proposal_id=1, repo="Midas's Hoard",
                          commit_sha="ffafaa0", agora_space="ecosystem", agora_task=526, implementation="parcial")
    load(store, tmp_path, table)
    assert store.q("SELECT target, implementation FROM deliveries") == [{"target": "midas", "implementation": "parcial"}]


def test_legacy_task_requires_matching_repository_and_whole_task(store, tmp_path):
    import subprocess
    from darwin_ingest.deliveries import verify_deliveries

    def repo(name):
        folder = tmp_path / name
        folder.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                                            *args], cwd=folder, text=True).strip()

        git("init", "-b", "main")
        git("commit", "--allow-empty", "-m", name)
        return git("rev-parse", "HEAD")

    a, b = repo("one"), repo("two")
    tasks = {
        11: {"repo": "two", "commits": [b]}, 12: {"repo": "one", "commits": [a]},
        13: {"repo": "one", "commits": [a, b]}, 14: {"repo": "one", "commits": [a], "status": "review"},
        15: {"repo": "one", "commits": [a, "invalid"]},
        16: {"repo": "one", "commits": [a], "repositories": ["one", "two"]},
    }
    ids = ["#11", "#12", "#12, #11", "#13", "#14", "#15", "#16"]
    for key in ids:
        store.upsert_delivery(key=key, source_id=None, target="one", repo="one",
                              declared={"tracker_status": f"✅ ({key})"})
    evidence = verify_deliveries(store, {name: str(tmp_path / name) for name in ("one", "two")},
                                 agora_lookup=lambda n: {"task": tasks[n]})["deliveries"]
    assert evidence[0]["reason"] == "tracker_repository_mismatch"
    assert evidence[1]["via"] == "agora_task"
    assert evidence[2]["reason"] == "ambiguous_tracker_tasks"
    assert all(r["status"] == "unknown" for r in evidence[3:])
    assert [r["agora_task"] for r in store.q("SELECT agora_task FROM deliveries ORDER BY id")] == [
        None, 12, None, None, None, None, None,
    ]
