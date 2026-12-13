import pytest

from darwin_hoard import query, views
from darwin_hoard.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "reviews.db")
    s.upsert_source(repo="org/example", meta={"pinned": True})
    yield s
    s.close()


def test_exploration_is_independent_and_reappears(store):
    assert query.find(store, queue="sin_revision")["total"] == 1
    store.record_review(1, "revisada", "Scope confirmed", 0, 0, "agent")
    assert query.find(store, queue="decidir")["total"] == 1
    assert query.find(store, queue="revisada")["items"][0]["pinned"]
    with pytest.raises(ValueError):
        store.record_review(1, "sin_accion", "Stale", 0, 0, "agent")
    store.add_capture(capture_key="a", channel="manual", source_id=1)
    assert query.find(store, queue="revisar")["total"] == 1
    with pytest.raises(ValueError):
        store.record_review(1, "sin_accion", "Stale", 0, 1, "agent")
    store.record_review(1, "sin_accion", "Already covered", 1, 1, "agent")
    store.add_capture(capture_key="a", channel="manual", source_id=1)
    assert query.find(store, queue="resuelta")["total"] == 1
    g = query.genealogy(store, source_id=1)
    assert [r["note"] for r in g["reviews"]] == ["Scope confirmed", "Already covered"]
    assert g["state"] == "sin_propuesta" and not g["deliveries"]


def test_check_filter_preserves_scope_counts_and_history(store):
    from darwin_hoard import functional_checks

    def receipt(pid, key, scope="integrada", verification="documentada"):
        return store.upsert_delivery(key=key, source_id=1, target="one", proposal_id=pid,
                                     implementation=scope, verification=verification, commit_sha="abc1234")

    def record(did, result):
        d = next(r for r in query.genealogy(store, source_id=1)["deliveries"] if r["id"] == did)
        functional_checks.record(store, delivery_id=did, proposal_id=d["proposal_id"], revision=d["check_revision"],
                                 scenario="Check delivery", observed="Result", environment="aislado",
                                 result=result, evidence_ref="", by="agent")

    a = store.upsert_proposal(key="a", source_id=1, target="one", state="aceptada")
    b = store.upsert_proposal(key="b", source_id=1, target="one", state="investigando")
    d1 = receipt(a, "one")
    d2 = receipt(a, "two")
    d3 = receipt(a, "three", "parcial")
    d4 = receipt(b, "four", "parcial")
    receipt(b, "five", "sin_implementar")
    assert views.proposals(store, check="sin_prueba", limit=1)["total"] == 2
    for did in (d1, d2, d4):
        record(did, "bloqueada")
    record(d3, "fallida")
    page = views.proposals(store, check="bloqueada", offset=1, limit=1)
    assert page["total"] == 2 and len(page["items"]) == 1
    assert page["check_counts"]["bloqueada"] == 2 and page["check_counts"]["fallida"] == 1
    assert page["work_counts"]["verificar"] == page["work_counts"]["implementar"] == 1
    assert views.proposals(store, work="verificar", check="fallida")["check_counts"]["bloqueada"] == 1
    assert views.proposals(store, check="fallida", state="investigando")["total"] == 0
    assert views.proposals(store, check="fallida", target="two")["total"] == 0
    record(d3, "correcta")
    assert views.proposals(store, check="fallida")["total"] == 0
    row = views.proposals(store, check="correcta")["items"][0]
    assert row["id"] == a and row["work"] == "verificar"
    assert row["checks"][0]["delivery_id"] == d3 and row["checks"][0]["scenario"] == "Check delivery"
    store.set_state("deliveries", d3, "verification", "recomprobar", by="receipt")
    assert views.proposals(store, check="correcta")["total"] == 0
    stale = views.proposals(store, check="repetir")["items"][0]["checks"][0]
    assert stale["check_id"] is None and not stale["scenario"] and stale["at"] is None
    store.set_state("deliveries", d3, "implementation", "sustituida")
    assert views.proposals(store, check="repetir")["total"] == 0
    assert views.proposals(store, check="sin_prueba")["total"] == 0
    receipt(b, "legacy", verification="probada")
    assert views.proposals(store, check="sin_detalle")["total"] == 1
    assert views.proposals(store, check="correcta")["total"] == 0


