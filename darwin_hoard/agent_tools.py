"""Tools for assistants and for the UI (one catalogue: ``/api/agent/*`` for the MCP bridge, ``/api/ui/call`` for the page)."""

from __future__ import annotations

import json
import time
from contextvars import ContextVar
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from . import APP_ID, __version__, backing, brief, coverage, harnesses, memory, mopple_shadow, query, reconcile, replies, returns, skill_impacts, suit_seeds, suits, tree, views, watches
from .canon import canonical_url, extract_refs, family_key, repo_of, source_key
from . import decide, hypotheses
from .errors import DarwinError
from .hoard_link import fam_know, fam_open
from .hoard_link.agentkit import Empty, Tool, ann
from .hoard_link.agentkit import call_tool as _call_tool
from .hoard_link.agentkit import tool_catalog as _catalog
from .hoard_link.agentkit import uncapped  # noqa: F401 - re-exported for the UI routes
from .services import Services
from .source_fit import fit_source
from .store import IMPLEMENTATION_STATES, PROPOSAL_STATES, VERIFICATION_STATES

_caller: ContextVar[str] = ContextVar("darwin_caller", default="agent")

def _actor(services: Services) -> str:
    return services.owner_id if _caller.get() == "ui" else "agent"


AGENT_INSTRUCTIONS = """Darwin's Hoard keeps every discovery (GitHub repository, article, paper, video, idea) that could improve Faustus or a Hoard, where it came from (radar line, Ágora task, chat message, screenshot), what was proposed for which app, what was delivered (commit, task) and the capability tree of the family: Faustus > Hoard Hub > Hoards > absorbed modules > capabilities > tools.
Before analysing a repository or idea, call darwin_add (or darwin_find): if it already exists you get its history and states and must not redo the work. darwin_source gives one discovery's full genealogy (captures with provenance, proposals per target app with their history, deliveries with commits). darwin_tree / darwin_capability_find answer «which app already does X» with evidence (declarada = manifest, viva = tool Faustus sees, probada = tested). darwin_propose records a proposal for a target app; darwin_set_state changes a state with history (never invent a delivered state: «integrada» needs a commit or a done Ágora task). darwin_gap_add records something the owner wants and no app does yet.
Use darwin_check_delivery with the latest check_revision from darwin_source to log a functional test and environment.
States are separate axes: proposal (pendiente, investigando, debatida, aceptada, aplazada, descartada, cubierta), implementation per delivery (sin_implementar, parcial, integrada, sustituida), verification (documentada, probada, recomprobar, desconocida).
darwin_skill_impacts maps implemented repository deliveries to the published skills they improve, with documented reasons, commits and separately labelled term-match suggestions. Read the procedure with darwin_skill_impact_read before documenting a contribution with darwin_skill_impact_link. The source genealogy and radar include the same map; a link never edits a skill or proves a quality improvement."""


def _d(first: str, detail: str = "", synonyms: str = "") -> str:
    return "\n".join(p for p in (first, detail, ("Sinónimos: " + synonyms) if synonyms else "") if p)


class ReviewProposal(BaseModel):
    target: str = Field(min_length=1, max_length=60, description="App id.")
    reason: str = Field("", max_length=1000, description="What it would add to that app; the review note when empty.")


class ReviewArgs(BaseModel):
    source_id: int = Field(ge=1)
    verdict: Literal["revisada", "sin_accion", "faltan_datos", "reabrir"]
    note: str = Field(min_length=1, max_length=1500)
    captures: int = Field(ge=0, description="source.captures from darwin_source.")
    revision: int = Field(ge=0, description="follow_up.record.revision, or 0 on the first review.")
    propose: list[ReviewProposal] = Field(default_factory=list, max_length=12, description="Apps this conclusion asks work of: each gets a pending proposal with its reason.")


class ReviewRoutesArgs(BaseModel):
    source_ids: list[int] = Field(default_factory=list, max_length=500, description="Only these discoveries; empty = all of them.")
    target: str = Field("", max_length=60, description="Only conclusions for this app.")
    apply: bool = Field(False, description="Create the missing proposals (pendiente) with the conclusion as their reason.")
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)


class FindArgs(BaseModel):
    queue: Literal["", "vuelve", "sin_revision", "revisar", "faltan_datos", "revisada", "con_decision",
                   "decidir", "implementar", "verificar", "aplazada", "resuelta", "espera"] = Field(
        "", description="Exploration stage or outstanding action, scoped to target. Use instead of raw state for work queues. "
                        "vuelve = settled and then sent again; follow_up.returned says what is new since the decision.")
    query: str = Field("", max_length=300, description="Text, owner/repo, web URL, family address or radar number (#123).")
    state: str = Field("", max_length=30, description="Aggregate or proposal/implementation state to filter on.")
    target: str = Field("", max_length=60, description="App id (faustus, links, silver, hoardhub…).")
    channel: str = Field("", max_length=30, description="Capture channel: radar, radar-ideas, tracker, guide, agora, whatsapp, links, talos, agent, manual.")
    kind: str = Field("", max_length=20)
    pinned: Optional[bool] = Field(None, description="Only what the account holder marked (📌).")
    commented: Optional[bool] = Field(None, description="true = only discoveries the account holder replied to in the chat; false = the rest.")
    radar_from: Optional[int] = Field(None, ge=0, le=100000)
    radar_to: Optional[int] = Field(None, ge=0, le=100000)
    order: Literal["recent", "oldest", "radar", "radar_desc", "captures", "title", "fitness"] = Field(
        "recent", description="fitness = open discoveries most worth a look first (gaps, reappearances, stars, licence, recency).")
    limit: int = Field(30, ge=1, le=500)
    offset: int = Field(0, ge=0)
    saved: str = Field("", max_length=60, description="Name of a saved filter (darwin_saved_filters) to apply underneath the other arguments.")


class CoverageArgs(BaseModel):
    source_id: Optional[int] = Field(None, ge=1, description="A discovery to check.")
    text: str = Field("", max_length=4000, description="Or a free text: an idea, a gap, a repository description.")


class SourceCorrectArgs(BaseModel):
    source_id: int = Field(..., ge=1, description="The mistaken discovery (an OCR cut or misreading of a repository or link).")
    into_id: int = Field(..., ge=1, description="The discovery it was meant to be.")
    note: str = Field("", max_length=500)
    by: str = Field("agent", max_length=60)


class HarnessListArgs(BaseModel):
    scope: Literal["all", "unseen", "new", "known"] = "all"
    q: str = Field("", max_length=120)
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0)


class HarnessSaveArgs(BaseModel):
    repo: str = Field(min_length=3, max_length=145)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class HarnessWeeklyArgs(BaseModel):
    enabled: bool = Field(strict=True)


class RadarPlanArgs(BaseModel):
    limit: int = Field(10, ge=1, le=100)
    remember: bool = Field(True, description="Store this plan as the baseline, so the next one only reports what changed (notify).")


class RadarRunArgs(BaseModel):
    top: int = Field(3, ge=1, le=10, description="How many of the plan's first gaps to search.")
    per_gap: int = Field(5, ge=1, le=20, description="Repositories per search.")
    add: bool = Field(False, description="Register the repositories Darwin did not know as discoveries (channel radar).")
    gap_ids: list[int] = Field(default_factory=list, description="Search these gaps instead of the plan's first ones.")
    web: bool = Field(False, description="Also run the plan's web query on the keyless web search and report (or register) the pages.")


class WatchAddArgs(BaseModel):
    question: str = Field(..., min_length=3, max_length=500, description="The question to keep, e.g. «¿hay algo para leer PDFs escaneados?».")
    note: str = Field("", max_length=1000)
    target: str = Field("", max_length=60, description="App it is about, if any.")


class WatchUpdateArgs(BaseModel):
    id: int = Field(..., ge=1)
    state: Literal["", "activa", "pausada"] = ""
    delete: bool = False
    clear_news: bool = Field(False, description="Mark the news as read.")


class ProposalsArgs(BaseModel):
    check: Literal["", "fallida", "bloqueada", "repetir", "sin_prueba", "correcta", "sin_detalle"] = Field(
        "", description="Require a matching integrated or partial receipt. checks lists status per receipt. "
                        "check_counts counts proposals once per status before this filter. repetir is a stale or "
                        "reset check, sin_detalle is marked tested without a recorded run.")
    work: Literal["", "decidir", "implementar", "verificar", "aplazada", "resuelta", "historica"] = Field(
        "", description="Next step for this proposal and app. work_counts ignores work but honors other filters. "
                        "receipts and untested list matching delivery IDs and integrated IDs without a recorded test.")
    current: bool = Field(False, description="Exclude generic pending radar entries superseded by app proposals or a no-action review.")
    state: str = Field("", max_length=30)
    target: str = Field("", max_length=60)
    origin: str = Field("", max_length=30, description="owner, agent, agora, radar, tracker…")
    query: str = Field("", max_length=200)
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)


class FiltersArgs(BaseModel):
    action: Literal["list", "save", "delete"] = "list"
    name: str = Field("", max_length=60)
    filter: dict[str, Any] = Field(default_factory=dict, description="query, queue, state, target, channel, kind, pinned, order (as darwin_find).")


class PanelArgs(BaseModel):
    app: str = Field("", max_length=60, description="App id.")
    space: str = Field("", max_length=60, description="Or the Ágora space / Faustus project slug (research = the whole family).")
    project: str = Field("", max_length=200, description="Or the Faustus project name.")
    limit: int = Field(8, ge=1, le=30)


class FamilySearchArgs(BaseModel):
    query: str
    sphere: Literal["", "all", "personal", "work", "freelance"] = ""


class SourceArgs(BaseModel):
    id: Optional[int] = Field(None, ge=1)
    key: str = Field("", max_length=500, description="owner/repo, URL or source key.")
    radar_no: Optional[int] = Field(None, ge=0)


class SkillImpactArgs(BaseModel):
    source_id: Optional[int] = Field(None, ge=1)
    target: str = Field("", max_length=60)
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)


class SkillImpactLinkArgs(BaseModel):
    delivery_id: int = Field(..., ge=1)
    slug: str = Field(..., min_length=1, max_length=81)
    reason: str = Field("", max_length=2000)
    on: bool = True


