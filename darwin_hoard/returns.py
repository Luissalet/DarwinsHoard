"""What happened to a discovery after it was decided, and where a written conclusion points.

* :func:`since_decision`: a discovery that was covered, dismissed or delivered and is then sent again. The decision
  stands; the new sightings travel with it, so whoever looks again sees what is new instead of redoing the analysis.
* :func:`routes`: reviews that name a destination («Vulcan + Home · Adaptar. …») and never became a proposal for it.
  A conclusion kept only inside a discovery's page reaches no work queue."""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from .store import Store
from .tree import folded

#: Documents Darwin imports and reads it makes itself: they repeat what was known, nobody sent the discovery again.
NOT_A_SIGHTING = ("radar", "radar-ideas", "tracker", "guide", "agora", "post", "agent")
CHUNK = 400
EXCERPTS = 5
_URL = re.compile(r"https?://\S+")

#: The verdict a review line carries after its destination. The first group asks for work, the second keeps a reference.
ASKS_WORK = ("prioridad", "adaptar", "contrastar", "priority", "adapt", "contrast")
KEEPS = ("conservar", "sin evidencia", "corregir", "keep", "no evidence", "correct")
#: Names people write that are not the app's own name.
ALSO_CALLED = {"agora": "hoardhub", "hub": "hoardhub", "hoard hub": "hoardhub", "writers": "writer", "home": "homehoard",
               "kinect": "kinect-hoard", "blood arrows": "blood-arrows", "cook": "cookhoard", "gamer": "gamerhoard", "faustus": "faustus"}


def _chunks(ids: Iterable[int]) -> Iterable[list[int]]:
    ids = list(ids)
    for i in range(0, len(ids), CHUNK):
        yield ids[i:i + CHUNK]


def _decided_at(store: Store, ids: list[int]) -> dict[int, float]:
    """When each discovery was last settled: a proposal created closed or moved by someone, a review, or a delivery."""
    out: dict[int, float] = {}
    for part in _chunks(ids):
        marks = ",".join("?" * len(part))
        for row in store.q(
                f"""SELECT source_id, MAX(at) AS at FROM (
                      SELECT source_id, created AS at FROM proposals WHERE source_id IN ({marks}) AND state<>'pendiente'
                      UNION ALL
                      SELECT p.source_id, h.at FROM history h JOIN proposals p ON h.entity='proposals' AND h.entity_id=p.id
                        WHERE p.source_id IN ({marks}) AND h.field='state'
                      UNION ALL
                      SELECT source_id, created FROM deliveries WHERE source_id IN ({marks})
                      UNION ALL
                      SELECT id, CAST(json_extract(meta, '$.review.at') AS REAL) FROM sources WHERE id IN ({marks})
                    ) WHERE at IS NOT NULL GROUP BY source_id""", part * 4):
            out[row["source_id"]] = row["at"]
    return out


def since_decision(store: Store, ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """``{source_id: {decided_at, count, captures}}`` for the discoveries seen again after their last decision."""
    ids = list(ids)
    settled = _decided_at(store, ids)
    if not settled:
        return {}
    out: dict[int, dict[str, Any]] = {}
    known = ",".join("?" * len(NOT_A_SIGHTING))
    oldest = min(settled.values())
    for part in _chunks(settled):
        rows = store.q("SELECT cs.source_id AS sid, c.id, c.channel, c.at, c.text, json_extract(c.provenance, '$.from_me') AS mine "
                       f"FROM capture_sources cs JOIN captures c ON c.id=cs.capture_id WHERE cs.source_id IN ({','.join('?' * len(part))}) "
                       f"AND c.at>? AND c.channel NOT IN ({known}) ORDER BY c.at DESC", [*part, oldest, *NOT_A_SIGHTING])
        for r in rows:
            if r["at"] <= settled[r["sid"]]:
                continue
            entry = out.setdefault(r["sid"], {"decided_at": settled[r["sid"]], "count": 0, "captures": []})
            entry["count"] += 1
            if len(entry["captures"]) < EXCERPTS:
                said = " ".join(_URL.sub("", r["text"] or "").split())
                entry["captures"].append({"id": r["id"], "channel": r["channel"], "at": r["at"], "said": said[:280]})
    return out


# ------------------------------------------------------------------ conclusions that name an app

def _names(store: Store) -> dict[str, str]:
    """Folded short name -> app id for every app, module and hub of the tree."""
    names = dict(ALSO_CALLED)
    for r in store.q("SELECT app_id, name FROM capabilities WHERE level IN ('root','hub','app','module') AND app_id IS NOT NULL"):
        short = re.sub(r"\s*(?:'s|’s)?\s*\bhoard\b.*$", "", folded(r["name"] or "")).strip()
        names.setdefault(folded(r["app_id"]), r["app_id"])
        if short:
            names.setdefault(short, r["app_id"])
    return names


def destinations(names: dict[str, str], note: str) -> tuple[list[str], str]:
    """The apps a review line asks work of, and the sentence that says what: «… · App + App · Adaptar. What to do.»"""
    parts = [p.strip() for p in re.split(r"\s·\s", note or "")]
    for i, part in enumerate(parts[:-1]):
        apps = [names.get(folded(x).strip()) for x in re.split(r"\s*(?:\+|,|/|\by\b|\band\b)\s*", part) if x.strip()]
        if not apps or not all(apps):
            continue
        after = " · ".join(parts[i + 1:])
        verdict = folded(after)
        if verdict.startswith(KEEPS) or not verdict.startswith(ASKS_WORK):
            return [], ""
        what = re.sub(r"^[^.]{3,16}\.\s*", "", after)
        what = re.sub(r"\s*Evidencia en (?:ficha \d+|https?://\S+(?: @ [0-9a-f]+)?)\.?", "", what).strip()
        return list(dict.fromkeys(a for a in apps if a)), what or after
    return [], ""


def routes(store: Store, source_id: Optional[int] = None) -> list[dict[str, Any]]:
    """Reviewed discoveries whose conclusion asks work of an app that has no proposal for them yet, newest review first."""
    names = _names(store)
    where, args = "json_extract(meta, '$.review.note') IS NOT NULL", []
    if source_id is not None:
        where += " AND id=?"
        args.append(source_id)
    rows = store.q("SELECT id, key, title, url, json_extract(meta, '$.review.note') AS note, json_extract(meta, '$.review.at') AS at "
                   f"FROM sources WHERE {where} ORDER BY at DESC", args)
    proposed: dict[int, set[str]] = {}
    for part in _chunks(r["id"] for r in rows):
        for p in store.q(f"SELECT source_id, target FROM proposals WHERE target IS NOT NULL AND source_id IN ({','.join('?' * len(part))})", part):
            proposed.setdefault(p["source_id"], set()).add(p["target"])
    out = []
    for r in rows:
        apps, what = destinations(names, r["note"])
        missing = [a for a in apps if a not in proposed.get(r["id"], set())]
        if missing:
            out.append({"source_id": r["id"], "key": r["key"], "title": r["title"], "url": r["url"], "reviewed_at": r["at"],
                        "targets": missing, "reason": what})
    return out
