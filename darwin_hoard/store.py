"""The Darwin store (SQLite, ``<data>/darwin.db``): one row per thing, every write idempotent by a key.

Genealogy: capture -> source -> idea -> proposal (idea x target) -> delivery (proposal x repo/commit) -> evidence, plus the
capability tree and the gaps. Four state axes are kept apart and never folded into one flag:

* proposal:        pendiente | investigando | debatida | aceptada | aplazada | descartada | cubierta
* implementation:  sin_implementar | parcial | integrada | sustituida      (per delivery: capability x target)
* verification:    documentada | probada | recomprobar | desconocida        (per delivery)
* operation:       disponible | detenida | desconocida                       (per capability node, from the hub)

``declared`` columns keep what a document or a person said, word for word; a state change goes through
:meth:`Store.set_state`, which writes the old value to ``history`` so nothing is overwritten silently.

Contract used by other packages (``darwin_ingest``): :meth:`add_capture` (idempotent on ``capture_key``),
:meth:`upsert_source`, :meth:`link_capture`, :meth:`upsert_proposal`, :meth:`upsert_delivery`, :meth:`set_state`."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from .canon import canonical_url, repo_of, source_key
from .errors import DarwinError
from . import workspace

PROPOSAL_STATES = ("pendiente", "investigando", "debatida", "aceptada", "aplazada", "descartada", "cubierta")
IMPLEMENTATION_STATES = ("sin_implementar", "parcial", "integrada", "sustituida")
VERIFICATION_STATES = ("documentada", "probada", "recomprobar", "desconocida")
OPERATION_STATES = ("disponible", "detenida", "desconocida")
RELATIONS = ("inspirado_por", "codigo_de", "dependencia", "desconocida")
SOURCE_KINDS = ("repo", "article", "video", "paper", "post", "idea", "tool")
GAP_STATES = ("abierta", "resuelta", "descartada")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sources(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL DEFAULT 'repo', url TEXT, repo TEXT, github_id INTEGER,
  title TEXT, summary TEXT, license TEXT, stars TEXT, legacy_radar_no INTEGER, first_seen REAL, last_seen REAL,
  captures INTEGER NOT NULL DEFAULT 0, created REAL, updated REAL, meta TEXT);
CREATE INDEX IF NOT EXISTS sources_radar ON sources(legacy_radar_no);
CREATE TABLE IF NOT EXISTS source_aliases(alias TEXT PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id));
CREATE TABLE IF NOT EXISTS captures(
  id INTEGER PRIMARY KEY, capture_key TEXT NOT NULL UNIQUE, channel TEXT NOT NULL, source_id INTEGER REFERENCES sources(id),
  at REAL, author TEXT, chat TEXT, text TEXT, url TEXT, attachment TEXT, provenance TEXT, declared TEXT, created REAL);
CREATE INDEX IF NOT EXISTS captures_source ON captures(source_id);
CREATE INDEX IF NOT EXISTS captures_channel ON captures(channel, at);
CREATE TABLE IF NOT EXISTS capture_sources(capture_id INTEGER NOT NULL, source_id INTEGER NOT NULL, PRIMARY KEY(capture_id, source_id));
CREATE TABLE IF NOT EXISTS ideas(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, source_id INTEGER REFERENCES sources(id), title TEXT, benefit TEXT,
  created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS hypotheses(
  idea_id INTEGER PRIMARY KEY REFERENCES ideas(id), revision TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hypothesis_notes(
  idea_id INTEGER PRIMARY KEY REFERENCES hypotheses(idea_id) ON DELETE CASCADE, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hypothesis_steps(
  id INTEGER PRIMARY KEY, idea_id INTEGER NOT NULL REFERENCES hypotheses(idea_id) ON DELETE CASCADE,
  title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, outcome TEXT NOT NULL DEFAULT '',
  quote_index INTEGER, UNIQUE(idea_id, title));
CREATE TABLE IF NOT EXISTS hypothesis_step_tasks(
  step_id INTEGER PRIMARY KEY REFERENCES hypothesis_steps(id) ON DELETE CASCADE,
  agora_task INTEGER NOT NULL, agora_thread INTEGER NOT NULL, agora_status TEXT);
CREATE TABLE IF NOT EXISTS hypothesis_receipts(
  request_id TEXT PRIMARY KEY, digest TEXT NOT NULL, response TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hypothesis_dispatches(
  request_id TEXT PRIMARY KEY, idea_id INTEGER NOT NULL REFERENCES hypotheses(idea_id),
  target TEXT NOT NULL, response TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hypothesis_dispatches_idea ON hypothesis_dispatches(idea_id);
CREATE TABLE IF NOT EXISTS hypothesis_dispatch_inputs(
  request_id TEXT PRIMARY KEY REFERENCES hypothesis_dispatches(request_id), envelope TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hypothesis_verdicts(
  request_id TEXT PRIMARY KEY, idea_id INTEGER NOT NULL REFERENCES hypotheses(idea_id),
  data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hypothesis_verdicts_idea ON hypothesis_verdicts(idea_id);
CREATE TABLE IF NOT EXISTS proposals(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, source_id INTEGER REFERENCES sources(id), idea_id INTEGER REFERENCES ideas(id),
  target TEXT, capability_key TEXT, state TEXT NOT NULL DEFAULT 'pendiente', reason TEXT, origin TEXT,
  agora_space TEXT, agora_task INTEGER, agora_thread INTEGER, declared TEXT, created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS proposals_source ON proposals(source_id);
CREATE INDEX IF NOT EXISTS proposals_target ON proposals(target, state);
CREATE TABLE IF NOT EXISTS deliveries(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, proposal_id INTEGER REFERENCES proposals(id), source_id INTEGER REFERENCES sources(id),
  target TEXT, capability_key TEXT, repo TEXT, commit_sha TEXT, relation TEXT NOT NULL DEFAULT 'desconocida',
  implementation TEXT NOT NULL DEFAULT 'sin_implementar', verification TEXT NOT NULL DEFAULT 'desconocida', evidence TEXT,
  agora_space TEXT, agora_task INTEGER, declared TEXT, created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS deliveries_source ON deliveries(source_id);
CREATE TABLE IF NOT EXISTS attribution_changes(
  id INTEGER PRIMARY KEY, delivery_id INTEGER NOT NULL REFERENCES deliveries(id), proposal_id INTEGER NOT NULL,
  action TEXT NOT NULL, before_scope TEXT NOT NULL, reference TEXT NOT NULL, history_id INTEGER NOT NULL,
  removed_link INTEGER NOT NULL DEFAULT 0,
  note TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS attribution_latest ON attribution_changes(delivery_id,id);
CREATE INDEX IF NOT EXISTS task_peers ON deliveries(agora_space,agora_task,target);
CREATE TABLE IF NOT EXISTS delivery_checks(
  id INTEGER PRIMARY KEY, delivery_id INTEGER NOT NULL REFERENCES deliveries(id), revision TEXT NOT NULL, history_id INTEGER NOT NULL,
  repo TEXT, commit_sha TEXT, agora_task INTEGER, target TEXT, scenario TEXT NOT NULL,
  observed TEXT NOT NULL, environment TEXT NOT NULL, result TEXT NOT NULL, evidence_ref TEXT NOT NULL,
  at REAL NOT NULL, by TEXT NOT NULL, UNIQUE(delivery_id, revision));
CREATE INDEX IF NOT EXISTS checks_latest ON delivery_checks(delivery_id, id);
CREATE TABLE IF NOT EXISTS capabilities(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, parent_key TEXT, level TEXT NOT NULL, name TEXT, app_id TEXT, detail TEXT,
  evidence TEXT NOT NULL DEFAULT 'declarada', operation TEXT NOT NULL DEFAULT 'desconocida', since REAL, seen REAL, meta TEXT);
CREATE INDEX IF NOT EXISTS capabilities_parent ON capabilities(parent_key);
CREATE INDEX IF NOT EXISTS capabilities_app ON capabilities(app_id);
CREATE TABLE IF NOT EXISTS gaps(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, detail TEXT, target TEXT, capability_key TEXT, state TEXT NOT NULL DEFAULT 'abierta',
  watch TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY, entity TEXT NOT NULL, entity_id INTEGER NOT NULL, field TEXT NOT NULL, old TEXT, new TEXT,
  at REAL NOT NULL, by TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS history_entity ON history(entity, entity_id);
CREATE TRIGGER IF NOT EXISTS delivery_scope_changed
AFTER UPDATE OF implementation ON deliveries
WHEN NEW.implementation IS NOT OLD.implementation AND NEW.implementation IN ('integrada','parcial')
 AND NEW.verification='probada'
BEGIN
  INSERT INTO history(entity,entity_id,field,old,new,at,by,note)
    VALUES ('deliveries',NEW.id,'verification',NEW.verification,'recomprobar',
            (julianday('now')-2440587.5)*86400.0,'receipt','Changed delivery scope');
  UPDATE deliveries SET verification='recomprobar' WHERE id=NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS delivery_check_changed
AFTER UPDATE OF repo, commit_sha, agora_task, agora_space, target ON deliveries
WHEN (NEW.repo IS NOT OLD.repo OR NEW.commit_sha IS NOT OLD.commit_sha
      OR NEW.agora_task IS NOT OLD.agora_task OR NEW.agora_space IS NOT OLD.agora_space OR NEW.target IS NOT OLD.target)
 AND EXISTS (SELECT 1 FROM delivery_checks WHERE delivery_id=NEW.id)
BEGIN
  INSERT INTO history(entity,entity_id,field,old,new,at,by,note)
    VALUES ('deliveries',NEW.id,'verification',NEW.verification,'recomprobar',
            (julianday('now')-2440587.5)*86400.0,'receipt','Changed delivery reference');
  UPDATE deliveries SET verification='recomprobar' WHERE id=NEW.id;
END;
CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY, name TEXT, file TEXT, sha256 TEXT, at REAL, counts TEXT);
CREATE TABLE IF NOT EXISTS capability_backing(
  capability_key TEXT PRIMARY KEY, evidence TEXT NOT NULL, note TEXT, by TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS suits(
  id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, objective TEXT, inputs TEXT, concepts TEXT, operations TEXT,
  views TEXT, acceptance TEXT, recipe TEXT, judgement TEXT, origin TEXT, proposal TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS suit_evaluations(
  id INTEGER PRIMARY KEY, suit_id INTEGER NOT NULL REFERENCES suits(id) ON DELETE CASCADE, eval_id TEXT NOT NULL, payload TEXT NOT NULL,
  sha256 TEXT, backing_at_import TEXT, imported REAL, UNIQUE(suit_id, eval_id));
CREATE TABLE IF NOT EXISTS gap_flags(
  gap_id INTEGER PRIMARY KEY REFERENCES gaps(id) ON DELETE CASCADE, status TEXT NOT NULL, capability_key TEXT, evidence TEXT, reason TEXT,
  matched TEXT, flagged REAL, updated REAL);
CREATE TABLE IF NOT EXISTS watches(
  id INTEGER PRIMARY KEY, question TEXT NOT NULL, note TEXT, target TEXT, state TEXT NOT NULL DEFAULT 'activa',
  seen TEXT, last_checked REAL, last_news TEXT, last_news_at REAL, created REAL, updated REAL);
"""

