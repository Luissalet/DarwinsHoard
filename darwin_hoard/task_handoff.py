"""Send Darwin proposals and hypothesis steps to the Agora."""

from __future__ import annotations

from pathlib import Path
from subprocess import SubprocessError
import re
import time
from urllib.parse import urlencode

from . import hypotheses
from .brief import _markdown_ref
from .debate import SPACE, Fetch
from .errors import DarwinError
from .hoard_link._process import run_hidden
from .repo_map import norm
from .store import Store
from .task_commits import _primary_branch, closed_group, task_commits


def _request(hub: str, headers: dict, fetch: Fetch, path: str, payload: dict | None = None) -> dict:
    if payload is None:
        status, response, reason = fetch(hub + path, method="GET", timeout=10.0, headers=headers)
    else:
        status, response, reason = fetch(hub + path, payload, method="POST", timeout=15.0, headers=headers)
    if status != 200 or not isinstance(response, dict) or not response.get("ok"):
        error = response.get("error") if isinstance(response, dict) else reason
        raise DarwinError("unavailable", error or "The Agora could not open the task.")
    return response


def _task(hub: str, headers: dict, fetch: Fetch, task_id: int, space: str) -> dict:
    response = _request(hub, headers, fetch, f"/api/agora/tasks/{task_id}?{urlencode({'space_id': space})}")
    return response["task"]


def _reserve_space(store: Store, proposal: dict, hub: str, headers: dict, fetch: Fetch) -> str:
    declared = proposal.get("declared") or {}
    if declared.get("handoff_space"):
        return declared["handoff_space"]
    directory = _request(hub, headers, fetch, "/api/agora/spaces")
    target = proposal.get("target")
    space = next((row["id"] for row in directory["spaces"] if row["id"] == target), SPACE)
    # Reserve the route before sending so a timeout can be retried in the same space.
    with store.tx() as c:
        c.execute(
            "UPDATE proposals SET declared=json_set(COALESCE(declared, '{}'), '$.handoff_space', ?) "
            "WHERE id=? AND json_extract(declared, '$.handoff_space') IS NULL",
            (space, proposal["id"]),
        )
        return c.execute(
            "SELECT json_extract(declared, '$.handoff_space') FROM proposals WHERE id=?", (proposal["id"],)
        ).fetchone()[0]


def _receipt(hub: str, space: str, task_id: int, thread_id: int, *, existing: bool) -> dict:
    return {"id": task_id, "space": space, "url": f"{hub}/?{urlencode({'space_id': space})}#agora-{thread_id}",
            "existing": existing}


def hypothesis_steps(store: Store, idea_id: int, hub: str) -> dict:
    result = hypotheses.steps(store, idea_id)
    tasks = store.q(
        "SELECT t.step_id, t.agora_task, t.agora_thread, t.agora_status FROM hypothesis_step_tasks t "
        "JOIN hypothesis_steps s ON s.id=t.step_id WHERE s.idea_id=?",
        (idea_id,),
    )
    receipts = {}
    for item in tasks:
        receipt = _receipt(hub, SPACE, item["agora_task"], item["agora_thread"], existing=True)
        if item["agora_status"]:
            receipt["status"] = item["agora_status"]
        receipts[item["step_id"]] = receipt
    for step in result["items"]:
        if step["id"] in receipts:
            step["task"] = receipts[step["id"]]
    return result


