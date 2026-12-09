"""Shadow comparison of ``darwin_find`` against Mopple's Hoard (the family's central memory).

``knowledge.backend`` is ``local`` (default: nothing here runs), ``shadow`` (the local answer is returned unchanged and the same question
is asked to Mopple in a background worker, only to compare) or ``mopple`` (Mopple answers: see ``mopple_read``; no comparison runs).
``darwin_find`` returns sources, so a hit is identified as ``"sources:<id>"`` and compared with Mopple's items of origin app ``darwin``:
a ``source`` item maps by its id; a ``capture`` item (the local search also matches capture text, which Mopple keeps on the capture,
not on the source) maps to the sources it belongs to through the local database.
The comparison log holds ids, counts and timings only, never text.

The comparison asks the paged recall the way the ``mopple`` read does (``match: all``, ``order: recent``, newest recorded
first), the first ``k`` hits: measured 2026-12-09 on 24 queries it is three times cheaper than the classic recall (p50 48 ms
against 135 ms) and its top ``k`` is comparable with the local page (mean overlap 0.83 against 0.07, local recall 0.83 against
0.84). ``order_by: meta.last_seen`` (the local order) was measured too and did worse (0.81): only sources carry ``last_seen``,
so the captures fall to the end. Each row names its ``lane`` (``text``, ``filtered``, ``lookup``, ``ordered``; see
``lane_of``) and its ``local_recall`` (share of the local page the central answer also lists)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("darwin.mopple_shadow")

SETTING = "knowledge.backend"
BACKENDS = ("local", "shadow", "mopple")
LOG_NAME = "mopple-shadow.jsonl"
TABLE = "sources"                           # the Darwin table darwin_find searches
KIND = "source"                             # Mopple kind the importer gives that table
KINDS = (KIND, "capture")                   # captures carry the text the local search also matches
URI_PREFIX = "hoard://darwin/source/"       # importer rule: hoard://darwin/<kind>/<id> for an integer primary key
CAPTURE_PREFIX = "hoard://darwin/capture/"
APP_PREFIX = "hoard://darwin/"
QUEUE_SIZE = 16
TIMEOUT_S = 5.0
MAX_LINES = 2000
FETCH_MAX = 50                              # most hits asked of Mopple per comparison
SCOPE = {"sphere": "personal"}
COMPARE = {"match": "all", "order": "recent"}   # the paged recall the shadow asks (see the module note)
LANES = ("text", "filtered", "lookup", "ordered")

def query_digest(query: str) -> str:
    """A short stable mark of a query: the log never keeps what was asked."""
    return hashlib.sha256(query.strip().lower().encode("utf-8")).hexdigest()[:12]



def hit_id(source_id: Any) -> str:
    return f"{TABLE}:{source_id}"


def hit_id_of(uri: Any) -> Optional[str]:
    """``"sources:<id>"`` for a Mopple source URI of Darwin, else None."""
    if isinstance(uri, str) and uri.startswith(URI_PREFIX):
        tail = uri[len(URI_PREFIX):]
        if tail.isascii() and tail.isdecimal():
            return hit_id(int(tail))
    return None


def _int_tail(uri: Any, prefix: str) -> Optional[int]:
    if isinstance(uri, str) and uri.startswith(prefix):
        tail = uri[len(prefix):]
        if tail.isascii() and tail.isdecimal():
            return int(tail)
    return None


def capture_id_of(uri: Any) -> Optional[int]:
    """The capture id of a Mopple capture URI of Darwin, else None."""
    return _int_tail(uri, CAPTURE_PREFIX)


def captures_to_sources(store: Any, capture_ids: list[int]) -> dict[int, list[int]]:
    """Source ids each capture belongs to (its primary source first, then its associations), from the local database."""
    ids = sorted({int(i) for i in capture_ids})
    out: dict[int, list[int]] = {}
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    for row in store.q(f"SELECT id, source_id FROM captures WHERE id IN ({marks}) AND source_id IS NOT NULL", ids):
        out.setdefault(row["id"], []).append(row["source_id"])
    for row in store.q(f"SELECT capture_id, source_id FROM capture_sources WHERE capture_id IN ({marks}) ORDER BY source_id", ids):
        owners = out.setdefault(row["capture_id"], [])
        if row["source_id"] not in owners:
            owners.append(row["source_id"])
    return out


def resolve(uris: list[Any], captures: Optional[Callable[[list[int]], dict[int, list[int]]]] = None) -> tuple[list[int], list[str]]:
    """Darwin source ids for Mopple hit URIs, in first-seen order, and the Darwin URIs that map to no source.
    Another app's items are ignored; a capture maps through ``captures`` (none given: it is unmapped)."""
    wanted = [c for c in (capture_id_of(u) for u in uris) if c is not None]
    owners: dict[int, list[int]] = {}
    if wanted and captures is not None:
        try:
            owners = captures(wanted) or {}
        except Exception as exc:  # noqa: BLE001 - an unreadable mapping leaves the captures unmapped
            log.warning("capture mapping failed: %s", type(exc).__name__)
    found: list[int] = []
    unmapped: list[str] = []
    for uri in uris:
        if not isinstance(uri, str) or not uri.startswith(APP_PREFIX):
            continue
        source = _int_tail(uri, URI_PREFIX)
        mapped = [source] if source is not None else owners.get(capture_id_of(uri) or -1, [])
        if not mapped:
            unmapped.append(uri[:200])
        for sid in mapped:
            if sid not in found:
                found.append(sid)
    return found, unmapped


