"""Closed tasks name their repositories. Neither a shared space nor a sibling's Git history is proof."""

import io
import json
from types import SimpleNamespace

import pytest

from darwin_hoard import task_handoff
from darwin_hoard.errors import DarwinError
from darwin_hoard.hoard_link._process import run_hidden
from darwin_hoard.legacy import LegacyImporter
from darwin_hoard.repo_map import RepoMap
from darwin_hoard.services import Services
from darwin_hoard.store import Store
from darwin_ingest import verify_deliveries


@pytest.fixture(scope="module")
def repos(tmp_path_factory):
    root = tmp_path_factory.mktemp("repos")
    one = root / "One's Hoard"
    two = root / "Two's Hoard"

    def git(path, *args):
        return run_hidden(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          cwd=path, capture_output=True, check=True, text=True).stdout.strip()

    for path in (one, two):
        path.mkdir()
        git(path, "init", "-b", "main")
        git(path, "commit", "--allow-empty", "-m", path.name)
    base = git(one, "rev-parse", "HEAD")
    git(one, "commit", "--allow-empty", "-m", "New")
    head = git(one, "rev-parse", "HEAD")
    git(one, "checkout", "-b", "topic")
    git(one, "commit", "--allow-empty", "-m", "Unmerged")
    topic = git(one, "rev-parse", "HEAD")
    return SimpleNamespace(one=one, two=two, base=base, head=head, topic=topic, other=git(two, "rev-parse", "HEAD"))


@pytest.fixture
def case(tmp_path, repos):
    store = Store(tmp_path / "test.db")
    store.upsert_source(repo="org/widget", legacy_radar_no=42)
    for target in ("one", "two"):
        store.upsert_proposal(key=target, source_id=1, target=target, agora_space="shared", agora_task=3)
    task = dict(id=3, space_id="shared", status="done", repo="One", repositories=["One", "Two"],
                commits=[repos.base, repos.head, repos.other],
                commits_by_repo={repos.one.name: [repos.base, repos.head], "TWO": [repos.other]})
    inventory = RepoMap(hub_repos={p.name: str(p) for p in (repos.one, repos.two)}, spaces={"shared": str(repos.two)})

    def collect(pid=1, **changes):
        def fetch(*args, **kwargs):
            return 200, {"ok": True, "task": {**task, **changes}}, ""
        return task_handoff.collect(store, pid, 3, "integrada", "Feature", "http://localhost", {}, fetch,
                                    repo_map=lambda: inventory)

    def verify():
        def forbidden(*args):
            pytest.fail("A scoped receipt cannot fall back to a different closing commit.")
        return verify_deliveries(store, inventory.roots(["One", "Two"]), agora_lookup=forbidden)["deliveries"]

    yield SimpleNamespace(store=store, task=task, inventory=inventory, collect=collect, verify=verify)
    store.close()


def test_recover_closed_group_requires_exact_mapping_and_matching_change(case, repos, tmp_path):
    path = tmp_path / "Demo"
    path.mkdir()

    def git(*args):
        return run_hidden(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          cwd=path, capture_output=True, check=True, text=True).stdout.strip()

    def commit(file, value, title):
        (path / file).write_text(value)
        git("add", file)
        git("commit", "-m", title, "--date=2025-03-04T15:00:00+00:00")
        return git("rev-parse", "HEAD")

    git("init", "-b", "main")
    base = commit("one", "a", "Base")
    git("checkout", "-b", "topic")
    detached = commit("one", "b", "Feature")
    wrong = commit("two", "b", "Feature")
    git("checkout", "main")
    commit("other", "xyz", "Different parent")
    head = commit("one", "b", "Feature")
    inv = RepoMap(hub_repos={"One": str(path)}, spaces={})
    old, older = "1" * 40, "2" * 40
    path_map = path / ".git/filter-repo/commit-map"
    path_map.parent.mkdir()
    ids = [old[:7], older]
    task = dict(id=3, space_id="shared", status="done", owner="a", reviewer="b", reviewed=True,
                submission_revision=2, reviewed_submission_revision=2, repo="One", repositories=["One"],
                commits=ids, reviewed_commits=ids)

    def collect(recover=True, second=None, **changes):
        versions = iter([{**task, **changes}, {**task, **(second or {})}])
        return task_handoff.collect(case.store, 1, 3, "integrada", "Feature", "http://localhost", {},
                                    lambda *a, **k: (200, {"ok": True, "task": next(versions)}, ""),
                                    repo_map=lambda: inv, recover_rewrites=recover)

    good = f"{old} {base}\n{older} {detached}\n"
    for text in ("", good + "unexpected\n", good + f"{old} {head}  \n", good + f"{old[:7]}{'3' * 33} {head}\n", good.replace(detached, wrong),
                 good.replace(detached, "0" * 40), good.replace(detached, base)):
        path_map.write_text(text)
        with pytest.raises(DarwinError):
            collect()
    path_map.write_text("old            new\n" + good)
    nested = path / "nested"
    nested.mkdir()
    inv = RepoMap(hub_repos={"One": str(nested)}, spaces={})
    with pytest.raises(DarwinError):
        collect()
    inv = RepoMap(hub_repos={"One": str(path)}, spaces={})
    for kwargs in ({"reviewed_submission_revision": 2.0}, {"recover": False}, {"reviewed": False}, {"reviewer": "a"},
                   {"reviewed_submission_revision": 1}, {"second": {"status": "claimed"}},
                   {"second": {"reviewed": 1}}, {"second": {"reviewed_submission_revision": 2.0}},
                   {"second": {"reviewed_commits": [old]}}, {"repositories": ["One", "Two"]}):
        with pytest.raises(DarwinError):
            collect(**kwargs)
    assert not case.store.q("SELECT id FROM deliveries")
    d = collect()
    assert d["commit_sha"] == f"{base}, {head}" and d["verification"] == "documentada"
    assert d["declared"]["rewrites"] == [
        {"original": old, "mapped": base, "current": base},
        {"original": older, "mapped": detached, "current": head}]
    assert d["declared"]["main_sha"] == head and collect()["id"] == d["id"]


