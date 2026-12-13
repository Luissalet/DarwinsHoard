"""Read models for the full views: the proposals list, saved history filters and the per-app summary that Faustus's
project panel shows (``/panel``)."""

from __future__ import annotations

from collections import Counter, defaultdict
import re
import time
from typing import Any, Optional

from . import query
from .store import OPEN_GAP_SQL, PROPOSAL_STATES, Store

FILTER_KEYS = ("queue", "query", "state", "target", "channel", "kind", "pinned", "commented", "order")
FAMILY_SPACES = {"research", "ecosystem", "familia", "family", "hoards", "darwin-family"}


WORK = ("decidir", "implementar", "verificar", "aplazada", "resuelta", "historica")


def _matches_receipt(p: dict, d: dict, siblings: int) -> bool:
    if d["implementation"] == "sustituida":
        return False
    if (p["target"] or "") != (d["target"] or ""):
        return False
    if d["proposal_id"] is None:
        if not p["source_id"] or not p["target"] or p["state"] in query.CLOSED_PROPOSAL_STATES:
            return False
    return query._delivers(d, p, siblings)


def _proposal_work(row: dict, receipts: list[dict]) -> str:
    if row["historical"]:
        return "historica"
    integrated = [d for d in receipts if d["implementation"] == "integrada"]
    if integrated:
        return "verificar" if any(d["verification"] != "probada" for d in integrated) else "resuelta"
    if row["state"] in query.CLOSED_PROPOSAL_STATES:
        return "resuelta"
    if row["state"] == "aplazada":
        return "aplazada"
    return "implementar" if receipts or row["state"] == "aceptada" else "decidir"


CHECK_RESULTS = ("fallida", "bloqueada", "repetir", "sin_prueba", "correcta", "sin_detalle")


def _check_result(d: dict) -> str:
    """The latest check only applies until the next reference or status change."""
    if d["implementation"] not in ("integrada", "parcial"):
        return ""
    if d["result"] and d["history_id"] == d["last_event"]:
        expected = "probada" if d["result"] == "correcta" else "recomprobar"
        if d["verification"] == expected:
            return d["result"]
    if d["result"] or d["verification"] == "recomprobar":
        return "repetir"
    return "sin_detalle" if d["verification"] == "probada" else "sin_prueba"


def _checks(receipts: list[dict]) -> list[dict]:
    result = []
    for d in receipts:
        status = _check_result(d)
        if not status:
            continue
        current = status in ("correcta", "fallida", "bloqueada")
        result.append({"delivery_id": d["id"], "implementation": d["implementation"], "status": status,
                       "check_id": d["check_id"] if current else None, "at": d["at"] if current else None,
                       "scenario": d["scenario"] if current else ""})
    return result


