"""Send Darwin proposals and hypothesis steps to the Agora."""

from __future__ import annotations

import re
import time
from urllib.parse import urlencode

from . import hypotheses
from .brief import _markdown_ref
from .debate import SPACE, Fetch
from .errors import DarwinError
from .store import Store


def _request(hub: str, headers: dict, fetch: Fetch, path: str, payload: dict | None = None) -> dict:
    if payload is None:
        status, response, reason = fetch(hub + path, method="GET", timeout=10.0, headers=headers)
    else:
        status, response, reason = fetch(hub + path, payload, method="POST", timeout=15.0, headers=headers)
    if status != 200 or not isinstance(response, dict) or not response.get("ok"):
        error = response.get("error") if isinstance(response, dict) else reason
        raise DarwinError("unavailable", error or "The Agora could not open the task.")
    return response


def _task(hub: str, headers: dict, fetch: Fetch, task_id: int, space: str) -> dict:
    response = _request(hub, headers, fetch, f"/api/agora/tasks/{task_id}?{urlencode({'space_id': space})}")
    return response["task"]


def _reserve_space(store: Store, proposal: dict, hub: str, headers: dict, fetch: Fetch) -> str:
    declared = proposal.get("declared") or {}
    if declared.get("handoff_space"):
        return declared["handoff_space"]
    directory = _request(hub, headers, fetch, "/api/agora/spaces")
    target = proposal.get("target")
    space = next((row["id"] for row in directory["spaces"] if row["id"] == target), SPACE)
    # Reserve the route before sending so a timeout can be retried in the same space.
    with store.tx() as c:
        c.execute(
            "UPDATE proposals SET declared=json_set(COALESCE(declared, '{}'), '$.handoff_space', ?) "
            "WHERE id=? AND json_extract(declared, '$.handoff_space') IS NULL",
            (space, proposal["id"]),
        )
        return c.execute(
            "SELECT json_extract(declared, '$.handoff_space') FROM proposals WHERE id=?", (proposal["id"],)
        ).fetchone()[0]


def _receipt(hub: str, space: str, task_id: int, thread_id: int, *, existing: bool) -> dict:
    return {"id": task_id, "space": space, "url": f"{hub}/?{urlencode({'space_id': space})}#agora-{thread_id}",
            "existing": existing}


def hypothesis_steps(store: Store, idea_id: int, hub: str) -> dict:
    result = hypotheses.steps(store, idea_id)
    tasks = store.q(
        "SELECT t.step_id, t.agora_task, t.agora_thread, t.agora_status FROM hypothesis_step_tasks t "
        "JOIN hypothesis_steps s ON s.id=t.step_id WHERE s.idea_id=?",
        (idea_id,),
    )
    receipts = {}
    for item in tasks:
        receipt = _receipt(hub, SPACE, item["agora_task"], item["agora_thread"], existing=True)
        if item["agora_status"]:
            receipt["status"] = item["agora_status"]
        receipts[item["step_id"]] = receipt
    for step in result["items"]:
        if step["id"] in receipts:
            step["task"] = receipts[step["id"]]
    return result


def create_hypothesis_step_task(store: Store, idea_id: int, step_id: int, hub: str, headers: dict, fetch: Fetch) -> dict:
    step = store.one(
        "SELECT s.title, t.agora_task, t.agora_thread FROM hypothesis_steps s "
        "LEFT JOIN hypothesis_step_tasks t ON t.step_id=s.id WHERE s.idea_id=? AND s.id=?",
        (idea_id, step_id),
    )
    if not step:
        raise DarwinError("not_found", "No such step on this hypothesis.", status=404)
    if step["agora_task"] is not None:
        return _receipt(hub, SPACE, step["agora_task"], step["agora_thread"], existing=True)

    item = hypotheses.get(store, idea_id)
    source = item["ref"]["uri"]
    citations = "\n".join("- " + _markdown_ref(passage["source"], "Revisión") for passage in item["evidence"])
    body = "\n\n".join((f"Hipótesis de Darwin: <{source}>", item["claim"], f"Próximo paso: {step['title']}",
                        "Pasajes citados:\n" + citations))
    response = _request(hub, headers, fetch, "/api/agora/task_add", {
        "agent": "darwin",
        "space_id": SPACE,
        "title": step["title"][:300],
        "body": body,
        "origin_ref": f"{source}#step:{step_id}",
        "kind": "research",
    })
    task = response["task"]
    with store.tx() as c:
        c.execute("INSERT INTO hypothesis_step_tasks(step_id,agora_task,agora_thread) VALUES (?,?,?) "
                  "ON CONFLICT(step_id) DO NOTHING", (step_id, task["id"], task["thread_id"]))
    return _receipt(hub, SPACE, task["id"], task["thread_id"], existing=bool(response.get("existing")))


