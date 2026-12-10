"""Evidence-backed hypotheses stored as native Darwin ideas."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from time import monotonic, time
from typing import Annotated, Generic, Iterator, Literal, TypeVar
from urllib.parse import quote

from pydantic import BaseModel, Field

from .errors import DarwinError
from .hoard_link import fam_open, family
from .store import Store

Text = Annotated[str, Field(min_length=1)]


class Ref(BaseModel):
    uri: Text
    locator: str | None = None
    revision: Text


class Quote(BaseModel):
    source: Ref
    excerpt: Text


class Claim(BaseModel):
    claim: Text
    evidence: list[Quote] = Field(min_length=1)


class Scope(BaseModel):
    sphere: Text
    project: str | None = None
    world: str | None = None


Payload = TypeVar("Payload", bound=BaseModel)


class Envelope(BaseModel, Generic[Payload]):
    v: Literal[1]
    request_id: Text
    flow_id: Text
    origin: Ref
    scope: Scope
    project: Ref
    payload: Payload


EvidenceArgs = Envelope[Claim]


class Verdict(BaseModel):
    hypothesis: Ref
    verdict: Text
    proof: Quote


VerdictArgs = Envelope[Verdict]


class SendArgs(BaseModel):
    idea_id: int
    case: Ref
    project: Ref | None = None
    scope: Scope | None = None


class ReceiptArgs(BaseModel):
    request_id: Text


class DraftArgs(Claim):
    source_id: int | None = None


class IdeaArgs(BaseModel):
    idea_id: int


class VariantArgs(IdeaArgs):
    claim: Text


class RevisionArgs(Claim):
    idea_id: int
    from_step_id: int | None = None


class CompareRevisionArgs(IdeaArgs):
    against_idea_id: int | None = None
    include_earlier: bool = False


class DiscoveryLinkArgs(IdeaArgs):
    source_id: int | None


class WorkingNoteArgs(IdeaArgs):
    working_note: str


class AddStepArgs(IdeaArgs):
    title: Text


class StepArgs(IdeaArgs):
    step_id: int


class EditStepArgs(StepArgs):
    title: Text
    outcome: str | None = None
    quote_index: int | None = None


class StepStateArgs(StepArgs):
    done: bool


class PreviousCasesArgs(IdeaArgs):
    include_earlier: bool = False


class SavedCaseArgs(IdeaArgs):
    request_id: Text


class ListArgs(BaseModel):
    source_id: int | None = None


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: object) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _ref(idea_id: int, revision: str) -> dict:
    return {"uri": f"hoard://darwin/idea/{idea_id}", "revision": revision}


def _item(row: dict) -> dict:
    return {"idea_id": row["idea_id"], "source_id": row["source_id"],
            "ref": _ref(row["idea_id"], row["revision"]), "deliveries": json.loads(row["deliveries"]),
            "verdicts": json.loads(row["verdicts"]), "working_note": row["working_note"], **json.loads(row["data"])}


_SELECT = ("SELECT h.idea_id, h.revision, h.data, i.source_id, COALESCE(n.text, '') AS working_note, "
           "(SELECT json_group_array(json_object('case', json(d.target), 'receipt', json(d.response))) "
           "FROM hypothesis_dispatches d WHERE d.idea_id=h.idea_id) AS deliveries, "
           "(SELECT json_group_array(json(v.data)) FROM hypothesis_verdicts v WHERE v.idea_id=h.idea_id) AS verdicts "
           "FROM hypotheses h JOIN ideas i ON i.id=h.idea_id LEFT JOIN hypothesis_notes n ON n.idea_id=h.idea_id")


def get(store: Store, idea_id: int) -> dict:
    row = store.one(_SELECT + " WHERE h.idea_id=?", (idea_id,))
    if row is None:
        raise DarwinError("not_found", "No such hypothesis.", status=404)
    return _item(row)


def listing(store: Store, source_id: int | None = None) -> dict:
    rows = (store.q(_SELECT + " ORDER BY h.idea_id DESC") if source_id is None
            else store.q(_SELECT + " WHERE i.source_id=? ORDER BY h.idea_id DESC", (source_id,)))
    return {"items": [_item(row) for row in rows]}


def index(store: Store) -> dict:
    return {"items": store.q(
        """
        SELECT h.idea_id, i.title AS claim, i.source_id, s.title AS discovery_title,
          previous.title AS previous_claim, json_extract(h.data, '$.derivation') AS derivation,
          EXISTS(SELECT 1 FROM hypothesis_notes n WHERE n.idea_id=h.idea_id) AS has_note,
          (SELECT COUNT(*) FROM hypothesis_steps step WHERE step.idea_id=h.idea_id AND NOT step.done) AS pending_steps,
          EXISTS(SELECT 1 FROM hypothesis_dispatches d WHERE d.idea_id=h.idea_id
            AND json_extract(d.response, '$.status')='done') AS sent,
          EXISTS(SELECT 1 FROM hypothesis_dispatches d WHERE d.idea_id=h.idea_id
            AND json_extract(d.response, '$.status')<>'done') AS incomplete,
          EXISTS(SELECT 1 FROM hypothesis_verdicts v WHERE v.idea_id=h.idea_id) AS verdict,
          EXISTS(
            SELECT 1 FROM hypothesis_dispatches d WHERE d.idea_id=h.idea_id
            AND json_extract(d.response, '$.status')='done'
            AND NOT EXISTS (
              SELECT 1 FROM hypothesis_verdicts v WHERE v.idea_id=h.idea_id
              AND json_extract(v.data, '$.origin.uri')=json_extract(d.response, '$.result.uri')
            )
          ) AS waiting
        FROM hypotheses h JOIN ideas i ON i.id=h.idea_id
        LEFT JOIN sources s ON s.id=i.source_id
        LEFT JOIN ideas previous ON previous.id=CAST(substr(json_extract(h.data, '$.derived_from.uri'),
                                                            length('hoard://darwin/idea/') + 1) AS INTEGER)
        ORDER BY h.idea_id DESC
        """
    )}


def comparison(store: Store, idea_id: int) -> dict:
    item = get(store, idea_id)
    rows = store.q(
        """
        WITH citation AS (
          SELECT json_extract(value, '$.source.uri') AS uri,
                 json_extract(value, '$.source.locator') AS locator,
                 json_extract(value, '$.source.revision') AS revision
          FROM json_each(?)
        )
        SELECT h.idea_id, h.revision, i.title AS claim, json_group_array(json(q.value)) AS shared,
          (SELECT json_group_array(json(v.data)) FROM hypothesis_verdicts v WHERE v.idea_id=h.idea_id) AS verdicts,
          json_extract(h.data, '$.origin') AS origin
        FROM hypotheses h JOIN ideas i ON i.id=h.idea_id JOIN json_each(h.data, '$.evidence') q
        WHERE h.idea_id<>? AND EXISTS (
          SELECT 1 FROM citation c WHERE c.uri=json_extract(q.value, '$.source.uri')
          AND c.locator IS json_extract(q.value, '$.source.locator')
          AND c.revision=json_extract(q.value, '$.source.revision')
        )
        GROUP BY h.idea_id ORDER BY h.idea_id
        """,
        (_json(item["evidence"]), idea_id),
    )
    return {
        "items": [{"idea_id": row["idea_id"], "ref": _ref(row["idea_id"], row["revision"]),
                   "claim": row["claim"], "shared": json.loads(row["shared"]),
                   "verdicts": json.loads(row["verdicts"]), "origin": json.loads(row["origin"]) if row["origin"] else None}
                  for row in rows],
        "saved_cases": _saved_cases(store, idea_id),
    }


def _saved_cases(store: Store, idea_id: int) -> list[dict]:
    confirmed = store.q(
        "SELECT d.request_id, d.target FROM hypothesis_dispatches d JOIN hypothesis_dispatch_inputs i USING(request_id) "
        "WHERE d.idea_id=? AND json_extract(d.response, '$.status')='done' ORDER BY d.rowid DESC",
        (idea_id,),
    )
    return [{"request_id": row["request_id"], "case": json.loads(row["target"])} for row in confirmed]


def _write(store: Store, connection, key: str, source_id: int | None, data: dict) -> tuple[int, str]:
    revision = _digest(data)
    idea_id = store.write_idea(connection, key=key, source_id=source_id, title=data["claim"], now=time())
    connection.execute("INSERT OR IGNORE INTO hypotheses(idea_id, revision, data) VALUES (?,?,?)",
                       (idea_id, revision, _json(data)))
    return idea_id, revision


def draft(store: Store, args: DraftArgs) -> dict:
    data = args.model_dump(exclude={"source_id"}, exclude_none=True)
    key = f"hypothesis-draft:{args.source_id}:{_digest(data)}"
    with store.tx() as connection:
        if args.source_id is not None and not connection.execute(
            "SELECT id FROM sources WHERE id=?", (args.source_id,),
        ).fetchone():
            raise DarwinError("not_found", "No such discovery.", status=404)
        idea_id, _ = _write(store, connection, key, args.source_id, data)
    return get(store, idea_id)


def _derive(store: Store, parent: dict, data: dict, kind: str) -> dict:
    context = {key: parent[key] for key in ("flow_id", "scope", "project") if key in parent}
    data = {**data, "derived_from": parent["ref"], **context}
    key = f"hypothesis-{kind}:{parent['idea_id']}:{_digest(data)}"
    with store.tx() as connection:
        idea_id, _ = _write(store, connection, key, parent["source_id"], data)
    return get(store, idea_id)


def variant(store: Store, args: VariantArgs) -> dict:
    parent = get(store, args.idea_id)
    return _derive(store, parent, {"claim": args.claim, "evidence": parent["evidence"]}, "variant")


def revise(store: Store, args: RevisionArgs) -> dict:
    parent = get(store, args.idea_id)
    data = args.model_dump(exclude={"idea_id", "from_step_id"}, exclude_none=True)
    if args.from_step_id is not None:
        step = store.one("SELECT id, title, outcome, quote_index FROM hypothesis_steps WHERE idea_id=? AND id=?",
                         (args.idea_id, args.from_step_id))
        if step is None:
            raise DarwinError("not_found", "No such step on this hypothesis.")
        source_step = {key: step[key] for key in ("id", "title", "outcome")}
        if step["quote_index"] is not None:
            source_step["evidence"] = parent["evidence"][step["quote_index"]]
        data["source_step"] = source_step
    return _derive(store, parent, {**data, "derivation": "revision"}, "revision")


def preceding_revision(store: Store, item: dict) -> dict:
    if item.get("derivation") != "revision" or not item.get("derived_from"):
        raise DarwinError("not_found", "This hypothesis has no preceding revision.", status=404)
    previous_id = int(item["derived_from"]["uri"].rsplit("/", 1)[1])
    return get(store, previous_id)


def _earlier_revisions(store: Store, item: dict) -> Iterator[dict]:
    while item.get("derivation") == "revision":
        item = preceding_revision(store, item)
        yield item


def revision_comparison(store: Store, args: CompareRevisionArgs) -> dict:
    current = get(store, args.idea_id)
    previous = (preceding_revision(store, current) if args.against_idea_id is None
                else get(store, args.against_idea_id))
    before = {_json(passage): passage for passage in previous["evidence"]}
    after = {_json(passage): passage for passage in current["evidence"]}
    columns = ("idea_id", "claim", "ref", "source_step")
    changes = {
        "previous": {key: previous[key] for key in columns if key in previous},
        "current": {key: current[key] for key in columns if key in current},
        "added": [passage for key, passage in after.items() if key not in before],
        "removed": [passage for key, passage in before.items() if key not in after],
        "kept": [passage for key, passage in after.items() if key in before],
    }
    if args.include_earlier:
        changes["earlier"] = [{key: item[key] for key in ("idea_id", "claim", "ref")}
                              for item in reversed(list(_earlier_revisions(store, current)))]
    return changes


def contrast_history(store: Store, idea_id: int) -> dict:
    current = get(store, idea_id)
    items = [current, *_earlier_revisions(store, current)]
    return {"items": [{key: item[key] for key in ("idea_id", "claim", "ref", "deliveries", "verdicts")}
                      for item in reversed(items)]}


def previous_cases(store: Store, args: PreviousCasesArgs) -> dict:
    current = get(store, args.idea_id)
    if not args.include_earlier:
        previous = preceding_revision(store, current)
        return {"items": _saved_cases(store, previous["idea_id"])}
    items = []
    for item in _earlier_revisions(store, current):
        origin = {key: item[key] for key in ("idea_id", "claim", "ref")}
        items.extend({**saved, "from_hypothesis": origin} for saved in _saved_cases(store, item["idea_id"]))
    return {"items": items}


def revisions(store: Store, idea_id: int) -> dict:
    parent = get(store, idea_id)["ref"]
    rows = store.q(
        "SELECT h.idea_id, h.revision, i.title AS claim FROM hypotheses h JOIN ideas i ON i.id=h.idea_id "
        "WHERE json_extract(h.data, '$.derivation')='revision' AND json_extract(h.data, '$.derived_from.uri')=? "
        "AND json_extract(h.data, '$.derived_from.revision')=? ORDER BY h.idea_id DESC",
        (parent["uri"], parent["revision"]),
    )
    return {"items": [{"idea_id": row["idea_id"], "claim": row["claim"], "ref": _ref(row["idea_id"], row["revision"])}
                      for row in rows]}


_STEP_COLUMNS = "id, title, done, outcome, quote_index"


def _step(row) -> dict:
    item = {**dict(row), "done": bool(row["done"])}
    if not item["outcome"]:
        del item["outcome"]
    if item["quote_index"] is None:
        del item["quote_index"]
    return item


def steps(store: Store, idea_id: int) -> dict:
    evidence = get(store, idea_id)["evidence"]
    rows = store.q(f"SELECT {_STEP_COLUMNS} FROM hypothesis_steps WHERE idea_id=? ORDER BY id", (idea_id,))
    items = [_step(row) for row in rows]
    for item in items:
        if "quote_index" in item:
            item["evidence"] = evidence[item["quote_index"]]
    return {"items": items}


def _step_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise DarwinError("invalid", "A step needs a title.")
    return title


def add_step(store: Store, args: AddStepArgs) -> dict:
    get(store, args.idea_id)
    title = _step_title(args.title)
    with store.tx() as connection:
        connection.execute("INSERT INTO hypothesis_steps(idea_id,title) VALUES (?,?) "
                           "ON CONFLICT(idea_id,title) DO NOTHING", (args.idea_id, title))
        row = connection.execute(f"SELECT {_STEP_COLUMNS} FROM hypothesis_steps WHERE idea_id=? AND title=?",
                                 (args.idea_id, title)).fetchone()
    return _step(row)


def edit_step(store: Store, args: EditStepArgs) -> dict:
    title = _step_title(args.title)
    update_quote = "quote_index" in args.model_fields_set
    if args.quote_index is not None and not 0 <= args.quote_index < len(get(store, args.idea_id)["evidence"]):
        raise DarwinError("not_found", "No such passage on this hypothesis.")
    with store.tx() as connection:
        try:
            row = connection.execute(
                "UPDATE hypothesis_steps SET title=?, outcome=COALESCE(?, outcome), "
                "quote_index=CASE WHEN ? THEN ? ELSE quote_index END "
                f"WHERE idea_id=? AND id=? RETURNING {_STEP_COLUMNS}",
                (title, args.outcome, update_quote, args.quote_index, args.idea_id, args.step_id),
            ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise DarwinError("conflict", "A step already has this title.") from exc
        if row is None:
            raise DarwinError("not_found", "No such step on this hypothesis.", status=404)
    return _step(row)


def set_step_state(store: Store, args: StepStateArgs) -> dict:
    with store.tx() as connection:
        row = connection.execute(
            f"UPDATE hypothesis_steps SET done=? WHERE idea_id=? AND id=? RETURNING {_STEP_COLUMNS}",
            (args.done, args.idea_id, args.step_id),
        ).fetchone()
        if row is None:
            raise DarwinError("not_found", "No such step on this hypothesis.", status=404)
    return _step(row)


def save_working_note(store: Store, args: WorkingNoteArgs) -> dict:
    note = args.working_note if args.working_note.strip() else ""
    with store.tx() as connection:
        if not connection.execute("SELECT idea_id FROM hypotheses WHERE idea_id=?", (args.idea_id,)).fetchone():
            raise DarwinError("not_found", "No such hypothesis.", status=404)
        if note:
            connection.execute("INSERT INTO hypothesis_notes(idea_id,text) VALUES (?,?) "
                               "ON CONFLICT(idea_id) DO UPDATE SET text=excluded.text", (args.idea_id, note))
        else:
            connection.execute("DELETE FROM hypothesis_notes WHERE idea_id=?", (args.idea_id,))
    return {"idea_id": args.idea_id, "working_note": note}


def link_discovery(store: Store, args: DiscoveryLinkArgs) -> dict:
    with store.tx() as connection:
        if not connection.execute("SELECT idea_id FROM hypotheses WHERE idea_id=?", (args.idea_id,)).fetchone():
            raise DarwinError("not_found", "No such hypothesis.", status=404)
        if args.source_id is not None and not connection.execute(
            "SELECT id FROM sources WHERE id=?", (args.source_id,),
        ).fetchone():
            raise DarwinError("not_found", "No such discovery.", status=404)
        connection.execute("UPDATE ideas SET source_id=?, updated=? WHERE id=? AND source_id IS NOT ?",
                           (args.source_id, time(), args.idea_id, args.source_id))
    return get(store, args.idea_id)


def _failed(request_id: str, code: str, *, retryable: bool = False) -> dict:
    return {"status": "failed", "request_id": request_id, "code": code, "retryable": retryable}


def _receipt(store: Store, args: Envelope, operation: str, apply) -> dict:
    data = args.model_dump(exclude_none=True)
    digest = _digest({"operation": operation, "input": data})
    with store.tx() as connection:
        previous = connection.execute(
            "SELECT digest, response FROM hypothesis_receipts WHERE request_id=?", (args.request_id,),
        ).fetchone()
        if previous:
            return (json.loads(previous["response"]) if previous["digest"] == digest
                    else _failed(args.request_id, "request_mismatch"))
        result = apply(connection, data)
        if result.get("status") == "failed":
            return result
        response = {"status": "done", "request_id": args.request_id, "result": result, "outputs": [], "details": {}}
        connection.execute("INSERT INTO hypothesis_receipts(request_id, digest, response) VALUES (?,?,?)",
                           (args.request_id, digest, _json(response)))
        return response


def receive(store: Store, args: EvidenceArgs) -> dict:
    def apply(connection, data):
        context = {key: data[key] for key in ("flow_id", "origin", "scope", "project")}
        idea_id, revision = _write(store, connection, f"hypothesis-received:{args.request_id}",
                                   None, {**data["payload"], **context})
        return _ref(idea_id, revision)

    return _receipt(store, args, "discovery_from_evidence", apply)


def receipt(store: Store, request_id: str) -> dict:
    row = store.one("SELECT response FROM hypothesis_receipts WHERE request_id=?", (request_id,))
    return json.loads(row["response"]) if row else {"status": "missing", "request_id": request_id}


def _family_result(app: str, operation: str, arguments: dict, timeout: float = 15.0) -> dict | None:
    response = family.call(app, operation, arguments, timeout=timeout)
    result = response.get("result") if response.get("ok") else None
    return result if isinstance(result, dict) else None


def _request_coase(operation: str, arguments: dict, request_id: str) -> dict:
    result = _family_result("coase", operation, arguments)
    if isinstance(result, dict) and result.get("request_id") == request_id:
        status = result.get("status")
        if status == "done":
            try:
                ref = Ref.model_validate(result.get("result"))
            except ValueError:
                return _failed(request_id, "missing_destination_reference", retryable=True)
            result = {**result, "result": ref.model_dump(exclude_none=True)}
        if status in ("done", "pending", "failed", "missing"):
            return result
    return _failed(request_id, "destination_unavailable", retryable=True)


def send(store: Store, args: SendArgs) -> dict:
    item = get(store, args.idea_id)
    project = args.project.model_dump(exclude_none=True) if args.project else item.get("project")
    if not project:
        raise DarwinError("invalid", "An Atlas project and its revision are needed for this handoff.")
    scope = args.scope.model_dump(exclude_none=True) if args.scope else item.get("scope", {"sphere": "personal"})
    target = args.case.model_dump(exclude_none=True)
    envelope = {"v": 1, "origin": item["ref"], "scope": scope, "project": project,
                "payload": {"case": target, "claim": item["claim"], "evidence": item["evidence"]}}
    request_id = "darwin-e03-" + _digest(envelope)
    envelope.update(request_id=request_id, flow_id=item.get("flow_id", request_id))
    with store.tx() as connection:
        initial = {"status": "unconfirmed", "request_id": request_id}
        inserted = connection.execute(
            "INSERT OR IGNORE INTO hypothesis_dispatches(request_id, idea_id, target, response) VALUES (?,?,?,?)",
            (request_id, args.idea_id, _json(target), _json(initial)),
        ).rowcount
        connection.execute("INSERT OR IGNORE INTO hypothesis_dispatch_inputs(request_id, envelope) VALUES (?,?)",
                           (request_id, _json(envelope)))
    if not inserted:
        return resume(store, request_id)
    return _save_response(store, request_id, _request_coase("case_attach_hypothesis", envelope, request_id))


def send_to_saved_case(store: Store, args: SavedCaseArgs) -> dict:
    row = store.one(
        "SELECT i.envelope FROM hypothesis_dispatches d JOIN hypothesis_dispatch_inputs i USING(request_id) "
        "WHERE d.request_id=? AND json_extract(d.response, '$.status')='done'",
        (args.request_id,),
    )
    if not row:
        raise DarwinError("not_found", "No confirmed hypothesis delivery with saved case context.", status=404)
    envelope = json.loads(row["envelope"])
    return send(store, SendArgs(idea_id=args.idea_id, case=envelope["payload"]["case"],
                               project=envelope["project"], scope=envelope["scope"]))


def resume(store: Store, request_id: str) -> dict:
    row = store.one(
        "SELECT d.response, i.envelope FROM hypothesis_dispatches d "
        "LEFT JOIN hypothesis_dispatch_inputs i USING(request_id) WHERE d.request_id=?",
        (request_id,),
    )
    if not row:
        raise DarwinError("not_found", "No such hypothesis delivery.", status=404)
    previous = json.loads(row["response"])
    if previous["status"] == "done":
        return previous
    result = _request_coase("family_delivery_get", {"request_id": request_id}, request_id)
    if result["status"] == "missing":
        result = (_request_coase("case_attach_hypothesis", json.loads(row["envelope"]), request_id)
                  if row["envelope"] else _failed(request_id, "original_request_unavailable", retryable=True))
    return _save_response(store, request_id, result)


def _save_response(store: Store, request_id: str, result: dict) -> dict:
    with store.tx() as connection:
        connection.execute("UPDATE hypothesis_dispatches SET response=? WHERE request_id=? "
                           "AND json_extract(response, '$.status') <> 'done'", (_json(result), request_id))
        saved = connection.execute("SELECT response FROM hypothesis_dispatches WHERE request_id=?", (request_id,)).fetchone()
        return json.loads(saved["response"])


def record_verdict(store: Store, args: VerdictArgs) -> dict:
    def apply(connection, data):
        target = args.payload.hypothesis
        parsed = fam_open.parse(target.uri)
        if not parsed or (parsed["app"], parsed["kind"]) != ("darwin", "idea"):
            return _failed(args.request_id, "hypothesis_not_found")
        row = connection.execute(
            "SELECT idea_id, revision FROM hypotheses WHERE idea_id=CAST(? AS INTEGER)", (parsed["id"],),
        ).fetchone()
        if row is None or parsed["id"] != str(row["idea_id"]):
            return _failed(args.request_id, "hypothesis_not_found")
        if row["revision"] != target.revision:
            return _failed(args.request_id, "revision_unavailable")
        verdict = {"origin": data["origin"], **data["payload"]}
        connection.execute("INSERT INTO hypothesis_verdicts(request_id, idea_id, data) VALUES (?,?,?)",
                           (args.request_id, row["idea_id"], _json(verdict)))
        return _ref(row["idea_id"], row["revision"])

    return _receipt(store, args, "hypothesis_verdict_from_case", apply)


def case_choices() -> dict:
    response = _family_result("coase", "coase_cases", {}, timeout=8.0)
    if response is None:
        raise DarwinError("unavailable", "The case list could not be loaded.", status=503)
    choices = []
    for case in response.get("cases", []):
        case_id = case["id"]
        revision = (case.get("updated_at") or case.get("created_at")
                    or hashlib.sha256(json.dumps(case, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
        choices.append({"name": case.get("name") or case_id, "as_of": case.get("as_of") or "",
                        "ref": {"uri": f"hoard://coase/case/{quote(case_id, safe='')}", "revision": revision}})
    return {"items": choices}


def project_choices() -> dict:
    response = _family_result("atlas", "atlas_projects", {}, timeout=8.0)
    if response is None or response.get("ok") is False:
        raise DarwinError("unavailable", "The project list could not be loaded.", status=503)
    return {"items": [
        {"name": project["name"], "sphere": project["sphere"], "project_id": project["id"],
         "ref": {"uri": f"hoard://atlas/project/{quote(project['id'], safe='')}", "revision": str(project["created"])}}
        for project in response.get("projects", [])
    ]}


def _proof(verdict: dict, evidence: dict, sources: dict, deadline: float) -> dict | None:
    excerpt = verdict.get("quote", "")
    if not verdict.get("quote_verified") or not excerpt:
        return None
    pattern = re.compile(r"\s+".join(re.escape(word) for word in excerpt.split()), re.IGNORECASE)
    for source_id in verdict.get("evidence_ids", []):
        if evidence.get(source_id, {}).get("kind") != "source":
            continue
        if source_id not in sources:
            remaining = deadline - monotonic()
            if remaining <= 0:
                continue
            sources[source_id] = _family_result("coase", "coase_source", {"source_id": source_id}, timeout=remaining)
        source = sources[source_id]
        if not source or not source.get("sha256") or not isinstance(source.get("text"), str):
            continue
        matched = pattern.search(source["text"])
        if matched and matched.group():
            return {"source": {"uri": f"hoard://coase/source/{quote(source_id, safe='')}",
                               "locator": f"chars:{matched.start()}-{matched.end()}",
                               "revision": source["sha256"]},
                    "excerpt": matched.group()}
    return None


def _delivery_for_review(store: Store, request_id: str) -> dict:
    row = store.one("SELECT request_id, idea_id, target, response FROM hypothesis_dispatches WHERE request_id=?", (request_id,))
    if row is None:
        raise DarwinError("not_found", "No such hypothesis delivery.", status=404)
    return row


def case_review(store: Store, request_id: str) -> dict:
    row = _delivery_for_review(store, request_id)
    if json.loads(row["response"])["status"] != "done":
        return {"status": "awaiting"}
    return _review_deliveries(store, json.loads(row["target"])["uri"], [row])[0]


def case_reviews(store: Store, request_id: str) -> dict:
    target = json.loads(_delivery_for_review(store, request_id)["target"])["uri"]
    rows = store.q(
        "SELECT request_id, idea_id, response FROM hypothesis_dispatches "
        "WHERE json_extract(target, '$.uri')=? AND json_extract(response, '$.status')='done' ORDER BY idea_id",
        (target,),
    )
    reviews = _review_deliveries(store, target, rows)
    return {"items": [{"idea_id": row["idea_id"], "request_id": row["request_id"], **review}
                      for row, review in zip(rows, reviews)]}


def _review_deliveries(store: Store, target: str, rows: list[dict]) -> list[dict]:
    case = fam_open.parse(target)
    assessment = _family_result("coase", "coase_hypotheses_list", {"case_id": case["id"]}, timeout=10.0) if case and rows else None
    if assessment is None:
        return [{"status": "unavailable"} for row in rows]
    remote_items = {item["id"]: item for item in assessment.get("hypotheses", [])}
    evidence = assessment.get("evidence_index", {})
    sources = {}
    deadline = monotonic() + 8.0
    results = []
    writes = []
    for row in rows:
        origin = json.loads(row["response"])["result"]
        hypothesis = fam_open.parse(origin["uri"])
        if not hypothesis:
            results.append({"status": "unavailable"})
            continue
        remote = remote_items.get(hypothesis["id"], {})
        verdict = remote.get("verdict")
        if not verdict:
            results.append({"status": "awaiting"})
            continue
        stale = bool(remote.get("stale"))
        review = {"origin": {**origin, "revision": remote.get("updated_at") or origin["revision"]},
                  "verdict": verdict["verdict"], "rationale": verdict.get("rationale", ""),
                  "assessment_revision": str(verdict["revision"]), "stale": stale,
                  "proof": None if stale else _proof(verdict, evidence, sources, deadline)}
        key = "case-review:" + _digest([row["request_id"], verdict["id"], verdict["revision"]])
        writes.append((key, row["idea_id"], _json(review)))
        results.append({"status": "received", "verdict": review})
    if writes:
        with store.tx() as connection:
            connection.executemany("INSERT INTO hypothesis_verdicts(request_id, idea_id, data) VALUES (?,?,?) "
                                   "ON CONFLICT(request_id) DO UPDATE SET data=excluded.data", writes)
    return results