@pytest.mark.parametrize("initial", ["parcial", "integrada"])
def test_changed_scope_requires_new_proof(store, initial):
    from darwin_hoard import functional_checks
    pid = store.upsert_proposal(key="p", source_id=1, target="one", state="aceptada")
    did = store.upsert_delivery(key="d", source_id=1, target="one", proposal_id=pid,
                                implementation=initial, commit_sha="abc1234")
    d = query.genealogy(store, source_id=1)["deliveries"][0]
    functional_checks.record(store, delivery_id=did, proposal_id=pid, revision=d["check_revision"],
                             scenario="Original scope", observed="OK", environment="aislado",
                             result="correcta", evidence_ref="", by="agent")
    if initial == "integrada":
        store.set_state("deliveries", did, "implementation", "sustituida")
    store.set_state("deliveries", did, "implementation", "integrada")
    d = query.genealogy(store, source_id=1)["deliveries"][0]
    assert d["verification"] == "recomprobar" and d["checks"][0]["previous_reference"]
    assert views.proposals(store, check="correcta")["total"] == 0
    row = views.proposals(store, check="repetir", work="verificar")["items"][0]
    assert row["untested"] == [did]
    assert query.find(store, queue="verificar")["total"] == 1


def test_generic_placeholder_is_history_only(store):
    generic = store.upsert_proposal(key="generic", source_id=1, origin="radar")
    assert views.proposals(store, current=True)["total"] == 1
    store.upsert_proposal(key="target", source_id=1, target="alpha", state="descartada")
    assert query.find(store, queue="decidir")["total"] == 0
    assert query.find(store, queue="con_decision")["items"][0]["follow_up"]["superseded_ids"] == [generic]
    assert views.proposals(store, current=True)["counts"]["pendiente"] == 0
    assert views.proposals(store, state="pendiente")["total"] == 1
    store.upsert_proposal(key="unrelated", source_id=1, origin="manual")
    assert views.proposals(store, current=True, state="pendiente")["total"] == 1
    assert query.find(store, queue="decidir")["total"] == 1


def test_action_keeps_open_units_and_proof_separate(store):
    a = store.upsert_proposal(key="a", source_id=1, target="one", state="aceptada")
    b = store.upsert_proposal(key="b", source_id=1, target="two", state="aceptada")
    store.upsert_delivery(key="done", source_id=1, target="one", proposal_id=a, implementation="integrada")
    store.record_review(1, "sin_accion", "No more candidates", 0, 0, "agent")
    assert query.find(store, queue="implementar", target="one")["total"] == 0
    assert query.find(store, queue="verificar", target="one")["total"] == 1
    assert query.find(store, queue="implementar", target="two")["total"] == 1
    f = query.find(store)["items"][0]["follow_up"]
    assert f["open_ids"] == [b] and f["pending_targets"] == ["two"]
    assert f["actions"] == ["implementar", "verificar"]


def test_missing_reopen_and_merge(store):
    store.record_review(1, "faltan_datos", "Missing URL", 0, 0, "agent")
    assert query.find(store, queue="faltan_datos")["total"] == 1
    store.record_review(1, "reabrir", "Retry", 0, 1, "agent")
    assert query.find(store, queue="revisar")["total"] == 1
    target = store.upsert_source(repo="org/correct")
    store.correct_source(1, target)
    assert len(query.genealogy(store, source_id=target)["reviews"]) == 2


def test_late_capture_link_reopens_once(store):
    store.record_review(1, "sin_accion", "No change", 0, 0, "agent")
    store.add_capture(capture_key="late", channel="manual")
    for _ in range(2):
        store.add_capture(capture_key="late", channel="manual", source_id=1)
    g = query.genealogy(store, source_id=1)
    assert g["source"]["captures"] == len(g["captures"]) == 1
    assert g["follow_up"]["stage"] == "revisar"