def proposals(store: Store, *, check: str = "", work: str = "", current: bool = False, state: str = "", target: str = "", origin: str = "", query_text: str = "",
              limit: int = 100, offset: int = 0) -> dict[str, Any]:
    # Keep the full ledger addressable. An app decision replaces only the radar placeholder.
    historical = """(COALESCE(p.target,'')='' AND COALESCE(p.origin,'')='radar' AND p.state='pendiente'
               AND (EXISTS (SELECT 1 FROM proposals a WHERE a.source_id=p.source_id AND COALESCE(a.target,'')<>'')
                    OR COALESCE(json_extract(s.meta,'$.review.verdict'),'')='sin_accion'))"""
    scope = "NOT " + historical if current else "1=1"
    where, args = [scope], []
    if target:
        where.append("p.target=?")
        args.append(target)
    if origin == "owner" or origin in store.legacy_owner_ids:
        owner_origins = ["owner", *sorted(store.legacy_owner_ids)]
        placeholders = ",".join("?" for _ in owner_origins)
        where.append(f"substr(p.origin, 1, instr(p.origin || ':', ':') - 1) IN ({placeholders})")
        args.extend(owner_origins)
    elif origin:
        where.append("p.origin LIKE ?")
        args.append(origin + "%")
    for word in query_text.lower().split()[:6]:
        like = f"%{word}%"
        where.append("(LOWER(COALESCE(s.title,'')) LIKE ? OR LOWER(COALESCE(s.repo,'')) LIKE ? OR LOWER(COALESCE(p.reason,'')) LIKE ?)")
        args += [like, like, like]
    sql_where = " AND ".join(where)
    # Resolve work before pagination. Keep sibling proposals in scope when matching
    # unnamed legacy receipts, even if a text or state filter hides them.
    siblings = Counter((p["source_id"], p["target"]) for p in store.q(
        "SELECT source_id, target, state FROM proposals") if p["state"] not in query.CLOSED_PROPOSAL_STATES)
    by_source = defaultdict(list)
    # Read each receipt and its latest check together. History IDs also distinguish
    # a return to the same commit or restoration of a withdrawn delivery.
    for d in store.q("""
        SELECT d.id, d.source_id, d.proposal_id, d.target, d.capability_key, d.implementation, d.verification,
               c.id AS check_id, c.result, c.history_id, c.at, substr(c.scenario,1,160) AS scenario,
               (SELECT MAX(h.id) FROM history h WHERE h.entity='deliveries' AND h.entity_id=d.id AND
                  (h.field IN ('repo','commit_sha','agora_task','target','implementation','verification')
                   OR h.by='receipt')) AS last_event
          FROM deliveries d LEFT JOIN delivery_checks c ON c.id=(
               SELECT MAX(id) FROM delivery_checks WHERE delivery_id=d.id)
         ORDER BY d.id DESC"""):
        by_source[d["source_id"]].append(d)
    steps, states, outcomes = Counter(), Counter(), Counter()
    rows = []
    total = 0
    for p in store.q("SELECT p.id, p.source_id, p.target, p.state, p.reason, p.origin, p.capability_key, p.agora_space, "
                     "p.agora_task, p.agora_thread, p.created, p.updated, s.title, s.repo, s.url, s.legacy_radar_no AS radar_no, "
                     f"{historical} AS historical FROM proposals p LEFT JOIN sources s ON s.id=p.source_id "
                     f"WHERE {sql_where} ORDER BY p.updated DESC, p.id DESC", args):
        sibling_count = siblings[p["source_id"], p["target"]]
        receipts = [d for d in by_source[p["source_id"]] if _matches_receipt(p, d, sibling_count)]
        # Old databases can predate invalidation on a change of scope.
        for receipt in receipts:
            if receipt["verification"] == "probada" and _check_result(receipt) == "repetir":
                receipt["verification"] = "recomprobar"
        step = _proposal_work(p, receipts)
        checks = _checks(receipts)
        statuses = {c["status"] for c in checks}
        if (not work or step == work) and (not state or state == p["state"]):
            outcomes.update(statuses)
        if check and check not in statuses:
            continue
        if not work or step == work:
            states[p["state"]] += 1
        if state and p["state"] != state:
            continue
        steps[step] += 1
        if work and step != work:
            continue
        if offset <= total < offset + limit:
            p.pop("historical")
            p.update(work=step, checks=checks, receipts=[d["id"] for d in receipts],
                     untested=[d["id"] for d in receipts
                               if d["implementation"] == "integrada" and d["verification"] != "probada"])
            rows.append(p)
        total += 1
    counts = {r["state"]: r["n"] for r in store.q(
        "SELECT p.state, COUNT(*) AS n FROM proposals p LEFT JOIN sources s ON s.id=p.source_id "
        f"WHERE {scope} GROUP BY p.state")}
    origins: dict[str, int] = {}
    for row in store.q("SELECT substr(origin, 1, instr(origin || ':', ':') - 1) AS origin, COUNT(*) AS n "
                       f"FROM proposals p LEFT JOIN sources s ON s.id=p.source_id WHERE {scope} GROUP BY 1"):
        role = store.origin_role(row["origin"]) or "?"
        origins[role] = origins.get(role, 0) + row["n"]
    for row in rows:
        row["origin_role"] = store.origin_role(row["origin"])
        if row["origin_role"] == "owner":
            raw_origin = row["origin"]
            row["origin_actor"] = raw_origin.removeprefix("owner:") if raw_origin != "owner" else ""
    return {"total": total, "offset": offset, "limit": limit, "items": rows, "counts": {k: counts.get(k, 0) for k in PROPOSAL_STATES},
            "state_counts": {k: states[k] for k in PROPOSAL_STATES},
            "origins": origins, "check_counts": {k: outcomes[k] for k in CHECK_RESULTS},
            "work_counts": {k: steps[k] for k in WORK}}


# ---------------------------------------------------------------------- saved filters of the history

def saved_filters(store: Store) -> dict[str, dict[str, Any]]:
    return store.get_meta("saved_filters", {}) or {}


def save_filter(store: Store, name: str, spec: dict[str, Any]) -> dict[str, Any]:
    name = name.strip()[:60]
    if not name:
        raise ValueError("Give the filter a name.")
    clean = {k: spec[k] for k in FILTER_KEYS if k in spec and spec[k] not in (None, "")}
    if not clean:
        raise ValueError("The filter is empty: set at least a search, state, app, origin or order.")
    allf = saved_filters(store)
    allf[name] = {**clean, "saved": time.time()}
    store.set_meta("saved_filters", allf)
    return {"filters": allf}


