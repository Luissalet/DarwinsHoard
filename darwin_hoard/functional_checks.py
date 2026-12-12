"""Functional evidence tied to the exact delivery the reviewer saw."""
from __future__ import annotations

import hashlib
import json
import time

from .errors import DarwinError

_IDENTITY = ("id", "source_id", "proposal_id", "target", "repo", "commit_sha", "agora_space", "agora_task",
             "implementation", "verification")
_INPUT = ("scenario", "observed", "environment", "result", "evidence_ref")


def _version(row, history_id):
    values = [row[k] for k in _IDENTITY] + [history_id]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def describe(store, delivery):
    history = delivery["history"]
    last = max((h["id"] for h in history), default=0)
    # A -> B -> A is still a new reference, even though its visible hash is the same.
    changed = max((h["id"] for h in history if h["field"] in ("repo", "commit_sha", "agora_task", "target")
                   or h["by"] == "receipt"), default=0)
    checks = store.q("SELECT * FROM delivery_checks WHERE delivery_id=? ORDER BY id DESC", (delivery["id"],))
    for check in checks:
        check["previous_reference"] = check["history_id"] < changed
    return {"check_revision": _version(delivery, last), "checks": checks}


def record(store, *, delivery_id, revision, scenario, observed, environment, result, evidence_ref, by):
    data = (scenario.strip(), observed.strip(), environment, result, evidence_ref.strip())
    if not data[0] or not data[1] or result not in ("correcta", "fallida", "bloqueada") or environment not in ("aislado", "habitual"):
        raise DarwinError("invalid", "Describe the test and the observed result.", "Describe la prueba y el resultado observado.")
    with store.tx() as c:
        row = c.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()
        if row is None:
            raise DarwinError("not_found", "No such delivery.")
        prior = c.execute("SELECT * FROM delivery_checks WHERE delivery_id=? AND revision=?",
                          (delivery_id, revision)).fetchone()
        last = c.execute("SELECT COALESCE(MAX(id),0) FROM history WHERE entity='deliveries' AND entity_id=?",
                         (delivery_id,)).fetchone()[0]
        if prior and prior["by"] == by and tuple(prior[k] for k in _INPUT) == data:
            return {"check_id": prior["id"], "existing": True, "delivery_id": delivery_id,
                    "verification": row["verification"], "check_revision": _version(row, last)}
        if prior or revision != _version(row, last):
            raise DarwinError("conflict", "This delivery changed. Review it before resubmitting.",
                              "La entrega ha cambiado. Revisa la versión actual antes de volver a guardar.")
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
                "check_revision": _version({**dict(row), "verification": status}, event)}
