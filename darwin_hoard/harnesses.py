"""Read the public project index without creating a discovery for every row."""

import hashlib
import json
import re
import time

import httpx

from .canon import repo_key
from .errors import DarwinError

ORIGIN = "https://github.com/RyanAlberts/best-of-Agent-Harnesses"
FEED = "https://raw.githubusercontent.com/RyanAlberts/best-of-Agent-Harnesses/main/harnesses.json"
SNAPSHOT = "harness_snapshot"
WEEKLY = "harness_weekly"
ATTEMPT = "harness_attempt"
WEEK = 7 * 86400
MAX_BYTES = 4 * 1024 * 1024


def download():
    # Fixed endpoint. No user URL, redirects, project downloads or GitHub credentials.
    data = bytearray()
    started = time.monotonic()
    with httpx.stream("GET", FEED, timeout=15, follow_redirects=False,
                      headers={"Accept-Encoding": "identity"}) as response:
        response.raise_for_status()
        for block in response.iter_bytes():
            if len(data) + len(block) > MAX_BYTES or time.monotonic() - started > 25:
                raise ValueError("Invalid catalogue length")
            data.extend(block)
    return json.loads(data)


def normalize(data):
    if not isinstance(data, dict) or not isinstance(data.get("meta"), dict):
        raise ValueError("Invalid catalogue")
    projects, meta = data.get("projects"), data["meta"]
    if (meta.get("name") != "best-of-Agent-Harnesses" or not isinstance(projects, list)
            or not 1 <= len(projects) <= 2000 or len(projects) != meta.get("project_count")):
        raise ValueError("Incomplete catalogue")
    result = {}
    for item in projects:
        if not isinstance(item, dict):
            raise ValueError("Invalid row")
        repo = item.get("github_id")
        if not isinstance(repo, str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,104}/?", repo):
            raise ValueError("Invalid repository")
        repo = re.sub(r"(?i)\.git$", "", repo.rstrip("/"))
        url = item.get("url")
        if (repo.split("/")[1] in ("", ".", "..") or repo_key(repo) != "repo:" + repo.lower()
                or not isinstance(url, str)
                or re.sub(r"(?i)\.git$", "", url.rstrip("/")).lower() != "https://github.com/" + repo.lower()):
            raise ValueError("Inconsistent repository")
        category = item.get("category_title", "")
        archived = item.get("archived")
        if not isinstance(category, str) or (archived is not None and type(archived) is not bool and
                                             not (isinstance(archived, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", archived))):
            raise ValueError("Invalid project metadata")
        if not archived:
            result.setdefault(repo.lower(), {"repo": repo, "category": " ".join(category.split())[:100]})
    if not result:
        raise ValueError("Empty catalogue")
    return result


def due(store, now):
    if not store.get_meta(WEEKLY, False):
        return False
    last = store.get_meta(SNAPSHOT, {}).get("at")
    attempt = store.get_meta(ATTEMPT, {})
    return ((last is None or now >= last + WEEK)
            and (not attempt.get("failed") or now >= attempt["at"] + 3600))


def refresh(store, lock, *, scheduled=False):
    if not lock.acquire(blocking=False):
        raise DarwinError("conflict", "Ya hay una actualización en curso.")
    try:
        if scheduled and not due(store, time.time()):
            return
        try:
            rows = normalize(download())
        except (ValueError, httpx.HTTPError, OSError, RecursionError) as exc:
            store.set_meta(ATTEMPT, {"at": time.time(), "failed": True})
            raise DarwinError("unavailable", "No se pudo validar el catálogo. Se conserva la última lectura.") from exc
        now = time.time()
        previous = store.get_meta(SNAPSHOT, {})
        # A temporary absence from the feed must not turn a baseline project into news.
        baseline = previous.get("baseline")
        if baseline is None:
            baseline = sorted(k for k, v in previous["projects"].items() if not v["added"]) if previous else sorted(rows)
        original = set(baseline)
        for key, row in rows.items():
            row["added"] = key not in original
        revision = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        store.set_meta(SNAPSHOT, {"at": now, "revision": revision, "projects": rows, "baseline": baseline})
        store.set_meta(ATTEMPT, {"at": now, "failed": False})
        return listing(store, limit=1)
    finally:
        lock.release()


def listing(store, *, scope="all", q="", limit=20, offset=0):
    snapshot = store.get_meta(SNAPSHOT, {})
    known = {row["key"]: row["id"] for row in store.q(
        "SELECT key,id FROM sources WHERE key LIKE 'repo:%'")}
    for alias in store.q("SELECT alias, source_id FROM source_aliases WHERE alias LIKE 'repo:%'"):
        known.setdefault(alias["alias"], alias["source_id"])
    counts = dict(all=0, known=0, unseen=0, new=0)
    items = []
    matches = 0
    for key, item in snapshot.get("projects", {}).items():
        sid = known.get("repo:" + key)
        added = not sid and item["added"]
        counts["all"] += 1
        counts["known" if sid else "unseen"] += 1
        counts["new"] += int(added)
        if ((scope == "known" and not sid) or (scope == "unseen" and sid)
                or (scope == "new" and not added)):
            continue
        if q.strip().casefold() not in (key + " " + item["category"]).casefold():
            continue
        if offset <= matches < offset + limit:
            items.append({"repo": item["repo"], "category": item["category"], "source_id": sid, "new": added})
        matches += 1
    return dict(items=items, counts=counts, total=matches, offset=offset, weekly=store.get_meta(WEEKLY, False),
                origin=ORIGIN, updated=snapshot.get("at"), revision=snapshot.get("revision"),
                last_attempt=store.get_meta(ATTEMPT, {}))


def select(store, lock, repo, revision):
    if not lock.acquire(blocking=False):
        raise DarwinError("conflict", "Actualización en curso. Vuelve a abrir la lista.")
    try:
        snapshot = store.get_meta(SNAPSHOT, {})
        if revision != snapshot.get("revision"):
            raise DarwinError("conflict", "La lista cambió. Vuelve a abrirla.")
        row = snapshot["projects"].get(repo.lower())
        if not row:
            raise DarwinError("invalid", "El repositorio no está en la lista.")
        return store.add_catalogue_repo(row["repo"], FEED, revision)
    finally:
        lock.release()