class SkillImpactReadArgs(BaseModel):
    slug: str = Field(..., min_length=1, max_length=81)


class EditSourceArgs(BaseModel):
    source_id: int
    title: Optional[str] = None
    summary: Optional[str] = None
    working_note: Optional[str] = None


class SourcePinArgs(BaseModel):
    source_id: int
    pinned: Optional[bool] = None


class DiscoveryBriefArgs(BaseModel):
    source_id: int
    language: Literal["es", "en"] = "es"


class HypothesisBriefArgs(hypotheses.IdeaArgs):
    language: Literal["es", "en"] = "es"


class SourceReferencesArgs(BaseModel):
    source_id: int
    address: str = Field("", description="Family address to add or remove, with its optional locator.")
    title: str = Field("", description="Optional display name.")
    remove: bool = False


class PublishReferenceArgs(BaseModel):
    source_id: int
    address: str = Field(..., description="Exact family address saved on the discovery.")


class PublishSourceArgs(BaseModel):
    source_id: int


class AddArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000, description="Web URL, hoard:// address, owner/repo or free text (a message, an OCR'd screenshot).")
    note: str = Field("", max_length=2000, description="Why it matters / what to look at.")
    target: str = Field("", max_length=60, description="App it is proposed for, if known.")
    channel: Literal["agent", "manual", "links", "talos", "whatsapp"] = "agent"
    author: str = Field("", max_length=60)
    family_scope: Optional[dict[str, Any]] = None


class ProposeArgs(BaseModel):
    source_id: int = Field(..., ge=1)
    target: str = Field(..., min_length=1, max_length=60)
    state: Literal[PROPOSAL_STATES] = "pendiente"  # type: ignore[valid-type]
    reason: str = Field("", max_length=2000)
    capability: str = Field("", max_length=200, description="Capability key in the tree, if it maps to one.")
    agora_space: str = Field("", max_length=60)
    agora_task: Optional[int] = Field(None, ge=1)


class AttributionArgs(BaseModel, extra="forbid"):
    delivery_id: int = Field(..., ge=1)
    proposal_id: int = Field(..., ge=1)
    revision: str = Field(..., pattern="^[a-f0-9]{64}$")
    action: Literal["retirar", "restaurar"]
    unlink_task: Optional[int] = Field(None, strict=True, ge=1, description=(
        "Optional for retirar only. Pass the exact unlinkable_task from the delivery to also remove "
        "an incorrect tracker task link. Otherwise the tracker link is retained."))
    note: str = Field(..., min_length=1, max_length=400)


def _attribution(s: Services, a: AttributionArgs) -> dict:
    from .functional_checks import attribute
    return attribute(s.store, **a.model_dump(), by=_actor(s))


class CheckDeliveryArgs(BaseModel, extra="forbid"):
    proposal_id: Optional[int] = Field(None, ge=1, description="Confirm the tested proposal for a shared task.")
    delivery_id: int = Field(..., ge=1)
    revision: str = Field(..., pattern="^[a-f0-9]{64}$", description="check_revision from this delivery in darwin_source")
    scenario: str = Field(..., min_length=1, max_length=400)
    observed: str = Field(..., min_length=1, max_length=700)
    environment: Literal["aislado", "habitual"]
    result: Literal["correcta", "fallida", "bloqueada"]
    evidence_ref: str = Field("", max_length=350, description="Optional plain-text reference, never opened or uploaded.")


def _check_delivery(s: Services, a: CheckDeliveryArgs) -> dict:
    from .functional_checks import record
    return record(s.store, **a.model_dump(), by=_actor(s))


class SetStateArgs(BaseModel):
    unlink_imported_task: Optional[int] = Field(None, strict=True, ge=1, description=(
        "Exact Agora task without receipts to unlink on cubierta, descartada or aplazada. Requires a note."))
    entity: Literal["proposals", "deliveries"]
    id: int = Field(..., ge=1)
    field: Literal["state", "implementation", "verification"]
    value: str = Field(..., min_length=1, max_length=30)
    note: str = Field("", max_length=1000)
    by: str = Field("agent", max_length=60)


class TreeArgs(BaseModel):
    root: str = Field(tree.ROOT, max_length=300, description="Node key: faustus, hoardhub, app:<id>, cap:<app>:<cap>.")
    depth: int = Field(2, ge=0, le=8)
    tools: bool = Field(True, description="Include tool leaves.")


class CapFindArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(15, ge=1, le=60)
    tools: bool = True


class GapArgs(BaseModel):
    title: str = Field(..., min_length=3, max_length=300)
    detail: str = Field("", max_length=4000)
    target: str = Field("", max_length=60)
    capability: str = Field("", max_length=200)
    watch: str = Field("", max_length=500, description="What would make it solvable (a condition to re-check).")


class SuitsArgs(BaseModel):
    status: Literal["", "proposed", "partial", "backed", "evaluated"] = Field(
        "", description="Only suits in this status. proposed: nothing backed; partial: some operations backed; backed: all required operations exist "
                        "AND carry evidence; evaluated: results from Pygmalion imported.")


class SuitRef(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64, description="Suit id, e.g. repository-intake.")


class SuitSaveArgs(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64, description="Lower case letters, digits and hyphens.")
    name: Optional[str] = Field(None, max_length=200)
    objective: Optional[str] = Field(None, max_length=3000)
    inputs: Optional[list[dict[str, Any]]] = Field(None, description="[{name, kind, identity}]: what comes in and how each input is identified.")
    concepts: Optional[list[dict[str, Any]]] = Field(None, description="[{term, meaning}]: domain concepts.")
    operations: Optional[list[dict[str, Any]]] = Field(
        None, description="[{name, capability_key, required?, note?, missing_reason?}]: the operations, each pointing to a node of the capability tree "
                          "(darwin_tree). Leave capability_key empty for a capability that does not exist yet and say why.")
    views: Optional[list[dict[str, Any]]] = Field(None, description="[{name, shows}]: views to inspect while working.")
    acceptance: Optional[list[dict[str, Any]]] = Field(None, description="[{id, check, kind: executable|judge, ...}]: acceptance criteria of the deliverable.")
    recipe: Optional[list[dict[str, Any]]] = Field(None, description="[{step, op?}]: execution recipe.")
    judgement: Optional[list[dict[str, Any]]] = Field(None, description="[{point, why}]: where a model has to judge.")
    origin: Optional[str] = Field(None, max_length=300)
    proposal: Optional[str] = Field(None, max_length=300, description="Research proposal this suit comes from.")


class EvidenceItem(BaseModel):
    kind: Literal["commit", "test", "qa_file"]
    ref: str = Field(..., min_length=1, max_length=300, description="Commit hash (or repo@hash), test path (file::name) or QA file path.")
    note: str = Field("", max_length=300)


class MarkArgs(BaseModel):
    key: str = Field(..., min_length=1, max_length=300, description="Capability node key (darwin_tree / darwin_capability_find).")
    implemented: bool = Field(True, description="false removes the mark.")
    evidence: list[EvidenceItem] = Field(default_factory=list, description="At least one link is required to mark a node implemented.")
    note: str = Field("", max_length=1000)
    by: str = Field("agent", max_length=60)


class ReconcileArgs(BaseModel):
    confirm_ids: list[int] = Field(default_factory=list, description="Gaps a person checked and confirms as resolved (state resuelta).")
    dismiss_ids: list[int] = Field(default_factory=list, description="Flagged gaps that are NOT answered by the capability: keep open, do not flag again.")
    by: str = Field("agent", max_length=60)
    semantic: bool = Field(False, description="Also ask the local model whether a proven capability already does what each open gap asks, "
                                              "by meaning and not only by name (flags it possibly stale; never closes).")
    limit: int = Field(40, ge=1, le=200, description="With semantic: how many gaps to ask about in this run.")


class GapsImportArgs(BaseModel):
    use_model: bool = Field(True, description="Let the local model separate what is still wanted from what is done in the long logs "
                                              "(Faustus's and Writer's OBJETIVOS.md). False = the cue words alone decide.")
    days: int = Field(0, ge=0, le=3650, description="Only sections dated within this many days of the newest one (0 = 21).")
    max_new: int = Field(0, ge=0, le=500, description="Most new gaps to take from one log in this run (0 = 60); the rest wait for the next run.")


class SuitEvalImportArgs(BaseModel):
    result: Optional[dict[str, Any]] = Field(None, description="The evaluation exported by Pygmalion's Hoard (format pygmalion-suit-eval/1).")
    path: str = Field("", max_length=1000, description="Or the path of the JSON file Pygmalion exported.")
    slug: str = Field("", max_length=64, description="Suit to attach it to; default: the one named in the file.")


class ImportArgs(BaseModel):
    inspiration_dir: str = Field("", max_length=500)
    radar_ideas: str = Field("", max_length=500)
    agora: bool = True


class CommentsArgs(BaseModel):
    source_id: Optional[int] = Field(None, ge=1, description="Only the comments linked to this discovery.")
    query: str = Field("", max_length=200, description="Words in the comment or in the message it answers.")
    from_me: bool = Field(True, description="Only the account holder's replies (false also includes other participants).")
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)


class CapturePromoteArgs(BaseModel):
    capture_id: int
    reference: str = ""


class InboxArgs(BaseModel):
    channel: str = Field("", max_length=30)
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)


class ChatsArgs(BaseModel):
    query: str = Field("", max_length=100, description="Part of the chat name, e.g. Gittrend.")


class AskArgs(BaseModel):
    question: str = Field(..., min_length=3, max_length=500, description="A question in plain words, e.g. «¿qué tenemos para transcribir reuniones?».")


class LoginArgs(BaseModel):
    site: Literal["x", "instagram", "threads", "tiktok", "reddit", "facebook", "youtube"]
    finish: bool = Field(False, description="Save the session after the account holder signs in.")
    cancel: bool = Field(False, description="Close the sign-in window.")


class PostsArgs(BaseModel):
    limit: int = Field(30, ge=1, le=300)
    digest: bool = Field(True, description="Also have Links watch the videos of the reels read (video_digest) and keep the digest as the source's summary.")


