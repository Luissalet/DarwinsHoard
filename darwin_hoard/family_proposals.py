"""What an agent may propose to change in Darwin: a discovery, its proposals for each app, or a gap, change by change."""

from __future__ import annotations

import json
import time
from functools import partial

from .decide import app_names
from .hoard_link import fam_proposals
from .hoard_link.agentkit import AppError
from .hoard_link.fam_proposals import MISSING
from .store import GAP_STATES, PROPOSAL_STATES

LABELS = {"title": "Título", "summary": "Resumen", "note": "Nota de trabajo", "detail": "Detalle", "target": "App", "state": "Estado", "reason": "Motivo"}


def _number(ident) -> int:
    return int(ident) if str(ident).isdigit() else -1


def load_source(services, ident):
    row = services.store.source(_number(ident))
    if row is None:
        return None
    rows = services.store.q("SELECT id, target, state, reason FROM proposals WHERE source_id = ? AND target IS NOT NULL ORDER BY id", (row["id"],))
    return {"title": row["title"] or "", "summary": row["summary"] or "", "note": (row["meta"] or {}).get("working_note") or "",
            "proposals": [{"id": str(p["id"]), "target": p["target"], "state": p["state"], "reason": p["reason"] or ""} for p in rows]}


def _put_away(store, kind, ident, tables):
    """Take back a thing an agent just made: its rows go together and are kept, so that redoing it brings back the same."""
    with store.tx() as c:
        rows = [[table, [dict(r) for r in c.execute(f"SELECT * FROM {table} WHERE {where}", (ident,) * where.count("?"))]] for table, where in tables]
        if not rows[0][1]:
            raise AppError("not_found", "It is not there any more.")
        if kind == "source":      # a message with two links stays with the other one
            c.execute("UPDATE captures SET source_id = (SELECT MIN(source_id) FROM capture_sources WHERE capture_id = captures.id AND source_id <> ?) WHERE source_id = ? "
                      "AND id IN (SELECT capture_id FROM capture_sources WHERE source_id <> ?)", (ident, ident, ident))
        for table, where in reversed(tables):
            c.execute(f"DELETE FROM {table} WHERE {where}", (ident,) * where.count("?"))
        c.execute("INSERT INTO meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (f"away:{kind}:{ident}", json.dumps(rows, ensure_ascii=False)))


def _bring_back(store, kind, ident):
    rows = store.get_meta(f"away:{kind}:{ident}")
    if not rows:
        raise AppError("not_found", "What it held is not kept any more.")
    with store.tx() as c:
        for table, found in rows:
            for row in found:
                row = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in row.items()}
                # the number of a row that went away is given to the next one that is added
                taken = [k for k in ("id", "key", "capture_key") if k in row and c.execute(f"SELECT 1 FROM {table} WHERE {k} = ?", (row[k],)).fetchone()]
                if table == "history" and taken:
                    del row["id"]
                elif taken:
                    raise AppError("conflict", "Something added since then has taken its place: add it again instead.")
                c.execute(f"INSERT OR IGNORE INTO {table}({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        c.execute("DELETE FROM meta WHERE key = ?", (f"away:{kind}:{ident}",))


ONLY_ITS = "id IN (SELECT capture_id FROM capture_sources WHERE source_id = ?) AND id NOT IN (SELECT capture_id FROM capture_sources WHERE source_id <> ?)"
# in the order they are put back; they are taken away the other way round
SOURCE_ROWS = [("sources", "id = ?"), ("capture_sources", "source_id = ?"), ("captures", ONLY_ITS), ("source_aliases", "source_id = ?"), ("proposals", "source_id = ?"),
               ("history", "(entity = 'sources' AND entity_id = ?) OR (entity = 'proposals' AND entity_id IN (SELECT id FROM proposals WHERE source_id = ?))")]
PROPOSAL_ROWS = [("proposals", "id = ?"), ("history", "entity = 'proposals' AND entity_id = ?")]
GAP_ROWS = [("gaps", "id = ?"), ("gap_flags", "gap_id = ?"), ("history", "entity = 'gaps' AND entity_id = ?")]


def _whole_source(store, sid, value):
    if value is not MISSING:
        return _bring_back(store, "source", sid)
    worked = store.one("SELECT (SELECT COUNT(*) FROM deliveries WHERE source_id = ?) + (SELECT COUNT(*) FROM ideas WHERE source_id = ?) + (SELECT COUNT(*) FROM "
                       "proposals WHERE source_id = ? AND (agora_task IS NOT NULL OR agora_thread IS NOT NULL)) AS n", (sid, sid, sid))["n"]
    if worked or store.one("SELECT 1 FROM captures c JOIN capture_sources s ON s.capture_id = c.id WHERE s.source_id = ? AND "
                           "COALESCE(json_extract(c.provenance, '$.via'), '') <> 'darwin_add'", (sid,)):
        raise AppError("conflict", "It has arrived from somewhere else or there is work behind it: dismiss it instead.")
    _put_away(store, "source", sid, SOURCE_ROWS)


def apply_source(services, ref, value):
    store, sid = services.store, _number(ref.id)
    if not ref.parts:
        return _whole_source(store, sid, value)
    if ref.parts in (("title",), ("summary",), ("note",)):
        field = "working_note" if ref.parts[0] == "note" else ref.parts[0]
        store.edit_source(sid, **{field: "" if value is MISSING else str(value)})
        return None
    if ref.parts[:1] != ("proposals",) or len(ref.parts) not in (2, 3):
        raise AppError("unsupported", "Only the title, the summary, the note and the proposals of a discovery can be changed.")
    if len(ref.parts) == 3:
        _set_proposal(services, _number(ref.parts[1]), ref.parts[2], value)
        return None
    if value is MISSING:
        _drop_proposal(store, _number(ref.parts[1]))
        return None
    value = value if isinstance(value, dict) else {}
    target = str(value.get("target") or value.get("app_id") or "").strip()
    if not target:
        raise AppError("invalid_arguments", "A proposal is {target, reason, state?}.")
    key = f"{store.source(sid)['key']}->{target}"
    if store.one("SELECT 1 FROM proposals WHERE key = ?", (key,)):
        raise AppError("conflict", f"There is already a proposal for {target}.")
    kept = store.get_meta(f"away:proposal:{ref.parts[1]}")
    was = kept[0][1][0] if kept and kept[0][1][0]["key"] == key else {}
    if was and not store.one("SELECT 1 FROM proposals WHERE id = ?", (was["id"],)):
        _bring_back(store, "proposal", was["id"])  # it was here before: the same one, with what it was for and its history
        return None
    return f"proposals/{store.upsert_proposal(capability_key=was.get('capability_key') or '', key=key, source_id=sid, target=target, state=value.get('state') or value.get('status') or 'pendiente', reason=str(value.get('reason') or ''), origin=f'owner:{services.owner_id}', by=services.owner_id)}"


def _set_proposal(services, pid, field, value):
    if field == "state":
        services.store.set_state("proposals", pid, "state", str(value), by=services.owner_id, proposal_origin=f"owner:{services.owner_id}")
    elif field == "reason":
        with services.store.tx() as c:
            c.execute("UPDATE proposals SET reason = ?, updated = ? WHERE id = ?", ("" if value is MISSING else str(value), time.time(), pid))
    else:
        raise AppError("unsupported", "Only the state and the reason of a proposal can be changed.")


def _drop_proposal(store, pid):
    """A proposal goes, and what it held is kept to bring it back; one with work behind it stays."""
    row = store.one("SELECT agora_task, agora_thread FROM proposals WHERE id = ?", (pid,))
    if row is None:
        return
    if row["agora_task"] or row["agora_thread"] or store.one("SELECT 1 FROM deliveries WHERE proposal_id = ?", (pid,)):
        raise AppError("conflict", "That proposal has a task, a discussion or a delivery already: change its state instead.")
    _put_away(store, "proposal", pid, PROPOSAL_ROWS)


def load_proposal(services, ident):
    row = services.store.one("SELECT state, reason FROM proposals WHERE id = ?", (_number(ident),))
    return row and {"state": row["state"], "reason": row["reason"] or ""}


def apply_proposal(services, ref, value):
    if len(ref.parts) != 1:
        raise AppError("unsupported", "Only the state and the reason of a proposal can be changed.")
    _set_proposal(services, _number(ref.id), ref.parts[0], value)


def load_gap(services, ident):
    row = services.store.one("SELECT title, detail, target, state FROM gaps WHERE id = ?", (_number(ident),))
    return row and {k: row[k] or "" for k in ("title", "detail", "target", "state")}


def apply_gap(services, ref, value):
    if not ref.parts:
        return _put_away(services.store, "gap", _number(ref.id), GAP_ROWS) if value is MISSING else _bring_back(services.store, "gap", _number(ref.id))
    field = ref.parts[0]
    if len(ref.parts) != 1 or field not in ("title", "detail", "target", "state") or (field == "state" and value not in GAP_STATES):
        raise AppError("unsupported", "Only the title, the detail, the app and the state of a gap can be changed.")
    with services.store.tx() as c:
        old = c.execute(f"SELECT {field} FROM gaps WHERE id = ?", (_number(ref.id),)).fetchone()
        c.execute(f"UPDATE gaps SET {field} = ?, updated = ? WHERE id = ?", ("" if value is MISSING else str(value), time.time(), _number(ref.id)))
        if field == "state" and old and old[0] != value:
            c.execute("INSERT INTO history(entity, entity_id, field, old, new, at, by, note) VALUES ('gaps',?,?,?,?,?,?,?)",
                      (_number(ref.id), "state", old[0], value, time.time(), services.owner_id, ""))


def propose(services, name, args):
    """The changes of the write tools whose effect can be shown in place; None stores the call whole."""
    if name == "darwin_edit_source":
        changes = [{"path": path, "after": args[field]} for field, path in (("title", "title"), ("summary", "summary"), ("working_note", "note"))
                   if args.get(field) is not None]
        return changes and {"uri": f"hoard://darwin/source/{args.get('source_id')}", "changes": changes}
    if name == "darwin_propose":
        doc = load_source(services, args.get("source_id"))
        if doc is None:
            return None
        uri = f"hoard://darwin/source/{args['source_id']}"
        known = next((p for p in doc["proposals"] if p["target"] == args.get("target")), None)
        if known is None:
            made = {"app_id": args.get("target"), "status": args.get("state") or "pendiente", "reason": args.get("reason") or ""}
            return {"uri": uri, "changes": [{"path": f"proposals/new-{args.get('target')}", "op": "insert", "after": made}]}
        changes = [{"path": f"proposals/{known['id']}/{field}", "after": args[field]} for field in ("state", "reason")
                   if args.get(field) and args[field] != known[field]]
        return changes and {"uri": uri, "changes": changes}
    if name == "darwin_set_state" and args.get("entity") == "proposals" and args.get("value") in PROPOSAL_STATES:
        row = services.store.one("SELECT source_id, target FROM proposals WHERE id = ?", (_number(args.get("id")),))
        if row and row["source_id"] and row["target"]:
            return {"uri": f"hoard://darwin/source/{row['source_id']}",
                    "changes": [{"path": f"proposals/{args['id']}/state", "after": args["value"], "reason": args.get("note") or ""}]}
    return None


def _label(names, doc, path):
    parts = fam_proposals.split_path(path)
    if parts[0] != "proposals":
        return LABELS.get(parts[0], parts[0])
    row = next((p for p in (doc or {}).get("proposals") or [] if p["id"] == parts[1]), None)
    app = row["target"] if row else parts[1].removeprefix("new-")
    return f"Para {names().get(app, app)}" + (f", {LABELS[parts[2]].lower()}" if len(parts) == 3 else "")


def build(data_dir, services):
    """The proposals of this instance: the agent routes and the page share them."""
    proposals = fam_proposals.Proposals(data_dir, app="darwin", ctx=services)
    label = partial(_label, lambda: app_names(proposals.context().store))
    proposals.kind("source", load=load_source, apply=apply_source, whole=True, label=label, title=lambda s, i: (s.store.source(_number(i)) or {}).get("title") or f"#{i}",
                   url=lambda i, path: f"/?open={i}#history")
    proposals.kind("proposal", load=load_proposal, apply=apply_proposal, label=label, url=lambda i, path: f"/?item=proposal:{i}#history")
    proposals.kind("gap", load=load_gap, apply=apply_gap, whole=True, label=label, title=lambda s, i: (load_gap(s, i) or {}).get("title") or f"#{i}",
                   url=lambda i, path: f"/?item=gap:{i}#gaps")
    from .agent_tools import TOOLS, call_tool
    proposals.tools(TOOLS, call=lambda s, name, args: call_tool(s, name, args), propose=propose, things=_things, creates={"darwin_add": "source", "darwin_gap_add": "gap"})
    return proposals


def _things(name, args, result):
    if name == "darwin_add":
        return [f"hoard://darwin/source/{s['source']['id']}" for s in (result or {}).get("sources") or [] if not s["existing"]]
    if name == "darwin_gap_add":
        return [f"hoard://darwin/gap/{result['id']}"] if (result or {}).get("id") else []
    found = [f"hoard://darwin/source/{args['source_id']}"] if str(args.get("source_id") or "").isdigit() else []
    if name == "darwin_set_state" and args.get("entity") == "proposals":
        found.append(f"hoard://darwin/proposal/{args.get('id')}")
    return found


__all__ = ["build", "json"]
