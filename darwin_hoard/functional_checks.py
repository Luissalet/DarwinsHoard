"""Functional evidence tied to the exact delivery the reviewer saw."""
from __future__ import annotations

import hashlib
import json
import time

from .errors import DarwinError

_IDENTITY = ("id", "source_id", "proposal_id", "target", "repo", "commit_sha", "agora_space", "agora_task",
             "implementation", "verification")
_INPUT = ("scenario", "observed", "environment", "result", "evidence_ref")


def _commits(row):
    from darwin_ingest.deliveries import split_commits
    declared = row["declared"] or {}
    if isinstance(declared, str):
        try:
            declared = json.loads(declared)
        except ValueError:
            declared = {}
    values = (declared.get("commits") or []) if isinstance(declared, dict) else []
    values = values if isinstance(values, list) else [values]
    return sorted({sha for value in [row["commit_sha"], *values] for sha in split_commits(value) or []})


def _repository(name):
    name = (name or "").casefold().replace("’", "'").strip()
    return name.removesuffix("'s hoard")


def _sharing(fetch, row):
    """Task identity needs a space and a repository. Never expose sibling notes or titles."""
    if not (row["proposal_id"] and row["agora_task"] and row["agora_space"] and row["repo"]):
        return []
    peers = fetch("SELECT id,source_id,proposal_id,repo,commit_sha,declared,implementation FROM deliveries "
                  "WHERE agora_space=? AND agora_task=? AND proposal_id<>? AND target=? ORDER BY id",
                  (row["agora_space"], row["agora_task"], row["proposal_id"], row["target"]))
    peers = [p for p in peers if _repository(p["repo"]) == _repository(row["repo"])]
    if not peers:
        return []
    commits = {d["id"]: _commits(d) for d in [row, *peers]}
    all_ids = sorted(set().union(*commits.values()))
    leaves = [s for i, s in enumerate(all_ids) if i + 1 == len(all_ids) or not all_ids[i + 1].startswith(s)]

    # Short SHAs provide a hint only when they have one expansion within this task.
    def expand(sha):
        longest = [s for s in leaves if s.startswith(sha)]
        return longest[0] if len(longest) == 1 else None

    def ids(key):
        return {expand(s) for s in commits[key]} - {None}

    mine = ids(row["id"])
    return [{**{k: p[k] for k in ("id", "source_id", "proposal_id", "implementation")},
             "overlap": sorted(mine & ids(p["id"])), "commits": commits[p["id"]]} for p in peers]


def _reference(row):
    return [row[k] for k in _IDENTITY[:-2]] + [_commits(row)]


