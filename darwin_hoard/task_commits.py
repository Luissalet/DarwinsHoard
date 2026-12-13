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
            current, match = mapped, "ancestor"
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
                match = "blobs"
                if not equal and len(hits) == 1:
                    # Rebased onto a different base: same author time, subject and changed paths with
                    # modes, but other blob IDs. Still the same reviewed change, recorded as such.
                    def paths(raw):
                        fields = raw.split(b"\x00")
                        return sorted((meta.split(b" ")[:2] + [meta.split(b" ")[-1], name])
                                      for meta, name in zip(fields[0::2], fields[1::2]) if meta)
                    if paths(change(hits[0])) == paths(signature):
                        equal, match = hits, "paths"
                if len(equal) != 1:
                    raise ValueError("no unique main equivalent")
                current = equal[0]
            git("merge-base", "--is-ancestor", current, head)
            resolved.append(current)
            proofs.append({"original": old, "mapped": mapped, "current": current,
                           **({"match": "same paths, rebased"} if match == "paths" else {})})
        if (len(set(resolved)) != len(selected) or mapping.read_bytes() != raw or _primary_branch(git) != branch
                or git("rev-parse", "--verify", ref).decode("ascii") != head):
            raise ValueError("unstable mapping")
    except (OSError, SubprocessError, ValueError) as exc:
        raise DarwinError("conflict", "Cannot prove all rewritten changes on the primary branch.",
                          "Revisa el mapa de Git y los cambios de cada commit en la rama principal.") from exc
    return resolved, dict(rewrites=proofs, main_branch=branch, main_sha=head, submission_revision=revision)


#: «Hoard Hub + Faustus», «Faustus, Prospero», «Faustus & Prospero», «Faustus y Prospero»: one field, several repositories.
_REPO_SEPARATORS = re.compile(r"\s*(?:\+|,|;|&|\s(?:y|and)\s)\s*", re.I)


def split_repos(value) -> list:
    """The repositories one ``repo`` field declares. Older closures wrote several names in a single string."""
    if not isinstance(value, str):
        return [value]
    parts = [part.strip() for part in _REPO_SEPARATORS.split(value) if part.strip()]
    return parts or [value]


def _loose(key: str) -> str:
    return key[:-1] if key.endswith("s") else key


def _pick(chosen: str, named: dict) -> str:
    """The declared repository a target names. « borges » finds « Borges's Hoard » and « BorgesHoard »."""
    if chosen in named:
        return chosen
    hits = [key for key in named if _loose(key) == _loose(chosen)]
    return hits[0] if len(hits) == 1 else chosen


def _assign(commits: list[str], named: dict, inventory) -> dict[str, list[str]]:
    """Resolve every commit of a multi-repository closure in its own local repository."""
    if not inventory:
        raise DarwinError("conflict", "Missing commits_by_repo for a multi-repository task.",
                          "Falta el reparto de commits por repositorio y no hay inventario para resolverlos.")
    homes: dict[str, set[str]] = {sha: set() for sha in commits}
    seen: dict[Path, str] = {}
    for key, name in named.items():
        path = _path(inventory, name)
        if not path or not (path / ".git").exists():
            raise DarwinError("conflict", f"Cannot locate a unique local repository for {name}.",
                              f"Revisa el inventario y los alias de {name} para repartir los commits.")
        if path in seen:
            raise DarwinError("conflict", f"{seen[path]} and {name} are the same repository.",
                              f"{seen[path]} y {name} son el mismo repositorio. Declara uno solo.")
        seen[path] = name
        for sha in _present(path, name, commits) + _rewritten(path, commits):
            homes[sha].add(key)
    lost = [sha for sha, keys in homes.items() if len(keys) != 1]
    if lost:
        raise DarwinError("conflict", f"Cannot place {', '.join(lost)} in exactly one declared repository.",
                          f"No se puede situar {', '.join(lost)} en uno solo de los repositorios declarados.")
    return {key: [sha for sha in commits if key in homes[sha]] for key in named}