class CollectArgs(BaseModel):
    parallel_to: Optional[int] = Field(None, strict=True, ge=1, description=(
        "Original task ID. Use verify_main and task_id of a later reviewed closed task citing the proposal "
        "or its original task. Keep the original assignment."))
    recover_rewrites: bool = Field(False, strict=True, description=(
        "For reviewed closed tasks with missing original commits only. Verify each unique filter-repo mapping "
        "and the exact changes on the primary branch. Preserve original IDs without transferring tests."))
    continuation_of: Optional[int] = Field(None, strict=True, ge=1, description="Partial receipt ID. Requires parent_revision, verify_main and an explicit proposal reference on the later task.")
    parent_revision: Optional[str] = Field(None, pattern="^[a-f0-9]{64}$", description="The partial receipt's check_revision.")
    verify_main: bool = Field(False, strict=True, description="For an approved task awaiting closure, verify every reviewed commit on local main or, when main is absent, a verified master tracking origin/master.")
    replace_invalid_task: bool = Field(False, strict=True, description=(
        "When the linked task cannot be a receipt (no repository, unrecoverable closure): collect from a later closed "
        "task that names the proposal (task_id, task_space) or from evidence_repo and evidence_commits on its primary "
        "branch (task_id = the linked task). The history records the invalid receipt and why."))
    task_space: str = Field("", max_length=60, description="Space of the evidence task (default: the proposal's space).")
    evidence_repo: str = Field("", max_length=200)
    evidence_commits: Optional[list[str]] = Field(None, max_length=50)
    proposal_id: int = Field(ge=1)
    task_id: int = Field(ge=1)
    implementation: Literal["parcial", "integrada"]
    what: str = Field(min_length=1, max_length=1500)


class ExecutionTaskArgs(BaseModel):
    proposal_id: int
    with_status: bool = False


class DiscussArgs(BaseModel):
    proposal_id: int = Field(..., ge=1)
    note: str = Field("", max_length=4000, description="Optional note to add (attributed to its author and posted by the agent darwin).")


class TriageArgs(BaseModel):
    channel: str = Field("", max_length=30, description="Only discoveries that arrived through this channel (e.g. whatsapp).")
    limit: int = Field(20, ge=1, le=200)


class OcrArgs(BaseModel):
    limit: int = Field(60, ge=1, le=500, description="How many unread screenshots to read in this call.")


class SyncArgs(BaseModel):
    chat: str = Field("", max_length=200, description="Exact JID; empty = the chat chosen in settings.")
    max_pages: int = Field(50, ge=1, le=500)
    from_start: bool = Field(False, description="Forget the cursor and read every page the bridge retains again: stored captures are completed "
                                                "(the message each reply quotes, and the link to its discovery) and never duplicated.")


class IngestArgs(BaseModel):
    channel: Literal["links", "talos", "whatsapp", "manual", "agent"] = "agent"
    records: list[dict[str, Any]] = Field(..., min_length=1, max_length=2000,
                                          description="Each with a stable capture_key and text/url/at/author/chat/attachment/provenance.")


class SinceArgs(BaseModel):
    since: Optional[float] = Field(None, description="Epoch seconds; default: 7 days ago.")
    limit: int = Field(200, ge=1, le=1000)


class FixDeliveryArgs(BaseModel):
    id: int = Field(..., ge=1, description="Delivery id (darwin_source lists them; Resumen → Entregas).")
    repo: str = Field("", max_length=200, description="Repository where the code really lives (a name the hub or an alias resolves).")
    commit_sha: str = Field("", max_length=400, description="The commit(s) that are in main today (7-40 hex digits, comma separated).")
    agora_task: int = Field(0, ge=0, description="The Ágora task that delivered it.")
    clear_commit: bool = Field(False, description="The declared commit belongs to another task: drop it (the delivery keeps no commit).")
    note: str = Field("", max_length=1000, description="Why: how you found it (patch-id, subject, Ágora task).")
    by: str = Field("agent", max_length=60)


class RepoAliasArgs(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, description="Repository name as deliveries use it, e.g. «Galton's Hoard».")
    repo: str = Field("", max_length=200, description="Today's repository name in the hub's inventory, e.g. «Pygmalion's Hoard».")
    path: str = Field("", max_length=500, description="Or a local folder that is a git repository.")
    subdir: str = Field("", max_length=300, description="Folder inside it where a folded app lives, e.g. galton_hoard.")
    search: bool = Field(False, description="Old umbrella name: look for its commits in every repository.")
    remove: bool = Field(False, description="Drop the configured entry for this name (a built-in alias comes back).")


def _find(s: Services, a: FindArgs) -> dict[str, Any]:
    args = a.model_dump()
    saved = args.pop("saved")
    if saved:
        try:
            args = views.apply_filter(s.store, saved, args)
        except KeyError as exc:
            raise DarwinError("not_found", str(exc), "List them with darwin_saved_filters.") from exc
    backend = s.settings.get("knowledge.backend")
    if backend == "mopple":                     # Mopple answers a text search; the local search runs only when it is needed
        return s.mopple_read.find(args, lambda: query.find(s.store, **args))
    started = time.perf_counter()
    result = query.find(s.store, **args)
    if backend == "shadow":                     # local (default): nothing else runs
        _shadow_find(s, args, result, (time.perf_counter() - started) * 1000)
    return result


def _shadow_find(s: Services, args: dict[str, Any], result: dict[str, Any], local_ms: float) -> None:
    """Ask Mopple the same text question in the background and compare ids; never changes or delays the answer."""
    text = str(args.get("query") or "").strip()
    if not text or args.get("offset"):          # only text searches from the first page are comparable
        return
    others = ("queue", "state", "target", "channel", "kind", "pinned", "commented", "radar_from", "radar_to")
    filtered = any(args.get(k) not in (None, "") for k in others)
    s.shadow.submit(text, [mopple_shadow.hit_id(i["id"]) for i in result["items"]], local_ms,
                    filtered=filtered, limit=int(args.get("limit") or 50), lane=mopple_shadow.lane_of(args, filtered))


def _coverage(s: Services, a: CoverageArgs) -> dict[str, Any]:
    if not a.source_id and not a.text.strip():
        raise DarwinError("invalid", "Give a source_id or a text.")
    try:
        return coverage.classify(s.store, source_id=a.source_id, text=a.text)
    except KeyError as exc:
        raise DarwinError("not_found", str(exc)) from exc


def _watch_update(s: Services, a: WatchUpdateArgs) -> dict[str, Any]:
    try:
        return watches.set_state(s.store, a.id, state=a.state, delete=a.delete, clear_news=a.clear_news)
    except KeyError as exc:
        raise DarwinError("not_found", str(exc)) from exc


def _filters(s: Services, a: FiltersArgs) -> dict[str, Any]:
    try:
        if a.action == "save":
            return views.save_filter(s.store, a.name, a.filter)
        if a.action == "delete":
            return views.delete_filter(s.store, a.name)
    except KeyError as exc:
        raise DarwinError("not_found", str(exc)) from exc
    except ValueError as exc:
        raise DarwinError("invalid", str(exc)) from exc
    return {"filters": views.saved_filters(s.store)}


def _edit_source(s: Services, a: EditSourceArgs) -> dict:
    item = s.store.edit_source(a.source_id, title=a.title, summary=a.summary, working_note=a.working_note)
    if not item:
        raise DarwinError("not_found", "No such discovery.")
    return item


def _source_references(s: Services, a: SourceReferencesArgs) -> dict:
    address = a.address.strip()
    if address and (not (parsed := fam_open.parse(address)) or not parsed["id"]):
        raise DarwinError("invalid", "Use a family address that points to an item.")
    try:
        references = s.store.source_references(a.source_id, address=address, title=a.title.strip(), remove=a.remove)
    except KeyError as exc:
        raise DarwinError("not_found", "No such discovery.") from exc
    return {"references": references}


def _review_source(s: Services, a: ReviewArgs) -> dict[str, Any]:
    src = s.store.source(a.source_id)
    try:
        out = s.store.record_review(**a.model_dump(exclude={"propose"}), by=_actor(s))
    except KeyError as exc:
        raise DarwinError("not_found", "No such discovery.") from exc
    except ValueError as exc:
        raise DarwinError("review_conflict", str(exc)) from exc
    if a.propose:
        out["proposals"] = [_route(s, src, p.target, p.reason.strip() or a.note.strip()) for p in a.propose]
    return out


def _route(s: Services, src: dict[str, Any], target: str, reason: str) -> dict[str, Any]:
    """The proposal of ``src`` for ``target``, created pending when there is none. An existing one keeps its state."""
    actor = _actor(s)
    pid = s.store.upsert_proposal(key=f"{src['key']}->{target}", source_id=src["id"], target=target, state=None, reason=reason,
                                  origin=f"owner:{actor}" if _caller.get() == "ui" else "agent", by=actor)
    return s.store.one("SELECT id, source_id, target, state, reason FROM proposals WHERE id=?", (pid,))


def _review_routes(s: Services, a: ReviewRoutesArgs) -> dict[str, Any]:
    found = [r for r in returns.routes(s.store) if (not a.source_ids or r["source_id"] in a.source_ids)
             and (not a.target or a.target in r["targets"])]
    page = found[a.offset:a.offset + a.limit]
    if not a.apply:
        return {"total": len(found), "items": page}
    created = []
    for r in page:
        src = s.store.source(r["source_id"])
        created += [_route(s, src, t, r["reason"]) for t in r["targets"] if not a.target or t == a.target]
    return {"total": len(found), "created": created}


def _source_pin(s: Services, a: SourcePinArgs) -> dict[str, Any]:
    pinned = s.store.source_pin(a.source_id, a.pinned)
    if pinned is None:
        raise DarwinError("not_found", "No such discovery.")
    return {"source_id": a.source_id, "pinned": pinned}


def _source(s: Services, a: SourceArgs) -> dict[str, Any]:
    g = query.genealogy(s.store, source_id=a.id, key=a.key, radar_no=a.radar_no)
    if not g:
        raise DarwinError("not_found", "No such discovery.", "Search with darwin_find.")
    g["skill_impacts"] = s.skill_impacts(source_id=g["source"]["id"])
    return fit_source(g)


