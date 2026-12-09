"""Evidence-backed hypotheses stored as native Darwin ideas."""

from __future__ import annotations

import hashlib
import json
from time import time
from typing import Annotated

from pydantic import BaseModel, Field

from .errors import DarwinError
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


class DraftArgs(Claim):
    source_id: int


class IdeaArgs(BaseModel):
    idea_id: int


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
            "ref": _ref(row["idea_id"], row["revision"]), **json.loads(row["data"])}


_SELECT = ("SELECT h.idea_id, h.revision, h.data, i.source_id FROM hypotheses h "
           "JOIN ideas i ON i.id=h.idea_id")


def get(store: Store, idea_id: int) -> dict:
    row = store.one(_SELECT + " WHERE h.idea_id=?", (idea_id,))
    if row is None:
        raise DarwinError("not_found", "No such hypothesis.", status=404)
    return _item(row)


def listing(store: Store, source_id: int | None = None) -> dict:
    rows = (store.q(_SELECT + " ORDER BY h.idea_id DESC") if source_id is None
            else store.q(_SELECT + " WHERE i.source_id=? ORDER BY h.idea_id DESC", (source_id,)))
    return {"items": [_item(row) for row in rows]}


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
        if not connection.execute("SELECT id FROM sources WHERE id=?", (args.source_id,)).fetchone():
            raise DarwinError("not_found", "No such discovery.", status=404)
        idea_id, _ = _write(store, connection, key, args.source_id, data)
    return get(store, idea_id)
