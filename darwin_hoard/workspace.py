"""Use the local Mopple store as the durable home of a Darwin workspace.

The in-memory relational projection runs the same queries, constraints and triggers
as a local checkout. Only the attached store has a persistent write transaction.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import uuid


def binding(path):
    marker = path.with_suffix(".mopple.json")
    if not marker.exists():
        return None
    data = json.loads(marker.read_text(encoding="utf-8"))
    if not data.get("profile") or not Path(data["database"]).is_absolute():
        raise ValueError("Invalid Mopple workspace binding")
    return data


def _layout(db):
    return {name: [col[1] for col in db.execute(f'PRAGMA main.table_info("{name}")')]
            for name, in db.execute("SELECT name FROM main.sqlite_schema WHERE type='table' "
                                    "AND name NOT LIKE 'sqlite_%' ORDER BY name")}


def _payload(row):
    return json.dumps(dict(row), ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _insert(db, table, columns, rows):
    fields = ",".join(f'"{c}"' for c in columns)
    marks = ",".join("?" for _ in columns)
    db.executemany(f'INSERT INTO main."{table}"(rowid,{fields}) VALUES (?,{marks})',
                   ((rid, *(row[c] for c in columns)) for rid, row in rows))


def _validate(db):
    if db.execute("PRAGMA main.foreign_key_check").fetchone() or db.execute(
            "PRAGMA main.integrity_check").fetchone()[0] != "ok":
        raise ValueError("Darwin data failed validation")


class Projection:
    def __init__(self, db, config):
        self.db = db
        self.profile = config["profile"]
        layout = _layout(db)
        path = Path(config["database"]).resolve(strict=True)
        db.execute("ATTACH DATABASE ? AS central", (path.as_uri() + "?mode=rw",))
        db.execute("BEGIN")
        db.execute("PRAGMA defer_foreign_keys=ON")
        state = self._state()
        self.revision = state["revision"]
        if json.loads(state["layout"]) != layout:
            raise ValueError("Incompatible Darwin workspace schema")
        count = 0
        for table, columns in layout.items():
            rows = db.execute("SELECT rid,payload FROM central.darwin_rows WHERE dataset=? ORDER BY rid", (table,))
            _insert(db, table, columns, ((rid, json.loads(raw)) for rid, raw in rows))
            count += db.execute(f'SELECT count(*) FROM main."{table}"').fetchone()[0]
        if count != state["row_count"]:
            raise ValueError("Incomplete Darwin workspace")
        _validate(db)
        db.execute("COMMIT")
        # Capture row identifiers, then read the final versions after cascading changes.
        db.execute("CREATE TEMP TABLE dirty(dataset TEXT, rid INTEGER)")
        db.execute("PRAGMA recursive_triggers=ON")
        for table in layout:
            for action, refs in (("insert", ["new"]), ("delete", ["old"]), ("update", ["old", "new"])):
                values = ",".join(f"('{table}',{ref}.rowid)" for ref in refs)
                db.execute(f'CREATE TEMP TRIGGER "{table}_{action}" AFTER {action} ON main."{table}" '
                           f'BEGIN INSERT INTO dirty VALUES {values}; END')

    def _state(self):
        state = self.db.execute("SELECT * FROM central.darwin_workspace WHERE id=1 AND profile=?",
                                (self.profile,)).fetchone()
        if not state:
            raise ValueError("Darwin workspace unavailable or bound to another profile")
        return state

    def check(self):
        if self._state()["revision"] != self.revision:
            raise RuntimeError("The Mopple workspace changed in another process. Reopen Darwin.")

    def status(self):
        state = self._state()
        return {"backend": "mopple", "revision": self.revision, "indexed": state["indexed"],
                "current": self.revision == state["revision"]}

    def flush(self):
        dirty = self.db.execute("SELECT DISTINCT dataset,rid FROM dirty").fetchall()
        if not dirty:
            return False
        for table, rid in dirty:
            row = self.db.execute(f'SELECT * FROM main."{table}" WHERE rowid=?', (rid,)).fetchone()
            if row is None:
                self.db.execute("DELETE FROM central.darwin_rows WHERE dataset=? AND rid=?", (table, rid))
            else:
                self.db.execute("INSERT OR REPLACE INTO central.darwin_rows VALUES (?,?,?)",
                                (table, rid, _payload(row)))
        self.db.execute("DELETE FROM dirty")
        self.db.execute("UPDATE central.darwin_workspace SET revision=revision+1, "
                        "row_count=(SELECT count(*) FROM central.darwin_rows) WHERE id=1")
        return True


def activate(data_dir: Path, mopple_dir: Path):
    """Offline cutover. The original, if present, stays intact."""
    from .store import SCHEMA
    data_dir.mkdir(parents=True, exist_ok=True)
    local = data_dir / "darwin.db"
    central = (mopple_dir / "mopple.db").resolve(strict=True)
    # Mopple's CLI and scheduler use this same process lock. An importer
    # already reading the local snapshot must finish before the cutover.
    with closing(sqlite3.connect(central.with_suffix(".darwin.lock"), timeout=0)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        return _activate(local, central, SCHEMA)


def _activate(local, central, schema):
    marker = local.with_suffix(".mopple.json")
    profile = uuid.uuid4().hex
    config = {"profile": profile, "database": str(central)}
    with closing(sqlite3.connect(":memory:")) as src, closing(sqlite3.connect(
            central.as_uri() + "?mode=rw", uri=True, timeout=10)) as dst:
        src.row_factory = sqlite3.Row
        src.executescript(schema)
        expected = _layout(src)
        if local.exists():
            with closing(sqlite3.connect(local.resolve().as_uri() + "?mode=ro", uri=True)) as origin:
                origin.backup(src)
            if {k: set(v) for k, v in _layout(src).items()} != {k: set(v) for k, v in expected.items()}:
                raise ValueError("Update the local Darwin schema before activating Mopple")
        _validate(src)
        with dst:
            dst.execute("BEGIN IMMEDIATE")
            if dst.execute("SELECT 1 FROM darwin_workspace").fetchone() or dst.execute(
                    "SELECT 1 FROM darwin_rows").fetchone():
                raise ValueError("Mopple already contains a Darwin workspace")
            for table in expected:
                rows = src.execute(f'SELECT rowid AS _rid, * FROM "{table}"')
                dst.executemany("INSERT INTO darwin_rows VALUES (?,?,?)", (
                    (table, row["_rid"], _payload({k: row[k] for k in expected[table]})) for row in rows))
            count = dst.execute("SELECT count(*) FROM darwin_rows").fetchone()[0]
            dst.execute("INSERT INTO darwin_workspace(id, profile, layout, revision, row_count) VALUES (1,?,?,1,?)",
                        (profile, json.dumps(expected), count))
            # Exclusive creation also guards two simultaneous cutovers to different stores.
            file = marker.open("x", encoding="utf-8")
            try:
                with file:
                    json.dump(config, file)
                dst.commit()
            except BaseException:
                marker.unlink(missing_ok=True)
                raise
    return count


def export(data_dir: Path, output: Path):
    """Write a verified, standalone rollback copy without replacing an existing file."""
    from .store import Store
    path = data_dir / "darwin.db"
    if not binding(path):
        raise ValueError("No Mopple workspace is configured")
    with closing(Store(path)) as store:
        output.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(output)) as local:
                store._conn.backup(local)
                _validate(local)
            store.workspace.check()
        except BaseException:
            output.unlink(missing_ok=True)
            raise
        return store.storage_status()["revision"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--activate", type=Path, metavar="MOPPLE_DIR")
    group.add_argument("--export", type=Path, metavar="NEW_DB")
    args = parser.parse_args()
    if args.activate:
        print("Rows stored:", activate(args.data_dir, args.activate))
    else:
        print("Revision exported:", export(args.data_dir, args.export))


if __name__ == "__main__":
    main()