def closed_group(task: dict, target: str, repo_map, *, recover_rewrites=False) -> tuple[str, list[str], dict]:
    """The Hub can replace the flat commit list on closure without updating its submission groups."""
    repos = task.get("repositories")
    if repos is None:
        repos = [task.get("repo")]
    if isinstance(repos, list):
        repos = [part for name in repos for part in split_repos(name)]
    groups = task.get("commits_by_repo") or {}
    if not isinstance(repos, list) or not repos or not isinstance(groups, dict):
        raise DarwinError("conflict", "Invalid task repositories.", "Revisa los repositorios declarados en la tarea.")
    named = {_repo_id(name): name for name in repos}
    by_id = {_repo_id(name): refs for name, refs in groups.items()}
    if (len(named) != len(repos) or len(by_id) != len(groups)
            or (task.get("repo") and _repo_id(split_repos(task["repo"])[0]) != _repo_id(repos[0]))):
        raise DarwinError("conflict", "Ambiguous task repositories.",
                          "Hay nombres equivalentes o el repositorio principal no coincide con la lista.")
    commits = task_commits(task)
    extra: dict = {}
    cached: list = []

    def load():
        if not cached:
            cached.append(repo_map() if repo_map else None)
        return cached[0]

    if groups:
        if (named.keys() != by_id.keys() or not all(isinstance(refs, list) and refs
                and all(isinstance(sha, str) for sha in refs) for refs in groups.values())
                or sorted(sha.lower() for refs in groups.values() for sha in refs) != sorted(sha.lower() for sha in commits)):
            raise DarwinError("conflict", "commits_by_repo does not cover the final repositories and commits.",
                              "El reparto por repositorio no coincide con el cierre. Revisa todos los grupos y commits.")
    elif len(named) > 1:
        by_id = _assign(commits, named, load())
        extra["commits_by_repo"] = {named[key]: refs for key, refs in by_id.items()}

    chosen = _pick(_repo_id(target), named)
    inventory = load() if repo_map and (recover_rewrites or len(commits) > 1 or chosen not in named) else None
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
    if not selected:
        raise DarwinError("conflict", f"No commit of the closure belongs to {repo}.",
                          f"Ningún commit del cierre pertenece a {repo}.")
    if recover_rewrites:
        resolved, proof = _recover_closed(task, paths.get(chosen), selected)
        return repo, resolved, dict(repository_count=len(named), **extra, **proof)
    if len(commits) > 1:
        # Older flat lists can silently mix repositories even when only one name is present.
        path = paths.get(chosen)
        if not path or not (path / ".git").exists():
            raise DarwinError("conflict", f"Cannot locate a unique local repository for {repo}.",
                              f"Revisa el inventario y los alias de {repo} antes de atribuir varios commits.")
        _check_local(path, repo, selected)
    return repo, selected, {"repository_count": len(named), **extra}


def _path(inventory, name: str) -> Path | None:
    hit = inventory.resolve(name) or {}
    if not hit.get("path"):
        return None
    # An app folded into another (Galton into Pygmalion) keeps committing in the host repository:
    # the host's path is where its later commits live, and _check_local still proves each one.
    path = Path(hit["path"]).resolve()
    # RepoMap normally picks one exact match. An ambiguous spelling cannot attest a receipt; a configured or
    # built-in alias is an explicit choice and wins over an old inventory entry with the same name.
    if hit.get("via") == "inventory" and any(Path(p).resolve() != path for n, p in inventory.hub.items()
                                             if norm(n).removesuffix("hoard") == _repo_id(name)):
        raise DarwinError("conflict", f"Ambiguous repository paths for {name}.",
                          f"El inventario tiene varias rutas posibles para {name}.")
    return path


def _present(path: Path, repo: str, commits: list[str]) -> list[str]:
    """The commits that resolve to exactly one commit object in ``path``."""
    try:
        lines = run_hidden(["git", "--no-replace-objects", "-C", str(path), "cat-file",
                            "--batch-check=%(objectname) %(objecttype)"], timeout=10, capture_output=True,
                           text=True, check=True, input="".join(sha + "\n" for sha in commits)).stdout.splitlines()
    except (OSError, SubprocessError) as exc:
        raise DarwinError("conflict", f"Could not inspect {repo}.", f"No se ha podido comprobar {repo}.") from exc
    if len(lines) != len(commits):
        raise DarwinError("conflict", f"Could not inspect {repo}.", f"No se ha podido comprobar {repo}.")
    return [sha for sha, line in zip(commits, lines) if line.endswith(" commit") and line.startswith(sha.lower())]


def _rewritten(path: Path, commits: list[str]) -> list[str]:
    """Commits a history rewrite of ``path`` renamed (its filter-repo map lists them). Only places a commit in a
    repository; collecting it still goes through _recover_closed, which proves every changed file on main."""
    try:
        olds = [line.split()[0] for line in (path / ".git" / "filter-repo" / "commit-map").read_text("ascii").splitlines()
                if line.strip() and not line.startswith("old")]
    except (OSError, ValueError, IndexError):
        return []
    return [sha for sha in commits if sum(old.startswith(sha.lower()) for old in olds) == 1]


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