def create_hypothesis_step_task(store: Store, idea_id: int, step_id: int, hub: str, headers: dict, fetch: Fetch) -> dict:
    step = store.one(
        "SELECT s.title, t.agora_task, t.agora_thread FROM hypothesis_steps s "
        "LEFT JOIN hypothesis_step_tasks t ON t.step_id=s.id WHERE s.idea_id=? AND s.id=?",
        (idea_id, step_id),
    )
    if not step:
        raise DarwinError("not_found", "No such step on this hypothesis.", status=404)
    if step["agora_task"] is not None:
        return _receipt(hub, SPACE, step["agora_task"], step["agora_thread"], existing=True)

    item = hypotheses.get(store, idea_id)
    source = item["ref"]["uri"]
    citations = "\n".join("- " + _markdown_ref(passage["source"], "Revisión") for passage in item["evidence"])
    body = "\n\n".join((f"Hipótesis de Darwin: <{source}>", item["claim"], f"Próximo paso: {step['title']}",
                        "Pasajes citados:\n" + citations))
    response = _request(hub, headers, fetch, "/api/agora/task_add", {
        "agent": "darwin",
        "space_id": SPACE,
        "title": step["title"][:300],
        "body": body,
        "origin_ref": f"{source}#step:{step_id}",
        "kind": "research",
    })
    task = response["task"]
    with store.tx() as c:
        c.execute("INSERT INTO hypothesis_step_tasks(step_id,agora_task,agora_thread) VALUES (?,?,?) "
                  "ON CONFLICT(step_id) DO NOTHING", (step_id, task["id"], task["thread_id"]))
    return _receipt(hub, SPACE, task["id"], task["thread_id"], existing=bool(response.get("existing")))


def refresh_hypothesis_step_task(store: Store, idea_id: int, step_id: int, hub: str, headers: dict, fetch: Fetch) -> dict:
    linked = store.one(
        "SELECT t.agora_task, t.agora_thread FROM hypothesis_step_tasks t "
        "JOIN hypothesis_steps s ON s.id=t.step_id WHERE s.idea_id=? AND s.id=?",
        (idea_id, step_id),
    )
    if not linked:
        raise DarwinError("not_found", "No task is linked to this step.")
    task_id = linked["agora_task"]
    status = _task(hub, headers, fetch, task_id, SPACE).get("status")
    if not status:
        raise DarwinError("unavailable", "The Agora did not report a task status.")

    with store.tx() as c:
        if status == "done":
            # A later manual reopening stays in effect until a new closing transition.
            c.execute("UPDATE hypothesis_steps SET done=1 WHERE id=? AND "
                      "(SELECT agora_status FROM hypothesis_step_tasks WHERE step_id=?) IS NOT 'done'",
                      (step_id, step_id))
        c.execute("UPDATE hypothesis_step_tasks SET agora_status=? WHERE step_id=?", (status, step_id))
        done = c.execute("SELECT done FROM hypothesis_steps WHERE id=?", (step_id,)).fetchone()["done"]
    receipt = _receipt(hub, SPACE, task_id, linked["agora_thread"], existing=True)
    return {"task": {**receipt, "status": status}, "done": bool(done)}


