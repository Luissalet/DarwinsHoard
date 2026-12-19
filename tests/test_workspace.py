from contextlib import closing
import sqlite3

import pytest

from darwin_hoard.store import Store
from darwin_hoard.workspace import activate, export


@pytest.fixture
def central(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    with closing(sqlite3.connect(root / "mopple.db")) as db:
        db.executescript("""
            CREATE TABLE darwin_workspace(id INTEGER PRIMARY KEY, profile TEXT, layout TEXT,
                revision INTEGER, indexed INTEGER DEFAULT 0, row_count INTEGER);
            CREATE TABLE darwin_rows(dataset TEXT,rid INTEGER,payload TEXT,PRIMARY KEY(dataset,rid));
        """)
    return root


def test_round_trip(tmp_path, central):
    path = tmp_path / "darwin.db"
    with closing(Store(path)) as local:
        key = local.upsert_source(title="Línea de prueba")
        local.add_capture(capture_key="1", channel="manual", source_id=key, text="α")
        local.upsert_proposal(key="p", source_id=key, target="example")
        local.set_meta("private", ["one", 2])
    backup = path.read_bytes()
    assert activate(tmp_path, central) >= 4
    with closing(Store(path)) as store:
        assert store.get_meta("private") == ["one", 2]
        assert store.source(key)["title"] == "Línea de prueba"
        store.set_meta("private", "updated")
        with pytest.raises(RuntimeError), store.tx() as db:
            db.execute("DELETE FROM meta")
            raise RuntimeError("interrupted")
        with store.tx() as db:
            db.execute("DELETE FROM proposals WHERE key='p'")
        assert store.storage_status()["revision"] == 3
    assert path.read_bytes() == backup
    path.rename(tmp_path / "old.db")
    with closing(Store(path)) as store:
        assert not store.q("SELECT * FROM proposals")
        assert store.get_meta("private") == "updated"
        assert store.one("SELECT text FROM captures")["text"] == "α"
    assert not path.exists()
    copy = tmp_path / "copy.db"
    assert export(tmp_path, copy) == 3
    with closing(Store(copy)) as restored:
        assert restored.get_meta("private") == "updated"
        assert restored.storage_status() == {"backend": "local"}
    with pytest.raises(FileExistsError):
        export(tmp_path, copy)


def test_conflict_and_no_silent_fallback(tmp_path, central):
    path = tmp_path / "darwin.db"
    with closing(sqlite3.connect(central / "mopple.darwin.lock")) as lock:
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            activate(tmp_path, central)
        assert not path.with_suffix(".mopple.json").exists()
    assert activate(tmp_path, central) == 0
    with closing(Store(path)) as a, closing(Store(path)) as b:
        a.set_meta("a", "new")
        assert not b.storage_status()["current"]
        with pytest.raises(RuntimeError):
            b.set_meta("a", "old")
        with pytest.raises(RuntimeError):
            b.get_meta("a")
    with pytest.raises(ValueError):
        activate(tmp_path, central)
    with closing(sqlite3.connect(central / "mopple.db")) as db:
        with db:
            db.execute("DELETE FROM darwin_rows")
    with pytest.raises(ValueError, match="Incomplete"):
        Store(path)
    (central / "mopple.db").rename(central / "offline.db")
    with pytest.raises(FileNotFoundError):
        Store(path)
    assert not path.exists()