def effective(backend: str) -> str:
    """What actually answers: ``local``, ``shadow`` (local answers, Mopple compared) or ``mopple``."""
    return backend if backend in BACKENDS else "local"


PAGED_OPTIONS = ("match", "order", "offset")   # Mopple's paged recall (match any|all|text, order relevance|recent, offset >= 0)


def lane_of(args: dict[str, Any], filtered: bool) -> str:
    """The kind of ``darwin_find`` search a comparison is: ``lookup`` (an exact ``#radar``, repository or URL lookup, which
    the ``mopple`` read leaves local), ``filtered`` (a filter besides the text), ``ordered`` (an order other than ``recent``)
    or ``text``."""
    from . import query as local_query
    if local_query.exact_lookup(str(args.get("query") or "").strip()):
        return "lookup"
    if filtered:
        return "filtered"
    return "ordered" if (args.get("order") or "recent") != "recent" else "text"


def _default_recall(query: str, limit: int, timeout_s: float, **options: Any) -> dict:
    """Mopple's recall of Darwin's sources and captures through the shared client. ``match``, ``order`` and ``offset`` ask
    for the paged answer (adds ``total`` and ``has_more``); any other option (``order_by``, ...) goes through ``options``.
    Without them the answer is the classic one."""
    from .hoard_link import fam_know
    named = {k: options.pop(k) for k in PAGED_OPTIONS if k in options}
    extra = {k: v for k, v in options.items() if v is not None}
    return fam_know.recall(query, dict(SCOPE), list(KINDS), limit=limit, source_app="darwin", **named,
                           options=extra or None, timeout_s=timeout_s)


def _hits(envelope: Any) -> list[dict]:
    data = envelope.get("result") if isinstance(envelope, dict) else None
    hits = data.get("hits") if isinstance(data, dict) else data
    return [h for h in hits if isinstance(h, dict)] if isinstance(hits, list) else []

