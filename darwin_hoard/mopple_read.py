"""``knowledge.backend = mopple``: ``darwin_find`` text searches answered through Mopple's Hoard and hydrated from the local database.

Two matching modes, chosen by the setting ``knowledge.match``:

``strict`` (default): the answer is the local search's answer, found through Mopple. Mopple matches whole words, the local
search substrings (``agent`` also finds ``agents``), so each query word is expanded to itself plus every word of Darwin's own
text that contains it (``plan``; the word list is built from the local database and cached). Mopple is asked for Darwin's
``source`` and ``capture`` items (origin app ``darwin``) holding any of those words: ``match="all"`` when there is one word
in all, else ``match="text"`` (any of them; this also keeps the sources whose words sit in different fields or captures,
which ``all`` on a single item cannot see), ``order="recent"`` and ``offset``/``limit`` pages of ``page`` hits, until the
whole list (``total`` hits) is read. A source hit
maps by its id and a capture hit to the sources it belongs to (``mopple_shadow.resolve``); the sources changed in the last
``fresh_s`` seconds are added (Mopple re-imports Darwin once a day, so newer rows are not in its index yet). That candidate set
is answered by ``query.find`` with the same text, filters, order, offset and limit as the local search: the local word test
(every word as a substring, in any field or capture) drops what Mopple matched more loosely (accents, stop words, URLs), the
order is the local one (``last_seen``, newest first; Mopple's ``valid_from`` is ``first_seen`` for a source and the capture
date for a capture, so its order is not used) and ``total`` is the exact number of matching sources. Darwin pages are cut
locally because the captures of a source collapse into one row, so Mopple's ``total`` counts hits, not sources: it is used to
read the complete list and to check it was read completely, never shown. A list longer than ``max_items`` hits is not read
(fallback ``over_window``).
Some searches cannot be expanded that way and stay local (counted in ``local_only`` and ``routed_local``, reason in
``last_local_reason``): a word with anything but letters and digits (``punctuation``: ``next.js`` spans two words), more
than ``max_terms`` words in all (``too_many_variants``: Mopple reads 64) or a word Mopple drops as a stop word
(``stopword_variant``: ``on`` inside the query or among the variants).

``semantic``: the earlier behaviour. One call (``window`` hits, Mopple's default OR plus meaning), Mopple's order, ``total``
counts the hits of that window that map to local sources, later pages page through that window.

In both modes the local answer is served instead, and counted as a fallback, when Mopple fails, takes longer than
``timeout_s`` (all the calls of one search together) or finds nothing where the local search finds something. Exact lookups
(``#<radar>``, a repository, a URL), searches without text and any order other than the default (``recent``) stay local and
are counted as ``local_only``. The local search runs only when it is needed (a local answer, a fallback, an empty answer to
check). Nothing here writes.

Mopple's ``limit: 0`` (the count alone) is not used to plan the pages: measured 2026-12-09 it costs about as much as a page
of 500 (p50 47 against 54 ms) and the largest list of 24 queries was 381 hits, so a first page of 500 is the count and
usually the whole answer in one call."""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Callable, Optional, Union

from . import query
from .mopple_shadow import _hits, captures_to_sources, resolve
from .store import Store