def _add_refs(s: Services, text: str, scope: dict | None = None) -> list[dict[str, str]]:
    addresses: dict[str, str] = {}
    text_parts = []
    end = 0
    for match in fam_open.find_uris(text):
        text_parts.append(text[end:match["start"]])
        end = match["end"]
        addresses.setdefault(match["uri"], text[match["start"]:end])
    refs = extract_refs(" ".join([*text_parts, text[end:]]))
    if not addresses:
        return refs

    pending = []
    for uri in addresses:
        existing = s.store.source_by_key(family_key(uri))
        if not existing or existing["title"] == uri:
            pending.append(uri)
    titles = {}
    deadline = time.monotonic() + 2.0
    for offset in range(0, len(pending), fam_know.GET_MAX):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        batch = pending[offset:offset + fam_know.GET_MAX]
        result = fam_know.get(batch, scope=scope, timeout_s=remaining)
        if not result.get("ok"):
            break
        for item in (result.get("result") or {}).get("items", ()):
            if item.get("title"):
                titles[item["uri"]] = item["title"]
    refs.extend({"key": family_key(uri), "url": "", "raw": titles.get(uri, uri), "kind": "family",
                 "uri": uri, "address": address} for uri, address in addresses.items())
    return refs


def _discovery_refs(s: Services, text: str, scope: dict | None = None) -> list[dict[str, str]]:
    refs = _add_refs(s, text, scope)
    if not refs and (repo_of(text) or text.startswith("http")):
        refs = [{"key": source_key(url=text if text.startswith("http") else "", repo=repo_of(text) or ""), "url": canonical_url(text) if text.startswith("http") else f"https://github.com/{repo_of(text)}", "kind": "url"}]
    if not refs:
        title = text[:200]
        refs = [{"key": source_key(title=title), "url": "", "raw": title, "kind": "idea"}]
    return refs


def _add(s: Services, a: AddArgs) -> dict[str, Any]:
    """One capture and a discovery for each reference, or one discovery for a standalone note."""
    text = a.text.strip()
    refs = _discovery_refs(s, text, a.family_scope)
    capture_key = f"{a.channel}:{source_key(title=text)[5:]}"
    actor_role = "owner" if _caller.get() == "ui" else "agent"
    actor = _actor(s)
    author = actor if a.channel in ("agent", "manual") else a.author or actor
    cid, created = s.store.add_capture(capture_key=capture_key, channel=a.channel, text=text, author=author,
                                       declared={"note": a.note, "target": a.target} if (a.note or a.target) else None,
                                       provenance={"via": "darwin_add", "at": time.time(), "actor": actor, "actor_role": actor_role})
    origin = (f"owner:{actor}" if actor_role == "owner" else "agent") if a.channel == "manual" else a.channel
    results = _link_discoveries(s, cid, refs, note=a.note, target=a.target, origin=origin, actor=actor)
    return {"capture_id": cid, "capture_created": created, "sources": results}


def _link_discoveries(s: Services, capture_id: int, refs: list[dict[str, str]], *,
                      note: str = "", target: str = "", origin: str = "", actor: str = "") -> list[dict[str, Any]]:
    results = []
    for ref in refs:
        existed = s.store.source_by_key(ref["key"])
        candidate = ref["kind"] == "candidate"
        uri = ref.get("uri", "")
        address = ref.get("address", "")
        meta = {"family_uri": uri} if uri else {"candidate": True} if candidate else None
        summary = "\n\n".join(filter(None, (note, address)))
        sid = s.store.upsert_source(key=ref["key"], url=ref["url"], title=ref.get("raw", ""), summary=summary,
                                    meta=meta, fallback_title=uri)
        s.store.link_capture(capture_id, sid)
        if target:
            src = s.store.source(sid)
            s.store.upsert_proposal(key=f"{src['key']}->{target}", source_id=sid, target=target, state=None,
                                    origin=origin, reason=note, by=actor)
        g = query.genealogy(s.store, source_id=sid)
        results.append({"existing": bool(existed), "candidate": candidate, "source": g["source"],
                        "state": g["state"], "proposals": g["proposals"], "deliveries": g["deliveries"]})
    return results


def _promote_capture(s: Services, a: CapturePromoteArgs) -> dict[str, Any]:
    capture = s.store.one("SELECT * FROM captures WHERE id=?", (a.capture_id,))
    if not capture:
        raise DarwinError("not_found", "No such capture.")
    ocr = (capture.get("declared") or {}).get("ocr") or {}
    text = a.reference.strip() or capture["url"] or capture["text"] or ocr.get("text") or ""
    refs = _discovery_refs(s, text.strip() or f"Captura #{a.capture_id}")
    results = _link_discoveries(s, a.capture_id, refs)
    return {"capture_id": a.capture_id, "sources": results}


def _comments(s: Services, a: CommentsArgs) -> dict[str, Any]:
    if a.source_id:
        items = replies.comments_of(s.store, a.source_id, only_mine=a.from_me)
        return {"total": len(items), "items": items[a.offset:a.offset + a.limit]}
    return replies.comments(s.store, from_me=a.from_me, query=a.query, limit=a.limit, offset=a.offset)


def _propose(s: Services, a: ProposeArgs) -> dict[str, Any]:
    src = s.store.source(a.source_id)
    if not src:
        raise DarwinError("not_found", f"Discovery {a.source_id} does not exist.")
    pid = s.store.upsert_proposal(key=f"{src['key']}->{a.target}", source_id=a.source_id, target=a.target, state=a.state,
                                  origin="agent", reason=a.reason, capability_key=a.capability, agora_space=a.agora_space,
                                  agora_task=a.agora_task, by="agent")
    out = {"proposal": s.store.one("SELECT * FROM proposals WHERE id=?", (pid,)), "history": s.store.history_of("proposals", pid)}
    own_comments = replies.comments_of(s.store, a.source_id, only_mine=True)
    if own_comments:
        out["own_comments"] = [c["line"] for c in own_comments]
    return out


def _source_correct(s: Services, a: SourceCorrectArgs) -> dict[str, Any]:
    try:
        out = s.store.correct_source(a.source_id, a.into_id, by=_actor(s), note=a.note)
    except KeyError as exc:
        raise DarwinError("not_found", str(exc.args[0]), "Search with darwin_find.") from exc
    except ValueError as exc:
        raise DarwinError("invalid", str(exc)) from exc
    return {**out, "source": _source(s, SourceArgs(id=a.into_id))}


def _set_state(s: Services, a: SetStateArgs) -> dict[str, Any]:
    allowed = {("proposals", "state"): PROPOSAL_STATES, ("deliveries", "implementation"): IMPLEMENTATION_STATES,
               ("deliveries", "verification"): VERIFICATION_STATES}
    if (a.entity, a.field) not in allowed:
        raise DarwinError("invalid", f"{a.entity}.{a.field} is not a state.", "proposals.state, deliveries.implementation or deliveries.verification.")
    if a.value not in allowed[(a.entity, a.field)]:
        raise DarwinError("invalid", f"{a.value} is not a valid {a.field}.", ", ".join(allowed[(a.entity, a.field)]))
    if a.entity == "deliveries" and a.field == "implementation" and a.value == "integrada":
        row = s.store.one("SELECT commit_sha, agora_task FROM deliveries WHERE id=?", (a.id,))
        if row and not (row["commit_sha"] or row["agora_task"]):
            raise DarwinError("invalid", "«integrada» needs a commit or an Ágora task on the delivery.", "Record the evidence first.")
    try:
        actor = _actor(s)
        origin = f"owner:{actor}" if _caller.get() == "ui" else "agent"
        changed = s.store.set_state(a.entity, a.id, a.field, a.value, by=actor, note=a.note, proposal_origin=origin,
                                    unlink_imported_task=a.unlink_imported_task)
    except KeyError as exc:
        raise DarwinError("not_found", str(exc)) from exc
    if (not changed and a.entity == "proposals" and a.field == "state"
            and (s.store.one("SELECT state FROM proposals WHERE id=?", (a.id,)) or {}).get("state") != a.value):
        raise DarwinError("conflict", "The owner decided this proposal.",
                          "Un agente puede cerrarla como «cubierta» o «descartada» con el motivo o la evidencia en la "
                          "nota (entrega, commit o capacidad); no puede reabrirla ni tocar una descartada o vetada por el dueño.")
    return {"changed": changed, "history": s.store.history_of(a.entity, a.id)}


def _tree(s: Services, a: TreeArgs) -> dict[str, Any]:
    t = tree.subtree(s.store, a.root, a.depth, include_tools=a.tools)
    if t is None:
        if not s.store.counts()["capabilities"]:
            s.refresh_tree()
            t = tree.subtree(s.store, a.root, a.depth, include_tools=a.tools)
        if t is None:
            raise DarwinError("not_found", f"No node {a.root}.", "Start from 'faustus' or 'hoardhub'.")
    return {"tree": t, "path": tree.path_of(s.store, a.root), "refreshed_at": s.store.get_meta("tree_refreshed_at")}


def _gap(s: Services, a: GapArgs) -> dict[str, Any]:
    gid = s.store.add_gap(title=a.title, detail=a.detail, target=a.target, capability_key=a.capability,
                          watch={"condition": a.watch} if a.watch else None)
    return s.store.one("SELECT * FROM gaps WHERE id=?", (gid,))


class DecisionsArgs(BaseModel):
    target: str = Field("", max_length=60, description="Only what is proposed for this app.")
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)


class DecisionArgs(BaseModel):
    source_id: int = Field(ge=1)


class DecideArgs(BaseModel):
    source_id: int = Field(ge=1)
    verdict: Literal["go", "later", "no", "covered"] = Field(description="go: do it for those apps; later: ask again in a month; no: dismiss; covered: that app already does it.")
    apps: list[str] = Field(default_factory=list, max_length=12, description="App ids; empty = the ones already proposed.")
    reason: str = Field("", max_length=1500)
    tonight: bool = Field(False, description="With go: the night shift studies it and leaves what it finds as a proposal on the discovery. Without an app yet, it finds out which one and the discovery is back in the queue tomorrow.")


class DecideUndoArgs(BaseModel):
    decision: str = Field("", max_length=40, description="The id darwin_decide gave; empty = the last one.")


def _hub(path: str, body: dict[str, Any]) -> dict[str, Any]:
    """An order to the Hub: what it says, with ``ok`` false and why when it did not take it."""
    from .hoard_link.fam_gestures import ask_hub
    status, _, answer = ask_hub("POST", path, body=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, timeout=8)
    try:
        said = json.loads(answer.read() or b"{}") if answer is not None else {}
    except ValueError:
        said = {}
    if status == 200 and said.get("ok", True):
        return {**said, "ok": True}
    return {"ok": False, "error": said.get("error") or said.get("detail") or ("The Hub does not answer." if not status else f"HTTP {status}")}