def test_final_receipt_for_same_proposal_supersedes_partial(store):
    p = store.upsert_proposal(key="p", target="app", source_id=1, capability_key="blend", state="aceptada")
    store.upsert_delivery(key="early", source_id=1, proposal_id=p, target="app", implementation="parcial")
    store.upsert_delivery(key="final", source_id=1, proposal_id=p, target="app", capability_key="blend",
                          implementation="integrada", verification="probada")
    assert query.find(store)["items"][0]["follow_up"]["actions"] == ["resuelta"]


def test_steps_by_destination_preserve_state_and_show_proof(store):
    a = store.upsert_proposal(key="a", source_id=1, target="one", capability_key="a")
    b = store.upsert_proposal(key="b", source_id=1, target="one", capability_key="b", state="aceptada")
    store.upsert_proposal(key="generic", source_id=1, origin="radar")
    store.upsert_proposal(key="other", source_id=1, target="two", state="aplazada")
    store.upsert_delivery(key="part", source_id=1, target="one", proposal_id=a, implementation="parcial")
    assert views.proposals(store, work="implementar")["total"] == 2
    store.upsert_delivery(key="end", source_id=1, target="one", proposal_id=a,
                          implementation="integrada", verification="probada")
    r = views.proposals(store, target="one", work="implementar", limit=1)
    assert r["items"][0]["id"] == b and r["work_counts"]["resuelta"] == 1
    assert sum(r["work_counts"].values()) == 2
    assert sum(r["state_counts"].values()) == 1 and r["state_counts"]["aceptada"] == 1
    assert sum(r["counts"].values()) == 4
    assert views.proposals(store, target="one", state="pendiente")["work_counts"]["resuelta"] == 1
    assert views.proposals(store, work="historica", current=True)["total"] == 0
    assert views.proposals(store, work="historica")["total"] == 1
    assert views.proposals(store, work="aplazada")["total"] == 1
    [p] = views.proposals(store, work="resuelta")["items"]
    assert p["state"] == "pendiente" and p["receipts"] == [2, 1] and p["untested"] == []
    receipt = store.upsert_delivery(key="more", source_id=1, target="one", proposal_id=a, implementation="integrada")
    assert views.proposals(store, work="verificar")["items"][0]["untested"] == [receipt]
    with store.tx() as c:
        c.execute("UPDATE proposals SET target='three' WHERE id=?", (a,))
    assert views.proposals(store, target="three", work="decidir")["total"] == 1
    assert a in query.find(store)["items"][0]["follow_up"]["open_ids"]


def test_filter_and_page_cannot_make_legacy_receipt_unique(store):
    for key in ["alpha", "beta", "gamma"]:
        store.upsert_proposal(key=key, source_id=1, target="one", reason=key, capability_key=key)
    store.upsert_delivery(key="unknown", source_id=1, target="one", implementation="integrada")
    store.upsert_delivery(key="known", source_id=1, target="one", capability_key="gamma", implementation="integrada")
    r = views.proposals(store, work="decidir", offset=1, limit=1)
    assert r["total"] == 2 and r["items"][0]["reason"] == "alpha"
    assert views.proposals(store, query_text="beta")["items"][0]["receipts"] == []
    assert views.proposals(store, work="verificar")["items"][0]["receipts"] == [2]


def test_unnamed_receipt_cannot_close_two_unnamed_proposals(store):
    ids = [store.upsert_proposal(key=k, source_id=1, target="one", state="aceptada") for k in ("a", "b")]
    store.upsert_delivery(key="generic", source_id=1, target="one", implementation="integrada", verification="probada")
    row = query.find(store)["items"][0]
    assert row["state"] == "mixta" and sorted(row["follow_up"]["open_ids"]) == ids
    assert row["follow_up"]["actions"] == ["implementar"]
    assert views.proposals(store, work="implementar")["total"] == 2