def _approved_main(task: dict, repo_map, ancestors=()) -> dict:
    """Only attest a reviewed snapshot in the registered space's primary branch."""
    repo, revision, commits = task.get("repo"), task.get("submission_revision"), task["commits"]
    # A task the Ágora already closed stands on its closure: its commits still have to be full IDs on main.
    # One still waiting for closure needs its current approval.
    pending = task.get("status") != "done"
    if ((pending and (task.get("reviewed") is not True or not task.get("reviewer") or not task.get("owner")
                      or task["owner"] == task["reviewer"] or type(revision) is not int or revision < 1
                      or task.get("reviewed_submission_revision") != revision or task.get("reviewed_commits") != commits))
            or not repo or task.get("repositories") != [repo] or task.get("commits_by_repo")
            or not all(len(sha) in (40, 64) for sha in commits)):
        raise DarwinError("conflict", "A current approval for exact commits in one repository is required.")
    inventory = repo_map()
    workspace = inventory.spaces.get(task["space_id"])
    names = {norm(repo), norm(f"{repo} Hoard")}
    matches = [Path(path).resolve() for name, path in inventory.hub.items() if norm(name) in names]
    # A closed task in a shared space (mejoras, ecosystem) names its repository; the space's workspace is not it.
    if (len(matches) != 1 or not (matches[0] / ".git").exists()
            or (pending and (not workspace or matches[0] != Path(workspace).resolve()))):
        raise DarwinError("conflict", "The repository must match the registered workspace unambiguously.")

    def git(*args):
        return run_hidden(["git", "--no-replace-objects", "-C", str(matches[0]), *args],
                          timeout=10, capture_output=True, check=True).stdout.strip()

    try:
        branch = _primary_branch(git)
        ref = "refs/heads/" + branch + "^{commit}"
        main = git("rev-parse", "--verify", ref).decode("ascii")
        for sha in commits:
            if len(sha) != len(main) or git("cat-file", "-t", sha) != b"commit":
                raise DarwinError("conflict", "Expected a full commit ID.")
            git("merge-base", "--is-ancestor", sha, main)
            for parent in ancestors:
                if (not re.fullmatch(r"[a-fA-F0-9]+", parent) or len(parent) != len(main)
                        or parent.lower() == sha.lower() or git("cat-file", "-t", parent) != b"commit"):
                    raise DarwinError("conflict", "A continuation requires distinct full commit IDs.")
                git("merge-base", "--is-ancestor", parent, sha)
        if git("rev-parse", "--verify", ref).decode("ascii") != main or _primary_branch(git) != branch:
            raise DarwinError("conflict", "The primary branch changed during verification.")
    except (OSError, SubprocessError) as exc:
        raise DarwinError("conflict", "Could not confirm all reviewed commits on the local primary branch.",
                          "No se pudieron confirmar todos los commits revisados en la rama principal local.") from exc
    return {"main_sha": main, "main_branch": branch, "submission_revision": revision}


def _proposal_refs(task, *, include_title=False):
    """Read explicit declarations, rejecting broken links rather than guessing."""
    refs = set()
    fields = ("origin_ref", "body", "result")
    for field in fields + (("title",) if include_title else ()):
        text = (task.get(field) or "").strip()
        # Reject the entire declaration if any reference has a malformed ID.
        for marker in re.finditer(r"hoard://darwin/proposal/", text):
            identifier = re.match(r"""([1-9]\d*)(?=$|[\s\]\)\}>»"'’”`*]|[.,;:](?!\w))""", text[marker.end():])
            if not identifier or (marker.start() and text[marker.start() - 1] not in " \t\r\n([<{«\"'‘“`*"):
                raise DarwinError("conflict", "Malformed proposal reference.")
            refs.add(identifier[1])
        # Older tasks use an initial standalone declaration, e.g. "Darwin 42."
        header = re.match(r"^Darwin #?([1-9]\d*)\.(?:\s|$)", text)
        if header:
            refs.add(header[1])
    return refs


def _continuation(task, p, parent, revision, corrected_from=()):
    refs = _proposal_refs(task)
    origin = task.get("origin_ref")
    if (refs != {str(p["id"])} or (origin and origin != f"hoard://darwin/proposal/{p['id']}")
            or not parent or not revision or parent["implementation"] != "parcial"
            or any(parent[k] != p[k] for k in ("source_id", "target", "agora_space"))
            or parent["proposal_id"] != p["id"] or not parent["agora_task"]
            or task["id"] <= parent["agora_task"] or task["repo"] != parent["repo"]):
        raise DarwinError("conflict", "Check the prior partial receipt and explicit proposal reference.",
                          "Revisa la entrega parcial y la referencia explícita a la propuesta en la tarea.")
    return parent_commits(task_commits(parent["declared"]), parent["commit_sha"], corrected_from)


def _split_shas(value) -> list[str]:
    return [sha for sha in re.split(r"[\s,;]+", str(value or "")) if sha]


