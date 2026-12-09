"""Publish a discovery under the same address as the memory importer."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .errors import DarwinError
from .hoard_link import fam_know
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
