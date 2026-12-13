"""Attribute closed Ágora receipts consistently in collection and historical imports."""

from __future__ import annotations

import re
from pathlib import Path
from subprocess import CalledProcessError, SubprocessError

from .errors import DarwinError
from .hoard_link._process import run_hidden
from .repo_map import norm


def task_commits(task: dict) -> list[str]:
    commits = task.get("commits")
    if not isinstance(commits, list) or not commits or not all(
            isinstance(sha, str) and re.fullmatch(r"[a-fA-F0-9]{7,64}", sha) for sha in commits):
        raise DarwinError("conflict", "The task has no usable commit list.")
    if len({sha.lower() for sha in commits}) != len(commits):
        raise DarwinError("conflict", "The task contains duplicate commits.", "El cierre repite commits.")
    return commits


def _repo_id(name) -> str:
    if isinstance(name, str) and (key := norm(name).removesuffix("hoard")):
        return key
    raise DarwinError("conflict", "Missing repository on the closed task.",
                      "Falta el nombre del repositorio en el cierre. El espacio por sí solo no lo identifica.")


def _primary_branch(git) -> str:
    """Match the historical verifier's main-first order. Never use the checked-out branch."""
    refs = git("for-each-ref", "--format=%(refname)", "refs/heads/main", "refs/remotes/origin/main").splitlines()
    if b"refs/heads/main" in refs:
        return "main"
    # A local master can be an unrelated topic. Require a matching upstream and
    # reject even a dangling remote HEAD pointing at a different default branch.
    remote = b"refs/remotes/origin/master"
    try:
        default = git("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    except CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        default = None
    if (b"refs/remotes/origin/main" in refs or default not in (None, remote)
            or git("for-each-ref", "--format=%(upstream)", "refs/heads/master") != remote
            or git("config", "--get", "branch.master.remote") != b"origin"
            or git("config", "--get", "branch.master.merge") != b"refs/heads/master"):
        raise DarwinError("conflict", "Cannot establish the primary branch from local references.",
                          "No se puede confirmar la rama principal con las referencias locales.")
    git("rev-parse", "--verify", "refs/remotes/origin/master^{commit}")
    return "master"


def _recover_closed(task, path, selected):
    """Match reviewed IDs through filter-repo, proving the exact changed blobs on main."""

    revision = task.get("submission_revision")
    if (task.get("status") != "done" or not path or not (path / ".git").exists()
            or task.get("reviewed") is not True or type(task.get("reviewed_submission_revision")) is not int
            or not task.get("owner") or not task.get("reviewer") or task["owner"] == task["reviewer"]
            or type(revision) is not int or revision < 1 or revision != task.get("reviewed_submission_revision")
            or task.get("reviewed_commits") != task["commits"]):
        raise DarwinError("conflict", "Recovery needs the exact reviewed closure and its repository.")

    def git(*args):
        return run_hidden(["git", "--no-replace-objects", "-C", str(path), *args],
                          timeout=20, capture_output=True, check=True).stdout.rstrip(b"\n")

    def change(sha):
        return git("diff-tree", "--root", "--no-commit-id", "--no-renames", "--no-abbrev", "-r", "-z", sha)

    try:
        if Path(git("rev-parse", "--show-toplevel").decode("utf-8")).resolve() != path:
            raise ValueError("not a repository root")
        branch = _primary_branch(git)
        ref = "refs/heads/" + branch
        head = git("rev-parse", "--verify", ref).decode("ascii")
        common = git("rev-parse", "--git-common-dir").decode("utf-8")
        mapping = path / common / "filter-repo" / "commit-map"
        raw = mapping.read_bytes()
        pairs = []
        for number, line in enumerate(raw.decode("ascii").splitlines()):
            columns = line.split()
            if not columns or (not number and columns == ["old", "new"]):
                continue
            if len(columns) != 2 or not all(re.fullmatch(r"[a-f0-9]{40}", col) for col in columns):
                raise ValueError("malformed map")
            pairs.append(columns)
        history = None
        resolved, proofs = [], []
        for short in selected:
            matches = [(a, b) for a, b in pairs if a.startswith(short.lower())]
            if len(matches) != 1 or git("rev-parse", "--disambiguate=" + short.lower()):
                raise ValueError("ambiguous or live ID")
            old, mapped = matches[0]
            if (mapped in (old, "0" * 40) or git("cat-file", "-t", mapped) != b"commit"
                    or sum(b == mapped for _, b in pairs) != 1):
                raise ValueError("missing or collapsed commit")
            signature = change(mapped)
            if not signature:
                raise ValueError("missing change")
            current = mapped
            try:
                git("merge-base", "--is-ancestor", mapped, head)
            except CalledProcessError as exc:
                if exc.returncode != 1:
                    raise
                # Metadata only narrows the search. Require identical paths,
                # modes and before/after blob IDs for every changed file.
                if history is None:
                    history = git("log", "--no-merges", "--format=%H%x00%at%x00%s", head).splitlines()
                meta = git("show", "-s", "--format=%at%x00%s", mapped)
                hits = [line.partition(b"\x00")[0].decode("ascii") for line in history
                        if line.partition(b"\x00")[2] == meta]
                equal = [sha for sha in hits if change(sha) == signature]
                if len(equal) != 1:
                    raise ValueError("no unique main equivalent")
                current = equal[0]
            git("merge-base", "--is-ancestor", current, head)
            resolved.append(current)
            proofs.append({"original": old, "mapped": mapped, "current": current})
        if (len(set(resolved)) != len(selected) or mapping.read_bytes() != raw or _primary_branch(git) != branch
                or git("rev-parse", "--verify", ref).decode("ascii") != head):
            raise ValueError("unstable mapping")
    except (OSError, SubprocessError, ValueError) as exc:
        raise DarwinError("conflict", "Cannot prove all rewritten changes on the primary branch.",
                          "Revisa el mapa de Git y los cambios de cada commit en la rama principal.") from exc
    return resolved, dict(rewrites=proofs, main_branch=branch, main_sha=head, submission_revision=revision)


def closed_group(task: dict, target: str, repo_map, *, recover_rewrites=False) -> tuple[str, list[str], dict]:
    """The Hub can replace the flat commit list on closure without updating its submission groups."""
    repos = task.get("repositories", [task.get("repo")])
    groups = task.get("commits_by_repo", {})
    if not isinstance(repos, list) or not repos or not isinstance(groups, dict):
        raise DarwinError("conflict", "Invalid task repositories.", "Revisa los repositorios declarados en la tarea.")
    named = {_repo_id(name): name for name in repos}
    by_id = {_repo_id(name): refs for name, refs in groups.items()}
    if (len(named) != len(repos) or len(by_id) != len(groups)
            or (task.get("repo") and _repo_id(task["repo"]) != _repo_id(repos[0]))):
        raise DarwinError("conflict", "Ambiguous task repositories.",
                          "Hay nombres equivalentes o el repositorio principal no coincide con la lista.")
    commits = task_commits(task)
    if groups:
        if (named.keys() != by_id.keys() or not all(isinstance(refs, list) and refs
                and all(isinstance(sha, str) for sha in refs) for refs in groups.values())
                or sorted(sha.lower() for refs in groups.values() for sha in refs) != sorted(sha.lower() for sha in commits)):
            raise DarwinError("conflict", "commits_by_repo does not cover the final repositories and commits.",
                              "El reparto por repositorio no coincide con el cierre. Revisa todos los grupos y commits.")
    elif len(named) > 1:
        raise DarwinError("conflict", "Missing commits_by_repo for a multi-repository task.",
                          "Falta el reparto de commits por repositorio. Revisa el cierre en el Ágora.")

    chosen = _repo_id(target)
    inventory = repo_map() if repo_map and (recover_rewrites or len(commits) > 1 or chosen not in named) else None
    paths = {}
    if inventory:
        # Match app slugs and registered aliases, never the task's umbrella space.
        paths = {key: _path(inventory, name) for key, name in named.items()}
        destination = _path(inventory, target) or paths.get(chosen)
        if destination:
            matches = [key for key, path in paths.items() if path == destination]
            if len(matches) != 1 or (chosen in named and chosen != matches[0]):
                raise DarwinError("conflict", f"Ambiguous repository aliases for {target}.",
                                  f"Revisa los alias del destino {target} y los repositorios declarados.")
            chosen = matches[0]
    if chosen not in named:
        raise DarwinError("conflict", f"No unique repository for {target}.",
                          f"No hay un único repositorio declarado para {target}. Revisa el destino de la propuesta.")
    repo = named[chosen]
    selected = by_id.get(chosen, commits)
    if recover_rewrites:
        resolved, proof = _recover_closed(task, paths.get(chosen), selected)
        return repo, resolved, dict(repository_count=len(named), **proof)
    if len(commits) > 1:
        # Older flat lists can silently mix repositories even when only one name is present.
        path = paths.get(chosen)
        if not path or not (path / ".git").exists():
            raise DarwinError("conflict", f"Cannot locate a unique local repository for {repo}.",
                              f"Revisa el inventario y los alias de {repo} antes de atribuir varios commits.")
        _check_local(path, repo, selected)
    return repo, selected, {"repository_count": len(named)}


def _path(inventory, name: str) -> Path | None:
    hit = inventory.resolve(name) or {}
    if not hit.get("path") or hit.get("subdir"):
        return None
    path = Path(hit["path"]).resolve()
    # RepoMap normally picks one exact match. An ambiguous spelling cannot attest a receipt.
    if any(Path(p).resolve() != path for n, p in inventory.hub.items()
           if norm(n).removesuffix("hoard") == _repo_id(name)):
        raise DarwinError("conflict", f"Ambiguous repository paths for {name}.",
                          f"El inventario tiene varias rutas posibles para {name}.")
    return path


def _check_local(path: Path, repo: str, selected: list[str]) -> None:
    try:
        lines = run_hidden(["git", "--no-replace-objects", "-C", str(path), "cat-file",
                            "--batch-check=%(objectname) %(objecttype)"], timeout=10, capture_output=True,
                           text=True, check=True, input="".join(sha + "\n" for sha in selected)).stdout.splitlines()
    except (OSError, SubprocessError) as exc:
        raise DarwinError("conflict", f"Could not inspect {repo}.", f"No se ha podido comprobar {repo}.") from exc
    if len(lines) != len(selected) or len(set(lines)) != len(selected):
        raise DarwinError("conflict", f"Duplicate or unresolved commit for {repo}.",
                          f"Hay commits repetidos o ambiguos en el grupo de {repo}.")
    for sha, line in zip(selected, lines, strict=True):
        if not line.endswith(" commit") or not line.startswith(sha.lower()):
            raise DarwinError("conflict", f"Cannot attribute {sha} to {repo}.",
                              f"No consta el commit {sha} en {repo}. Revisa si el cierre mezcla repositorios.")