SETTING = "knowledge.match"
MATCHES = ("strict", "semantic")
TIMEOUT_S = 2.0                 # longer than this (all the calls of one search) and the local answer is served
WINDOW = 100                    # semantic: hits asked of Mopple per search (its maximum); a fixed window keeps the order stable across pages
PAGE = 500                      # strict: hits per Mopple call (the paged recall's maximum; 100 before: p95 131 -> 92 ms, 1.12 -> 1 call)
MAX_ITEMS = 1000                # strict: longest hit list read (2 calls); a longer one is answered locally
FRESH_S = 48 * 3600             # strict: rows changed this recently are searched locally too (Mopple imports Darwin every 24 h)
VOCAB_TTL_S = 600               # strict: the word list is rebuilt when the data changes or after this long
WORKERS = 4
MAX_WORDS = 8                   # the local search reads the first 8 words
FILTERS = ("queue", "state", "target", "channel", "kind", "pinned", "commented", "radar_from", "radar_to", "with_fitness")
_TOKEN = re.compile(r"[^\W_]+")     # runs of letters and digits, as Mopple's text index splits words
MAX_TERMS = 64                  # Mopple reads at most this many words of a query
#: Words Mopple's ``all``/``text`` matching drops from a query (its ``_paged.STOPWORDS``, docs/STORE.md «Paged recall»),
#: compared without case or accents. A search that would have to ask for one of them stays local.
MOPPLE_STOPWORDS = frozenset("""
    a an and are as at be but by for from has have he her his i if in into is it its me my no not of on or our she so
    than that the their them then there these they this to was we were what when where which who why will with you
    your al algo como con de del el ella ellas ellos en era es esa ese eso esta este esto fue ha han hay la las le
    les lo los mas me mi mis muy nos o para pero por que se sin sobre su sus te tu un una unas uno unos y ya yo
""".split())

Local = Union[dict, Callable[[], dict]]


class _Once:
    """The local answer, computed at most once and only when asked for."""

    def __init__(self, local: Local):
        self._value = None if callable(local) else local
        self._make = local if callable(local) else None

    def __call__(self) -> dict[str, Any]:
        if self._value is None:
            self._value = self._make()
        return self._value


def _fold(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c)).casefold()


def words_of(text: str) -> list[str]:
    """The words the local search requires, split exactly as ``query.find`` splits them."""
    return (text or "").strip().lower().split()[:MAX_WORDS]


