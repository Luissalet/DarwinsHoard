"""A linked task that cannot be a receipt is replaced by explicit evidence, with the invalid receipt in the history."""

import pytest

from darwin_hoard import task_handoff
from darwin_hoard.errors import DarwinError
from tests.test_task_receipts import case, repos  # noqa: F401 - fixtures


def _collect(case, tasks, task_id, **kwargs):  # noqa: F811
    def fetch(url, *args, **kw):
        tid = int(url.split("/api/agora/tasks/")[1].split("?")[0])
        return 200, {"ok": True, "task": tasks[tid]}, ""
    return task_handoff.collect(case.store, 1, task_id, "integrada", "Feature", "http://localhost", {}, fetch,
                                repo_map=lambda: case.inventory, **kwargs)


def _old(**changes):
    return {"id": 3, "space_id": "shared", "status": "done", "repo": "", "repositories": [], "commits": ["abcdef1"],
            "commits_by_repo": {}, **changes}


def test_later_task_replaces_a_receipt_without_repository(case, repos):  # noqa: F811
    evidence = {"id": 9, "space_id": "one", "status": "done", "repo": "One", "repositories": ["One"],
                "commits": [repos.base, repos.head], "commits_by_repo": {}, "title": "Registro Darwin 1: widget"}
    tasks = {3: _old(), 9: evidence}
    with pytest.raises(DarwinError):  # the old task alone cannot be collected
        _collect(case, tasks, 3)
    d = _collect(case, tasks, 9, replace_invalid_task=True, task_space="one")
    assert (d["repo"], d["commit_sha"], d["implementation"]) == ("One", f"{repos.base}, {repos.head}", "integrada")
    assert d["declared"]["invalid_receipt"]["task"] == 3 and d["declared"]["evidence"] == "task"
    p = case.store.one("SELECT agora_space, agora_task FROM proposals WHERE id=1")
    assert p == {"agora_space": "one", "agora_task": 9}
    last = case.store.history_of("proposals", 1)[-1]
    assert last["field"] == "agora_task" and "inválido" in last["note"]


def test_explicit_commits_on_the_primary_branch(case, repos):  # noqa: F811
    tasks = {3: _old()}
    with pytest.raises(DarwinError):  # an unmerged topic commit is not on main
        _collect(case, tasks, 3, replace_invalid_task=True, evidence_repo="One", evidence_commits=[repos.topic])
    d = _collect(case, tasks, 3, replace_invalid_task=True, evidence_repo="One", evidence_commits=[repos.head[:10]])
    assert d["commit_sha"] == repos.head and d["declared"]["evidence"] == "explicit"
    assert case.store.history_of("proposals", 1)[-1]["field"] == "receipt"


def test_a_valid_or_open_receipt_is_not_replaced(case, repos):  # noqa: F811
    valid = _old(repo="One", repositories=["One"], commits=[repos.head])
    evidence = {"id": 9, "space_id": "shared", "status": "done", "repo": "One", "repositories": ["One"],
                "commits": [repos.head], "commits_by_repo": {}, "title": "Darwin 1"}
    for old in (valid, _old(status="claimed")):
        with pytest.raises(DarwinError):
            _collect(case, {3: old, 9: evidence}, 9, replace_invalid_task=True)
    unnamed = {**evidence, "title": "Something else"}
    with pytest.raises(DarwinError):
        _collect(case, {3: _old(), 9: unnamed}, 9, replace_invalid_task=True)