def test_collect_only_closed_linked_result_and_keep_test_separate(store):
    from darwin_hoard import task_handoff
    from darwin_hoard.errors import DarwinError

    p = store.upsert_proposal(key="one", source_id=1, target="one", agora_space="one", agora_task=3)
    task = dict(id=3, space_id="one", status="review", repo="One", commits=["a" * 40])
    def fetch(url, **kwargs):
        assert url.endswith("/tasks/3?space_id=one")
        return 200, {"ok": True, "task": task}, ""
    def collect(task_id=3, scope="parcial"):
        return task_handoff.collect(store, p, task_id, scope, "Edited a clip", "http://localhost", {}, fetch)

    with pytest.raises(DarwinError):
        collect(4)
    with pytest.raises(DarwinError):
        collect()
    task.update(status="done", space_id="two")
    with pytest.raises(DarwinError):
        collect()
    task.update(space_id="one", commits=[])
    with pytest.raises(DarwinError):
        collect()
    assert store.q("SELECT id FROM deliveries") == []
    task.update(commits=["a" * 40])
    receipt = collect()
    assert collect()["id"] == receipt["id"]
    assert receipt["verification"] == "documentada" and receipt["declared"]["commits"] == task["commits"]
    assert views.proposals(store, work="implementar")["total"] == 1
    with pytest.raises(DarwinError):
        collect(scope="integrada")
    assert len(store.q("SELECT id FROM deliveries")) == 1
    task.update(commits=["c" * 40])
    last = collect(scope="integrada")
    assert views.proposals(store, work="verificar")["items"][0]["untested"] == [last["id"]]
    store.set_state("deliveries", last["id"], "verification", "probada")
    assert collect(scope="integrada")["verification"] == "probada"
    assert views.proposals(store, work="resuelta")["total"] == 1


def test_partial_continuation(store, tmp_path):
    from darwin_hoard import functional_checks, task_handoff
    from darwin_hoard.errors import DarwinError
    from darwin_hoard.hoard_link._process import run_hidden
    from darwin_hoard.repo_map import RepoMap

    repo = tmp_path / "One's Hoard"
    repo.mkdir()

    def git(*args):
        return run_hidden(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          cwd=repo, capture_output=True, check=True, text=True).stdout.strip()

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "Start")
    base = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-m", "More")
    tip = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-m", "Finish")
    final = git("rev-parse", "HEAD")
    inventory = RepoMap(hub_repos={repo.name: str(repo)}, spaces={"one": str(repo)})
    p = store.upsert_proposal(key="one", source_id=1, target="one", agora_space="one", agora_task=3)
    parent = store.upsert_delivery(key="one@" + base, source_id=1, target="one", proposal_id=p,
                                   repo="One", commit_sha=base, implementation="parcial", verification="probada",
                                   agora_space="one", agora_task=3, declared={"commits": [base]})
    def delivery(i):
        return store.one("SELECT * FROM deliveries WHERE id=?", (i,))

    def revision(i):
        with store.tx() as c:
            return functional_checks._context(c, i)[1]

    task = dict(id=4, space_id="one", status="done", repo="One", repositories=["One"], commits_by_repo={},
                reviewer="other", owner="author", reviewed=True, submission_revision=2, reviewed_submission_revision=2,
                commits=[tip], reviewed_commits=[tip], result=f"Continues hoard://darwin/proposal/{p}.")

    def collect(prior=parent, rev=None, pid=p, scope="parcial", verify=True, **changes):
        def fetch(*args, **kwargs):
            return 200, {"ok": True, "task": {**task, **changes}}, ""
        return task_handoff.collect(store, pid, changes.get("id", 4), scope, "Added", "http://localhost", {}, fetch,
                                    verify_main=verify, repo_map=lambda: inventory,
                                    continuation_of=prior, parent_revision=rev or revision(prior))

    sibling = store.upsert_proposal(key="two", source_id=1, target="one", agora_space="one", agora_task=3)
    for changes in (dict(rev="0"*64), dict(id=2), dict(verify=False), dict(result=""), dict(result="Darwin 11."),
                    dict(pid=sibling, result=f"Darwin {sibling}."), dict(space_id="two"), dict(reviewed=False, status="approved"),
                    dict(origin_ref="hoard://darwin/proposal/99"), dict(body="Darwin 99."),
                    dict(body=f"Darwin {p}. Conflicts with `hoard://darwin/proposal/99`"),
                    dict(body=f"Darwin {p}. Conflicts with [hoard://darwin/proposal/99]"),
                    dict(result=f"hoard://darwin/proposal/{p}a"), dict(result=f"hoard://darwin/proposal/{p}.1"),
                    dict(commits=[base], reviewed_commits=[base]), dict(reviewed_commits=[base], status="approved")):
        with pytest.raises(DarwinError):
            collect(**changes)
    assert len(store.q("SELECT * FROM deliveries")) == 1
    child = collect(result=f"[`hoard://darwin/proposal/{p}`]")
    assert collect(result=f"«hoard://darwin/proposal/{p}»")["id"] == child["id"]
    assert collect()["id"] == child["id"]
    assert child["verification"] == "documentada" and child["declared"]["continuation_of"] == parent
    assert delivery(parent)["verification"] == "probada"
    assert store.one("SELECT agora_task FROM proposals WHERE id=?", (p,))["agora_task"] == 3
    finish = dict(id=5, commits=[final], reviewed_commits=[final], scope="integrada", result="", body=f"Darwin {p}.")
    with pytest.raises(DarwinError):
        collect(**finish)
    # A task the Ágora closed without a review still completes the receipt: its commits are proven on main.
    assert collect(child["id"], **finish, reviewed=False, reviewer=None)["implementation"] == "integrada"
    assert len(store.q("SELECT * FROM deliveries")) == 3