def parent_commits(declared: list[str], commit_sha, corrected_from=()) -> list[str]:
    """The commits a receipt stands for. The stored ``commit_sha`` wins when it is the declared list, when every
    declared (maybe abbreviated) ID is the prefix of exactly one stored ID, or when a recorded fix of the receipt
    replaced the declared list (a rewritten history mapped to today's commits). Anything else names the clash."""
    stored = _split_shas(commit_sha)
    if [s.lower() for s in stored] == [s.lower() for s in declared]:
        return stored
    if not stored:
        raise DarwinError("conflict", "The receipt has no stored commits.", "La entrega no guarda commits.")
    hits = {d: [s for s in stored if s.lower().startswith(d.lower())] for d in declared}
    clashes = {d: h for d, h in hits.items() if len(h) > 1}
    if clashes:
        detail = "; ".join(f"{d} → {', '.join(h)}" for d, h in clashes.items())
        raise DarwinError("conflict", f"Ambiguous abbreviated commits in the receipt: {detail}.",
                          f"Commits abreviados ambiguos en la entrega: {detail}.")
    if all(len(h) == 1 for h in hits.values()) and len({h[0] for h in hits.values()}) == len(stored):
        return stored
    declared_text = {", ".join(declared).lower(), ",".join(declared).lower()}
    if any(str(old or "").lower() in declared_text for old in corrected_from):
        return stored
    missing = [d for d, h in hits.items() if not h]
    extra = [s for s in stored if not any(s in h for h in hits.values())]
    raise DarwinError("conflict", "The receipt does not identify a unique set of commits: declared "
                      f"{', '.join(declared)} not among the stored {', '.join(stored)}"
                      + (f" (no match for {', '.join(missing)})" if missing else "")
                      + (f" (stored only: {', '.join(extra)})" if extra else "") + ".",
                      "Corrige la entrega con darwin_delivery_fix para que los commits declarados y los guardados casen.")


def _invalid_receipt(old: dict | None, target: str, repo_map) -> str:
    """Why the linked task cannot be a receipt, or a conflict when it can."""
    if old is None:
        return "la tarea enlazada no se puede leer"
    if old.get("status") != "done":
        raise DarwinError("conflict", "The linked task is still open: collect it when it closes.",
                          "La tarea enlazada sigue abierta; recógela cuando se cierre.")
    reasons = []
    for recover in (False, True):
        try:
            closed_group(old, target, repo_map, recover_rewrites=recover)
        except DarwinError as exc:
            reasons.append(exc.hint or str(exc))
        else:
            raise DarwinError("conflict", "The linked task is a valid receipt: collect it directly.",
                              "La tarea enlazada sirve como recibo: recógela sin sustituirla.")
    return " / ".join(dict.fromkeys(reasons))


def _on_primary(repo_map, repo: str, commits: list[str]) -> dict:
    """Every commit is a full ID on the primary branch of the repository the name resolves to."""
    from .task_commits import _path
    path = _path(repo_map(), repo) if repo_map else None
    if not path or not (path / ".git").exists():
        raise DarwinError("conflict", f"Cannot locate the local repository of {repo}.",
                          f"No se encuentra el repositorio local de {repo}.")

    def git(*args):
        return run_hidden(["git", "--no-replace-objects", "-C", str(path), *args],
                          timeout=10, capture_output=True, check=True).stdout.strip()

    try:
        branch = _primary_branch(git)
        main = git("rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}").decode("ascii")
        full = []
        for sha in commits:
            resolved = git("rev-parse", "--verify", f"{sha}^{{commit}}").decode("ascii")
            git("merge-base", "--is-ancestor", resolved, main)
            full.append(resolved)
    except (OSError, SubprocessError) as exc:
        raise DarwinError("conflict", f"Not every commit is on the primary branch of {repo}.",
                          f"No todos los commits están en la rama principal de {repo}.") from exc
    return {"commits": full, "main_branch": branch, "main_sha": main}


