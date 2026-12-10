"""Publish Darwin records under the same addresses as the memory importer."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import quote

from . import hypotheses
from .canon import family_key
from .errors import DarwinError
from .hoard_link import fam_know, fam_open, family
from .mopple_shadow import SCOPE, _hits
from .store import Store


def publish(store: Store, source_id: int) -> dict:
    source = store.source(source_id)
    if not source:
        raise DarwinError("not_found", "No such discovery.")
    receipt = _remember(source)
    origin = (source["meta"] or {}).get("family_uri")
    if receipt["status"] == "published" and isinstance(origin, str) and origin and origin != receipt["uri"]:
        receipt["relation"] = _relate(receipt["uri"], origin)
    return receipt


def publish_hypothesis(store: Store, idea_id: int) -> dict:
    return _remember_hypothesis(hypotheses.get(store, idea_id))


def publish_revision_link(store: Store, idea_id: int) -> dict:
    current = hypotheses.get(store, idea_id)
    previous = hypotheses.preceding_revision(store, current)
    result = {"uri": current["ref"]["uri"], "previous": previous["ref"]}
    for item in (previous, current):
        if _remember_hypothesis(item)["status"] != "published":
            return {**result, "status": "queued"}
    return {**result, "status": _relate(result["uri"], previous["ref"]["uri"], "revises")}


def publish_hypothesis_case_link(store: Store, idea_id: int, request_id: str) -> dict:
    item = hypotheses.get(store, idea_id)
    case = next((delivery["case"] for delivery in item["deliveries"]
                 if delivery["receipt"]["request_id"] == request_id and delivery["receipt"]["status"] == "done"), None)
    if case is None:
        raise DarwinError("not_found", "No confirmed case delivery on this hypothesis.", status=404)
    result = {"uri": item["ref"]["uri"], "case": case}
    receipt = _remember_hypothesis(item)
    return {**result, "status": _relate(result["uri"], case["uri"]) if receipt["status"] == "published" else "queued"}


def _remember_hypothesis(item: dict) -> dict:
    meta = {"revision": item["ref"]["revision"], "citations": [quote["source"] for quote in item["evidence"]]}
    text = [item["claim"]]
    if source_step := item.get("source_step"):
        meta["source_step"] = source_step
        if source_step["outcome"]:
            text.append(source_step["outcome"])
    text.extend(passage["excerpt"] for passage in item["evidence"])
    if item.get("derived_from"):
        meta["derived_from"] = item["derived_from"]
    if item.get("origin"):
        meta["origin"] = item["origin"]
    if item["source_id"] is not None:
        meta["discovery_uri"] = f"hoard://darwin/source/{item['source_id']}"
    return _remember_item(
        {
            "uri": item["ref"]["uri"],
            "kind": "idea",
            "title": item["claim"],
            "text": "\n\n".join(text),
            "source": {"app": "darwin", "table": "ideas", "key": item["idea_id"]},
            "scope": item.get("scope", {"sphere": "personal"}),
            "meta": meta,
        },
        "Memory could not save the hypothesis.",
    )


def hypothesis_links(store: Store, idea_id: int) -> dict:
    item = hypotheses.get(store, idea_id)
    uri = item["ref"]["uri"]
    scope = item.get("scope", {"sphere": "personal"})
    answer = family.call("mopple", "mopple_around", {"uri": uri, "scope": scope, "depth": 1}, timeout=5.0)
    graph = answer.get("result") if answer.get("ok") else None
    if not isinstance(graph, dict) or graph.get("ok") is False:
        raise DarwinError("memory_unavailable", "Memory could not load linked items.", status=503)
    nodes = {node["uri"]: node for node in graph.get("nodes", [])}
    links = {}
    for edge in graph.get("edges", []):
        if edge["from_uri"] == uri:
            target, direction = edge["to_uri"], "outgoing"
        elif edge["to_uri"] == uri:
            target, direction = edge["from_uri"], "incoming"
        else:
            continue
        parsed = fam_open.parse(target)
        if target == uri or target not in nodes or not parsed or not parsed["id"]:
            continue
        links.setdefault(target, {"uri": parsed["uri"], "locator": parsed["locator"],
                                  "title": nodes[target].get("title") or target,
                                  "relation": edge["rel"], "direction": direction})
    return {"items": list(links.values())}


def publish_reference(store: Store, source_id: int, address: str) -> dict:
    source = store.source(source_id)
    if not source:
        raise DarwinError("not_found", "No such discovery.")
    references = (source["meta"] or {}).get("family_references", [])
    if not any(reference["address"] == address for reference in references):
        raise DarwinError("not_found", "No such reference on this discovery.")
    target = fam_open.parse(address)["uri"]
    receipt = _remember(source)
    uri = receipt["uri"]
    status = _relate(uri, target) if receipt["status"] == "published" else "source_queued"
    return {"uri": uri, "target": target, "status": status}


def _relate(uri: str, target: str, relation: str = "references") -> str:
    key = hashlib.sha256(f"{uri} {relation} {target}".encode()).hexdigest()
    result = fam_know.relate(uri, target, relation, idempotency_key=key, timeout_s=4)
    if result.get("ok"):
        return "linked"
    return "queued" if result.get("queued") else "failed"


def _remember(source: dict) -> dict:
    source_id = source["id"]
    uri = f"hoard://darwin/source/{source_id}"
    family_uri = (source["meta"] or {}).get("family_uri")
    item = {
        "uri": uri,
        "kind": "source",
        "title": source["title"] or source["repo"] or source["url"] or "Discovery",
        "text": "\n".join(filter(None, (source["summary"], source["url"], family_uri if isinstance(family_uri, str) else ""))),
        "source": {"app": "darwin", "table": "sources", "key": source_id},
        "scope": {"sphere": "personal"},
        "valid_from": datetime.fromtimestamp(source["first_seen"], tz=timezone.utc).isoformat(),
    }
    return _remember_item(item, "Memory could not save the discovery.")


def _remember_item(item: dict, error: str) -> dict:
    uri = item["uri"]
    version = hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
    result = fam_know.remember(item, idempotency_key=f"{uri}:{version}", timeout_s=4)
    if result.get("ok"):
        return {"uri": uri, "status": "published"}
    if result.get("queued"):
        return {"uri": uri, "status": "queued"}
    raise DarwinError("memory_unavailable", result.get("error") or error, status=503)

def search(store: Store, text: str, sphere: str = "") -> dict:
    text = text.strip()
    if not text:
        return {"items": [], "cached": False}

    scope = None if sphere == "all" else {"sphere": sphere} if sphere else SCOPE
    options = {"scope_mode": "all" if sphere == "all" else "sphere"} if sphere else None
    answer = fam_know.recall(text, scope=scope, limit=12, options=options, timeout_s=5)
    if not answer.get("ok"):
        raise DarwinError("unavailable", answer.get("error") or "Central memory could not search.")
    items = []
    for hit in _hits(answer):
        parsed = fam_open.parse(hit.get("uri"))
        if not parsed or not parsed["id"]:
            continue
        uri = parsed["uri"]
        locator = hit.get("locator") or parsed["locator"]
        address = f"{uri}#{quote(locator, safe=':')}" if isinstance(locator, str) and locator else uri
        item = {"title": hit.get("title") or uri, "address": address, "app": parsed["app"]}
        snippet = hit.get("snippet")
        if isinstance(snippet, str) and (excerpt := " ".join(snippet.split())):
            item["snippet"] = excerpt
        if isinstance(hit.get("scope"), dict):
            item["scope"] = hit["scope"]
        if parsed["app"] != "darwin" and (local := store.source_by_key(family_key(uri))):
            item["discovery_id"] = local["id"]
        items.append(item)
    return {"items": items, "cached": bool(answer.get("cached"))}