def test_collect_reviewed_main_requires_current_approval_and_exact_commits(store, tmp_path):
    from darwin_hoard import task_handoff
    from darwin_hoard.errors import DarwinError
    from darwin_hoard.hoard_link._process import run_hidden
    from darwin_hoard.repo_map import RepoMap

    repo = tmp_path / "One's Hoard"
    repo.mkdir()
    def git(*args):
        return run_hidden(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          cwd=repo, capture_output=True, check=True, text=True).stdout.strip()

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "Base")
    base = git("rev-parse", "HEAD")
    git("checkout", "-b", "topic")
    git("commit", "--allow-empty", "-m", "Feature")
    topic = git("rev-parse", "HEAD")
    inventory = RepoMap(hub_repos={repo.name: str(repo)}, spaces={"one": str(repo)})
    p = store.upsert_proposal(key="one", source_id=1, target="one", agora_space="one", agora_task=3)
    task = dict(id=3, space_id="one", status="approved", repo="One", repositories=["One"], commits_by_repo={},
                reviewer="other", owner="author", reviewed=True, review_state=None,
                submission_revision=2, reviewed_submission_revision=2, commits=[base], reviewed_commits=[base])

    def collect(enabled=True, **changes):
        def fetch(*args, **kwargs):
            return 200, {"ok": True, "task": {**task, **changes}}, ""
        return task_handoff.collect(store, p, 3, "integrada", "Feature", "http://localhost", {}, fetch,
                                    verify_main=enabled, repo_map=lambda: inventory)

    with pytest.raises(DarwinError):
        collect(False)
    for changes in (dict(reviewed=False), dict(reviewed_submission_revision=1), dict(reviewed_commits=[topic]),
                    dict(reviewer="author"), dict(repositories=["One", "Two"]), dict(repo="Two", repositories=["Two"]),
                    dict(status="review"), dict(space_id="two"), dict(id=4)):
        with pytest.raises(DarwinError):
            collect(**changes)
    for hashes in ([base[:8]], [base, topic], [topic, base], [base, "0" * 40]):
        with pytest.raises(DarwinError):
            collect(commits=hashes, reviewed_commits=hashes)
    inventory.hub["One"] = str(tmp_path)
    with pytest.raises(DarwinError):
        collect()
    del inventory.hub["One"]
    inventory.spaces["one"] = str(tmp_path)
    with pytest.raises(DarwinError):
        collect()
    inventory.spaces["one"] = str(repo)
    assert not store.q("SELECT id FROM deliveries")
    git("branch", "master", topic)
    git("remote", "add", "origin", str(tmp_path / "offline"))
    git("update-ref", "refs/remotes/origin/master", base)
    git("branch", "--set-upstream-to=origin/master", "master")
    task.update(commits=[base, topic], reviewed_commits=[base, topic])
    with pytest.raises(DarwinError):  # main exists, master is not evidence
        collect()
    git("branch", "-D", "main")
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    with pytest.raises(DarwinError):
        collect()
    git("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    git("update-ref", "refs/remotes/origin/main", base)
    with pytest.raises(DarwinError):
        collect()
    git("update-ref", "-d", "refs/remotes/origin/main")
    git("config", "branch.master.remote", "other")
    with pytest.raises(DarwinError):
        collect()
    git("config", "branch.master.remote", "origin")
    git("update-ref", "-d", "refs/remotes/origin/master")
    with pytest.raises(DarwinError):
        collect()
    git("update-ref", "refs/remotes/origin/master", base)
    assert not store.q("SELECT id FROM deliveries")
    git("branch", "-f", "main", topic)
    task.update(commits=[base, topic], reviewed_commits=[base, topic])
    receipt = collect()
    assert receipt["verification"] == "documentada"
    assert receipt["declared"] == {"what": "Feature", "commits": [base, topic],
                                              "submission_revision": 2, "main_branch": "main", "main_sha": topic, "agora_status": "approved"}
    assert collect(status="done")["id"] == receipt["id"]
    assert len(store.q("SELECT id FROM deliveries")) == 1

    git("branch", "-D", "main")
    p = store.upsert_proposal(key="second", source_id=1, target="one", agora_space="one", agora_task=3)
    receipt = collect()
    assert receipt["declared"]["main_branch"] == "master"
    assert receipt["declared"]["main_sha"] == topic
    assert receipt["verification"] == "documentada"


def test_parallel_delivery_retains_origin_and_verifies_receipt(store, tmp_path):
    from darwin_hoard import task_handoff
    from darwin_hoard.errors import DarwinError
    from darwin_hoard.hoard_link._process import run_hidden
    from darwin_hoard.repo_map import RepoMap

    repo = tmp_path / "One's Hoard"
    repo.mkdir()

    def git(*args):
        return run_hidden(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          cwd=repo, capture_output=True, check=True, text=True).stdout.strip()

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "Start")
    base = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-m", "More")
    tip = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-m", "Finish")
    final = git("rev-parse", "HEAD")
    inventory = RepoMap(hub_repos={repo.name: str(repo)}, spaces={"one": str(repo)})
    p = store.upsert_proposal(key="one", source_id=1, target="one", agora_space="one", agora_task=3)
    uri = f"hoard://darwin/proposal/{p}"
    parent = dict(id=3, space_id="one", status="claimed", origin_ref=uri)
    task = dict(id=4, space_id="one", status="done", repo=repo.name, repositories=[repo.name], commits_by_repo={},
                reviewer="other", owner="author", reviewed=True, submission_revision=2, reviewed_submission_revision=2,
                commits=[tip[:9]], reviewed_commits=[tip[:9]], result=uri)

    def collect(**changes):
        def fetch(url, *args, **kwargs):
            item = parent if "/tasks/3?" in url else {**task, **changes}
            return 200, {"ok": True, "task": item}, ""
        return task_handoff.collect(store, p, 4, "integrada", "Added", "http://localhost", {}, fetch,
                                    verify_main=True, repo_map=lambda: inventory, parallel_to=3)

    for changes in (dict(result=""), dict(result="#3 #7"), dict(result=uri+"0"), dict(status="claimed"),
                    dict(title="Other hoard://darwin/proposal/99"),
                    dict(reviewed=False), dict(reviewed_submission_revision=1), dict(space_id="two"),
                    dict(commits=["0"*40], reviewed_commits=["0"*40]), dict(owner="other")):
        with pytest.raises(DarwinError):
            collect(**changes)
    assert not store.q("SELECT id FROM deliveries")
    child = collect(result="Completes #3")
    assert collect()["id"] == child["id"]
    assert child["commit_sha"] == tip and child["verification"] == "documentada"
    assert child["agora_task"] == 4 and child["declared"]["parallel_to"] == 3
    assert store.one("SELECT agora_task FROM proposals WHERE id=?", (p,))["agora_task"] == 3
