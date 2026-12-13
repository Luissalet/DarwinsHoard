"""Fit a large genealogy into the agent's result budget without ever losing the fields that drive the next call.

The generic cap halves the largest list, which dropped whole deliveries and with them the ``check_revision`` that
``darwin_check_delivery`` needs. Here the bulky parts go first (long text, old history, evidence, captures) and every
proposal and delivery keeps its ids, states, commits, task link and ``check_revision``."""
from __future__ import annotations

import copy
import json
from typing import Any

from .hoard_link.agentkit import MAX_RESULT_BYTES, is_uncapped

#: Never removed from a proposal or a delivery, whatever the size.
CONTROL = ("id", "key", "proposal_id", "source_id", "target", "capability_key", "state", "origin", "repo", "commit_sha",
           "relation", "implementation", "verification", "agora_space", "agora_task", "agora_thread", "check_revision",
           "unlinkable_task")
LIMIT = MAX_RESULT_BYTES - 1500


def _size(value: Any) -> int:
    return len(json.dumps(value, default=str, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _short(value: Any, n: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= n else value[:n] + "…"
    if isinstance(value, (dict, list)) and _size(value) > n:
        return _short(json.dumps(value, default=str, ensure_ascii=False), n)
    return value


def _steps(g: dict) -> list[tuple[str, Any]]:
    def history(keep):
        def run():
            for key in ("proposals", "deliveries"):
                for item in g.get(key) or []:
                    if isinstance(item.get("history"), list) and len(item["history"]) > keep:
                        item["history_total"] = len(item["history"])
                        item["history"] = item["history"][-keep:]
        return run

    def texts(n):
        def run():
            for key, fields in (("captures", ("text", "declared", "provenance")), ("proposals", ("reason", "declared")),
                                ("deliveries", ("declared", "evidence")), ("ideas", ("benefit",))):
                for item in g.get(key) or []:
                    for field in fields:
                        if field in item:
                            item[field] = _short(item[field], n)
            if isinstance(g.get("source"), dict):
                g["source"] = {k: _short(v, n * 2) for k, v in g["source"].items()}
        return run

    def captures(keep):
        def run():
            if isinstance(g.get("captures"), list) and len(g["captures"]) > keep:
                g["captures_total"] = len(g["captures"])
                g["captures"] = g["captures"][-keep:]
        return run

    def extras():
        for key in ("skill_impacts", "fitness", "follow_up", "reviews", "comments"):
            if key in g and _size(g[key]) > 400:
                g[key] = _short(g[key], 400)

    def control_only():
        for key in ("proposals", "deliveries"):
            g[key] = [{k: item[k] for k in CONTROL if k in item} for item in g.get(key) or []]
        g.pop("captures", None)

    return [("history: last 3 entries", history(3)), ("long text cut to 600 characters", texts(600)),
            ("extras shortened", extras), ("history: last entry", history(1)),
            ("long text cut to 160 characters", texts(160)), ("captures: newest 3", captures(3)),
            ("proposals and deliveries: control fields only", control_only)]


def fit_source(g: dict, limit: int = LIMIT) -> dict:
    if is_uncapped() or _size(g) <= limit:
        return g
    g = copy.deepcopy(g)
    done = []
    for label, step in _steps(g):
        step()
        done.append(label)
        if _size(g) <= limit:
            break
    g["compacted"] = {"steps": done, "hint": "Ids, states, commits, task links and check_revision are complete; "
                                             "the source page in Darwin shows the full text and history."}
    return g
