"""Attribute closed Ágora receipts consistently in collection and historical imports."""

from __future__ import annotations

import re
from pathlib import Path
from subprocess import SubprocessError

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


def closed_group(task: dict, target: str, repo_map) -> tuple[str, list[str], dict]:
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
    inventory = repo_map() if repo_map and (len(commits) > 1 or chosen not in named) else None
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