def collect_replacing(store: Store, p: dict, task_id: int, implementation: str, what: str, hub: str, headers: dict,
                      fetch: Fetch, repo_map, *, task_space: str = "", evidence_repo: str = "",
                      evidence_commits: list[str] | None = None) -> dict:
    """The linked task cannot be a receipt (no repository, an unrecoverable closure): collect from explicit evidence,
    either a later closed task that names the proposal or a repository with commits on its primary branch.
    The proposal's history keeps the invalid receipt and why."""
    if not p["target"] or not p["agora_space"] or not p["agora_task"]:
        raise DarwinError("conflict", "The proposal has no linked task to replace.")
    if not what.strip() or implementation not in ("integrada", "parcial"):
        raise DarwinError("invalid", "Specify the delivered change and its scope.")
    old_space, old_id = p["agora_space"], p["agora_task"]
    try:
        old = _task(hub, headers, fetch, old_id, old_space)
    except DarwinError:
        old = None
    reason = _invalid_receipt(old, p["target"], repo_map)
    if evidence_commits:
        if task_id != old_id or not evidence_repo.strip():
            raise DarwinError("invalid", "Explicit evidence needs the linked task_id, a repository and commits.")
        source = {"id": old_id, "space_id": old_space, "status": "done", "repo": evidence_repo.strip(),
                  "repositories": [evidence_repo.strip()], "commits": list(evidence_commits), "commits_by_repo": {}}
        space, kind = old_space, "explicit"
    else:
        space = task_space or old_space
        source = _task(hub, headers, fetch, task_id, space)
        text = " ".join(str(source.get(k) or "") for k in ("title", "body", "result", "origin_ref"))
        if (task_id == old_id or source.get("status") != "done" or source.get("space_id") != space
                or not re.search(rf"(?:hoard://darwin/proposal/|\bDarwin #?){p['id']}(?!\d)", text)):
            raise DarwinError("conflict", "The evidence task must be another closed task that names the proposal.",
                              f"La tarea de evidencia debe estar cerrada y nombrar la propuesta (Darwin {p['id']}).")
        kind = "task"
    repo, commits, proof = closed_group(source, p["target"], repo_map)
    main = _on_primary(repo_map, repo, commits)
    commits = main.pop("commits")
    note = f"Recibo original {old_space}#{old_id} inválido: {reason}"
    with store.tx() as c:
        if kind == "task":
            store._write_state(c, "proposals", p["id"], "agora_task", old_id, task_id, "agent", note)
            c.execute("UPDATE proposals SET agora_space=? WHERE id=?", (space, p["id"]))
        else:
            c.execute("INSERT INTO history(entity, entity_id, field, old, new, at, by, note) VALUES "
                      "('proposals', ?, 'receipt', ?, ?, ?, 'agent', ?)",
                      (p["id"], f"{old_space}#{old_id}", f"{evidence_repo.strip()}@{commits[-1][:12]}", time.time(), note))
    p = store.one("SELECT * FROM proposals WHERE id=?", (p["id"],))
    did = store.upsert_delivery(
        key=f"{p['key']}@{commits[-1]}", linked_task_tip=commits[-1], source_id=p["source_id"], target=p["target"],
        proposal_id=p["id"], capability_key=p["capability_key"], repo=repo, commit_sha=", ".join(commits),
        implementation=implementation, verification="documentada", agora_space=p["agora_space"], agora_task=p["agora_task"],
        declared={"what": what.strip(), "commits": commits, "agora_status": "done", "evidence": kind,
                  "invalid_receipt": {"space": old_space, "task": old_id, "reason": reason}, **proof, **main})
    return store.one("SELECT * FROM deliveries WHERE id=?", (did,))