class Shadow:
    def __init__(self, data_dir: Path, recall: Optional[Callable[[str, int, float], dict]] = None, *, queue_size: int = QUEUE_SIZE,
                 timeout_s: float = TIMEOUT_S, max_lines: int = MAX_LINES, clock: Callable[[], float] = time.time,
                 captures: Optional[Callable[[list[int]], dict[int, list[int]]]] = None):
        self.path = Path(data_dir) / LOG_NAME
        self._recall = recall or _default_recall
        self._captures = captures
        self._timeout_s, self._max_lines, self._clock = timeout_s, max_lines, clock
        self._queue: "queue.Queue[Optional[dict]]" = queue.Queue(maxsize=queue_size)
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._lines: Optional[int] = None
        self._stats = {"comparisons": 0, "overlap_sum": 0.0, "errors": 0, "dropped": 0, "last_error": "", "reachable": None,
                       "recall_sum": 0.0, "recall_n": 0}

    # ------------------------------------------------------------------ request side (never blocks, never raises)
    def submit(self, query: str, local_ids: list[str], local_ms: float, filtered: bool = False, limit: int = 10, lane: str = "") -> bool:
        try:
            job = {"query": query, "local": list(local_ids), "local_ms": round(local_ms, 1), "filtered": bool(filtered), "k": max(1, int(limit)), "ts": self._clock(),
                   "lane": lane if lane in LANES else ("filtered" if filtered else "text")}
            self._queue.put_nowait(job)
        except queue.Full:
            with self._lock:
                self._stats["dropped"] += 1
            return False
        except Exception:  # noqa: BLE001
            return False
        self._ensure_worker()
        return True

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="darwin-mopple-shadow", daemon=True)
                self._thread.start()

    def close(self, timeout: float = 2.0) -> None:
        thread = self._thread
        if thread is None or not thread.is_alive():
            return
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            return
        thread.join(timeout)

    def drain(self, timeout: float = 5.0) -> bool:
        """Wait until the queued comparisons are done (tests)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return False

    # ------------------------------------------------------------------ worker
    def _run(self) -> None:
        while True:
            job = self._queue.get()
            try:
                if job is None:
                    return
                self._compare(job)
            except Exception as exc:  # noqa: BLE001 - the worker must survive anything
                self._fail(f"{type(exc).__name__}: {exc}"[:200])
            finally:
                self._queue.task_done()
    def _compare(self, job: dict) -> None:
        local = job["local"]
        k = job["k"]
        started = time.perf_counter()
        error = ""
        mopple: list[str] = []
        unmapped: list[str] = []
        try:
            envelope = self._recall(job["query"], min(FETCH_MAX, k), self._timeout_s, **COMPARE)
        except Exception as exc:  # noqa: BLE001
            envelope = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        mopple_ms = round((time.perf_counter() - started) * 1000, 1)
        if not isinstance(envelope, dict):
            error = "bad_envelope"
        elif not envelope.get("ok"):
            error = str(envelope.get("kind") or envelope.get("error") or "error")[:120]
        else:
            found, unmapped = resolve([hit.get("uri") for hit in _hits(envelope)], self._captures)
            mopple = [hit_id(i) for i in found][:k]
        overlap = local_recall = None
        if not error:
            union = max(len(local), len(mopple))
            overlap = 1.0 if union == 0 else round(len(set(local) & set(mopple)) / union, 4)
            if local:
                local_recall = round(len(set(local) & set(mopple)) / len(local), 4)
        row = {"ts": round(job["ts"], 3), "query_sha": query_digest(job["query"]), "query_len": len(job["query"]), "filtered": job["filtered"],
               "lane": job.get("lane") or "text", "local_ids": local, "mopple_ids": mopple, "overlap_at_k": overlap, "local_recall": local_recall, "k": k, "missing_in_mopple": [i for i in local if i not in mopple] if not error else [],
               "missing_in_local": [i for i in mopple if i not in local], "unmapped_mopple_uris": unmapped,
               "local_ms": job["local_ms"], "mopple_ms": mopple_ms, "error": error}
        self._append(row)
        with self._lock:
            self._stats["comparisons"] += 1
            self._stats["reachable"] = not error
            if error:
                self._stats["errors"] += 1
                self._stats["last_error"] = error
            else:
                self._stats["overlap_sum"] += overlap or 0.0
                if local:           # share of the local page Mopple also found: the overlap is capped by the shorter list
                    self._stats["recall_sum"] += len(set(local) & set(mopple)) / len(local)
                    self._stats["recall_n"] += 1

    def _fail(self, message: str) -> None:
        with self._lock:
            self._stats["errors"] += 1
            self._stats["last_error"] = message
        log.warning("shadow comparison failed: %s", message)

    def _append(self, row: dict) -> None:
        line = json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
            self._lines = (self._lines if self._lines is not None else self._count()) + 1
            if self._lines > self._max_lines + 200:
                self._trim()
        except OSError as exc:
            self._fail(f"log: {exc}"[:200])

    def _count(self) -> int:
        with open(self.path, "rb") as handle:
            return sum(1 for _ in handle)

    def _trim(self) -> None:
        with open(self.path, "r", encoding="utf-8", newline="\n") as handle:
            keep = handle.readlines()[-self._max_lines:]
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.writelines(keep)
        os.replace(tmp, self.path)
        self._lines = len(keep)

    # ------------------------------------------------------------------ status
    def summary(self, backend: str) -> dict[str, Any]:
        with self._lock:
            s = dict(self._stats)
        done = s["comparisons"] - s["errors"]
        out = {"backend": backend, "effective": effective(backend), "comparisons": s["comparisons"],
               "mean_overlap": round(s["overlap_sum"] / done, 4) if done > 0 else None,
               "mean_local_recall": round(s["recall_sum"] / s["recall_n"], 4) if s["recall_n"] else None, "errors": s["errors"],
               "last_error": s["last_error"], "mopple_reachable": s["reachable"], "dropped": s["dropped"]}
        if backend == "mopple":
            out["note"] = ("text searches are answered through Mopple and hydrated locally (knowledge.match: strict = the local "
                           "search's answer, semantic = Mopple's ranking); local answers on error, timeout or empty")
        return out