def _night(item: dict[str, Any], apps: list[str]) -> dict[str, Any]:
    """Hand the study of a discovery to the night shift, through the Hub."""
    said = _hub("/api/night/queue", {"uri": item["uri"], "title": item["title"], "instruction": decide.night_brief(item, apps)})
    return {"queued": True, "next": said.get("next"), "job": (said.get("mark") or {}).get("id") or ""} if said["ok"] else {"queued": False, "error": said["error"]}


def _decide(s: Services, a: DecideArgs) -> dict[str, Any]:
    actor = _actor(s)
    by = {"actor": actor, "origin": f"owner:{actor}" if _caller.get() == "ui" else "agent"}
    if a.tonight and a.verdict == "go" and not a.apps and not (item := decide.dossier(s.store, a.source_id))["proposals"]:
        night = _night(item, [])      # nobody knows yet which app it is for: finding out is the study, and it comes back tomorrow
        out = {"decision": decide.decide(s.store, a.source_id, "later", reason=a.reason.strip(), wait=decide.TOMORROW, **by) if night["queued"] else None, "night": night}
    else:
        out = {"decision": decide.decide(s.store, a.source_id, a.verdict, apps=a.apps, reason=a.reason.strip(), **by)}
        if a.tonight and a.verdict == "go":
            out["night"] = _night(decide.dossier(s.store, a.source_id), out["decision"]["apps"])
    if out.get("night", {}).get("job"):
        decide.keep_night(s.store, out["decision"], out["night"]["job"])
    return out


def _decide_undo(s: Services, a: DecideUndoArgs) -> dict[str, Any]:
    out = decide.undo(s.store, a.decision, actor=_actor(s))
    job = out.pop("night")
    if job:
        out["night_cancelled"] = _hub(f"/api/night/queue/{job}/remove", {})["ok"]
    return out


def _suit_save(s: Services, a: SuitSaveArgs) -> dict[str, Any]:
    return suits.save_suit(s.store, a.model_dump(exclude_unset=True), by="agent")


def _suit_import(s: Services, a: SuitEvalImportArgs) -> dict[str, Any]:
    payload = a.result
    if payload is None:
        if not a.path:
            raise DarwinError("invalid", "Give the evaluation as result or as path.")
        import json
        from pathlib import Path
        try:
            with Path(a.path).open("rb") as file:
                raw = file.read(suits.EVAL_MAX_BYTES + 1)
            if len(raw) > suits.EVAL_MAX_BYTES:
                raise suits.evaluation_too_large()
            payload = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as exc:
            raise DarwinError("invalid", f"Cannot read the evaluation file: {exc}") from exc
    return suits.import_evaluation(s.store, payload, slug=a.slug)


def _mark(s: Services, a: MarkArgs) -> dict[str, Any]:
    out = backing.mark(s.store, a.key, implemented=a.implemented, evidence=[e.model_dump() for e in a.evidence] if a.implemented else None,
                       note=a.note, by=_actor(s))
    out["gaps"] = reconcile.reconcile(s.store, by=_actor(s))
    return out


def _reconcile(s: Services, a: ReconcileArgs) -> dict[str, Any]:
    out = reconcile.reconcile(s.store, confirm_ids=a.confirm_ids, dismiss_ids=a.dismiss_ids, by=_actor(s))
    if a.semantic:
        out["semantic"] = reconcile.semantic(s.store, _family_chat(), limit=a.limit)
        out.update(reconcile.listing(s.store))
    return out


def _family_chat():
    from .hoard_link import family
    return family.chat


def _gaps(s: Services, a: Empty) -> dict[str, Any]:
    rec = reconcile.listing(s.store)
    flags = {g["id"]: g for g in rec["possibly_stale"]}
    gaps = s.store.q("SELECT * FROM gaps ORDER BY state, updated DESC")
    for g in gaps:
        if g["id"] in flags:
            f = flags[g["id"]]
            g["possibly_stale"] = {"capability_key": f["capability_key"], "capability_name": f["capability_name"], "evidence": f["evidence"],
                                   "reason": f["reason"], "matched": f["matched"]}
    return {"gaps": gaps, "open": rec["open"], "possibly_stale": rec["stale_count"]}