#: SQL condition for the gaps that really are open: not resolved, and not flagged as possibly stale by the reconciliation.
OPEN_GAP_SQL = "state='abierta' AND id NOT IN (SELECT gap_id FROM gap_flags WHERE status='possibly_stale')"

_STATE_FIELDS = {
    ("proposals", "state"): PROPOSAL_STATES,
    ("deliveries", "implementation"): IMPLEMENTATION_STATES,
    ("deliveries", "verification"): VERIFICATION_STATES,
    ("deliveries", "relation"): RELATIONS,
    ("capabilities", "operation"): OPERATION_STATES,
    ("gaps", "state"): GAP_STATES,
}
GAP_FLAG_STATES = ("possibly_stale", "dismissed")


def _j(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _row(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    out = dict(row)
    for key in ("provenance", "declared", "meta", "evidence", "watch", "counts"):
        if isinstance(out.get(key), str) and out[key][:1] in "{[":
            try:
                out[key] = json.loads(out[key])
            except ValueError:
                pass
    return out


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        binding = workspace.binding(self.path)
        self._conn = sqlite3.connect(":memory:" if binding else str(self.path), check_same_thread=False,
                                     isolation_level=None, uri=bool(binding), timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self.workspace = None
        if binding:
            try:
                self.workspace = workspace.Projection(self._conn, binding)
            except BaseException:
                self._conn.close()
                raise
        with self.tx() as connection:
            step_columns = {column["name"] for column in connection.execute("PRAGMA table_info(hypothesis_steps)")}
            if "outcome" not in step_columns:
                connection.execute("ALTER TABLE hypothesis_steps ADD COLUMN outcome TEXT NOT NULL DEFAULT ''")
            if "quote_index" not in step_columns:
                connection.execute("ALTER TABLE hypothesis_steps ADD COLUMN quote_index INTEGER")
            step_task_columns = connection.execute("PRAGMA table_info(hypothesis_step_tasks)").fetchall()
            if "agora_status" not in {column["name"] for column in step_task_columns}:
                connection.execute("ALTER TABLE hypothesis_step_tasks ADD COLUMN agora_status TEXT")
        self.owner_label = ""
        self.whatsapp_account = ""
        # Old manual proposals stored the owner identifier as an unqualified origin.
        # The other unqualified values emitted by the product are the named channels below.
        self.legacy_owner_ids = {row["origin"] for row in self.q(
            "SELECT DISTINCT origin FROM proposals WHERE origin<>'' AND instr(origin, ':')=0"
        ) if row["origin"] not in _ORIGIN_RANK}

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                if self.workspace:
                    self.workspace.check()
                yield self._conn
                changed = self.workspace and self.workspace.flush()
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            if changed:
                self.workspace.revision += 1

    def storage_status(self):
        with self._lock:
            return self.workspace.status() if self.workspace else {"backend": "local"}

    def q(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            if self.workspace:
                self.workspace.check()
            return [_row(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            if self.workspace:
                self.workspace.check()
            return _row(self._conn.execute(sql, tuple(args)).fetchone())

    def configure_attribution(self, owner_label: str, legacy_ids: list[str], account: str = "") -> None:
        self.owner_label = owner_label
        self.whatsapp_account = account
        previous = self.q("SELECT DISTINCT author FROM captures WHERE channel='manual' AND "
                          "json_extract(provenance,'$.via')='darwin_add' AND "
                          "json_extract(provenance,'$.actor_role') IS NULL")
        self.legacy_owner_ids.update(actor for actor in [*legacy_ids, *(row["author"] for row in previous)]
                                     if actor and actor not in _ORIGIN_RANK)

    def origin_role(self, origin: str) -> str:
        prefix = (origin or "").split(":", 1)[0]
        return "owner" if prefix in self.legacy_owner_ids else prefix

    def _proposal_rank(self, connection: sqlite3.Connection, row: sqlite3.Row) -> int:
        origin_rank = _ORIGIN_RANK.get(self.origin_role(row["origin"]), 1)
        decision = connection.execute("SELECT by FROM history WHERE entity='proposals' AND entity_id=? AND field='state' "
                                      "ORDER BY at DESC, id DESC LIMIT 1", (row["id"],)).fetchone()
        if decision and decision["by"] in self.legacy_owner_ids:
            return max(origin_rank, _ORIGIN_RANK["owner"])
        return origin_rank

    # ------------------------------------------------------------------ sources

    def upsert_source(self, *, url: str = "", repo: str = "", title: str = "", kind: str = "", summary: str = "",
                      license: str = "", stars: str = "", legacy_radar_no: Optional[int] = None, github_id: Optional[int] = None,
                      seen_at: Optional[float] = None, meta: Optional[dict] = None, key: str = "", fallback_title: str = "") -> int:
        """Create or enrich a source, filling blanks and replacing a temporary title with a known one."""
        repo = repo or (repo_of(url) or "")
        key = key or source_key(url=url, repo=repo, title=title)
        alias_id = self._alias(key)
        now = time.time()
        seen = seen_at or now
        kind = kind or ("repo" if key.startswith("repo:") else "idea" if key.startswith("idea:") else "article")
        url = f"https://github.com/{repo}" if repo and not url else (canonical_url(url) if url else "")
        with self.tx() as c:
            row = c.execute("SELECT * FROM sources WHERE key=? OR id=?", (key, alias_id or -1)).fetchone()
            if row is None and github_id:
                row = c.execute("SELECT * FROM sources WHERE github_id=?", (github_id,)).fetchone()
            if row is None:
                cur = c.execute(
                    "INSERT INTO sources(key, kind, url, repo, github_id, title, summary, license, stars, legacy_radar_no, first_seen, "
                    "last_seen, created, updated, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, kind, url, repo or None, github_id, title or repo or url, summary, license, stars, legacy_radar_no, seen, seen,
                     now, now, _j(meta or {})))
                return int(cur.lastrowid)
            sid = int(row["id"])
            fields = {"url": url, "repo": repo, "github_id": github_id, "title": title, "summary": summary, "license": license,
                      "stars": stars, "legacy_radar_no": legacy_radar_no}
            updates = {k: v for k, v in fields.items() if v not in (None, "") and row[k] in (None, "")}
            if title and fallback_title and row["title"] == fallback_title:
                updates["title"] = title
            if row["key"] != key:
                c.execute("INSERT OR IGNORE INTO source_aliases(alias, source_id) VALUES (?,?)", (key, sid))
            first = min(row["first_seen"] or seen, seen)
            last = max(row["last_seen"] or seen, seen)
            updates.update(first_seen=first, last_seen=last, updated=now)
            if meta:
                merged = dict(json.loads(row["meta"] or "{}"))
                for k, v in meta.items():
                    merged.setdefault(k, v)
                updates["meta"] = _j(merged)
            sets = ", ".join(f"{k}=?" for k in updates)
            c.execute(f"UPDATE sources SET {sets} WHERE id=?", (*updates.values(), sid))
            return sid

    def recanonicalize(self) -> dict[str, int]:
        """Re-key URL sources after a change in ``canonical_url``: a source whose key changes is renamed, or merged into
        the source that already has the new key (its captures, ideas, proposals and deliveries move with it). The old key
        stays as an alias so lookups by it still land. Idempotent."""
        renamed = merged = 0
        for row in self.q("SELECT id, key, url FROM sources WHERE key LIKE 'url:%'"):
            new_url = canonical_url(row["key"][4:])
            new_key = source_key(url=new_url) if new_url else row["key"]
            if new_key == row["key"]:
                continue
            with self.tx() as c:
                target = c.execute("SELECT id FROM sources WHERE key=?", (new_key,)).fetchone()
                sid = int(row["id"])
                if target is None:
                    c.execute("UPDATE sources SET key=?, url=?, updated=? WHERE id=?", (new_key, new_url, time.time(), sid))
                    c.execute("INSERT OR IGNORE INTO source_aliases(alias, source_id) VALUES (?,?)", (row["key"], sid))
                    renamed += 1
                    continue
                self._fold_source(c, sid, int(target["id"]), row["key"])
                merged += 1
        return {"renamed": renamed, "merged": merged}

    @staticmethod
    def _fold_source(c: sqlite3.Connection, sid: int, tid: int, alias: str) -> None:
        """Move everything of source ``sid`` (captures, ideas, proposals, deliveries, aliases) to ``tid`` and delete it;
        ``alias`` stays as a name of ``tid`` so lookups by the old key still land."""
        for table in ("captures", "ideas", "proposals", "deliveries"):
            c.execute(f"UPDATE {table} SET source_id=? WHERE source_id=?", (tid, sid))
        c.execute("INSERT OR IGNORE INTO capture_sources(capture_id, source_id) "
                  "SELECT capture_id, ? FROM capture_sources WHERE source_id=?", (tid, sid))
        c.execute("DELETE FROM capture_sources WHERE source_id=?", (sid,))
        c.execute("UPDATE OR IGNORE source_aliases SET source_id=? WHERE source_id=?", (tid, sid))
        c.execute("DELETE FROM source_aliases WHERE source_id=?", (sid,))
        c.execute("INSERT OR IGNORE INTO source_aliases(alias, source_id) VALUES (?,?)", (alias, tid))
        c.execute("UPDATE sources SET first_seen=MIN(first_seen, (SELECT first_seen FROM sources WHERE id=?)), "
                  "last_seen=MAX(last_seen, (SELECT last_seen FROM sources WHERE id=?)) WHERE id=?", (sid, sid, tid))
        c.execute("UPDATE history SET entity_id=? WHERE entity='sources' AND field='review' AND entity_id=?", (tid, sid))
        c.execute("DELETE FROM sources WHERE id=?", (sid,))
        c.execute("UPDATE sources SET captures=(SELECT COUNT(*) FROM capture_sources WHERE source_id=?) WHERE id=?", (tid, tid))

    def correct_source(self, wrong_id: int, into_id: int, *, by: str = "", note: str = "") -> dict[str, Any]:
        """Mark a source as the mistaken reading of another (an OCR cut «NousResearch/hern» of the real repository): its captures,
        proposals and deliveries move to the right one, its key stays as an alias, and what the wrong one said (title, summary,
        key) is kept in the right one's ``meta.corrections`` and in the history. When both have a proposal for the same app the
        right one's stays and the other's deliveries and history are folded into it. Returns the counts."""
        if wrong_id == into_id:
            raise ValueError("A source cannot correct itself.")
        with self.tx() as c:
            wrong = c.execute("SELECT * FROM sources WHERE id=?", (wrong_id,)).fetchone()
            good = c.execute("SELECT * FROM sources WHERE id=?", (into_id,)).fetchone()
            if wrong is None or good is None:
                raise KeyError(f"Discovery {wrong_id if wrong is None else into_id} does not exist.")
            folded = 0
            for dup in c.execute("SELECT w.id AS wid, g.id AS gid FROM proposals w JOIN proposals g ON g.target=w.target AND g.source_id=? "
                                 "WHERE w.source_id=?", (into_id, wrong_id)).fetchall():
                c.execute("UPDATE deliveries SET proposal_id=? WHERE proposal_id=?", (dup["gid"], dup["wid"]))
                c.execute("UPDATE history SET entity_id=? WHERE entity='proposals' AND entity_id=?", (dup["gid"], dup["wid"]))
                c.execute("DELETE FROM proposals WHERE id=?", (dup["wid"],))
                folded += 1
            moved = {"proposals": c.execute("SELECT COUNT(*) FROM proposals WHERE source_id=?", (wrong_id,)).fetchone()[0],
                     "deliveries": c.execute("SELECT COUNT(*) FROM deliveries WHERE source_id=?", (wrong_id,)).fetchone()[0],
                     "captures": c.execute("SELECT COUNT(*) FROM capture_sources WHERE source_id=?", (wrong_id,)).fetchone()[0]}
            meta = json.loads(good["meta"] or "{}")
            meta.setdefault("corrections", []).append({"id": wrong_id, "key": wrong["key"], "title": wrong["title"], "url": wrong["url"],
                                                       "summary": wrong["summary"], "at": time.time(), "by": by, "note": note})
            self._fold_source(c, wrong_id, into_id, wrong["key"])
            c.execute("UPDATE sources SET meta=?, updated=? WHERE id=?", (_j(meta), time.time(), into_id))
            c.execute("INSERT INTO history(entity, entity_id, field, old, new, at, by, note) VALUES ('sources', ?, 'correction', ?, ?, ?, ?, ?)",
                      (into_id, wrong["key"], good["key"], time.time(), by, note or f"#{wrong_id} was a misreading of #{into_id}"))
        return {"source_id": into_id, "corrected": wrong_id, "key": wrong["key"], "moved": moved, "proposals_folded": folded}

    def _alias(self, key: str) -> Optional[int]:
        row = self.one("SELECT source_id FROM source_aliases WHERE alias=?", (key,))
        return row["source_id"] if row else None

    def add_catalogue_repo(self, repo: str, origin: str, revision: str) -> dict:
        """One atomic selection. Never touch a known discovery or reopen its decisions."""
        key, now = source_key(repo=repo), time.time()
        url = f"https://github.com/{repo}"
        with self.tx() as c:
            existing = c.execute("SELECT id FROM sources WHERE key=? UNION ALL "
                                 "SELECT source_id FROM source_aliases WHERE alias=?", (key, key)).fetchone()
            if existing:
                return {"source_id": existing[0], "created": False}
            sid = c.execute("INSERT INTO sources(key, kind, url, repo, title, first_seen, last_seen, created, updated, meta) "
                            "VALUES (?, 'repo', ?, ?, ?, ?, ?, ?, ?, '{}')",
                            (key, url, repo, repo, now, now, now, now)).lastrowid
            provenance = {"via": "darwin_harness_save", "catalogue": origin, "revision": revision}
            cid = c.execute("INSERT INTO captures(capture_key, channel, at, text, url, provenance, declared, created) "
                            "VALUES (?, 'radar', ?, ?, ?, ?, '{}', ?)",
                            ("radar:harness:" + key, now, url, url, _j(provenance), now)).lastrowid
            self._link_capture(c, cid, sid)
        return {"source_id": sid, "created": True}

    def add_alias(self, source_id: int, alias: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO source_aliases(alias, source_id) VALUES (?,?)", (alias, source_id))

    def source(self, source_id: int) -> Optional[dict[str, Any]]:
        return self.one("SELECT * FROM sources WHERE id=?", (source_id,))

    def edit_source(self, source_id: int, *, title: str | None = None, summary: str | None = None,
                    working_note: str | None = None) -> dict | None:
        fields = {key: value.strip() for key, value in (
            ("title", title), ("summary", summary), ("working_note", working_note),
        ) if value is not None}
        select = ("SELECT id, title, summary, COALESCE(json_extract(meta, '$.working_note'), '') AS working_note "
                  "FROM sources WHERE id=?")
        if not fields:
            return self.one(select, (source_id,))
        with self.tx() as c:
            current = c.execute(select, (source_id,)).fetchone()
            if current is None:
                return None
            changed = {key: value for key, value in fields.items() if current[key] != value}
            if changed:
                note_assignment = "meta=json_set(COALESCE(meta, '{}'), '$.working_note', ?)"
                columns = ", ".join(note_assignment if key == "working_note" else f"{key}=?" for key in changed)
                c.execute(f"UPDATE sources SET {columns}, updated=? WHERE id=?", (*changed.values(), time.time(), source_id))
            return {**dict(current), **changed}

    def record_review(self, source_id: int, verdict: str, note: str, captures: int, revision: int, by: str) -> dict:
        """Save a conclusion against exactly the evidence the reviewer saw."""
        if verdict not in {"revisada", "sin_accion", "faltan_datos", "reabrir"} or not note.strip():
            raise ValueError("Choose a review outcome and give a reason.")
        with self.tx() as c:
            row = c.execute("SELECT meta, captures FROM sources WHERE id=?", (source_id,)).fetchone()
            if row is None:
                raise KeyError(source_id)
            old = json.loads(row["meta"] or "{}").get("review") or {}
            if captures != row["captures"] or revision != old.get("revision", 0):
                raise ValueError("La ficha ha cambiado. Vuelve a abrirla para revisar las novedades.")
            now = time.time()
            review = dict(verdict=verdict, note=note.strip(), at=now, captures=captures, revision=revision + 1)
            c.execute("UPDATE sources SET meta=json_set(COALESCE(meta, '{}'), '$.review', json(?)), updated=? WHERE id=?",
                      (_j(review), now, source_id))
            c.execute("INSERT INTO history(entity, entity_id, field, old, new, at, by, note) VALUES (?,?,?,?,?,?,?,?)",
                      ("sources", source_id, "review", old.get("verdict", ""), verdict, now, by, note.strip()))
            return review

    def source_pin(self, source_id: int, pinned: bool | None = None) -> bool | None:
        if pinned is None:
            row = self.one("SELECT json_extract(meta, '$.pinned') AS pinned FROM sources WHERE id=?", (source_id,))
            return bool(row["pinned"]) if row else None

        with self.tx() as c:
            row = c.execute(
                "UPDATE sources SET meta=json_set(COALESCE(meta, '{}'), '$.pinned', json(?)), "
                "updated=CASE WHEN COALESCE(json_extract(meta, '$.pinned'), 0) <> ? "
                "THEN ? ELSE updated END WHERE id=? RETURNING id",
                ("true" if pinned else "false", pinned, time.time(), source_id),
            ).fetchone()
        return pinned if row else None

    def source_references(self, source_id: int, *, address: str = "", title: str = "",
                          remove: bool = False) -> list[dict[str, str]]:
        if not address:
            source = self.source(source_id)
            if source is None:
                raise KeyError(source_id)
            return (source["meta"] or {}).get("family_references", [])
        with self.tx() as c:
            row = c.execute("SELECT meta FROM sources WHERE id=?", (source_id,)).fetchone()
            if row is None:
                raise KeyError(source_id)
            previous = json.loads(row["meta"] or "{}").get("family_references", [])
            references = {ref["address"]: ref for ref in previous}
            if remove:
                references.pop(address, None)
            else:
                references[address] = {"address": address, "title": title}
            result = list(references.values())
            if result != previous:
                c.execute("UPDATE sources SET meta=json_set(COALESCE(meta, '{}'), '$.family_references', json(?)), "
                          "updated=? WHERE id=?", (_j(result), time.time(), source_id))
            return result

    def source_by_key(self, key: str) -> Optional[dict[str, Any]]:
        row = self.one("SELECT * FROM sources WHERE key=?", (key,))
        if row is None:
            alias = self._alias(key)
            row = self.source(alias) if alias else None
        return row

    # ------------------------------------------------------------------ captures

    def add_capture(self, *, capture_key: str, channel: str, text: str = "", url: str = "", at: Optional[float] = None,
                    author: str = "", chat: str = "", attachment: str = "", provenance: Optional[dict] = None,
                    declared: Optional[dict] = None, source_id: Optional[int] = None) -> tuple[int, bool]:
        """Store one appearance of something. Idempotent on ``capture_key`` (returns ``(id, created)``): importing the
        same document or chat twice never duplicates a capture."""
        now = time.time()
        with self.tx() as c:
            row = c.execute("SELECT id, source_id FROM captures WHERE capture_key=?", (capture_key,)).fetchone()
            if row is not None:
                if source_id and not row["source_id"]:
                    self._link_capture(c, row["id"], source_id)
                return int(row["id"]), False
            cur = c.execute(
                "INSERT INTO captures(capture_key, channel, source_id, at, author, chat, text, url, attachment, provenance, declared, created) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (capture_key, channel, source_id, at or now, author, chat, text, url, attachment, _j(provenance or {}), _j(declared or {}), now))
            cid = int(cur.lastrowid)
            if source_id:
                c.execute("INSERT OR IGNORE INTO capture_sources(capture_id, source_id) VALUES (?,?)", (cid, source_id))
                c.execute("UPDATE sources SET captures=captures+1 WHERE id=?", (source_id,))
            return cid, True

    def drop_capture_declared(self, capture_id: int, key: str) -> None:
        """Remove one derived field (e.g. a failed ``ocr``) so the capture is read again."""
        with self.tx() as c:
            row = c.execute("SELECT declared FROM captures WHERE id=?", (capture_id,)).fetchone()
            if row is None:
                return
            data = json.loads(row["declared"] or "{}")
            if data.pop(key, None) is not None:
                c.execute("UPDATE captures SET declared=? WHERE id=?", (_j(data), capture_id))

    def set_capture_declared(self, capture_id: int, key: str, value: Any) -> None:
        """Add one derived field (e.g. ``ocr``) to a capture's ``declared`` JSON without touching the rest."""
        with self.tx() as c:
            row = c.execute("SELECT declared FROM captures WHERE id=?", (capture_id,)).fetchone()
            if row is None:
                return
            data = json.loads(row["declared"] or "{}")
            data[key] = value
            c.execute("UPDATE captures SET declared=? WHERE id=?", (_j(data), capture_id))

    def link_capture(self, capture_id: int, source_id: int) -> None:
        with self.tx() as c:
            self._link_capture(c, capture_id, source_id)

    @staticmethod
    def _link_capture(c: sqlite3.Connection, capture_id: int, source_id: int) -> None:
        cur = c.execute("INSERT OR IGNORE INTO capture_sources(capture_id, source_id) VALUES (?,?)", (capture_id, source_id))
        if cur.rowcount:
            c.execute("UPDATE sources SET captures=captures+1 WHERE id=?", (source_id,))
        c.execute("UPDATE captures SET source_id=COALESCE(source_id, ?) WHERE id=?", (source_id, capture_id))

    # ------------------------------------------------------------------ ideas, proposals, deliveries

    def upsert_idea(self, *, key: str, source_id: Optional[int], title: str, benefit: str = "") -> int:
        with self.tx() as c:
            return self.write_idea(c, key=key, source_id=source_id, title=title, benefit=benefit, now=time.time())

    @staticmethod
    def write_idea(c: sqlite3.Connection, *, key: str, source_id: Optional[int], title: str, now: float,
                   benefit: str = "") -> int:
        row = c.execute("SELECT id FROM ideas WHERE key=?", (key,)).fetchone()
        if row:
            return int(row["id"])
        return int(c.execute("INSERT INTO ideas(key, source_id, title, benefit, created, updated) VALUES (?,?,?,?,?,?)",
                             (key, source_id, title, benefit, now, now)).lastrowid)

    @staticmethod
    def task_import_blocked(c, pid, space, task):
        """Replaying the history must not undo a decision or a withdrawn association."""
        return c.execute(
            "SELECT 1 FROM proposals p WHERE p.id=? AND (p.state IN ('cubierta','descartada','aplazada') "
            "OR EXISTS (SELECT 1 FROM deliveries d WHERE d.proposal_id=p.id AND d.agora_space=? "
            "AND d.agora_task=? AND d.implementation='sustituida' AND "
            "(SELECT action FROM attribution_changes WHERE delivery_id=d.id ORDER BY id DESC LIMIT 1)='retirar'))",
            (pid, space, task)).fetchone() is not None

    def has_decision(self, c, row) -> bool:
        """A proposal is decided once a person or an agent set it (its origin), or once anyone but an import changed
        its state, even back to «pendiente». Imported documents only rank against each other until then."""
        if self.origin_role(row["origin"]) in ("agent", "owner"):
            return True
        return c.execute("SELECT 1 FROM history WHERE entity='proposals' AND entity_id=? AND field='state' "
                         "AND COALESCE([by], '')<>'import' LIMIT 1", (row["id"],)).fetchone() is not None

    @staticmethod
    def link_withdrawn(c, pid, task=None) -> bool:
        """Someone removed this proposal's link to ``task`` (to any task when ``task`` is None)."""
        return c.execute("SELECT 1 FROM history WHERE entity='proposals' AND entity_id=? AND field='agora_task' "
                         "AND new IS NULL AND (? IS NULL OR CAST(old AS INTEGER)=?) LIMIT 1",
                         (pid, task, task)).fetchone() is not None

    def upsert_proposal(self, *, key: str, source_id: Optional[int], target: str = "", state: Optional[str] = "pendiente", reason: str = "",
                        origin: str = "", idea_id: Optional[int] = None, capability_key: str = "", agora_space: str = "",
                        agora_task: Optional[int] = None, agora_thread: Optional[int] = None, declared: Optional[dict] = None,
                        by: str = "import") -> int:
        """Create a proposal, or fill the blanks of an existing one. A *different* state for an existing proposal goes
        through :meth:`set_state` (history) and only when ``origin`` ranks at least as high as the stored one.
        Pass ``None`` to keep the current state and start a new proposal as pending."""
        if state is not None and state not in PROPOSAL_STATES:
            raise ValueError(f"Unknown proposal state: {state}")
        now = time.time()
        with self.tx() as c:
            row = c.execute("SELECT * FROM proposals WHERE key=?", (key,)).fetchone()
            if row is None:
                return int(c.execute(
                    "INSERT INTO proposals(key, source_id, idea_id, target, capability_key, state, reason, origin, agora_space, agora_task, "
                    "agora_thread, declared, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, source_id, idea_id, target or None, capability_key or None, state or "pendiente", reason, origin, agora_space or None, agora_task,
                     agora_thread, _j(declared or {}), now, now)).lastrowid)
            pid = int(row["id"])
            if origin == "agora" and by == "import" and agora_task:
                if self.task_import_blocked(c, pid, agora_space, agora_task):
                    return pid
                # A task's workflow status is not a new decision by the reviewer.
                if self.origin_role(row["origin"]) in ("agent", "owner"):
                    state = None
            decided = by == "import" and self.has_decision(c, row)
            if decided:
                # Replaying a radar, tracker, guide or Ágora history never rewrites a decided proposal:
                # its state, reason, destination and links stay as the reviewer left them. Only a task that names the
                # proposal itself («Darwin <id>») may still be linked, through LegacyImporter._link_proposals.
                state = None
                reason = ""
                agora_space, agora_task, agora_thread = "", None, None
            fields = {"idea_id": idea_id, "target": target, "capability_key": capability_key, "reason": reason,
                      "agora_space": agora_space, "agora_task": agora_task, "agora_thread": agora_thread}
            updates = {k: v for k, v in fields.items() if v not in (None, "") and row[k] in (None, "")}
            if declared:
                merged = dict(json.loads(row["declared"] or "{}"))
                merged.update({k: v for k, v in declared.items() if k not in merged})
                updates["declared"] = _j(merged)
            if updates:
                updates["updated"] = now
                c.execute(f"UPDATE proposals SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?", (*updates.values(), pid))
            if state is not None and row["state"] != state and _ORIGIN_RANK.get(self.origin_role(origin), 1) >= self._proposal_rank(c, row):
                self._write_state(c, "proposals", pid, "state", row["state"], state, by, origin)
                c.execute("UPDATE proposals SET origin=? WHERE id=?", (origin, pid))
        return pid

    def upsert_delivery(self, *, key: str, source_id: Optional[int], target: str, proposal_id: Optional[int] = None, repo: str = "",
                        commit_sha: str = "", relation: str = "desconocida", implementation: str = "sin_implementar",
                        verification: str = "desconocida", capability_key: str = "", evidence: Optional[dict] = None,
                        agora_space: str = "", agora_task: Optional[int] = None, declared: Optional[dict] = None, by: str = "import",
                        linked_task_tip: str = "", from_task_import: bool = False) -> int:
        for field, value in (("relation", relation), ("implementation", implementation), ("verification", verification)):
            if value not in _STATE_FIELDS[("deliveries", field)]:
                raise ValueError(f"Unknown {field}: {value}")
        now = time.time()
        with self.tx() as c:
            row = c.execute("SELECT * FROM deliveries WHERE key=?", (key,)).fetchone()
            if linked_task_tip:
                if from_task_import and self.task_import_blocked(c, proposal_id, agora_space, agora_task):
                    raise DarwinError("conflict", "This task association requires manual review.")
                prior = (declared or {}).get("continuation_of")
                parallel = (declared or {}).get("parallel_to")
                linked_task = declared["original_task"] if prior else (parallel or agora_task)
                linked = c.execute("SELECT 1 FROM proposals WHERE id=? AND source_id IS ? AND target=? "
                                   "AND agora_space=? AND agora_task=? AND key || '@' || ?=?",
                                   (proposal_id, source_id, target, agora_space, linked_task, linked_task_tip, key)).fetchone()
                if not linked:
                    raise DarwinError("conflict", "The proposal changed. Reload before collecting.")
                if prior:
                    from .functional_checks import _context
                    parent, revision, _ = _context(c, prior)
                    latest = c.execute(
                        "SELECT id FROM deliveries WHERE proposal_id=? AND implementation IN ('parcial','integrada') "
                        "AND id<>? ORDER BY id DESC LIMIT 1", (proposal_id, row["id"] if row else -1)).fetchone()
                    if (parent["proposal_id"] != proposal_id or parent["implementation"] != "parcial"
                            or parent["repo"] != repo or revision != declared["parent_revision"]
                            or not latest or latest["id"] != prior
                            or c.execute("SELECT 1 FROM deliveries WHERE proposal_id=? AND implementation='integrada' "
                                         "AND id<>?", (proposal_id, row["id"] if row else -1)).fetchone()):
                        raise DarwinError("conflict", "The partial receipt changed or was already continued.",
                                          "La entrega parcial cambió o ya tiene continuación. Actualiza la ficha.")
                if row:
                    old = json.loads(row["declared"] or "{}")
                    if (old.get("continuation_of") != prior or old.get("parallel_to") != parallel
                            or row["proposal_id"] != proposal_id or row["agora_task"] != agora_task
                            or row["target"] != target or row["agora_space"] != agora_space
                            or (old.get("commits") and old["commits"] != declared["commits"])
                            or ("what" in declared and (row["implementation"] != implementation
                                                       or old.get("what") != declared["what"]))):
                        raise DarwinError("conflict", "An existing receipt has different details. Review its history.")
                    return int(row["id"])
            if row is None:
                return int(c.execute(
                    "INSERT INTO deliveries(key, proposal_id, source_id, target, capability_key, repo, commit_sha, relation, implementation, "
                    "verification, evidence, agora_space, agora_task, declared, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, proposal_id, source_id, target, capability_key or None, repo or None, commit_sha or None, relation, implementation,
                     verification, _j(evidence or {}), agora_space or None, agora_task, _j(declared or {}), now, now)).lastrowid)
            did = int(row["id"])
            fields = {"proposal_id": proposal_id, "capability_key": capability_key, "repo": repo, "commit_sha": commit_sha,
                      "agora_space": agora_space, "agora_task": agora_task}
            updates = {k: v for k, v in fields.items() if v not in (None, "") and row[k] in (None, "")}
            if updates:
                updates["updated"] = now
                c.execute(f"UPDATE deliveries SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?", (*updates.values(), did))
        return did

    def set_state(self, entity: str, entity_id: int, field: str, value: str, *, by: str = "", note: str = "",
                  proposal_origin: Optional[str] = None, unlink_imported_task: Optional[int] = None) -> bool:
        """Change one state field, writing the old value to ``history``. Returns False when nothing changed."""
        allowed = _STATE_FIELDS.get((entity, field))
        if allowed is None:
            raise ValueError(f"{entity}.{field} is not a state field")
        if value not in allowed:
            raise ValueError(f"{entity}.{field} must be one of: {', '.join(allowed)}")
        with self.tx() as c:
            row = c.execute(f"SELECT * FROM {entity} WHERE id=?", (entity_id,)).fetchone()
            if row is None:
                raise KeyError(f"{entity} {entity_id} does not exist")
            if entity == "deliveries" and row["implementation"] == "sustituida":
                change = c.execute("SELECT action FROM attribution_changes WHERE delivery_id=? ORDER BY id DESC LIMIT 1",
                                   (entity_id,)).fetchone()
                if change and change["action"] == "retirar" and by != "ancestry":
                    raise DarwinError("conflict", "Restore the delivery attribution first.", "Restaura primero la atribución.")
                if change and change["action"] == "retirar":
                    return False
            if (entity == "deliveries" and field == "verification" and value == "probada"
                    and row["verification"] != value):
                from .functional_checks import _sharing
                if _sharing(c.execute, row):
                    raise DarwinError("conflict", "Confirm the proposal with darwin_check_delivery.",
                                      "Registra una prueba para la propuesta concreta.")
            old = row[field]
            if unlink_imported_task is not None:
                if entity != "proposals" or value not in ("cubierta", "descartada", "aplazada") or not note.strip():
                    raise DarwinError("invalid", "Choose a closing decision and give a reason.",
                                      "Marca cubierta, descartada o aplazada e indica un motivo.")
                if (row["origin"] != "agora" or row["agora_thread"] or not row["agora_space"]
                        or type(unlink_imported_task) is not int or row["agora_task"] != unlink_imported_task
                        or not proposal_origin or _ORIGIN_RANK[self.origin_role(proposal_origin)] < self._proposal_rank(c, row)
                        or c.execute("SELECT 1 FROM deliveries WHERE proposal_id=? AND agora_space=? AND agora_task=?",
                                     (entity_id, row["agora_space"], unlink_imported_task)).fetchone()):
                    raise DarwinError("conflict", "Check the imported task and receipts before unlinking.",
                                      "Revisa la tarea importada y sus entregas antes de quitar el enlace.")
                self._write_state(c, entity, entity_id, "agora_task", unlink_imported_task, None, by, note)
            if old == value and unlink_imported_task is None and note.strip():
                # The author of the current decision may correct its reason: a new history row, same state.
                last = c.execute("SELECT by, note FROM history WHERE entity=? AND entity_id=? AND field=? "
                                 "ORDER BY at DESC, id DESC LIMIT 1", (entity, entity_id, field)).fetchone()
                previous = (last["note"] or "").removesuffix(" (corrige la nota anterior)").strip() if last else ""
                if last and last["by"] == by and previous != note.strip():
                    self._write_state(c, entity, entity_id, field, old, value, by,
                                      f"{note.strip()} (corrige la nota anterior)")
                    return True
            if old == value:
                return unlink_imported_task is not None
            if entity == "proposals" and proposal_origin is not None:
                if _ORIGIN_RANK[self.origin_role(proposal_origin)] < self._proposal_rank(c, row):
                    if not self._agent_may_close(c, row, value, note, proposal_origin):
                        return False
                    note = f"{note.strip()} (cierre de agente sobre «{old}» decidida por el dueño)"
                c.execute("UPDATE proposals SET origin=? WHERE id=?", (proposal_origin, entity_id))
            self._write_state(c, entity, entity_id, field, old, value, by, note)
        return True

    @staticmethod
    def owner_veto(c, row) -> bool:
        """For an owner-ranked proposal: the owner rejected it, or wrote «veto» on his latest decision."""
        last = c.execute("SELECT note FROM history WHERE entity='proposals' AND entity_id=? AND field='state' "
                         "ORDER BY at DESC, id DESC LIMIT 1", (row["id"],)).fetchone()
        return row["state"] == "descartada" or "veto" in ((last["note"] if last else "") or "").lower()

    def _agent_may_close(self, c, row, value: str, note: str, origin: str) -> bool:
        """Agents close the backlog: with a reason they may mark an owner-ranked proposal covered or rejected
        (its receipt, the capability or the reason goes in the note). They never reopen anything, nor touch
        a proposal the owner rejected or vetoed."""
        return (self.origin_role(origin) == "agent" and value in ("cubierta", "descartada")
                and len(note.strip()) >= 10 and not self.owner_veto(c, row))

    @staticmethod
    def _write_state(c, entity, entity_id, field, old, value, by, note):
        now = time.time()
        updated = "seen" if entity == "capabilities" else "updated"
        c.execute(f"UPDATE {entity} SET {field}=?, {updated}=? WHERE id=?", (value, now, entity_id))
        c.execute("INSERT INTO history(entity, entity_id, field, old, new, at, by, note) VALUES (?,?,?,?,?,?,?,?)",
                  (entity, entity_id, field, old, value, now, by, note))

    # ------------------------------------------------------------------ gaps, imports, meta

    def add_gap(self, *, title: str, detail: str = "", target: str = "", capability_key: str = "", watch: Optional[dict] = None) -> int:
        now = time.time()
        with self.tx() as c:
            return int(c.execute("INSERT INTO gaps(title, detail, target, capability_key, watch, created, updated) VALUES (?,?,?,?,?,?,?)",
                                 (title, detail, target or None, capability_key or None, _j(watch), now, now)).lastrowid)

    def record_import(self, *, name: str, file: str, sha256: str, counts: dict) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO imports(name, file, sha256, at, counts) VALUES (?,?,?,?,?)", (name, file, sha256, time.time(), _j(counts)))

    def get_meta(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set_meta(self, key: str, value: Any) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, _j(value)))

    # ------------------------------------------------------------------ reading

    def counts(self) -> dict[str, int]:
        out = {}
        for table in ("sources", "captures", "ideas", "proposals", "deliveries", "capabilities", "gaps"):
            out[table] = self.one(f"SELECT COUNT(*) AS n FROM {table}")["n"]
        return out

    def history_of(self, entity: str, entity_id: int) -> list[dict[str, Any]]:
        return self.q("SELECT * FROM history WHERE entity=? AND entity_id=? ORDER BY at", (entity, entity_id))


#: Who may override a proposal state set by whom: a person or the Ágora outranks a document; a document outranks a guess.
_ORIGIN_RANK = {"": 0, "mention": 1, "links": 1, "talos": 1, "whatsapp": 1, "manual": 1, "guide": 2, "radar": 2, "radar-ideas": 2, "tracker": 3, "agora": 4, "agent": 4, "owner": 5}