def refresh_hypothesis_step_task(store: Store, idea_id: int, step_id: int, hub: str, headers: dict, fetch: Fetch) -> dict:
    linked = store.one(
        "SELECT t.agora_task, t.agora_thread FROM hypothesis_step_tasks t "
        "JOIN hypothesis_steps s ON s.id=t.step_id WHERE s.idea_id=? AND s.id=?",
        (idea_id, step_id),
    )
    if not linked:
        raise DarwinError("not_found", "No task is linked to this step.")
    task_id = linked["agora_task"]
    status = _task(hub, headers, fetch, task_id, SPACE).get("status")
    if not status:
        raise DarwinError("unavailable", "The Agora did not report a task status.")

    with store.tx() as c:
        if status == "done":
            # A later manual reopening stays in effect until a new closing transition.
            c.execute("UPDATE hypothesis_steps SET done=1 WHERE id=? AND "
                      "(SELECT agora_status FROM hypothesis_step_tasks WHERE step_id=?) IS NOT 'done'",
                      (step_id, step_id))
        c.execute("UPDATE hypothesis_step_tasks SET agora_status=? WHERE step_id=?", (status, step_id))
        done = c.execute("SELECT done FROM hypothesis_steps WHERE id=?", (step_id,)).fetchone()["done"]
    receipt = _receipt(hub, SPACE, task_id, linked["agora_thread"], existing=True)
    return {"task": {**receipt, "status": status}, "done": bool(done)}


def collect(store: Store, proposal_id: int, task_id: int, implementation: str, what: str,
            hub: str, headers: dict, fetch: Fetch) -> dict:
    """Collect a declared result only from the linked task. Tests remain a separate decision."""
    p = store.one("SELECT * FROM proposals WHERE id=?", (proposal_id,))
    if not p:
        raise DarwinError("not_found", "No such proposal.")
    if not p["target"] or not p["agora_space"] or p["agora_task"] != task_id:
        raise DarwinError("conflict", "This task is not linked to the proposal and app.")
    if not what.strip() or implementation not in ("integrada", "parcial"):
        raise DarwinError("invalid", "Specify the delivered change and its scope.")
    task = _task(hub, headers, fetch, task_id, p["agora_space"])
    if (task.get("id") != task_id or task.get("space_id") != p["agora_space"]
            or task.get("status") != "done"):
        raise DarwinError("conflict", "The linked task must be closed in its own space.")
    commits = task.get("commits")
    if not isinstance(commits, list) or not commits or not all(
            isinstance(sha, str) and re.fullmatch(r"[a-fA-F0-9]{7,64}", sha) for sha in commits):
        raise DarwinError("conflict", "The task has no usable commit list.")
    # Use the same key as the historical importer. A repeated collection cannot
    # author a second receipt or silently promote a previously partial delivery.
    key = f"{p['key']}@{commits[-1]}"
    did = store.upsert_delivery(
        key=key, linked_task=True, source_id=p["source_id"], target=p["target"], proposal_id=proposal_id,
        capability_key=p["capability_key"], repo=task.get("repo") or p["target"],
        commit_sha=commits[-1], implementation=implementation, verification="documentada",
        agora_space=p["agora_space"], agora_task=task_id,
        declared={"what": what.strip(), "commits": commits, "agora_status": "done"})
    return store.one("SELECT * FROM deliveries WHERE id=?", (did,))


def create(store: Store, proposal_id: int, hub: str, headers: dict, fetch: Fetch, *, with_status: bool = False) -> dict:
    proposal = store.one("SELECT * FROM proposals WHERE id=?", (proposal_id,))
    if not proposal:
        raise DarwinError("not_found", "No such proposal.")
    declared = proposal.get("declared") or {}
    if task_id := proposal.get("agora_task"):
        space = proposal.get("agora_space") or SPACE
        thread_id = declared.get("task_thread")
        task = {}
        if with_status or not thread_id:
            try:
                task = _task(hub, headers, fetch, task_id, space)
                thread_id = task.get("thread_id") or thread_id
            except DarwinError:
                if not thread_id:
                    raise
        receipt = _receipt(hub, space, task_id, thread_id, existing=True)
        if with_status:
            receipt["status"] = task.get("status")
        return receipt

    source = store.source(proposal["source_id"]) or {}
    title = source.get("title") or source.get("repo") or f"Propuesta #{proposal_id}"
    origin = f"hoard://darwin/proposal/{proposal_id}"
    space = _reserve_space(store, proposal, hub, headers, fetch)
    lines = [f"Propuesta de Darwin: {origin}"]
    for entry in (proposal.get("reason"), source.get("summary"), source.get("url")):
        if entry:
            lines.append(entry)
    response = _request(hub, headers, fetch, "/api/agora/task_add", {
        "agent": "darwin",
        "space_id": space,
        "title": title[:300],
        "body": "\n\n".join(lines),
        "origin_ref": origin,
        "kind": "feature",
    })
    task = response["task"]
    with store.tx() as c:
        c.execute(
            "UPDATE proposals SET declared=json_set(COALESCE(declared, '{}'), '$.task_thread', ?, "
            "'$.debate_space', COALESCE(json_extract(declared, '$.debate_space'), agora_space, ?)), "
            "agora_task=?, agora_space=?, updated=? WHERE id=?",
            (task["thread_id"], SPACE, task["id"], space, time.time(), proposal_id),
        )
    receipt = _receipt(hub, space, task["id"], task["thread_id"], existing=bool(response.get("existing")))
    if with_status:
        receipt["status"] = task.get("status")
    return receipt
