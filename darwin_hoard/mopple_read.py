"""``knowledge.backend = mopple``: ``darwin_find`` text searches answered by Mopple's Hoard and hydrated from the local database.

Mopple ranks, Darwin's own rows answer. Mopple is asked for Darwin's ``source`` and ``capture`` items (origin app ``darwin``);
a source hit maps by its id and a capture hit to the sources it belongs to (``mopple_shadow.resolve``). Ids that no longer exist
locally drop out and the local filters (state, target, channel, kind, pinned, commented, radar range) apply to what is left.
The answer has exactly the local shape and paging (``total``, ``offset``, ``limit``, ``items`` with the same fields), in Mopple's
order; ``total`` counts what Mopple returned in its window (``WINDOW`` hits at most), so later pages page through that window.

The local answer is served instead, and counted as a fallback, when Mopple fails, takes longer than ``timeout_s`` or finds
nothing where the local search finds something. Exact lookups (``#<radar>``, a repository, a URL), searches without text and any
order other than the default (``recent``) stay local and are counted as ``local_only``. Nothing here writes."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Callable, Optional

from . import query
from .mopple_shadow import _hits, captures_to_sources, resolve
from .store import Store

TIMEOUT_S = 2.0                 # longer than this and the local answer is served
WINDOW = 100                    # hits asked of Mopple per search (its maximum); a fixed window keeps the order stable across pages
WORKERS = 4
FILTERS = ("state", "target", "channel", "kind", "pinned", "commented", "radar_from", "radar_to", "with_fitness")


class MoppleRead:
    def __init__(self, store: Store, recall_of: Callable[[], Callable[[str, int, float], dict]], *,
                 timeout_s: float = TIMEOUT_S, window: int = WINDOW):
        self.store = store
        self._recall_of = recall_of     # read at each call, so the shadow's client (and a test's fake) is the one used
        self.timeout_s, self.window = timeout_s, window
        self._pool: Optional[ThreadPoolExecutor] = None
        self._lock = threading.Lock()
        self._stats: dict[str, Any] = {"served_by_mopple": 0, "fallbacks": 0, "last_fallback_reason": "", "local_only": 0,
                                       "last_mopple_ms": None}

    @staticmethod
    def eligible(args: dict[str, Any]) -> bool:
        text = str(args.get("query") or "").strip()
        return bool(text) and not query.exact_lookup(text) and (args.get("order") or "recent") == "recent"

    def find(self, args: dict[str, Any], local: dict[str, Any]) -> dict[str, Any]:
        """Mopple's answer in the local shape, or ``local`` (already computed) when Mopple cannot answer. Never raises."""
        if not self.eligible(args):
            self._count("local_only")
            return local
        try:
            return self._serve(args, local)
        except Exception as exc:  # noqa: BLE001 - a bug here must never cost the search
            return self._fallback(local, f"error: {type(exc).__name__}")

    def _serve(self, args: dict[str, Any], local: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            envelope = self._executor().submit(self._recall_of(), str(args["query"]).strip(), self.window, self.timeout_s).result(self.timeout_s)
        except FutureTimeout:
            return self._fallback(local, "timeout")
        except Exception as exc:  # noqa: BLE001
            return self._fallback(local, f"error: {type(exc).__name__}")
        with self._lock:
            self._stats["last_mopple_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if not isinstance(envelope, dict):
            return self._fallback(local, "error: bad_envelope")
        if not envelope.get("ok"):
            return self._fallback(local, "error: " + str(envelope.get("kind") or envelope.get("error") or "error")[:120])
        ids, _ = resolve([hit.get("uri") for hit in _hits(envelope)], lambda c: captures_to_sources(self.store, c))
        answer = self._hydrate(args, ids)
        if not answer["total"] and local.get("total"):
            return self._fallback(local, "empty")
        self._count("served_by_mopple")
        return answer

    def _hydrate(self, args: dict[str, Any], ids: list[int]) -> dict[str, Any]:
        offset, limit = int(args.get("offset") or 0), int(args.get("limit") or 50)
        rows: list[dict[str, Any]] = []
        if ids:
            filters = {k: args[k] for k in FILTERS if k in args}
            by_id = {it["id"]: it for it in query.find(self.store, **filters, ids=ids, limit=len(ids), offset=0)["items"]}
            rows = [by_id[i] for i in ids if i in by_id]
        return {"total": len(rows), "offset": offset, "limit": limit, "items": rows[offset:offset + limit]}

    def _executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="darwin-mopple-read")
            return self._pool

    def _count(self, key: str) -> None:
        with self._lock:
            self._stats[key] += 1

    def _fallback(self, local: dict[str, Any], reason: str) -> dict[str, Any]:
        with self._lock:
            self._stats["fallbacks"] += 1
            self._stats["last_fallback_reason"] = reason
        return local

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {**self._stats, "timeout_s": self.timeout_s}

    def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