def _parallel(task, p, repo_map, hub, headers, fetch):
    """Keep the original assignment while recording another team's reviewed work."""
    original = p["agora_task"]
    revision = task.get("submission_revision")
    if (task["status"] != "done" or task["id"] <= original or not task.get("owner") or not task.get("reviewer")
            or task["owner"] == task["reviewer"] or task.get("reviewed") is not True
            or type(revision) is not int or revision < 1 or revision != task.get("reviewed_submission_revision")
            or task.get("reviewed_commits") != task.get("commits")
            or task.get("repositories") != [task.get("repo")] or task.get("commits_by_repo")):
        raise DarwinError("conflict", "Use a later closed and reviewed task for one repository.",
                          "Indica una tarea posterior, cerrada y revisada, de un único repositorio.")
    uri = f"hoard://darwin/proposal/{p['id']}"
    refs = _proposal_refs(task, include_title=True)
    if task.get("origin_ref") and task["origin_ref"] != uri:
        raise DarwinError("conflict", "The task has a different origin.")
    if not refs:
        # A team may explicitly cite the original Ágora task instead of its Darwin URI.
        text = " ".join(task.get(k) or "" for k in ("body", "title", "result"))
        ids = set(re.findall(r"(?<![\w/])#([1-9]\d*)\b", text))
        if ids == {str(original)}:
            parent = _task(hub, headers, fetch, original, p["agora_space"])
            if (parent.get("origin_ref") == uri and parent.get("id") == original
                    and parent.get("space_id") == p["agora_space"]):
                refs.add(str(p["id"]))
    if refs != {str(p["id"])}:
        raise DarwinError("conflict", "Check the proposal reference in the parallel task.",
                          "La tarea paralela debe citar esta propuesta o su tarea de origen.")
    repo, commits, proof = closed_group(task, p["target"], repo_map)
    main = _on_primary(repo_map, repo, commits)
    full = main.pop("commits")
    return repo, full, {**proof, **main, "parallel_to": original, "review_revision": revision}


def collect(store: Store, proposal_id: int, task_id: int, implementation: str, what: str,
            hub: str, headers: dict, fetch: Fetch, *, verify_main: bool = False, repo_map=None, recover_rewrites: bool = False,
            parallel_to: int | None = None, continuation_of: int | None = None, parent_revision: str | None = None, replace_invalid_task: bool = False,
            task_space: str = "", evidence_repo: str = "", evidence_commits: list[str] | None = None) -> dict:
    """Collect a declared result only from the linked task. Tests remain a separate decision."""
    p = store.one("SELECT * FROM proposals WHERE id=?", (proposal_id,))
    if not p:
        raise DarwinError("not_found", "No such proposal.")
    parallel = parallel_to is not None
    if parallel and (parallel_to != p["agora_task"] or continuation_of is not None or parent_revision is not None
                     or replace_invalid_task or recover_rewrites or not verify_main or not repo_map):
        raise DarwinError("conflict", "Confirm the original task and check the primary branch.")
    if replace_invalid_task:
        if continuation_of is not None or recover_rewrites:
            raise DarwinError("invalid", "Replace an invalid receipt on its own, without continuation or recovery.")
        return collect_replacing(store, p, task_id, implementation, what, hub, headers, fetch, repo_map,
                                 task_space=task_space, evidence_repo=evidence_repo, evidence_commits=evidence_commits)
    if task_space or evidence_repo or evidence_commits:
        raise DarwinError("invalid", "task_space and evidence_* are only for replace_invalid_task.")
    follow = continuation_of is not None
    if (not p["target"] or not p["agora_space"] or not p["agora_task"]
            or follow != (parent_revision is not None) or (follow or parallel) != (p["agora_task"] != task_id)
            or (follow and not (verify_main and repo_map))):
        raise DarwinError("conflict", "This task is not linked to the proposal and app.")
    if not what.strip() or implementation not in ("integrada", "parcial"):
        raise DarwinError("invalid", "Specify the delivered change and its scope.")
    task = _task(hub, headers, fetch, task_id, p["agora_space"])
    if (task.get("id") != task_id or task.get("space_id") != p["agora_space"]
            or (task.get("status") != "done" and not (
                verify_main and repo_map and task.get("status") == "approved"))):
        raise DarwinError("conflict", "The linked task must be closed in its own space.")
    if recover_rewrites and (follow or task["status"] != "done"):
        raise DarwinError("conflict", "Recover only a linked closed task.")
    if parallel:
        repo, commits, proof = _parallel(task, p, repo_map, hub, headers, fetch)
    elif task["status"] == "approved" or follow:
        commits = task_commits(task)
        ancestors = ()
        if follow:
            parent = store.one("SELECT * FROM deliveries WHERE id=?", (continuation_of,))
            corrected = [h["old"] for h in store.q("SELECT old FROM history WHERE entity='deliveries' AND entity_id=? "
                                                     "AND field='commit_sha'", (continuation_of,))]
            ancestors = _continuation(task, p, parent, parent_revision, corrected)
        proof = _approved_main(task, repo_map, ancestors)
        if follow:
            proof.update(continuation_of=continuation_of, parent_revision=parent_revision,
                         original_task=p["agora_task"])
        repo = task["repo"]
    else:
        repo, commits, proof = closed_group(task, p["target"], repo_map, recover_rewrites=recover_rewrites)
    if task["status"] == "approved" or follow or parallel or recover_rewrites:
        latest = _task(hub, headers, fetch, task_id, p["agora_space"])
        if any(type(latest.get(k)) is not type(task.get(k)) or latest.get(k) != task.get(k) for k in (
                "id", "space_id", "repo", "repositories", "commits_by_repo", "owner", "status", "reviewer",
                "origin_ref", "body", "result", "title",
                "reviewed", "commits", "reviewed_commits", "submission_revision", "reviewed_submission_revision")):
            raise DarwinError("conflict", "The task changed while checking the primary branch. Reload before collecting.")
    # The importer keys a receipt by the task tip, even if the proposal belongs to another group.
    did = store.upsert_delivery(
        key=f"{p['key']}@{task['commits'][-1]}", linked_task_tip=task["commits"][-1],
        source_id=p["source_id"], target=p["target"], proposal_id=proposal_id,
        capability_key=p["capability_key"], repo=repo,
        commit_sha=", ".join(commits), implementation=implementation, verification="documentada",
        agora_space=p["agora_space"], agora_task=task_id,
        declared={"what": what.strip(), "commits": commits, "agora_status": task["status"], **proof})
    return store.one("SELECT * FROM deliveries WHERE id=?", (did,))