def _version(row, history_id, sharing):
    values = _reference(row) + [row["implementation"], row["verification"], history_id, sharing]
    return hashlib.sha256(json.dumps(values, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def _context(c, delivery_id):
    row = c.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()
    if row is None:
        raise DarwinError("not_found", "No such delivery.")
    last = c.execute("SELECT COALESCE(MAX(id),0) FROM history WHERE entity='deliveries' AND entity_id=?",
                     (delivery_id,)).fetchone()[0]
    sharing = _sharing(c.execute, row)
    return row, _version(row, last, sharing), sharing


def _tracker_candidate(one, row):
    """Offer explicit unlinking only for the last active receipt for this task."""
    if not row["agora_task"] or row["implementation"] not in ("integrada", "parcial", "sin_implementar"):
        return None
    proposal = one(
        "SELECT id FROM proposals p WHERE id=? AND source_id=? AND target=? AND origin='tracker' "
        "AND agora_thread IS NULL AND agora_space=? AND agora_task=? AND NOT EXISTS ("
        "SELECT 1 FROM deliveries d WHERE d.proposal_id=p.id AND d.agora_task=p.agora_task "
        "AND d.agora_space=p.agora_space AND d.implementation IN ('integrada','parcial','sin_implementar') AND d.id<>?)",
        (row["proposal_id"], row["source_id"], row["target"], row["agora_space"], row["agora_task"], row["id"]))
    return row["agora_task"] if proposal else None


def _import_link(store, c, row, action, prior, signature, by, note, unlink_task):
    # A range once imported as a citation can leave a stale Collect button.
    # Only repair the importer’s own pointer. Never replace a later decision.
    p = c.execute("SELECT * FROM proposals WHERE id=?", (row["proposal_id"],)).fetchone()
    if unlink_task is not None:
        if (action != "retirar" or type(unlink_task) is not int
                or _tracker_candidate(lambda sql, args: c.execute(sql, args).fetchone(), row) != unlink_task):
            raise DarwinError("conflict", "Check the task and remaining tracker receipts before unlinking.",
                              "Revisa la tarea y las entregas del seguimiento antes de quitar el enlace.")
        store._write_state(c, "proposals", p["id"], "agora_task", unlink_task, None, by, note)
        return True
    if not (p and (p["origin"] == "agora" or (p["origin"] == "tracker" and action == "restaurar"))
            and not p["agora_thread"] and row["agora_task"]
            and p["agora_space"] == row["agora_space"]):
        return False
    if action == "retirar" and p["agora_task"] == row["agora_task"]:
        other = c.execute("SELECT 1 FROM deliveries WHERE proposal_id=? AND agora_task=? AND agora_space=? "
                          "AND implementation IN ('integrada','parcial','sin_implementar') AND id<>?",
                          (p["id"], row["agora_task"], row["agora_space"], row["id"])).fetchone()
        if not other:
            store._write_state(c, "proposals", p["id"], "agora_task", p["agora_task"], None, by, note)
            return True
    if (action == "restaurar" and not p["agora_task"] and prior and prior["removed_link"]
            and prior["reference"] == signature):
        store._write_state(c, "proposals", p["id"], "agora_task", None, row["agora_task"], by, note)
    return False


def attribute(store, *, delivery_id, proposal_id, revision, action, note, by, unlink_task=None):
    note = note.strip()
    if not note or action not in ("retirar", "restaurar"):
        raise DarwinError("invalid", "State the reason for the attribution change.", "Explica el cambio de atribución.")
    with store.tx() as c:
        row, current, _ = _context(c, delivery_id)
        if proposal_id != row["proposal_id"] or revision != current:
            raise DarwinError("conflict", "Review the current attribution.", "Revisa la atribución actual.")
        prior = c.execute("SELECT * FROM attribution_changes WHERE delivery_id=? ORDER BY id DESC LIMIT 1",
                          (delivery_id,)).fetchone()
        scope = row["implementation"]
        signature = json.dumps(_reference(row), separators=(",", ":"))
        if action == "retirar" and scope in ("integrada", "parcial", "sin_implementar"):
            replacement = "sustituida"
        elif action == "restaurar" and scope == "sustituida" and prior and prior["action"] == "retirar":
            # Never transfer a full implementation claim onto a different reference.
            replacement = prior["before_scope"]
            if replacement == "integrada" and prior["reference"] != signature:
                replacement = "parcial"
        else:
            raise DarwinError("conflict", "This attribution cannot be changed.", "Revisa la entrega actual.")
        removed = _import_link(store, c, row, action, prior, signature, by, note, unlink_task)
        store._write_state(c, "deliveries", delivery_id, "implementation", scope, replacement, by, note)
        store._write_state(c, "deliveries", delivery_id, "verification", row["verification"], "recomprobar", by, note)
        event = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("INSERT INTO attribution_changes(delivery_id,proposal_id,action,before_scope,reference,history_id,note,at,removed_link) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (delivery_id, proposal_id, action, scope, signature, event, note, time.time(), removed))
        return {"delivery_id": delivery_id, "proposal_id": proposal_id, "implementation": replacement,
                "verification": "recomprobar", "check_revision": _context(c, delivery_id)[1]}


def describe(store, delivery):
    history = delivery["history"]
    last = max((h["id"] for h in history), default=0)
    # A -> B -> A is still a new reference, even though its visible hash is the same.
    changed = max((h["id"] for h in history if h["field"] in ("repo", "commit_sha", "agora_task", "target")
                   or h["by"] == "receipt"), default=0)
    checks = store.q("SELECT * FROM delivery_checks WHERE delivery_id=? ORDER BY id DESC", (delivery["id"],))
    changes = store.q("SELECT proposal_id,action,note,at,history_id,before_scope FROM attribution_changes "
                      "WHERE delivery_id=? ORDER BY id DESC", (delivery["id"],))
    if changes:
        changed = max(changed, changes[0]["history_id"])
    sharing = _sharing(store.q, delivery)
    for check in checks:
        check["previous_reference"] = check["history_id"] < changed
    return {"check_revision": _version(delivery, last, sharing), "checks": checks,
            "shared_receipts": sharing, "attributions": changes, "unlinkable_task": _tracker_candidate(store.one, delivery)}


def record(store, *, delivery_id, revision, scenario, observed, environment, result, evidence_ref, by, proposal_id=None):
    data = (scenario.strip(), observed.strip(), environment, result, evidence_ref.strip())
    if not data[0] or not data[1] or result not in ("correcta", "fallida", "bloqueada") or environment not in ("aislado", "habitual"):
        raise DarwinError("invalid", "Describe the test and the observed result.", "Describe la prueba y el resultado observado.")
    with store.tx() as c:
        row, current, sharing = _context(c, delivery_id)
        if proposal_id is not None and proposal_id != row["proposal_id"]:
            raise DarwinError("conflict", "Wrong proposal for this delivery.", "Revisa la propuesta de esta entrega.")
        prior = c.execute("SELECT * FROM delivery_checks WHERE delivery_id=? AND revision=?",
                          (delivery_id, revision)).fetchone()
        if prior and prior["by"] == by and tuple(prior[k] for k in _INPUT) == data:
            return {"check_id": prior["id"], "existing": True, "delivery_id": delivery_id,
                    "verification": row["verification"], "check_revision": current}
        if prior or revision != current:
            raise DarwinError("conflict", "This delivery changed. Review it before resubmitting.",
                              "La entrega ha cambiado. Revisa la versión actual antes de volver a guardar.")
        if sharing and proposal_id is None:
            raise DarwinError("conflict", "Shared task. Confirm proposal_id from this delivery.",
                              "Tarea compartida. Confirma la propuesta que has probado.")
        if row["implementation"] not in ("integrada", "parcial"):
            raise DarwinError("conflict", "Only an integrated or partial delivery can be tested.",
                              "Elige una entrega integrada o parcial.")
        status = "probada" if result == "correcta" else "recomprobar"
        # Write even repeated passes: each run has evidence and advances the revision.
        store._write_state(c, "deliveries", delivery_id, "verification", row["verification"], status, by,
                           f"{result} · {environment} · {data[0]} — {data[1]}"[:1000])
        event = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        check = c.execute(
            "INSERT INTO delivery_checks(delivery_id,revision,history_id,repo,commit_sha,agora_task,target,"
            "scenario,observed,environment,result,evidence_ref,at,by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (delivery_id, revision, event, row["repo"], row["commit_sha"], row["agora_task"], row["target"],
             *data, time.time(), by)).lastrowid
        return {"check_id": check, "existing": False, "delivery_id": delivery_id, "verification": status,
                "check_revision": _version({**dict(row), "verification": status}, event, sharing)}