def test_attribution_uses_destination_not_global_tip(case, repos):
    one, two = case.collect(), case.collect(2)
    assert (one["repo"], one["commit_sha"], one["key"]) == ("One", f"{repos.base}, {repos.head}", "one@" + repos.other)
    assert one["declared"]["commits"] == [repos.base, repos.head]
    assert (two["repo"], two["commit_sha"]) == ("Two", repos.other)
    assert two["declared"]["commits"] == [repos.other]
    assert case.collect()["id"] == one["id"]
    proofs = case.verify()
    assert [r["status"] for r in proofs] == ["integrated", "integrated"]
    assert [c["commit"] for c in proofs[0]["commits"]] == [repos.base, repos.head]
    assert case.collect()["verification"] == "documentada"


def test_reject_ambiguous_stale_and_unattributable_closures(case, repos):
    a, b, c = case.task["commits"]
    for change in (
        dict(commits_by_repo={}, commits=[a, b, "f" * 40]), dict(repo="", repositories=[], commits_by_repo={}),
        dict(commits_by_repo={"One": [a], "Two": [b]}),
        dict(commits_by_repo={"One": [a, c], "Two": [b]}),
        dict(commits_by_repo={"One": [a, b], "Two": "bad"}),
        dict(commits_by_repo={"One": [a], "One's Hoard": [b], "Two": [c]}),
        dict(commits_by_repo={"One": [a], "Two": [a, c]}, commits=[a, a, c]),
        dict(repositories=["One", "Two", "Three"]), dict(repo="Two"),
        dict(repositories=["One"], commits_by_repo={}),  # mixed legacy list hidden behind a single name
        dict(repo="Two", repositories=["Two"], commits_by_repo={}, commits=[c]),
        dict(repo="", repositories=[], commits_by_repo={}, commits=[a]),
    ):
        with pytest.raises(DarwinError) as err:
            case.collect(**change)
        assert err.value.code == "conflict" and err.value.hint
    case.inventory.hub["One"] = str(repos.two)
    with pytest.raises(DarwinError):
        case.collect()
    assert not case.store.q("SELECT * FROM deliveries")


def test_verify_whole_flat_list_and_do_not_substitute_agora(case, repos):
    case.collect(repositories=["One"], commits_by_repo={}, commits=[repos.topic, repos.head])
    proof, = case.verify()
    assert proof["status"] == "not_in_main"
    assert [p["status"] for p in proof["commits"]] == ["not_in_main", "integrated"]


def test_preexisting_receipt_and_delivery_fix_are_preserved(case, repos):
    a, b = repos.base, repos.head
    legacy = dict(what="Feature", commits=[repos.other, b], agora_status="done")
    did = case.store.upsert_delivery(key="one@" + b, source_id=1, proposal_id=1, target="one", repo="One",
                                     commit_sha=b, agora_space="shared", agora_task=3, implementation="integrada",
                                     verification="probada", declared=legacy)
    proof, = case.verify()
    assert proof["status"] == "unknown" and proof["commits"][0]["reason"] == "commit_not_found"
    service = SimpleNamespace(store=case.store, repo_roots=lambda: case.inventory.roots(["One"]), _agora_task=None)
    assert Services.fix_delivery(service, did, commit_sha=a)["status"] == "integrated"
    proof, = case.verify()
    assert proof["commit"] == a and proof["status"] == "integrated"
    # A corrected single-repo receipt can be collected again even if the old hash disappeared.
    case.store.upsert_delivery(key="two@" + b, source_id=1, proposal_id=2, target="two", repo="Two",
                               commit_sha=b, agora_space="shared", agora_task=3, implementation="integrada",
                               verification="probada", declared=dict(what="Feature", commits=[b], agora_status="done"))
    Services.fix_delivery(service, did + 1, commit_sha=repos.other)
    row = case.collect(2, repo="Two", repositories=["Two"], commits_by_repo={}, commits=[b])
    assert (row["id"], row["commit_sha"], row["verification"]) == (did + 1, repos.other, "probada")
    assert len(case.store.q("SELECT * FROM deliveries")) == 2