class MoppleRead:
    def __init__(self, store: Store, recall_of: Callable[[], Callable[..., dict]], *, match_of: Callable[[], Any] = lambda: "strict",
                 timeout_s: float = TIMEOUT_S, window: int = WINDOW, page: int = PAGE, max_items: int = MAX_ITEMS,
                 fresh_s: float = FRESH_S, max_terms: int = MAX_TERMS, clock: Callable[[], float] = time.time):
        self.store = store
        self._recall_of = recall_of     # read at each call, so the shadow's client (and a test's fake) is the one used
        self._match_of = match_of
        self.timeout_s, self.window, self.page, self.max_items, self.fresh_s = timeout_s, window, page, max_items, fresh_s
        self.max_terms = max_terms
        self._clock = clock
        self._pool: Optional[ThreadPoolExecutor] = None
        self._lock = threading.Lock()
        self._vocab: tuple[Any, float, frozenset[str]] = (None, 0.0, frozenset())
        self._stats: dict[str, Any] = {"served_by_mopple": 0, "fallbacks": 0, "last_fallback_reason": "", "local_only": 0,
                                       "routed_local": 0, "last_local_reason": "", "last_mopple_ms": None, "last_mopple_calls": None,
                                       "last_terms": None}

    def mode(self) -> str:
        value = self._match_of()
        return value if value in MATCHES else "strict"

    @staticmethod
    def eligible(args: dict[str, Any]) -> bool:
        text = str(args.get("query") or "").strip()
        return bool(text) and not query.exact_lookup(text) and (args.get("order") or "recent") == "recent"

    def find(self, args: dict[str, Any], local: Local) -> dict[str, Any]:
        """Mopple's answer in the local shape, or the local answer (a dict, or a callable computing it) when Mopple cannot
        answer. Never raises."""
        local_of = _Once(local)
        if not self.eligible(args):
            self._count("local_only")
            return local_of()
        try:
            if self.mode() == "semantic":
                return self._serve_semantic(args, local_of)
            terms, why = self.plan(words_of(str(args["query"])))
            if not why:
                return self._serve_strict(args, terms, local_of)
        except Exception as exc:  # noqa: BLE001 - a bug here must never cost the search
            return self._fallback(local_of, f"error: {type(exc).__name__}")
        with self._lock:
            self._stats["local_only"] += 1
            self._stats["routed_local"] += 1
            self._stats["last_local_reason"] = why
        return local_of()

    # ------------------------------------------------------------------ strict
    def plan(self, words: list[str]) -> tuple[list[str], str]:
        """The whole words to ask Mopple for so that its candidates hold every source the local substring search finds:
        each query word plus every word of Darwin's own text that contains it. Or, with no terms, why that cannot work."""
        if any(not _TOKEN.fullmatch(w) for w in words):
            return [], "punctuation"            # a substring across a word boundary («next.js») has no whole word to ask for
        vocab = self._vocabulary()
        terms: list[str] = []
        for w in words:
            for t in [w, *sorted(t for t in vocab if len(t) > len(w) and w in t)]:
                if t not in terms:
                    terms.append(t)
        if len(terms) > self.max_terms:
            return [], "too_many_variants"      # Mopple reads at most 64 words of a query
        if any(_fold(t) in MOPPLE_STOPWORDS for t in terms):
            return [], "stopword_variant"       # Mopple would drop that word, and miss what only it matches
        return terms, ""

    def _vocabulary(self) -> frozenset[str]:
        """Every word of the text the local search reads (titles, repositories, summaries, captures), lowercased."""
        row = self.store.one("SELECT (SELECT COUNT(*) FROM sources) AS s, (SELECT MAX(updated) FROM sources) AS u, "
                             "(SELECT COUNT(*) FROM captures) AS c, (SELECT MAX(id) FROM captures) AS m") or {}
        signature = tuple(row.values())
        with self._lock:
            known, built, vocab = self._vocab
        if known == signature and time.monotonic() - built < VOCAB_TTL_S:
            return vocab
        words: set[str] = set()
        for r in self.store.q("SELECT title, repo, summary FROM sources"):
            for value in r.values():
                words.update(_TOKEN.findall(str(value or "").lower()))
        for r in self.store.q("SELECT text FROM captures"):
            words.update(_TOKEN.findall(str(r["text"] or "").lower()))
        vocab = frozenset(words)
        with self._lock:
            self._vocab = (signature, time.monotonic(), vocab)
        return vocab

    def _serve_strict(self, args: dict[str, Any], terms: list[str], local_of: _Once) -> dict[str, Any]:
        options = {"match": "all" if len(terms) == 1 else "text", "order": "recent"}
        text = " ".join(terms)
        with self._lock:
            self._stats["last_terms"] = len(terms)
        started = time.perf_counter()
        deadline = started + self.timeout_s
        requests: list[Future] = []

        def ask(offset: int):
            future = self._submit(deadline, text, self.page, offset=offset, **options)
            requests.append(future)
            return future

        try:
            first = self._envelope(ask(0).result(self._remaining(deadline)))
            if isinstance(first, str):
                return self._fallback(local_of, first)
            total = first.get("total")
            if not isinstance(total, int) or isinstance(total, bool) or total < 0:
                return self._fallback(local_of, "error: no_total")
            if total > self.max_items:
                return self._fallback(local_of, "over_window")
            uris = [hit.get("uri") for hit in _hits({"result": first})]
            rest = [ask(offset) for offset in range(self.page, total, self.page)]
            for future in rest:
                page = self._envelope(future.result(self._remaining(deadline)))
                if isinstance(page, str):
                    return self._fallback(local_of, page)
                uris += [hit.get("uri") for hit in _hits({"result": page})]
        except FutureTimeout:
            return self._fallback(local_of, "timeout")
        except Exception as exc:  # noqa: BLE001
            return self._fallback(local_of, f"error: {type(exc).__name__}")
        finally:
            for future in requests:
                future.cancel()
        with self._lock:
            self._stats["last_mopple_ms"] = round((time.perf_counter() - started) * 1000, 1)
            self._stats["last_mopple_calls"] = len(requests)
        if len(uris) != total or len({uri for uri in uris if isinstance(uri, str) and uri}) != total:
            return self._fallback(local_of, "incomplete")
        ids, _ = resolve(uris, lambda c: captures_to_sources(self.store, c))
        seen = set(ids)
        ids += [i for i in self._fresh_ids() if i not in seen]
        filters = {k: args[k] for k in FILTERS if k in args}
        answer = query.find(self.store, **filters, query=str(args["query"]), ids=ids, order="recent",
                            limit=int(args.get("limit") or 50), offset=int(args.get("offset") or 0))
        if not answer["total"] and local_of().get("total"):
            return self._fallback(local_of, "empty")
        self._count("served_by_mopple")
        return answer

    @staticmethod
    def _envelope(envelope: Any) -> Union[dict, str]:
        """The tool's result, or the fallback reason."""
        if not isinstance(envelope, dict):
            return "error: bad_envelope"
        if not envelope.get("ok"):
            return "error: " + str(envelope.get("kind") or envelope.get("error") or "error")[:120]
        data = envelope.get("result")
        return data if isinstance(data, dict) else "error: bad_envelope"

    def _fresh_ids(self) -> list[int]:
        """Sources created or changed, or with a capture added, in the last ``fresh_s`` seconds."""
        if self.fresh_s <= 0:
            return []
        cutoff = self._clock() - self.fresh_s
        rows = self.store.q("SELECT id FROM sources WHERE created>=? OR updated>=? "
                            "UNION SELECT source_id FROM captures WHERE created>=? AND source_id IS NOT NULL "
                            "UNION SELECT cs.source_id FROM capture_sources cs JOIN captures c ON c.id=cs.capture_id WHERE c.created>=?",
                            (cutoff, cutoff, cutoff, cutoff))
        return [r["id"] for r in rows]

    # ------------------------------------------------------------------ semantic (the earlier behaviour)
    def _serve_semantic(self, args: dict[str, Any], local_of: _Once) -> dict[str, Any]:
        started = time.perf_counter()
        deadline = started + self.timeout_s
        future = self._submit(deadline, str(args["query"]).strip(), self.window)
        try:
            envelope = future.result(self._remaining(deadline))
        except FutureTimeout:
            return self._fallback(local_of, "timeout")
        except Exception as exc:  # noqa: BLE001
            return self._fallback(local_of, f"error: {type(exc).__name__}")
        finally:
            future.cancel()
        with self._lock:
            self._stats["last_mopple_ms"] = round((time.perf_counter() - started) * 1000, 1)
            self._stats["last_mopple_calls"] = 1
        if not isinstance(envelope, dict):
            return self._fallback(local_of, "error: bad_envelope")
        if not envelope.get("ok"):
            return self._fallback(local_of, "error: " + str(envelope.get("kind") or envelope.get("error") or "error")[:120])
        ids, _ = resolve([hit.get("uri") for hit in _hits(envelope)], lambda c: captures_to_sources(self.store, c))
        answer = self._hydrate(args, ids)
        if not answer["total"] and local_of().get("total"):
            return self._fallback(local_of, "empty")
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

    # ------------------------------------------------------------------ plumbing
    @staticmethod
    def _remaining(deadline: float) -> float:
        return max(0.0, deadline - time.perf_counter())

    def _submit(self, deadline: float, text: str, limit: int, **options: Any) -> Future:
        recall = self._recall_of()

        def run():
            remaining = self._remaining(deadline)
            if not remaining:
                raise FutureTimeout()
            return recall(text, limit, remaining, **options)

        return self._executor().submit(run)

    def _executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="darwin-mopple-read")
            return self._pool

    def _count(self, key: str) -> None:
        with self._lock:
            self._stats[key] += 1

    def _fallback(self, local_of: _Once, reason: str) -> dict[str, Any]:
        with self._lock:
            self._stats["fallbacks"] += 1
            self._stats["last_fallback_reason"] = reason
        return local_of()

    def summary(self) -> dict[str, Any]:
        with self._lock:
            stats = dict(self._stats)
        return {**stats, "timeout_s": self.timeout_s, "match": self.mode(), "max_items": self.max_items, "fresh_s": self.fresh_s}

    def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
