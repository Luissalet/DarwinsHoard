"""What waits for a decision, one discovery at a time, with everything needed to decide it: what it is, which app already
does something like it, the gap it fills, what was said about it and what was proposed. A decision is one call and can be
taken back; «go ahead, tonight» hands the work to the night shift, whose findings come back as a proposal on the discovery."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Optional

from . import coverage, query, replies
from .errors import DarwinError
from .store import Store

VERDICTS = ("go", "later", "no", "covered")
STATE_OF = {"go": "aceptada", "later": "aplazada", "no": "descartada", "covered": "cubierta"}
CLOSED = ("descartada", "cubierta")
LATER = 30 * 86400
TOMORROW = 18 * 3600
KEPT = 60                       # decisions that can still be taken back
LOG = "decisions"


def _meta(row: dict[str, Any]) -> dict[str, Any]:
    return row["meta"] if isinstance(row.get("meta"), dict) else {}


def app_names(store: Store) -> dict[str, str]:
    return {r["app_id"]: r["name"] for r in store.q("SELECT app_id, name FROM capabilities WHERE level IN ('app','root','hub') AND app_id IS NOT NULL")}


def _why(item: dict[str, Any], meta: dict[str, Any], now: float) -> str:
    """Why a discovery is in the queue, or '' when it is not."""
    if meta.get("private") or meta.get("archived"):
        return ""
    until = meta.get("later_until") or 0
    if until > now:
        return ""
    if until:
        return "back"
    follow = item["follow_up"]
    if follow["stage"] == "vuelve" or "vuelve" in follow["actions"]:
        return "again"
    if any(p["state"] in ("pendiente", "debatida") and p.get("target") and p["id"] in follow["open_ids"] for p in item["proposals"]):
        return "proposal"
    settled = follow["stage"] in ("revisada", "con_decision") or item["deliveries"] or any(p.get("target") for p in item["proposals"])
    if not settled and (meta.get("triage") or {}).get("useful", True) and not meta.get("candidate"):
        return "new"
    return ""


def queue(store: Store, *, target: str = "", limit: int = 100, offset: int = 0) -> dict[str, Any]:
    """The discoveries that wait for a decision, the most promising first."""
    now, rows = time.time(), []
    metas = {r["id"]: _meta(r) for r in store.q("SELECT id, meta FROM sources")}
    for item in query.find(store, target=target, order="fitness", limit=1_000_000)["items"]:
        why = _why(item, metas.get(item["id"], {}), now)
        if why:
            rows.append({"id": item["id"], "uri": f"hoard://darwin/source/{item['id']}", "title": item["title"] or item["repo"] or item["url"], "url": item["url"],
                         "why": why, "score": item["fitness"], "last_seen": item["last_seen"],
                         "targets": sorted({p["target"] for p in item["proposals"] if p.get("target") and p["state"] not in CLOSED}),
                         "own_comment": item["own_comment"]})
    order = {"again": 0, "back": 1, "proposal": 2, "new": 2}
    rows.sort(key=lambda r: (order[r["why"]], -r["score"], -(r["last_seen"] or 0)))
    return {"total": len(rows), "items": rows[offset:offset + limit], "undo": (store.get_meta(LOG) or [None])[-1]}


def dossier(store: Store, source_id: int) -> dict[str, Any]:
    """One discovery as it is decided: short, and with the apps by name."""
    found = query.genealogy(store, source_id=source_id)
    if not found:
        raise DarwinError("not_found", f"Discovery {source_id} does not exist.")
    source, names = found["source"], app_names(store)
    cover = coverage.classify(store, source_id=source_id)
    fitness = found["fitness"]
    gap = store.one("SELECT id, title, detail FROM gaps WHERE id = ? AND state = 'abierta'", (fitness["gap"],)) if fitness.get("gap") else None
    said = [{"who": c.get("author") or "", "mine": bool(c.get("from_me")), "text": c.get("line") or c.get("text") or "", "at": c.get("at")} for c in found["comments"]]
    proposals = [{"id": p["id"], "app": p["target"], "name": names.get(p["target"], p["target"]), "state": p["state"], "reason": p["reason"] or "", "origin": p["origin"] or ""}
                 for p in found["proposals"] if p["target"]]
    similar = [{"app": a["app_id"], "name": names.get(a["app_id"], a["app_id"]), "does": list(dict.fromkeys(n["name"].replace("_", " ") for n in a["nodes"]))[:4], "sure": a["strong_evidence"]}
               for a in cover["apps"][:4] if (a["in_one_node"] if a["app_id"] in ("faustus", "hoardhub") else a["matched_groups"]) >= 2]
    return {"id": source_id, "uri": f"hoard://darwin/source/{source_id}", "title": source["title"] or source["repo"] or source["url"] or f"#{source_id}",
            "summary": source["summary"] or "", "url": source["url"] or "", "repo": source["repo"] or "", "stars": source["stars"], "license": source["license"],
            "first_seen": source["first_seen"], "last_seen": source["last_seen"], "captures": source["captures"], "state": found["state"],
            "covered": {"verdict": cover["verdict"], "apps": similar}, "gap": gap, "score": fitness["score"], "comments": said[:4], "proposals": proposals,
            "returned": found["follow_up"]["returned"], "apps": [{"id": k, "name": v} for k, v in sorted(names.items(), key=lambda kv: kv[1].lower())]}


def night_brief(item: dict[str, Any], apps: list[str]) -> str:
    """What the night shift is asked for after a «go ahead»: it reads the source and leaves what it finds as a proposal."""
    names = {a["id"]: a["name"] for a in item["apps"]}
    wanted = " y ".join(names.get(a, a) for a in apps) or "la app que mejor encaje"
    reasons = "; ".join(p["reason"] for p in item["proposals"] if p["app"] in apps and p["reason"])
    return (f"Lee {item['url'] or item['title']} y averigua qué aportaría a {wanted}: qué hace de verdad, qué licencia lleva, qué parte serviría y qué habría que "
            f"cambiar." + (f" La idea es: {reasons}." if reasons else "") + f" Deja lo que encuentres como propuesta sobre {item['uri']}: el resumen, la nota de trabajo "
            "y el motivo para cada app, sin tocar nada más.")


def _log(store: Store, entry: Optional[dict[str, Any]] = None, drop: str = "") -> None:
    log = [e for e in store.get_meta(LOG) or [] if e["id"] != drop]
    store.set_meta(LOG, [*log, *([entry] if entry else [])][-KEPT:])


def _patch_meta(store: Store, source_id: int, **values: Any) -> dict[str, Any]:
    """Set keys of a discovery's meta (None removes them) and return what they were."""
    with store.tx() as c:
        row = c.execute("SELECT meta FROM sources WHERE id = ?", (source_id,)).fetchone()
        meta = json.loads(row["meta"] or "{}")
        old = {k: meta.get(k) for k in values}
        for key, value in values.items():
            meta.pop(key, None) if value is None else meta.__setitem__(key, value)
        c.execute("UPDATE sources SET meta = ?, updated = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), time.time(), source_id))
    return old


def decide(store: Store, source_id: int, verdict: str, *, apps: Optional[list[str]] = None, reason: str = "", actor: str, origin: str, wait: float = LATER) -> dict[str, Any]:
    if verdict not in VERDICTS:
        raise DarwinError("invalid", f"Unknown decision: {verdict}.", ", ".join(VERDICTS))
    source = store.source(source_id)
    if source is None:
        raise DarwinError("not_found", f"Discovery {source_id} does not exist.")
    rows = [p for p in store.q("SELECT * FROM proposals WHERE source_id = ? AND target IS NOT NULL ORDER BY id", (source_id,))]
    asked = list(dict.fromkeys(a.strip() for a in apps or [] if a.strip()))
    if not asked:
        asked = [p["target"] for p in rows if p["state"] not in CLOSED]
    if not asked and verdict in ("go", "covered"):
        raise DarwinError("invalid", "Say which app it is for.", "apps: [\"kafka\"]")
    state, touched = STATE_OF[verdict], []
    for app in asked:
        row = next((p for p in rows if p["target"] == app), None)
        if row is None:
            if verdict in ("no", "later"):
                continue
            made = store.upsert_proposal(key=f"{source['key']}->{app}", source_id=source_id, target=app, state="pendiente", reason=reason, origin=origin, by=actor)
            row = {"id": made, "state": None, "origin": None}
        elif row["state"] == state:
            continue
        done = store.set_state("proposals", row["id"], "state", state, by=actor, note=reason, proposal_origin=origin)
        if done:
            touched.append({"id": row["id"], "app": app, "state": row["state"], "origin": row["origin"]})
    old = {"later_until": _meta(source).get("later_until"), "review": _meta(source).get("review")}
    _patch_meta(store, source_id, later_until=time.time() + wait if verdict == "later" else None)
    if verdict == "no" and not any(p["target"] in asked for p in rows) or _meta(source).get("review") or _returned(store, source_id):
        review = old["review"] or {}
        fresh = store.source(source_id)
        store.record_review(source_id, "sin_accion" if verdict == "no" else "revisada", reason or {"no": "No interesa", "later": "Más adelante", "go": "Adelante",
                            "covered": "Ya se hace"}[verdict], fresh["captures"], review.get("revision", 0), actor)
    entry = {"id": uuid.uuid4().hex[:12], "source_id": source_id, "title": source["title"] or source["repo"] or source["url"], "verdict": verdict,
             "apps": asked, "at": time.time(), "proposals": touched, "before": old}
    _log(store, entry)
    return entry


def keep_night(store: Store, entry: dict[str, Any], job: str) -> None:
    """The job left for tonight goes with the decision, so that taking one back takes the other."""
    _log(store, {**entry, "night": job}, drop=entry["id"])


def _returned(store: Store, source_id: int) -> bool:
    from . import returns
    return source_id in returns.since_decision(store, [source_id])


def undo(store: Store, decision_id: str = "", *, actor: str) -> dict[str, Any]:
    """Take back a decision (the last one by default). A proposal that got work since then keeps its state."""
    log = store.get_meta(LOG) or []
    entry = next((e for e in reversed(log) if not decision_id or e["id"] == decision_id), None)
    if entry is None:
        raise DarwinError("not_found", "There is no decision to take back.")
    kept = []
    for p in entry["proposals"]:
        with store.tx() as c:
            row = c.execute("SELECT state, agora_task FROM proposals WHERE id = ?", (p["id"],)).fetchone()
            if row is None:
                continue
            if row["state"] != STATE_OF[entry["verdict"]] or c.execute("SELECT 1 FROM deliveries WHERE proposal_id = ?", (p["id"],)).fetchone():
                kept.append(p["app"])
                continue
            if p["state"] is None and not row["agora_task"]:
                c.execute("DELETE FROM history WHERE entity = 'proposals' AND entity_id = ?", (p["id"],))
                c.execute("DELETE FROM proposals WHERE id = ?", (p["id"],))
            else:
                store._write_state(c, "proposals", p["id"], "state", row["state"], p["state"] or "pendiente", actor, "Decisión deshecha")
                c.execute("UPDATE proposals SET origin = ? WHERE id = ?", (p["origin"], p["id"]))
    _patch_meta(store, entry["source_id"], **entry["before"])
    _log(store, drop=entry["id"])
    return {"undone": entry["id"], "source_id": entry["source_id"], "kept": kept, "night": entry.get("night") or ""}


__all__ = ["VERDICTS", "decide", "dossier", "keep_night", "night_brief", "queue", "undo", "replies"]