def test_reject_changed_group_or_wrong_task_under_existing_key(case, repos):
    original = case.collect()
    with pytest.raises(DarwinError):
        case.collect(commits=[repos.head, repos.other], commits_by_repo={"One": [repos.head], "Two": [repos.other]})
    with case.store.tx() as c:
        c.execute("UPDATE deliveries SET agora_task=4")
    with pytest.raises(DarwinError):
        case.collect()
    assert case.store.one("SELECT id, agora_task FROM deliveries") == {"id": original["id"], "agora_task": 4}


def test_background_import_both_routes_retry_and_skips(case, repos, monkeypatch):
    task = {**case.task, "title": "Widget (Darwin 1, 2)"}
    radar = {**case.task, "id": 4, "title": "Radar #42", "space_id": "one"}
    pages = {"shared": [task], "one": [radar]}
    def urlopen(url, **kwargs):
        space = url.split("space_id=")[1].split("&")[0]
        return io.BytesIO(json.dumps({"tasks": pages[space]}).encode())
    monkeypatch.setattr("darwin_hoard.legacy.urllib.request.urlopen", urlopen)
    imp = LegacyImporter(case.store, lambda: case.inventory)
    def run():
        return imp.import_agora("http://local", spaces=pages).as_dict()
    assert run()["deliveries"] == 3
    rows = case.store.q("SELECT id, repo, commit_sha FROM deliveries ORDER BY id")
    assert [(r["repo"], r["commit_sha"]) for r in rows] == [
        ("One", f"{repos.base}, {repos.head}"), ("Two", repos.other), ("One", f"{repos.base}, {repos.head}")]
    case.store.set_state("deliveries", 3, "verification", "probada")
    with case.store.tx() as c:
        c.execute("UPDATE deliveries SET repo='Corrected', commit_sha=? WHERE id=3", (repos.base,))
    assert run()["deliveries"] == 3
    for t in (task, radar):
        t["commits_by_repo"] = {}
    report = run()
    # Without groups each commit is found in its own repository: the same receipts, nothing skipped.
    assert report["deliveries"] == 3 and report["skipped_count"] == 0
    assert case.store.one("SELECT repo, commit_sha, verification FROM deliveries WHERE id=3") == {
        "repo": "Corrected", "commit_sha": repos.base, "verification": "probada"}
    assert len(case.store.q("SELECT * FROM deliveries")) == 3



def test_fix_and_batch_keep_partial_scope_and_test_level(case, repos):
    did = case.store.upsert_delivery(key="partial", source_id=1, proposal_id=1, target="one", repo="One",
                                     commit_sha=repos.topic, implementation="parcial", verification="probada")
    service = SimpleNamespace(store=case.store, repo_roots=lambda: case.inventory.roots(["One"]), _agora_task=None)
    fixed = Services.fix_delivery(service, did, commit_sha=repos.base)
    assert fixed["status"] == "integrated" and fixed["implementation"] == "parcial"
    assert case.verify()[0]["status"] == "integrated"
    assert case.store.one("SELECT implementation, verification FROM deliveries") == {
        "implementation": "parcial", "verification": "probada"}


def test_destination_alias_must_resolve_once(case, repos):
    case.inventory = RepoMap(hub_repos=case.inventory.hub, custom={"Uno": {"repo": repos.one.name}})
    from darwin_hoard.task_commits import closed_group
    inventory = lambda: case.inventory
    repo, selected, _ = closed_group(case.task, "Uno", inventory)
    assert repo == "One" and selected == [repos.base, repos.head]
    mixed = {**case.task, "repositories": ["One", "Uno"],
             "commits_by_repo": {"One": [repos.base, repos.head], "Uno": [repos.other]}}
    with pytest.raises(DarwinError, match="aliases"):
        closed_group(mixed, "one", inventory)


def test_duplicate_git_object_under_short_and_full_names_is_ambiguous(case, repos):
    with pytest.raises(DarwinError):
        case.collect(repositories=["One"], commits_by_repo={}, commits=[repos.head[:10], repos.head])