def create(store: Store, proposal_id: int, hub: str, headers: dict, fetch: Fetch, *, with_status: bool = False) -> dict:
    proposal = store.one("SELECT * FROM proposals WHERE id=?", (proposal_id,))
    if not proposal:
        raise DarwinError("not_found", "No such proposal.")
    declared = proposal.get("declared") or {}
    if task_id := proposal.get("agora_task"):
        space = proposal.get("agora_space") or SPACE
        thread_id = declared.get("task_thread")
        task = {}
        if with_status or not thread_id:
            try:
                task = _task(hub, headers, fetch, task_id, space)
                thread_id = task.get("thread_id") or thread_id
            except DarwinError:
                if not thread_id:
                    raise
        receipt = _receipt(hub, space, task_id, thread_id, existing=True)
        if with_status:
            receipt["status"] = task.get("status")
        return receipt

    source = store.source(proposal["source_id"]) or {}
    title = source.get("title") or source.get("repo") or f"Propuesta #{proposal_id}"
    origin = f"hoard://darwin/proposal/{proposal_id}"
    space = _reserve_space(store, proposal, hub, headers, fetch)
    lines = [f"Propuesta de Darwin: {origin}"]
    for entry in (proposal.get("reason"), source.get("summary"), source.get("url")):
        if entry:
            lines.append(entry)
    response = _request(hub, headers, fetch, "/api/agora/task_add", {
        "agent": "darwin",
        "space_id": space,
        "title": title[:300],
        "body": "\n\n".join(lines),
        "origin_ref": origin,
        "kind": "feature",
    })
    task = response["task"]
    with store.tx() as c:
        c.execute(
            "UPDATE proposals SET declared=json_set(COALESCE(declared, '{}'), '$.task_thread', ?, "
            "'$.debate_space', COALESCE(json_extract(declared, '$.debate_space'), agora_space, ?)), "
            "agora_task=?, agora_space=?, updated=? WHERE id=?",
            (task["thread_id"], SPACE, task["id"], space, time.time(), proposal_id),
        )
    receipt = _receipt(hub, space, task["id"], task["thread_id"], existing=bool(response.get("existing")))
    if with_status:
        receipt["status"] = task.get("status")
    return receipt