TOOLS: list[Tool] = [
    Tool("darwin_skill_impact_read", _d("Read a published library skill named by darwin_skill_impacts, with its full procedure and version, including skills for other apps."),
         SkillImpactReadArgs, ann(read_only=True), lambda s, a: skill_impacts.read(s.config, a.slug), capped=False),
    Tool("darwin_skill_impacts", _d("Which skill each implemented repository improves: documented delivery links, reasons and commits; separately labelled suggestions from current app shelves. Paginated, including unmatched deliveries."),
         SkillImpactArgs, ann(read_only=True), lambda s, a: s.skill_impacts(**a.model_dump()), capped=False),
    Tool("darwin_skill_impact_link", _d("Document which published skill a delivery improves and how, or remove that association with on=false. Preserves commit evidence; does not edit the skill or claim it was tested."),
         SkillImpactLinkArgs, ann(idempotent=True), lambda s, a: skill_impacts.link(s.store, s.config, **a.model_dump())),
    Tool("darwin_link_health", _d("Check that Darwin answers tool calls. Reads nothing from the history.", "", "comprobar la conexión, sonda"),
         Empty, ann(read_only=True), lambda s, a: {"ok": True, "app": APP_ID, "version": __version__}),
    Tool("darwin_overview", _d("Overview: how many discoveries, proposals per state, deliveries, captures per channel, apps with most proposals, last imports, "
                               "and how many days the WhatsApp chat has gone without being read (whatsapp.days_without_sync)."),
         Empty, ann(read_only=True), lambda s, a: {**query.overview(s.store), "whatsapp": s.sync_status()}),
    Tool("darwin_find", _d("Search the discovery history with filters and order.", "Each result has its aggregate state, target apps, proposals and deliveries.",
                           "historial, buscar repo, radar, qué hay de"), FindArgs, ann(read_only=True), _find),
    Tool("darwin_search_family", _d("Find items in central memory with family addresses, locators and matching excerpts when available."),
         FamilySearchArgs, ann(read_only=True), lambda s, a: memory.search(s.store, a.query, a.sphere)),
    Tool("darwin_source", _d("One discovery's genealogy: captures with provenance, proposals per app with history, deliveries with commits. "
                             "A large one is compacted (see compacted) but always keeps ids, states, commits and check_revision.",
                             synonyms="dónde acabó, qué pasó con, historia de"), SourceArgs, ann(read_only=True), _source),
    Tool("darwin_edit_source", _d("Read or edit a discovery's title, summary and working note while keeping its identity."),
         EditSourceArgs, ann(idempotent=True), _edit_source),
    Tool("darwin_decisions", _d("Discoveries that wait for a decision, the most promising first: proposed for an app, new, or seen again after being settled.",
                                "", "qué hay por decidir, cola de decisiones, triaje"), DecisionsArgs, ann(read_only=True),
         lambda s, a: decide.queue(s.store, target=a.target, limit=a.limit, offset=a.offset)),
    Tool("darwin_decision", _d("Everything needed to decide one discovery: what it is, which apps already do something like it, the gap it fills, comments and proposals."),
         DecisionArgs, ann(read_only=True), lambda s, a: decide.dossier(s.store, a.source_id)),
    Tool("darwin_decide", _d("Decide a discovery in one call: go, later, no or covered, for the apps given. It can be taken back with darwin_decide_undo.",
                             "", "decidir, aceptar, descartar, aplazar, ya lo hace, que lo estudie esta noche"), DecideArgs, ann(), _decide),
    Tool("darwin_decide_undo", _d("Take back a decision made with darwin_decide, the last one by default, and the job it left for tonight."), DecideUndoArgs, ann(), _decide_undo),
    Tool("darwin_review_source", _d("Record or reopen an exploration with its conclusion. Keeps all proposals and deliveries.",
                                    "sin_accion retires a generic pending radar entry only. New captures return the source to revisar."),
         ReviewArgs, ann(), _review_source),
    Tool("darwin_review_routes", _d("Reviews whose conclusion names an app («Vulcan · Adaptar. …») that has no proposal for them: work nobody sees in a queue. "
                                    "apply=true turns them into pending proposals.", "Pass propose in darwin_review_source to do it when the review is written.",
                                    "conclusiones sin propuesta, revisiones con destino, pendientes ocultos"),
         ReviewRoutesArgs, ann(idempotent=True), _review_routes),
    Tool("darwin_pin_source", _d("Read a discovery's pin, or set it for the pinned history filter."),
         SourcePinArgs, ann(idempotent=True), _source_pin),
    Tool("darwin_discovery_brief", _d("Read a discovery brief in Markdown with its source, proposals and deliveries."),
         DiscoveryBriefArgs, ann(read_only=True), lambda s, a: brief.markdown(s.store, a.source_id, a.language)),
    Tool("discovery_from_evidence", _d("Receive cited passages and create a native idea under the family handoff contract."),
         hypotheses.EvidenceArgs, ann(idempotent=True), lambda s, a: hypotheses.receive(s.store, a)),
    Tool("hypothesis_verdict_from_case", _d("Record a case verdict and its proof alongside the original Darwin hypothesis."),
         hypotheses.VerdictArgs, ann(idempotent=True), lambda s, a: hypotheses.record_verdict(s.store, a)),
    Tool("family_delivery_get", _d("Recover the confirmed result of an evidence handoff by request id."),
         hypotheses.ReceiptArgs, ann(read_only=True), lambda s, a: hypotheses.receipt(s.store, a.request_id)),
    Tool("darwin_hypothesis_brief", _d("Read a hypothesis as Markdown with versioned citations, cases and verdict proofs."),
         HypothesisBriefArgs, ann(read_only=True), lambda s, a: brief.hypothesis_markdown(s.store, a.idea_id, a.language)),
    Tool("darwin_case_choices", _d("Find the native dossier references and revisions for a hypothesis delivery."),
         Empty, ann(read_only=True), lambda s, a: hypotheses.case_choices()),
    Tool("darwin_project_choices", _d("List Atlas projects with their handoff references, revisions and spheres."),
         Empty, ann(read_only=True), lambda s, a: hypotheses.project_choices()),
    Tool("darwin_check_case_verdict", _d("Refresh a hypothesis verdict from its confirmed case, with its exact proof when available."),
         hypotheses.ReceiptArgs, ann(idempotent=True), lambda s, a: hypotheses.case_review(s.store, a.request_id), timeout_s=22),
    Tool("darwin_check_case_verdicts", _d("Refresh all delivered hypothesis verdicts in the same case with one assessment lookup."),
         hypotheses.ReceiptArgs, ann(idempotent=True), lambda s, a: hypotheses.case_reviews(s.store, a.request_id), timeout_s=22),
    Tool("darwin_resume_hypothesis_delivery", _d("Refresh a saved hypothesis delivery or resume it with its original request."),
         hypotheses.ReceiptArgs, ann(idempotent=True), lambda s, a: hypotheses.resume(s.store, a.request_id), timeout_s=35),
    Tool("darwin_send_hypothesis_to_saved_case", _d("Send a hypothesis using the case, project and scope of a confirmed delivery."),
         hypotheses.SavedCaseArgs, ann(idempotent=True), lambda s, a: hypotheses.send_to_saved_case(s.store, a), timeout_s=35),
    Tool("darwin_send_hypothesis", _d("Attach a Darwin hypothesis and its passages to a Coase case via the family handoff."),
         hypotheses.SendArgs, ann(idempotent=True), lambda s, a: hypotheses.send(s.store, a), timeout_s=35),
    Tool("darwin_create_hypothesis", _d("Record a testable claim backed by identified passages, optionally linked to a discovery."),
         hypotheses.DraftArgs, ann(idempotent=True), lambda s, a: hypotheses.draft(s.store, a)),
    Tool("darwin_fork_hypothesis", _d("Form an independent hypothesis with the same exact evidence and a link to the original."),
         hypotheses.VariantArgs, ann(idempotent=True), lambda s, a: hypotheses.variant(s.store, a)),
    Tool("darwin_revise_hypothesis", _d("Save a new hypothesis revision and optionally preserve the result of its source step."),
         hypotheses.RevisionArgs, ann(idempotent=True), lambda s, a: hypotheses.revise(s.store, a)),
    Tool("darwin_hypothesis_contrast_history", _d("Read a line of hypothesis revisions with their case deliveries and received verdicts."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: hypotheses.contrast_history(s.store, a.idea_id)),
    Tool("darwin_previous_hypothesis_cases", _d("List confirmed deliveries from the preceding hypothesis or all earlier revisions."),
         hypotheses.PreviousCasesArgs, ann(read_only=True), lambda s, a: hypotheses.previous_cases(s.store, a)),
    Tool("darwin_compare_hypothesis_revision", _d("Compare exact claims and citations with an earlier revision or the preceding one."),
         hypotheses.CompareRevisionArgs, ann(read_only=True), lambda s, a: hypotheses.revision_comparison(s.store, a)),
    Tool("darwin_hypothesis_revisions", _d("Read direct revisions of this hypothesis independently of shared citations."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: hypotheses.revisions(s.store, a.idea_id)),
    Tool("darwin_hypothesis_steps", _d("List the next steps and linked Agora tasks attached to a hypothesis revision."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: s.hypothesis_steps(a.idea_id)),
    Tool("darwin_send_hypothesis_step_to_agora", _d("Create an Agora task for one next step or return its existing receipt."),
         hypotheses.StepArgs, ann(idempotent=True), lambda s, a: s.create_hypothesis_step_task(a.idea_id, a.step_id), timeout_s=18),
    Tool("darwin_refresh_hypothesis_step_task", _d("Read a linked Agora task status and complete the step when the task closes."),
         hypotheses.StepArgs, ann(idempotent=True), lambda s, a: s.refresh_hypothesis_step_task(a.idea_id, a.step_id)),
    Tool("darwin_add_hypothesis_step", _d("Add a next step to a hypothesis, or return the existing step with that title."),
         hypotheses.AddStepArgs, ann(idempotent=True), lambda s, a: hypotheses.add_step(s.store, a)),
    Tool("darwin_edit_hypothesis_step", _d("Edit a next step, record its outcome, or link a zero-based cited passage by quote_index. "
                                          "Set outcome to empty text or quote_index to null to clear either one."),
         hypotheses.EditStepArgs, ann(idempotent=True), lambda s, a: hypotheses.edit_step(s.store, a)),
    Tool("darwin_set_hypothesis_step_state", _d("Complete or reopen a next step without revising the hypothesis."),
         hypotheses.StepStateArgs, ann(idempotent=True), lambda s, a: hypotheses.set_step_state(s.store, a)),
    Tool("darwin_save_hypothesis_note", _d("Save the working note of a hypothesis, or clear it with an empty note."),
         hypotheses.WorkingNoteArgs, ann(idempotent=True), lambda s, a: hypotheses.save_working_note(s.store, a)),
    Tool("darwin_link_hypothesis", _d("Associate a hypothesis with a discovery, or clear the discovery with null."),
         hypotheses.DiscoveryLinkArgs, ann(idempotent=True), lambda s, a: hypotheses.link_discovery(s.store, a)),
    Tool("darwin_hypothesis_index", _d("List hypotheses, their preceding claims, linked discoveries and assessment states for navigation."),
         Empty, ann(read_only=True), lambda s, a: hypotheses.index(s.store)),
    Tool("darwin_compare_hypotheses", _d("Compare hypotheses citing the same passage revisions, their attributions and verdicts."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: hypotheses.comparison(s.store, a.idea_id)),
    Tool("darwin_hypothesis", _d("Read a hypothesis by its native idea id, with its cited passages."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: hypotheses.get(s.store, a.idea_id)),
    Tool("darwin_hypotheses", _d("List evidence-backed hypotheses, optionally for a discovery."),
         hypotheses.ListArgs, ann(read_only=True), lambda s, a: hypotheses.listing(s.store, a.source_id)),
    Tool("darwin_source_references", _d("List, add or remove family references for a discovery, keeping their locators."),
         SourceReferencesArgs, ann(idempotent=True), _source_references),
    Tool("darwin_publish_reference", _d("Publish a discovery and one of its saved references as a relation in central memory."),
         PublishReferenceArgs, ann(idempotent=True), lambda s, a: memory.publish_reference(s.store, a.source_id, a.address)),
    Tool("darwin_save_source_for_reading", _d("Send a discovery's web address to the reading library and keep a link back to the saved entry."),
         PublishSourceArgs, ann(idempotent=True), lambda s, a: s.save_source_for_reading(a.source_id), timeout_s=90),
    Tool("darwin_publish_hypothesis", _d("Publish a hypothesis, its versioned citations and its scope under its native idea address."),
         hypotheses.IdeaArgs, ann(idempotent=True), lambda s, a: memory.publish_hypothesis(s.store, a.idea_id)),
    Tool("darwin_publish_revision_link", _d("Publish a hypothesis revision and its predecessor with their relationship in central memory."),
         hypotheses.IdeaArgs, ann(idempotent=True), lambda s, a: memory.publish_revision_link(s.store, a.idea_id), timeout_s=16),
    Tool("darwin_publish_hypothesis_case_link", _d("Publish a hypothesis and link it to a confirmed Coase case in central memory."),
         hypotheses.SavedCaseArgs, ann(idempotent=True),
         lambda s, a: memory.publish_hypothesis_case_link(s.store, a.idea_id, a.request_id), timeout_s=12),
    Tool("darwin_hypothesis_links", _d("Read a hypothesis's direct published links in the family memory."),
         hypotheses.IdeaArgs, ann(read_only=True), lambda s, a: memory.hypothesis_links(s.store, a.idea_id), timeout_s=8),
    Tool("darwin_publish_source", _d("Publish a discovery to central memory under its family address."),
         PublishSourceArgs, ann(idempotent=True), lambda s, a: memory.publish(s.store, a.source_id)),
    Tool("darwin_add", _d("Add a discovery (web URL, family address, owner/repo or text) or get the existing one with its states.",
                          "A browser link to /?capture=<encoded address or text> prefills the quick-add form.",
                          synonyms="apuntar, guardar repo, nuevo descubrimiento"), AddArgs, ann(idempotent=True), _add),
    Tool("darwin_collect_delivery", _d("Record a partial or complete delivery from the proposal's linked Agora task. Requires closure unless verify_main is enabled for a reviewed integration. "
                                       "Records every commit of the proposal's repository only. Mixed closures require complete commits_by_repo matching the final list. "
                                       "For a follow-up cite hoard://darwin/proposal/{proposal_id} in the task and supply continuation_of and parent_revision. Does not certify a test."),
         CollectArgs, ann(idempotent=True), lambda s, a: s.collect_delivery(**a.model_dump())),
    Tool("darwin_create_execution_task", _d("Open an execution task for a proposal or return the linked task, with its current status on request."),
         ExecutionTaskArgs, ann(idempotent=True), lambda s, a: s.create_execution_task(a.proposal_id, with_status=a.with_status)),
    Tool("darwin_promote_capture", _d("Link the original inbox capture to a discovery, keeping its provenance."),
         CapturePromoteArgs, ann(idempotent=True), _promote_capture),
    Tool("darwin_propose", _d("Record (or update) a proposal: this discovery for this app, with reason and Ágora task."),
         ProposeArgs, ann(idempotent=True), _propose),
    Tool("darwin_source_correct", _d("Mark a discovery as the mistaken reading of another (a repository or link the OCR cut or garbled): its captures, "
                                     "proposals and deliveries move to the right one, and the wrong one's key, title and summary are kept in the right one's history.",
                                     "So the wrong one no longer shows as «sin propuesta». Both ids come from darwin_find.",
                                     "es una corrección de, fusionar fuentes, unir descubrimientos, nombre cortado por el OCR"),
         SourceCorrectArgs, ann(idempotent=True), _source_correct),
    Tool("darwin_delivery_attribution", _d("Withdraw a wrong link to a proposal or restore it for rechecking. "
                                           "Use check_revision from darwin_source. Keeps receipt, tests and history.",
                                           "Retirar una atribución incorrecta o recuperarla para volver a probarla."),
         AttributionArgs, ann(), _attribution),
    Tool("darwin_check_delivery", _d("Record a functional test on one exact delivery. Use check_revision from darwin_source. "
                                      "If shared_receipts exist confirm proposal_id. A pass marks tested. Otherwise recheck.",
                                      "Registrar prueba funcional en una entrega, escenario, resultado y evidencia."),
         CheckDeliveryArgs, ann(idempotent=True), _check_delivery),
    Tool("darwin_set_state", _d("Change a proposal state or a delivery's implementation/verification, keeping the history.",
                                "An agent can close a proposal the owner accepted or deferred as cubierta or descartada "
                                "with the evidence or reason in note; it cannot reopen owner decisions or change one the "
                                "owner rejected or vetoed."),
         SetStateArgs, ann(idempotent=True), _set_state),
    Tool("darwin_tree", _d("The capability tree from a node: Faustus > Hub > Hoards > modules > capabilities > tools, with evidence and state.",
                           synonyms="árbol, mapa de capacidades, qué hace cada hoard"), TreeArgs, ann(read_only=True), _tree),
    Tool("darwin_capability_find", _d("Which apps already do something, with the matching capabilities/tools and their path in the tree.",
                                      synonyms="quién hace, dónde hacemos, ya tenemos"), CapFindArgs, ann(read_only=True),
         lambda s, a: tree.find(s.store, a.query, a.limit, a.tools)),
    Tool("darwin_tree_refresh", _d("Rebuild the capability tree now from the hub, Faustus's tool catalogue and the manifests."),
         Empty, ann(idempotent=True), lambda s, a: s.refresh_tree(), timeout_s=120),
    Tool("darwin_gaps", _d("Gaps: things the owner wants that no app does yet, with the ones the tree now answers flagged possibly_stale.",
                           "«open» counts only gaps not flagged; a flagged gap shows the capability and its evidence."), Empty, ann(read_only=True), _gaps),
    Tool("darwin_gaps_reconcile", _d("Flag gaps that a capability marked implemented with evidence now answers (possibly stale); list them.",
                                     "Never closes a gap by itself. confirm_ids resolves gaps a person checked; dismiss_ids keeps a flagged gap open.",
                                     "carencias obsoletas, reconciliar, ya está hecho, conciliar carencias"),
         ReconcileArgs, ann(idempotent=True), lambda s, a: _reconcile(s, a), timeout_s=600),
    Tool("darwin_gaps_import", _d("Bring in the gaps of every OBJETIVOS.md: lists item by item and the long logs of Faustus and Writer, "
                                  "where the local model separates what is still wanted from what is done. Idempotent; a gap leaves with its text.",
                                  "Each gap keeps file, section and line (watch). Without a model the cue words (falta, pendiente, sigue sin...) decide.",
                                  "importar objetivos, carencias de faustus, carencias de writer, leer objetivos"),
         GapsImportArgs, ann(idempotent=True), lambda s, a: s.import_gaps(use_model=a.use_model, days=a.days, max_new=a.max_new), timeout_s=900),
    Tool("darwin_capability_mark", _d("Mark a capability node as implemented with evidence (commit, test or QA file); refused without evidence.",
                                      "A capability name alone proves nothing. Evidence is what lets suits read «backed» and gaps read «possibly stale».",
                                      "marcar implementada, aportar prueba, respaldo de una capacidad"), MarkArgs, ann(idempotent=True), _mark),
    Tool("darwin_suits", _d("What engagements Darwin can solve: suits with status proposed / partial / backed / evaluated.",
                            "A suit is a reusable work configuration for a kind of job. backed needs every required operation to exist in the tree with evidence.",
                            "trajes, qué encargos sabes resolver, biblioteca de trajes, suits"), SuitsArgs, ann(read_only=True),
         lambda s, a: suits.list_suits(s.store, a.status)),
    Tool("darwin_suit_get", _d("One suit in full: objective, inputs, concepts, operations with their state, views, acceptance, recipe, judgement points.",
                               "Each operation says backed, unproven (exists but no evidence) or missing; an evaluation shows its arms and excluded cases.",
                               "ver un traje, detalle del traje"), SuitRef, ann(read_only=True), lambda s, a: suits.get_suit(s.store, a.slug)),
    Tool("darwin_suit_save", _d("Create or update a suit by slug; only the fields given change.",
                                "Operations reference capability nodes by key; an operation without key is declared missing.", "crear traje, editar traje, guardar traje"),
         SuitSaveArgs, ann(idempotent=True), _suit_save),
    Tool("darwin_suit_delete", _d("Delete a suit and its imported evaluations."), SuitRef, ann(), lambda s, a: suits.delete_suit(s.store, a.slug)),
    Tool("darwin_suits_seed", _d("Insert the six suits of research proposal 36 that are not in the library yet (never overwrites)."),
         Empty, ann(idempotent=True), lambda s, a: suit_seeds.seed(s.store)),
    Tool("darwin_suit_import_eval", _d("Import a suit evaluation exported by Pygmalion's Hoard; the suit becomes evaluated.",
                                       "Needs at least one scored case; cases used to build the improvement arrive excluded. The backing at import time is kept.",
                                       "importar evaluación de un traje, resultados de Pygmalion"), SuitEvalImportArgs, ann(idempotent=True), _suit_import),
    Tool("darwin_gap_add", _d("Record a gap (something wanted that nothing does), optionally with the condition that would make it solvable."),
         GapArgs, ann(), _gap),
    Tool("darwin_changes_since", _d("What changed since a moment: new discoveries and captures, state changes, deliveries.",
                                    synonyms="qué hay de nuevo, desde la última vez"), SinceArgs, ann(read_only=True),
         lambda s, a: query.changes_since(s.store, a.since if a.since is not None else time.time() - 7 * 86400, a.limit)),
    Tool("darwin_inbox", _d("Captures not linked to any discovery yet (a chat note, a screenshot without a URL): kept to be enriched.",
                             synonyms="bandeja, sin clasificar"), InboxArgs, ann(read_only=True),
         lambda s, a: query.inbox(s.store, channel=a.channel, limit=a.limit, offset=a.offset)),
    Tool("darwin_ingest", _d("Store captures from another app (Links, Talos OCR, a chat) idempotently by capture_key and link their URLs/repos."),
         IngestArgs, ann(idempotent=True), lambda s, a: s.ingest(a.records, a.channel)),
    Tool("darwin_verify_deliveries", _d("Check every delivery's commit against the main branch of its local repository (no fetch, no checkout).",
                                        "Checks each commit in a grouped task receipt only in its destination. Preserves partial scope and functional verification. "
                                        "For unscoped historical deliveries, old repository names go through the alias map; "
                                        "a commit missing after a history rewrite is matched by patch-id or subject+author date (equivalent_of), "
                                        "or by the commit the Ágora task says reached main; an app folded into another without its history "
                                        "reads «imported». Summary keys: integrated, integrated:<via>, imported, not_in_main, unknown:<reason>.",
                                        "comprobar entregas, commits en main, historia reescrita, equivalente"),
         Empty, ann(idempotent=True), lambda s, a: s.verify_deliveries(), timeout_s=600),
    Tool("darwin_repo_aliases", _d("Where each repository name deliveries use lives today: built-in and configured aliases, the folder of apps "
                                   "folded into others, and the names nothing resolves yet.",
                                   synonyms="mapa de repositorios, alias de repos, repos renombrados, apps fusionadas"),
         Empty, ann(read_only=True), lambda s, a: s.repo_aliases()),
    Tool("darwin_repo_alias_set", _d("Save (or remove) an alias: an old repository name → today's repository (and subfolder of a folded app).",
                                     "Saved in settings repo_aliases; it wins over the built-in alias for the same name. Run darwin_verify_deliveries after.",
                                     "mapear repositorio, añadir alias, repo fusionado"),
         RepoAliasArgs, ann(idempotent=True),
         lambda s, a: s.set_repo_alias(a.name, repo=a.repo, path=a.path, subdir=a.subdir, search=a.search, remove=a.remove)),
    Tool("darwin_delivery_fix", _d("Correct the repository, commit or Ágora task of one delivery whose declared commit cannot be found (history rewritten, "
                                   "wrong repository) and check it again against main.",
                                   "The values it declared are kept in the delivery and every change is written to its history. Nothing is invented: "
                                   "give the commit you found (git log --all, patch-id, subject) and say how in note.",
                                   "corregir entrega, arreglar commit de una entrega, entrega sin prueba"),
         FixDeliveryArgs, ann(idempotent=True), lambda s, a: s.fix_delivery(a.id, repo=a.repo, commit_sha=a.commit_sha, agora_task=a.agora_task,
                                                                             note=a.note, by=_actor(s), clear_commit=a.clear_commit), timeout_s=300),
    Tool("darwin_whatsapp_chats", _d("WhatsApp chats Faustus's bridge knows (to pick the Gittrend chat's exact JID)."),
         ChatsArgs, ann(read_only=True), lambda s, a: {"chats": s.whatsapp_chats(a.query)}),
    Tool("darwin_sync_whatsapp", _d("Read the chosen WhatsApp chat through Faustus's bridge, page by page, without repeating what is stored.",
                                    "Read only: it never sends or marks anything as read.", "gittrend, sincronizar whatsapp"),
         SyncArgs, ann(idempotent=True), lambda s, a: s.sync_whatsapp(chat=a.chat, max_pages=a.max_pages, from_start=a.from_start), timeout_s=600),
    Tool("darwin_comments", _d("Quoted chat replies with sender and linked discoveries.",
                               "A reply to a reel or link belongs to that discovery: it explains why it was sent and for which app. Use it as the main context "
                               "before proposing or triaging; darwin_source and darwin_find (commented) show the same per discovery.",
                               "comentarios propios, respuestas citadas, qué dijo la cuenta, por qué se envió"),
         CommentsArgs, ann(read_only=True), _comments),
    Tool("darwin_ask", _d("Answer a question in plain words from the capability tree, the discoveries and the gaps, citing them.",
                          "Retrieval runs locally; the answer is written by the family's local model. Without a model the material is returned.",
                          "pregunta, preguntar, qué tenemos, quién hace"),
         AskArgs, ann(read_only=True), lambda s, a: s.ask(a.question), timeout_s=180),
    Tool("darwin_import_links", _d("Bring in what the owner saved in Links for Darwin: links tagged darwin and every GitHub repository (idempotent).",
                                   "Words of a title never become a guessed owner/name.", "links, enlaces guardados, importar"),
         Empty, ann(idempotent=True), lambda s, a: s.import_links(), timeout_s=120),
    Tool("darwin_brain_export", _d("Write Darwin into Faustus's Brain as linked Markdown notes (Notes/Darwin: index, one note per app, one per live discovery).",
                                   "Only Darwin's own notes are overwritten or removed; runs every few hours on its own.", "cerebro, brain, exportar, notas"),
         Empty, ann(idempotent=True), lambda s, a: s.brain_export(), timeout_s=300),
    Tool("darwin_accounts", _d("Which sites Links holds a signed-in session for (X, Instagram, Threads, TikTok, Reddit…), to read posts.",
                               "No cookie values are ever returned.", "cuentas, sesiones, conectar instagram, conectar x"),
         Empty, ann(read_only=True), lambda s, a: s.accounts(), timeout_s=30),
    Tool("darwin_account_login", _d("Open Links' sign-in window for a site on the account holder's computer; the account holder signs in and the session is kept.",
                                    "OPENS A WINDOW on the desktop (annotation opensWindow): only when the person asked to sign in. Never ask for or type a password.",
                                    "conectar cuenta, iniciar sesión"),
         LoginArgs, {**ann(), "opensWindow": True}, lambda s, a: s.account_login(a.site, finish=a.finish, cancel=a.cancel), timeout_s=60),
    Tool("darwin_read_posts", _d("Read the social posts behind discoveries (X, Instagram, Threads…) with the signed-in sessions and link the repositories and links inside.",
                                 "Each post is read once; a login wall stops the run and names the site. A reel or video post is also digested by Links "
                                 "(a few per run): the digest becomes the source's summary and the repositories it names are linked.",
                                 "leer tuits, leer posts, de qué repo habla, resumir reels"),
         PostsArgs, ann(idempotent=True), lambda s, a: s.read_posts(limit=a.limit, digest=a.digest), timeout_s=900),
    Tool("darwin_discuss", _d("Open (or show) the Ágora thread that debates one proposal, with the discovery's genealogy; an optional note is added.",
                              "One thread per proposal, kept on it; Darwin writes as the agent darwin.", "debatir, discutir, ágora"),
         DiscussArgs, ann(), lambda s, a: s.discuss(a.proposal_id, note=a.note, note_by=_actor(s)), timeout_s=60),
    Tool("darwin_triage", _d("Suggest an app for discoveries nobody proposed yet: a pending proposal with origin agent, or a note that it is noise.",
                             "The family's local model picks from the real app catalogue; the owner's decisions take precedence.",
                             "repartir, clasificar, triaje, proponer apps"),
         TriageArgs, ann(idempotent=True), lambda s, a: s.triage(channel=a.channel, limit=a.limit), timeout_s=900),
    Tool("darwin_read_screenshots", _d("Read the unread screenshots in the inbox with the family's OCR and link the repositories and links they show.",
                                       "A repository GitHub does not know is completed from its owner's repositories when exactly one fits, otherwise it is not taken. "
                                       "If Kafka is stopped the hub is asked to start it, and failing that the vision model reads the picture. An image is read once.",
                                       "ocr, capturas, fotos, pantallazos"),
         OcrArgs, ann(idempotent=True), lambda s, a: s.ocr_inbox(limit=a.limit), timeout_s=900),
    Tool("darwin_coverage", _d("Does the family already do this? A discovery or a free text against the capability tree: covered, partial or gap, with the matching apps and nodes.",
                               "covered needs half of the text's ideas (three or more) in one app's capabilities or tools, with live, tested or backed nodes. "
                               "It explains, it never blocks.", "ya lo tenemos, cobertura, aptitud, encaja, cubre"),
         CoverageArgs, ann(read_only=True), _coverage),
    Tool("darwin_harness_catalog", _d("Compare the cached agent catalogue with discovery history without network access.",
                                    "Use unseen for unrecorded projects or new for unrecorded additions since the first read."),
         HarnessListArgs, ann(read_only=True), lambda s, a: harnesses.listing(s.store, **a.model_dump())),
    Tool("darwin_harness_refresh", _d("Refresh the public agent catalogue without registering any projects."),
         Empty, ann(), lambda s, a: harnesses.refresh(s.store, s.harness_lock), timeout_s=55),
    Tool("darwin_harness_weekly", _d("Turn weekly checks of the public agent catalogue on or off."),
         HarnessWeeklyArgs, ann(idempotent=True), lambda s, a: s.set_harness_weekly(a.enabled), timeout_s=55),
    Tool("darwin_harness_save", _d("Save one project from a reviewed catalogue revision, preserving previous decisions."),
         HarnessSaveArgs, ann(idempotent=True), lambda s, a: harnesses.select(s.store, s.harness_lock, a.repo, a.revision)),
    Tool("darwin_radar_plan", _d("The gap-driven radar: open gaps ranked by how much a search would help, each with its GitHub and web queries, the "
                                 "discoveries Darwin already holds that may answer it and whether the tree may already cover it.",
                                 "notify is false when nothing changed since the previous plan: a scheduled radar stays quiet then. Then run the "
                                 "searches (or darwin_radar_run) and record findings with darwin_add.", "radar, qué buscar, plan del radar, carencias"),
         RadarPlanArgs, ann(idempotent=True), lambda s, a: s.radar_plan(limit=a.limit, remember=a.remember), timeout_s=150),
    Tool("darwin_radar_run", _d("Search GitHub for the plan's first gaps and report each repository as already known or new; add=true registers the new ones.",
                                "Uses GitHub's public anonymous search (ten searches a minute). A failed search is reported and the rest go on.",
                                "buscar repos para carencias, lanzar radar"),
         RadarRunArgs, ann(idempotent=True), lambda s, a: s.radar_run(top=a.top, per_gap=a.per_gap, add=a.add, gap_ids=a.gap_ids or None, web=a.web),
         timeout_s=240),
    Tool("darwin_watch_add", _d("Keep a question («avísame cuando…»): Darwin asks it again every few hours and notifies the owner only when the answer grows.",
                                "The first check is the baseline; later ones report new discoveries, state changes and apps.",
                                "avísame cuando, pregunta guardada, vigilar"), WatchAddArgs, ann(),
         lambda s, a: watches.add(s.store, a.question, note=a.note, target=a.target)),
    Tool("darwin_watches", _d("Saved questions with their last news."), Empty, ann(read_only=True), lambda s, a: watches.listing(s.store)),
    Tool("darwin_watches_check", _d("Ask every saved question again now; notify is true when one has news (a family notification is sent)."),
         Empty, ann(idempotent=True), lambda s, a: s.check_watches(), timeout_s=180),
    Tool("darwin_watch_update", _d("Pause, resume or delete a saved question, or mark its news as read."), WatchUpdateArgs, ann(), _watch_update),
    Tool("darwin_proposals", _d("Proposals (a discovery for an app) filtered by state, app, origin or words, newest change first, with counts per state.",
                                synonyms="propuestas, qué se propuso, pendientes de decidir"), ProposalsArgs, ann(read_only=True),
         lambda s, a: views.proposals(s.store, check=a.check, work=a.work, current=a.current, state=a.state, target=a.target, origin=a.origin, query_text=a.query, limit=a.limit, offset=a.offset)),
    Tool("darwin_saved_filters", _d("List, save or delete named filters of the discovery history; darwin_find applies one with saved=<name>.",
                                    synonyms="filtros guardados, vistas guardadas"), FiltersArgs, ann(idempotent=True), _filters),
    Tool("darwin_panel", _d("What Darwin knows about one app (or the whole family): open discoveries worth a look, proposals by state, gaps, recent "
                            "changes; the family view adds the radar's next searches. Faustus's project panel shows it.",
                            "Resolves the app from its id, an Ágora space or a Faustus project name; research/ecosystem = the family.",
                            "resumen de una app, panel, qué hay para este hoard"), PanelArgs, ann(read_only=True),
         lambda s, a: views.panel(s.store, app=a.app, space=a.space, project=a.project, limit=a.limit), timeout_s=120),
    Tool("darwin_import_legacy", _d("Import (idempotently) the radar Markdown files, the tracker, the guide and the Ágora tasks that cite the radar."),
         ImportArgs, ann(idempotent=True), lambda s, a: s.import_legacy(**a.model_dump()), timeout_s=300),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tool_catalog() -> list[dict[str, Any]]:
    return _catalog(TOOLS)


def _legacy_reply_fields(value: Any, actors: set[str]) -> None:
    if isinstance(value, list):
        for item in value:
            _legacy_reply_fields(item, actors)
    elif isinstance(value, dict):
        for key, item in list(value.items()):
            if key in {"own_comment", "own_comments", "from_me"}:
                for actor in actors:
                    alias = f"from_{actor}" if key == "from_me" else f"{actor}_{key.removeprefix('own_')}"
                    value.setdefault(alias, item)
            if key in {"items", "captures", "comments", "reply"}:
                _legacy_reply_fields(item, actors)


def call_tool(svc: Services, name: str, arguments: Optional[dict[str, Any]], caller: str = "agent") -> Any:
    legacy_ids = set(getattr(getattr(svc, "store", None), "legacy_owner_ids", ()))
    if name == "darwin_comments" and arguments and "from_me" not in arguments:
        # Older clients used a single from_<account holder> flag. The account id
        # need not already exist in a newly created or imported profile.
        aliases = [key for key in arguments if key.startswith("from_") and len(key) > 5]
        known = [key for key in aliases if key[5:] in legacy_ids]
        choices = known or aliases
        if len(choices) == 1:
            key = choices[0]
            arguments = {**arguments, "from_me": arguments[key]}
            legacy_ids.add(key[5:])
    token = _caller.set(caller)
    try:
        result = _call_tool(TOOLS_BY_NAME, svc, name, arguments)
        if legacy_ids and name in {"darwin_comments", "darwin_source", "darwin_find", "darwin_propose", "darwin_inbox"}:
            _legacy_reply_fields(result, legacy_ids)
        return result
    finally:
        _caller.reset(token)
