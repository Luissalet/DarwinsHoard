"""Darwin's things for the family: discoveries, gaps, hypotheses and suits, with what each one says."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import brief, query, suits
from .errors import DarwinError
from .hoard_link import fam_materials as fm

STATES = {"integrada": "Integrada", "mixta": "Integrada en parte", "parcial": "Parcial", "aceptada": "Aceptada", "investigando": "En marcha",
          "debatida": "Debatida", "pendiente": "Pendiente", "aplazada": "Aplazada", "cubierta": "Ya cubierta", "descartada": "Descartada",
          "sin_propuesta": "Sin propuesta"}


def _iso(stamp) -> str | None:
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp else None


def _line(text, size=160) -> str:
    return " ".join(str(text or "").replace("**", "").replace("`", "").split())[:size]


def _hidden(row) -> bool:
    meta = row.get("meta") or {}
    return bool(meta.get("private") or meta.get("archived"))


def gap_markdown(gap: dict) -> str:
    watch = gap.get("watch") if isinstance(gap.get("watch"), dict) else {}
    parts = [f"# {gap['title']}", gap.get("detail") or ""]
    if gap.get("target"):
        parts.append(f"App: {gap['target']}")
    if watch.get("condition") or watch.get("text"):
        parts.append(f"Qué lo haría posible: {watch.get('condition') or watch.get('text')}")
    return "\n\n".join(filter(None, parts)) + "\n"


def suit_markdown(suit: dict) -> str:
    parts = [f"# {suit['name']}", suit.get("objective") or ""]
    if suit.get("operations"):
        parts.append("## Operaciones\n\n" + "\n".join(f"- {op.get('name') or op.get('title') or op.get('id')}" for op in suit["operations"]))
    if suit.get("acceptance"):
        parts.append("## Criterios de aceptación\n\n" + "\n".join(
            f"- {c if isinstance(c, str) else c.get('text') or c.get('name') or json.dumps(c, ensure_ascii=False)}" for c in suit["acceptance"]))
    return "\n\n".join(filter(None, parts)) + "\n"


def install(app, services):
    store = lambda: services().store  # noqa: E731 - the store exists once the app has started

    def _where(q, table, fields):
        where, args = ["1=1"], []
        if q.id is not None:
            where.append(f"{table}.id = ?")
            args.append(int(q.id) if str(q.id).isdigit() else -1)
        if q.since:
            where.append(f"{fields[-1]} >= ?")
            args.append(q.since.timestamp())
        for word in q.text.split()[:6]:
            where.append("(" + " OR ".join(f"{f} LIKE ?" for f in fields[:-1]) + ")")
            args += [f"%{word}%"] * (len(fields) - 1)
        return " AND ".join(where), args

    def things(q):
        out = []
        if q.wants("source"):
            where, args = _where(q, "s", ["s.title", "s.repo", "s.summary", "s.url", "COALESCE(s.updated, s.last_seen)"])
            rows = store().q(f"""SELECT s.*, (SELECT group_concat(DISTINCT p.target) FROM proposals p WHERE p.source_id = s.id AND p.target IS NOT NULL) AS targets
                                 FROM sources s WHERE {where} ORDER BY COALESCE(s.updated, s.last_seen) DESC LIMIT ?""", (*args, q.limit))
            for r in rows:
                if _hidden(r):
                    continue
                apps = ", ".join(sorted((r["targets"] or "").split(","))) if r["targets"] else ""
                out.append(fm.thing("source", r["id"], r["title"] or r["repo"] or r["url"] or f"#{r['id']}", updated=_iso(r["updated"] or r["last_seen"]),
                                    created=_iso(r["first_seen"] or r["created"]), summary=_line(r["summary"]) or (f"Para {apps}" if apps else r["url"]),
                                    formats=(["link/url"] if (r["url"] or "").startswith("http") else []) + ["text/markdown"], matched=bool(q.text)))
        if q.wants("gap"):
            where, args = _where(q, "g", ["g.title", "g.detail", "g.updated"])
            out += [fm.thing("gap", r["id"], r["title"], updated=_iso(r["updated"]), created=_iso(r["created"]), summary=_line(r["detail"]) or r["target"] or "",
                             matched=bool(q.text))
                    for r in store().q(f"SELECT * FROM gaps g WHERE g.state = 'abierta' AND {where} ORDER BY g.updated DESC LIMIT ?", (*args, q.limit))]
        if q.wants("idea"):
            where, args = _where(q, "i", ["i.title", "i.updated"])
            out += [fm.thing("idea", r["id"], r["title"], updated=_iso(r["updated"]), created=_iso(r["created"]), matched=bool(q.text),
                             summary=f"{r['quotes']} " + ("pasaje citado" if r["quotes"] == 1 else "pasajes citados"))
                    for r in store().q("SELECT i.*, json_array_length(h.data, '$.evidence') AS quotes FROM ideas i JOIN hypotheses h ON h.idea_id = i.id "
                                       f"WHERE {where} ORDER BY i.updated DESC LIMIT ?", (*args, q.limit))]
        if q.wants("suit"):
            where, args = _where(q, "u", ["u.name", "u.updated"])
            out += [fm.thing("suit", r["id"], r["name"], updated=_iso(r["updated"]), summary=_line(r["objective"]), matched=bool(q.text))
                    for r in store().q(f"SELECT * FROM suits u WHERE {where} ORDER BY u.updated DESC LIMIT ?", (*args, q.limit))]
        return out

    def _suit(ident):
        row = store().one("SELECT slug FROM suits WHERE id = ?", (ident,)) if str(ident).isdigit() else None
        return suits.get_suit(store(), row["slug"]) if row else None

    def _gap(ident):
        return store().one("SELECT * FROM gaps WHERE id = ?", (ident,)) if str(ident).isdigit() else None

    def text_of(ref):
        if not str(ref.id).isdigit():
            return None
        if ref.kind == "source":
            row = store().source(int(ref.id))
            return brief.markdown(store(), int(ref.id), "es")["markdown"] if row and not _hidden(row) else None
        if ref.kind == "gap":
            gap = _gap(ref.id)
            return gap and gap_markdown(gap)
        if ref.kind == "suit":
            suit = _suit(ref.id)
            return suit and suit_markdown(suit)
        try:
            return brief.hypothesis_markdown(store(), int(ref.id), "es")["markdown"]
        except DarwinError:
            return None

    def preview(ref):
        if ref.kind != "source" or not str(ref.id).isdigit():
            text = text_of(ref)
            return text and [fm.text(text, format="markdown")]
        found = query.genealogy(store(), source_id=int(ref.id))
        if not found or _hidden(found["source"]):
            return None
        src = found["source"]
        targets = sorted({p["target"] for p in found["proposals"] if p["target"]})
        facts = [("Estado", "State", STATES.get(found["state"], found["state"])), ("Para", "For", ", ".join(targets)), ("Estrellas", "Stars", src["stars"]),
                 ("Licencia", "License", src["license"]), ("Apariciones", "Seen", src["captures"])]
        blocks = [fm.text(src["summary"] or src["title"] or src["repo"] or "", format="plain"),
                  fm.facts([{"label": {"es": es, "en": en}, "value": str(value)} for es, en, value in facts if value not in (None, "", 0)])]
        if (src["url"] or "").startswith("http"):
            blocks.append(fm.link(src["url"], title=src["repo"] or src["title"] or src["url"]))
        return blocks

    def material(ref, type):
        if type == "link/url":
            row = store().source(int(ref.id)) if str(ref.id).isdigit() else None
            return fm.url(row["url"]) if row and not _hidden(row) and row["url"] else None
        text = text_of(ref)
        return text and fm.content(text)

    fm.install_fastapi(app, "darwin", things=things, preview=preview, material=material)