def delete_filter(store: Store, name: str) -> dict[str, Any]:
    allf = saved_filters(store)
    if name not in allf:
        raise KeyError(f"No saved filter called {name}.")
    allf.pop(name)
    store.set_meta("saved_filters", allf)
    return {"filters": allf}


def apply_filter(store: Store, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Arguments of darwin_find with the saved filter underneath: what the caller sets explicitly wins."""
    spec = saved_filters(store).get(name)
    if spec is None:
        raise KeyError(f"No saved filter called {name}.")
    out = dict(args)
    for k in FILTER_KEYS:
        if k in spec and out.get(k) in (None, "", "recent" if k == "order" else None):
            out[k] = spec[k]
    return out


# ---------------------------------------------------------------------- the panel of a Faustus project

def _norm(value: str) -> str:
    v = re.sub(r"'s\b", "", str(value or "").lower())
    return re.sub(r"[^a-z0-9]", "", v.replace("hoard", ""))


def resolve_app(store: Store, *, app: str = "", space: str = "", project: str = "") -> Optional[dict[str, str]]:
    """The app a Faustus project (or Ágora space) is about, by id or name; None for the family-wide projects (Research)."""
    names = {r["app_id"]: r["name"] for r in store.q("SELECT app_id, name FROM capabilities WHERE level IN ('app','module','hub','root') "
                                                      "AND app_id IS NOT NULL")}
    for t in store.q("SELECT DISTINCT target FROM proposals WHERE target IS NOT NULL"):
        names.setdefault(t["target"], t["target"])
    wanted = [w for w in (app, space, project) if w]
    if not wanted or any(_norm(w) in FAMILY_SPACES or str(w).strip().lower() in FAMILY_SPACES for w in wanted):
        return None
    for w in wanted:
        if w in names:
            return {"app_id": w, "name": names[w]}
    by_norm = {}
    for aid, nm in names.items():
        for key in (_norm(aid), _norm(nm)):
            if key:
                by_norm.setdefault(key, aid)
    for w in wanted:
        aid = by_norm.get(_norm(w))
        if aid:
            return {"app_id": aid, "name": names[aid]}
    return None


def panel(store: Store, *, app: str = "", space: str = "", project: str = "", limit: int = 8) -> dict[str, Any]:
    """What Faustus's project panel shows: for one app, its open discoveries worth a look, its proposals by state, its gaps
    and the latest changes; for the family (Research), the same over every app plus the radar's next searches."""
    from . import radar, watches
    hit = resolve_app(store, app=app, space=space, project=project)
    target = hit["app_id"] if hit else ""
    found = query.find(store, target=target, order="fitness", limit=limit)
    open_items = [i for i in found["items"] if i.get("fitness")][:limit]
    if target:
        pcounts = {r["state"]: r["n"] for r in store.q("SELECT state, COUNT(*) AS n FROM proposals WHERE target=? GROUP BY state", (target,))}
        gaps = store.q("SELECT id, title, detail, created FROM gaps WHERE target=? AND " + OPEN_GAP_SQL + " ORDER BY created DESC", (target,))
        recent = store.q("SELECT p.id, p.state, p.updated, s.id AS source_id, s.title FROM proposals p LEFT JOIN sources s ON s.id=p.source_id "
                         "WHERE p.target=? ORDER BY p.updated DESC LIMIT 6", (target,))
    else:
        pcounts = {r["state"]: r["n"] for r in store.q("SELECT state, COUNT(*) AS n FROM proposals GROUP BY state")}
        gaps = store.q("SELECT id, title, detail, target, created FROM gaps WHERE " + OPEN_GAP_SQL + " ORDER BY created DESC LIMIT 12")
        recent = store.q("SELECT p.id, p.state, p.target, p.updated, s.id AS source_id, s.title FROM proposals p "
                         "LEFT JOIN sources s ON s.id=p.source_id ORDER BY p.updated DESC LIMIT 6")
    out: dict[str, Any] = {"app": hit, "scope": "app" if hit else "family", "asked": {"app": app, "space": space, "project": project},
                           "discoveries_total": found["total"], "top": open_items, "proposals_by_state": pcounts,
                           "gaps": gaps, "recent_proposals": recent,
                           "watches_with_news": [w for w in watches.listing(store)["watches"] if w.get("last_news")][:5]}
    if not hit:
        out["radar"] = radar.plan(store, limit=5, remember=False)["gaps"]
        asked = [w for w in (app, space, project) if w]
        out["unresolved"] = bool(asked) and not any(_norm(w) in FAMILY_SPACES or w.strip().lower() in FAMILY_SPACES for w in asked)
    return out
