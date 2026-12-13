"""Closures that name several repositories in one field, possessive names and apps folded into another repository."""

import pytest

from darwin_hoard.errors import DarwinError
from darwin_hoard.repo_map import RepoMap, norm
from darwin_hoard.task_commits import closed_group
from tests.test_task_receipts import case, repos  # noqa: F401 - fixtures


def test_split_repos_reads_one_field_with_several_names():
    from darwin_hoard.task_commits import split_repos

    assert split_repos("Hoard Hub + Faustus") == ["Hoard Hub", "Faustus"]
    assert split_repos("Faustus, Prospero's Hoard") == ["Faustus", "Prospero's Hoard"]
    assert split_repos("Writers hoard desktop") == ["Writers hoard desktop"]


@pytest.mark.parametrize("field", ["repo", "repositories"])
def test_collect_resolves_each_commit_in_its_own_repository(case, repos, field):  # noqa: F811
    combined = "One + Two"
    changes = dict(repo=combined, repositories=[combined] if field == "repositories" else None, commits_by_repo={})
    if field == "repo":
        changes.pop("repositories")
        case.task.pop("repositories", None)
    one = case.collect(1, **changes)
    two = case.collect(2, **changes)
    assert (one["repo"], one["commit_sha"]) == ("One", f"{repos.base}, {repos.head}")
    assert (two["repo"], two["commit_sha"]) == ("Two", repos.other)
    assert one["declared"]["commits_by_repo"] == {"One": [repos.base, repos.head], "Two": [repos.other]}


def test_a_commit_found_in_no_declared_repository_is_refused(case, repos):  # noqa: F811
    task = dict(case.task, repo="One + Two", repositories=["One + Two"], commits_by_repo={},
                commits=[repos.base, "f" * 40])
    with pytest.raises(DarwinError, match="exactly one declared repository"):
        closed_group(task, "one", lambda: case.inventory)


def test_possessive_names_keep_their_own_s(repos):  # noqa: F811
    assert norm("Borges's Hoard") == "borgeshoard"
    assert norm("Galton's Hoard") == norm("GaltonsHoard") == norm("galton hoard")
    task = dict(id=1, status="done", repo="Borges's Hoard", commits=[repos.base])
    assert closed_group(task, "borges", None)[0] == "Borges's Hoard"
    inventory = RepoMap(hub_repos={"Writers hoard desktop": str(repos.one)})
    assert inventory.resolve("borges")["subdir"] == "publishing/borges"
    assert inventory.resolve("BorgesHoard")["subdir"] == "publishing/borges"


def test_folded_app_accepts_every_commit_made_in_its_host(repos):  # noqa: F811
    inventory = RepoMap(hub_repos={repos.one.name: str(repos.one)},
                        custom={"Uno's Hoard": {"repo": repos.one.name, "subdir": "uno"}})
    task = dict(id=1, status="done", repo="Uno's Hoard", commits=[repos.base, repos.head])
    assert closed_group(task, "uno", lambda: inventory)[1] == [repos.base, repos.head]
    with pytest.raises(DarwinError):
        closed_group(dict(task, commits=[repos.base, repos.other]), "uno", lambda: inventory)
