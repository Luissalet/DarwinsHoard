"""Publish a discovery under the same address as the memory importer."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import quote

from .canon import family_key
from .errors import DarwinError
from .hoard_link import fam_know, fam_open
from .mopple_shadow import SCOPE, _hits
from .store import Store


def publish(store: Store, source_id: int) -> dict:
    source = store.source(source_id)
    if not source:
        raise DarwinError("not_found", "No such discovery.")
    uri = f"hoard://darwin/source/{source_id}"
    family_uri = (source.get("meta") or {}).get("family_uri")
    item = {
        "uri": uri,
        "kind": "source",
        "title": source["title"] or source["repo"] or source["url"] or "Discovery",
        "text": "\n".join(filter(None, (source["summary"], source["url"], family_uri if isinstance(family_uri, str) else ""))),
        "source": {"app": "darwin", "table": "sources", "key": source_id},
        "scope": {"sphere": "personal"},
        "valid_from": datetime.fromtimestamp(source["first_seen"], tz=timezone.utc).isoformat(),
    }
    version = hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
    result = fam_know.remember(item, idempotency_key=f"{uri}:{version}", timeout_s=4)
    if result.get("ok"):
        receipt = {"uri": uri, "status": "published"}
        if isinstance(family_uri, str) and family_uri and family_uri != uri:
            key = hashlib.sha256(f"{uri} references {family_uri}".encode()).hexdigest()
            edge = fam_know.relate(uri, family_uri, "references", idempotency_key=key, timeout_s=4)
            receipt["relation"] = "linked" if edge.get("ok") else "queued" if edge.get("queued") else "failed"
        return receipt
    if result.get("queued"):
        return {"uri": uri, "status": "queued"}
    raise DarwinError("memory_unavailable", result.get("error") or "Memory could not save the discovery.", status=503)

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
