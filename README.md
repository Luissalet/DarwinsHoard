# Darwin's Hoard

## Optional Mopple workspace

Darwin normally uses its local database. A local Mopple store can hold the
entire structured workspace while Darwin runs its relational queries in memory.
The overview shows the stored and indexed revisions. Search refreshes independently.

With Darwin and refresh jobs stopped, back up both data directories. Open the
updated Mopple store once to initialize it. From the Darwin checkout run
`python -m darwin_hoard.workspace DARWIN_DATA --activate MOPPLE_DATA`.
The original database stays untouched. Keep `darwin.mopple.json` with the profile.
If the store is unavailable Darwin refuses to open. Only one writer is supported.

For an offline recovery copy, run
`python -m darwin_hoard.workspace DARWIN_DATA --export NEW_FOLDER/darwin.db`
in an existing empty destination folder. Use that folder as a separate local profile.
The previous local file predates subsequent edits. Export does not move the
Mopple refresh source back to that file.

A local app that keeps every discovery that could improve Faustus or one of the Hoards (a GitHub repository, an article, a paper, a reel, a loose idea) together with its source, the proposals made for each app, what was delivered, and the capability tree of the whole family.

Paste a Gittrend link (`gittrend.io/repo/owner/project`) or read one from a screenshot to reuse the GitHub discovery and keep the original message. OCR completes a shortened name only when a single repository matches.

In **History → Collect delivery**, enter a parallel task number when another team completes a change. Darwin checks the closed review and primary branch, keeps the original task and tracks functional tests on each delivery separately.

[Leer en español](README.es.md)

## What it is

Before anyone spends time on a link, Darwin answers two questions: *have we seen this already, and what happened to it?* and *which app already does this?* A discovery is traced from its capture to its evidence:

capture → source → idea → proposal (idea × app) → delivery (proposal × repository/commit/task) → evidence.

State axes are kept apart and never folded into one flag:

- proposal: `pendiente`, `investigando`, `debatida`, `aceptada`, `aplazada`, `descartada`, `cubierta`;
- implementation per delivery: `sin_implementar`, `parcial`, `integrada`, `sustituida`;
- verification per delivery: `documentada`, `probada`, `recomprobar`, `desconocida`;
- operation per tree node: `disponible`, `detenida`, `desconocida`.

What a document or a person declared is stored as declared; checks add evidence next to it without overwriting it. Every state change keeps the previous value in a history.

Part of the Hoard family (Faustus copilot, Hoard Hub window, MCP bridge). The app id is `darwin`. The page follows the browser's language, or the one chosen in the side list (Spanish or English); a few messages that come from the server are only in Spanish.
- Open by URI: the manifest declares `x-family.open`, so the hub opens a discovery (`/?open=<id>#history`) and, through `?item=<kind>:<id>`, a capture, idea, proposal or delivery on its discovery's page and a gap in **Carencias**, marked (`GET /api/locate/<kind>/<id>` finds the discovery).

## What it does

**Decide.** The first screen shows what is waiting for an answer, one discovery at a time, with what is needed to give it: what it is, the app it is proposed for and why, the gap it would fill, which app already does something like it, what was said about it and, with the Hub running, what the rest of the family knows. Five answers, each with its key: go ahead (`1`), study it tonight (`2`), later (`3`, it comes back in a month), already done (`4`) and dismiss (`5`), with an optional reason. `Ctrl+Z` takes the last one back whole, except in apps where work had already started. «Study it tonight» also leaves the job to the Hub's night shift, which returns what it finds as a proposal on the discovery. If it is not clear which app it is for, that is what the night finds out, and the discovery is back the next day. Taking the decision back also takes the job back. Without the Hub the decision is kept and the page says that nobody was asked.

**Changes proposed by an agent.** An agent can leave its changes to a discovery (title, summary, note, an app and its reason) or to a gap waiting instead of writing them. They are shown in place, in Decide and in the record, and each one is kept, discarded or undone on its own. What an agent adds by itself (a discovery, a gap) can be taken back too, unless it has also arrived from somewhere else or there is work behind it.

**Shared with the other apps.** Discoveries, gaps, ideas and suits are things of the family: they can be previewed with `Space`, dragged to the tray, sent to another app and received from one. `Ctrl+K` opens the family's palette, with Darwin's own orders in it.

**Discoveries**
- **Rewritten Git history**. In Collect delivery, opt into recovery for a reviewed, closed task if all original commits of the destination are missing. Each needs a unique Git rewrite map entry. A detached mapped commit needs an exact match of changed paths, modes and before/after file hashes on the primary branch. The receipt keeps all IDs and starts untested.
- **Test result**. Filter proposals by the latest check on a partial or integrated delivery. Recheck means a stale or reset check. Changing the scope of a tested delivery requires a fresh check. Tested without details preserves a tested flag with no recorded run. Counts are distinct proposals per result. Different receipts may put the same proposal in several groups. Open the receipt number to inspect its evidence.
- **Follow-up**. Filter history by exploration stage, prior decision or work left to decide, implement or verify. Record a conclusion with evidence in the discovery. New captures bring it back for review. **Seen again** lists what was covered, dismissed or delivered and then sent again: the card shows the date of the decision and what arrived after it, and you reopen the proposal or keep the decision. When a conclusion names an app that has no proposal for it, the card offers to create it, and `darwin_review_routes` lists them all. The proposals page defaults to current entries. Filter by app and next step to distinguish decisions, implementation, missing tests and deferred proposals. Counts follow the search and receipt links open the corresponding evidence. The original state is preserved. In the discovery, Collect delivery records the scope and changes from a closed linked task. For an approved task awaiting closure, opt in to check all reviewed commits against local `main`. If it is absent, `master` must track a resolvable `origin/master` with no conflicting local origin references. This requires a single registered repository matching the workspace. The receipt preserves the approval revision, primary branch, commit and task status at collection time. It does not close the task. Functional tests are tracked separately. Clear the current-only checkbox to see generic radar entries superseded by app proposals or a no-action review.
- **Imported tracking rows**. A heading such as `Galton: …` in the outcome column names the destination app. Import never changes the state, reason, destination or task links of a proposal someone already decided; only a task that names the proposal itself (`Darwin <id>`) can still link to it. A discovery that already has proposals per app gets no new proposal without destination. Multiple destinations, an unassigned task or a missing commit require review. Check the import report and original capture, then collect each applicable task against its own proposal.
- **Shared tasks**. The delivery shows the other proposals for that task and repository. Confirm which one you tested. **Withdraw attribution** keeps the evidence and stops counting an incorrect link. On the last active receipt for a tracker task, a separate checkbox also unlinks that task from the proposal. Restoring the same receipt recovers its link if still free. Restore it to recheck the delivery. If the reference changed, a complete delivery returns as partial. An unimplemented task always returns as unimplemented. Agora import recognises explicit radar lists and ignores ranges, dates and compound agent names. It preserves covered, rejected and deferred decisions and withdrawn links. To remove an imported task without receipts, tick its checkbox and mark the proposal covered, rejected or deferred with a reason.
- **Functional tests**. Open a partial or integrated delivery and select **Record test**. Record the scenario, environment, observed result and an optional text reference. **Passed** marks this delivery tested. **Failed** and **Blocked** request a recheck. Partial scope stays partial. If the record changed, review the current version before saving. Earlier tests and notes remain in the delivery.
- **Continue delivery**. Open the last partial receipt and enter the next task number and its contribution. Cite `hoard://darwin/proposal/ID` in the task origin, description or result. Darwin checks that reviewed commits descend from the earlier work on the same repository's primary branch. The first receipt keeps its checks. Test the new receipt separately.
- **Task receipts**. Open a discovery, choose **Collect delivery** under a proposal and describe the scope. The same rules apply to `darwin_collect_delivery` via MCP and `POST /api/ui/call`, and to closed tasks from Ágora imports. A task may declare several repositories in `repositories`, in `commits_by_repo` or in one field such as `Hoard Hub + Faustus`. Without `commits_by_repo`, Darwin finds each commit in its own local repository (also through a history rewrite's map) and records the split in the receipt. Darwin records only the proposal's repository. For a list of several commits, every selected commit must exist locally in that repository, or in the host repository of an app folded into another. Possessive names keep their own final s (`Borges's Hoard`). Ambiguous assignments remain pending with a reason in the form or import report (`skipped`). When the linked task cannot be a receipt (no repository, an unrecoverable closure), the delivery can come from a later closed task that names the proposal or from commits on the repository's primary branch; the history keeps the invalid receipt and why. The historical receipt key uses the task's last hash. Read `repo` and `commit_sha` for the actual assignment.
- **Check the receipt**. `darwin_verify_deliveries` checks the whole group in its repository. A different app or a closing note cannot supply missing commits. Checking or correcting a commit preserves partial scope and the functional test level. Repeating collection keeps existing corrections.
- **Historial**: discoveries filterable by text, `owner/repo`, URL or radar number, state, app, origin and pinned ones, in several orders. Each opens its genealogy with appearances (including file and line when available), proposals per app with their history, deliveries with commits and any recorded evidence of integration.
- **Añadir** box: takes a URL, `owner/repo` or free text and returns the existing record when there is one. Sources are deduplicated by canonical key (`repo:owner/name`, canonical `url:` without tracking parameters, or `idea:<hash>`).
- Saved filters, reusable by name from the list and by agents.
- **Puntuación**: every open discovery gets a 0-100 score with its reasons (matches an open gap, keeps coming back, stars, permissive licence, recent, concrete repository). Decided discoveries score 0.
- **¿Ya lo cubre alguna app?**: compares a discovery's words (with Spanish-English aliases) against the capability tree and reports *covered*, *partially covered*, *nobody does it*, or *insufficient data*.
- Each proposal can have its own Ágora discussion thread with notes. **Proponer apps (IA)** reviews discoveries without proposals, records the triage result (which can mark a discovery as noise) and creates a pending proposal when the family model identifies a useful match.
- **Propuestas**: every proposal in one list, filterable by state, app, origin and words, with state changes from the row.
- **Novedades**: new discoveries, state changes and deliveries since the last saved mark, or over the last day, week or month. **Marcar como visto** updates the saved mark.

**Questions and research**
- Under **Research → Agent tools**, choose **Refresh catalogue** to compare [Best of Agent Harnesses](https://github.com/RyanAlberts/best-of-Agent-Harnesses) with discovery history. Filter by repository or category. **Unrecorded** shows projects without a record. **New arrivals** narrows this to projects added after the initial read. Archived projects are excluded. **Save** records the source and provenance and leaves proposals and decisions untouched.
- **Refresh weekly** is optional. While Darwin runs it checks seven days after the last valid refresh. A failed check preserves the previous list and delays background retries for at least an hour. Use `GET /api/radar/harnesses` for local reads or the MCP tools `darwin_harness_catalog`, `darwin_harness_refresh`, `darwin_harness_weekly` and `darwin_harness_save`.
- **Pregunta a Darwin**: asks the family's model to answer in plain language from the tree, discoveries and gaps, citing discoveries by number and naming relevant apps. The matching records are also available when the model cannot answer.
- **Investigaciones**: a radar by gaps ranks open gaps by how much a search would help and builds GitHub and web queries for each. It can run the GitHub search, include the keyless web search and optionally save new results. Web search uses `ddgs` when available and falls back to HTML search.
- **Saved questions (Preguntas guardadas)**: Darwin checks active questions against its records every four hours by default while running. The first check establishes a baseline. Later checks show new discoveries, state changes and apps, and send a notification when enabled and the Hub is available.
- **Skills improved by implemented repositories**: under **Investigaciones**, inspect delivery-to-skill links and suggestions, read the published skill, and document or remove a link with its contribution. See [Skill impacts](docs/SKILL-IMPACTS.md).

**Working hypotheses**
- A hypothesis starts from a discovery with its cited evidence, from an existing citation (as an alternative) or from cited passages received from another app. The index searches by text and status, filters hypotheses with pending steps and opens each working note.
- Each hypothesis has steps edited in place, with an outcome per step. Progress of linked tasks syncs into the steps, a step can be sent to the Agora and each step has its own shareable address.
- Revisions keep earlier evidence. They compare with their predecessor or earlier revisions, keep their own notes and carry the assessment history across cases.
- Cases: a hypothesis is attached to a case file, recovers its receipt if the response is lost and shows verdicts with their verified passages. Case proof is reused in a revision and verdicts are refreshed together per case.
- Hypotheses that share passages or evidence are compared with each other. Evidence and outcomes copy as Markdown.
- Hypotheses, revisions and outcomes are published to central memory under their own address.

**Discoveries across the family**
- Working notes, editable title and summary, pinning and a Markdown brief with its family references.
- From a discovery you can search the family, save references and send its web sources to the reading library. A proposal creates execution tasks and shows their status.
- The overview resumes the last discovery or several at once and opens family search. Quick capture is prefilled from family addresses.

**Capability tree and gaps**
- **Árbol**: Faustus > Hoard Hub > Hoards > absorbed modules > capabilities > the tools Faustus actually sees, with evidence (*declarada* from a manifest, *viva* from Faustus's tool catalogue) and state. The «¿Quién hace…?» search answers which apps already cover something; descriptions that deny a feature never count as a match.
- **Carencias**: records what is missing and what would make it possible. Imports from `OBJETIVOS.md` are idempotent and can close imported gaps whose item disappears. Long logs use a cue heuristic and, when enabled and available, the family model to classify candidates.
- **Gap reconciliation**: gaps matched to a capability with evidence appear separately as *possibly stale*, outside the open count. A person can confirm the gap is obsolete or dismiss the match.

**Suits (Trajes)**
A suit is a reusable work configuration for a kind of engagement: objective, inputs, domain concepts, operations, views, acceptance criteria, recipe and points needing a model's judgement. Each operation points to a tree node (`capability_key`); an operation with no key is a capability that does not exist yet and says why. Status is computed on every read:

| Status | Meaning |
|---|---|
| `proposed` | none of the required operations is backed |
| `partial` | some required operations are backed |
| `backed` | every required operation points to an existing node marked implemented with evidence |
| `evaluated` | an evaluation exported by Pygmalion's Hoard (`pygmalion-suit-eval/1`) was imported; the backing state at that moment is stored next to it |

Evaluation imports accept JSON up to 4 MiB. Larger HTTP uploads and agent imports return `evaluation_too_large` (HTTP 413).

A node counts as backed only after `darwin_capability_mark` with at least one evidence link (a `commit`, a `test` as `file::name`, or a `qa_file` path). Marking without evidence is refused, unmarking removes the proof, and both are kept in the history. A starter set of six suits is seeded once.

**Deliveries**
- **Comprobar entregas** checks local Git history without fetching and records the evidence used: the declared commit is in the main branch (`direct`), in the main branch of another local repository (`other_repository`), named by a cherry-pick trailer, or has an equivalent in the main branch (same `git patch-id` or matching subject and author date). When local checks do not establish integration, Darwin can use the delivery's Ágora task to find and check the commit that landed. Code folded into another repository without its history can be marked `imported`. `not_in_main` means a commit is outside the main branch or the task was closed without integration. If the result is `unknown`, Darwin gives the reason.
- **Mapa de repositorios**: maps renamed repositories, the old umbrella folder, Ágora workspaces and apps folded into another as a subfolder. Your own aliases (old name → repository, subfolder, or search all) win over the built-in ones.
- A delivery can be corrected (repository, commit, Ágora task); the old declaration is kept and the delivery is rechecked at once.

**Capture and reading**
- **Bandeja** keeps captures without a source yet and lets you turn them into discoveries. **Leer capturas (OCR)** runs on demand, and in the background after a chat sync that saved new messages. It extracts URLs and checks GitHub repository names, correcting incomplete or misread names when there is a unique match. A detected name alone needs confirmation. An explicit repository URL can be kept as unverified when GitHub is unreachable. If Kafka is unavailable, Darwin asks the Hub to start it and can fall back to the family's vision model. Marking one discovery as a correction moves its captures, proposals and deliveries to the correct one.
- **Cuentas para leer posts**: connect X, Instagram, Threads, TikTok, Reddit, Facebook or YouTube through Links' sign-in window. Enter your password directly in that window. Darwin passes only the site and the sign-in action to Links. **Leer posts** turns supported posts into captures with a readable title and summary. For Instagram reels and other supported Instagram video posts, and for TikTok videos, Darwin also requests a video digest from Links and uses its card as the discovery's summary when available.

**In Faustus**
- A Darwin card in each Faustus project's overview shows open discoveries, proposals by state, gaps and recent changes for the Hoard the project is about. Family-wide projects also show the next radar searches. Faustus serves `GET /api/hoard/darwin/panel` via the Hub. Darwin serves `GET /api/panel`, with an embeddable view at `/?embed=panel&space=…&project=…`.
- **Brain de Faustus**: Darwin writes linked Markdown notes under `Notes/Darwin/` (an index, one note per app with what was proposed, delivered and missing, one note per live discovery) every few hours and on `darwin_brain_export`. Only notes marked `generated_by: darwins-hoard` are rewritten or removed.
- **Resumen**: counts, discoveries per state, apps with most proposals, origins, deliveries (declared and proven in main), chat sync status and imports with the file hash of each.

## Where the data comes from

| Origin | How |
|---|---|
| Radar files | `RADAR_GITTREND.md`, `IMPLEMENTACION_RADAR.md`, `GUIA_IMPLEMENTACION.md` (folder set in settings) and the entries exported to `radar-ideas.md`. Idempotent; an edited line becomes a second appearance. |
| Ágora | Tasks citing a radar number already in Darwin become proposals for the space's app. A title containing `(Darwin N)` can link an existing proposal by id. Completed tasks with commits add declared deliveries. |
| WhatsApp | Read-only import through Faustus's WhatsApp bridge, page by page with a cursor. Darwin reads the history retained by the bridge and can ask Faustus to start it if stopped. When the Hub has moved Faustus to a Spark, the calls follow it. A quoted reply is kept with the quoted message and linked to the same discoveries. Replies from the connected account appear with their sender, can be filtered, affect the discovery score and, when present, are the main context for triage. **Resumen** lets you configure the attribution name and WhatsApp account separately and shows how long the selected chat has gone without syncing. Darwin catches up on start and sends screenshots to the inbox for OCR. |
| Links' Hoard | Every few hours and on `darwin_import_links`: links tagged `darwin` and every GitHub repository saved there. |
| Other apps and agents | `darwin_ingest` and `darwin_add`. |
| Capability tree | The Hub's `/api/apps` and Faustus's `/api/tools/catalog` and `/api/tools/footprint`. If the Hub is unreachable, local `faustus-plugin.json` manifests supply the declared tree. |

## Running

Windows:

```powershell
git clone https://github.com/Luissalet/DarwinsHoard.git
cd DarwinsHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m darwin_hoard   # http://127.0.0.1:5233
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/DarwinsHoard.git
cd DarwinsHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m darwin_hoard   # http://127.0.0.1:5233
```

Start it from the Hoard Hub, or run `python -m darwin_hoard` after installing the dependencies in `requirements.txt`. Requires Python 3.11+. On Windows, **Iniciar Darwin's Hoard.cmd** creates the environment and installs them on first use. Hoard Link is vendored in `darwin_hoard/hoard_link`.

The standalone launcher prefers `http://127.0.0.1:5233` and leaves the browser closed by default. Use `--browser` to open it, or `--no-browser` or `HOARD_NO_BROWSER=1` to suppress opening it. `--host` sets the bind address. `--port` and `--data-dir` override `DARWIN_PORT` and `DARWIN_DATA_DIR`. Set `PORT_STRICT=1` to require the requested port. Data defaults to `data/`, with `darwin.db` (SQLite) and `settings.json` for the radar inputs, Faustus URL, chat, refresh intervals and Brain export.

`HOARD_HUB_URL` is the address of the Hub; `DARWIN_HUB_URL` changes it only for what Darwin asks it. `DARWIN_HOARDS_ROOT` and `DARWIN_FAUSTUS_DIR` override the local roots used to read manifests or repository files. `DARWIN_ALLOWED_HOSTS` adds allowed HTTP hosts.

## Connection with Faustus and the Hub

The plugin manifest is `faustus-plugin.json`. The stdio MCP bridge (`mcp_server.py`) calls the running app with a Bearer token. Set `DARWIN_URL` to point the bridge at a local Darwin. If unset, it uses loopback with `DARWIN_PORT` or port 5233. The bridge takes the token from `DARWIN_TOKEN` or the file selected by `DARWIN_TOKEN_FILE`, defaulting to `mcp-token` in the data directory. While Darwin is stopped, the bridge lists the package's catalogue and calls return `not_running`; start the app explicitly.

Darwin's native MCP tools, by group:
- Discoveries: `darwin_overview`, `darwin_find`, `darwin_source`, `darwin_add`, `darwin_ingest`, `darwin_propose`, `darwin_set_state`, `darwin_changes_since`, `darwin_inbox`, `darwin_triage`, `darwin_discuss`, `darwin_proposals`, `darwin_saved_filters`, `darwin_ask`, `darwin_decisions`, `darwin_decision`, `darwin_decide`, `darwin_decide_undo`, `darwin_coverage`, `darwin_review_source`, `darwin_review_routes`, `darwin_source_correct`.
- Tree and gaps: `darwin_tree`, `darwin_capability_find`, `darwin_tree_refresh`, `darwin_capability_mark`, `darwin_gaps`, `darwin_gap_add`, `darwin_gaps_reconcile`, `darwin_gaps_import`.
- Deliveries: `darwin_verify_deliveries`, `darwin_delivery_fix`, `darwin_repo_aliases`, `darwin_repo_alias_set`.
- Suits: `darwin_suits`, `darwin_suit_get`, `darwin_suit_save`, `darwin_suit_delete`, `darwin_suits_seed`, `darwin_suit_import_eval`.
- Research: `darwin_radar_plan`, `darwin_radar_run`, `darwin_watch_add`, `darwin_watches`, `darwin_watches_check`, `darwin_watch_update`.
- Skill impacts: `darwin_skill_impacts`, `darwin_skill_impact_read`, `darwin_skill_impact_link`.
- Capture and reading: `darwin_whatsapp_chats`, `darwin_sync_whatsapp`, `darwin_comments`, `darwin_read_screenshots`, `darwin_accounts`, `darwin_account_login`, `darwin_read_posts`, `darwin_import_links`, `darwin_import_legacy`.
- Faustus: `darwin_brain_export`, `darwin_panel`.

The REST API includes `/api/health`, `/api/discoveries`, `/api/coverage`, `/api/radar/plan`, `/api/radar/run`, `/api/watches`, `/api/proposals`, `/api/filters`, `/api/panel`, `/api/suits`, `/api/evaluations`, `/api/capabilities/mark`, `/api/gaps`, `/api/deliveries/{delivery_id}/fix` and `/api/skill-impacts`. Agents can list tools with `GET /api/agent/tools` and call them with `POST /api/agent/call` and a Bearer token. From PowerShell, scheduled agents can use `.\darwin.ps1 <tool> -ArgsFile args.json` (UTF-8 JSON) and `.\darwin.ps1 -List` with the default data directory. Radar instructions are in [docs/RADAR.md](docs/RADAR.md).

**Skills.** The app requests procedures from the family's skill library for connecting agents (`discovery-to-capability`, `learn-this-repo`, `codebase-onboarding`, `search-first`, `reuse-before-you-write`, `deep-research`). Available procedures can be listed with `skills_list` and read with `skill_read`. Manage them on the skills page (`/api/agent/skills/page`) or in the Hub's Skills tab.

**App Dock.** Beside a Faustus chat, the page registers `darwin_open`, `darwin_filter` and `darwin_view` through `window.HoardApp`. They open a discovery by id or a unique title match, apply history filters and switch sections. A title that matches several discoveries returns candidates. The Dock reports the current section, selection and history filters, and `dock/changed` refreshes the view while preserving drafts in the selected discovery.

**Related across the family.** The bottom of a discovery's detail shows matching items from other apps. The page identifies the discovery by its address. Darwin asks central memory using the stored title, in the personal sphere and excluding its own results. Private and archived discoveries are skipped. When matches are available, the button beside the title brings the panel into view. Slow queries, a stopped memory service and failed responses have distinct messages. Results open through the hub.

**Family addresses and links.** Discoveries, captures, ideas, proposals, deliveries, gaps, tree nodes, suits, evaluations, saved questions, status changes and imports have family addresses. Darwin focuses the record or section on arrival and highlights it for four seconds. The manifest declares the patterns in `x-family.open`. Addresses written as `hoard://app/type/id` in read-only content and Darwin's answers become links that open through the hub.

**Reading from Mopple's Hoard.** The setting `knowledge.backend` (`PUT /api/settings`, body `{"knowledge.backend": "shadow"}`) is `local` by default: `darwin_find` answers from the local database and nothing else runs. With `shadow` the local answer is returned unchanged and, for text searches on the first page, the same question is asked in the background to Mopple (kinds `source` and `capture`, origin app `darwin`; a capture counts as the sources it belongs to, because the local search also matches capture text) and compared by source id. The comparison asks for the first `k` results with `match: "all"` and `order: "recent"`. The comparison (ids, counts and timings, never text) goes to `data/mopple-shadow.jsonl` (last 2000 lines) and `/api/health` gets a `knowledge` block with `mean_overlap` and `mean_local_recall` (share of the local page Mopple also found). With `mopple` a text search with the default order is answered through Mopple; how is set by `knowledge.match`:

- `strict` (default) gives exactly the local answer: same sources, same order (`last_seen`, newest first), same `total`, same pages. Mopple matches whole words and the local search substrings, so each query word is expanded to itself plus every word of Darwin's own text that contains it (`agent` also asks for `agents`, `agentic`…). Mopple is asked for Darwin's sources and captures holding them (`match: "all"` for a single word, `"text"` otherwise, so a source whose words sit in different captures is kept), `order: "recent"`, in pages of 500 (`offset`; one call for most searches) until its `total` is read; at most 1000 hits, beyond that the search is answered locally (`over_window`). Captures map to their sources, sources changed in the last 48 h are added (Mopple re-imports Darwin once a day), and that candidate set goes through the local search itself (words, filters, order, `offset`/`limit`), which drops what Mopple matched more loosely (accents, stop words, URLs). Mopple's `total` counts hits, and several captures collapse into one source, so it is used only to read the whole list and check it arrived complete; the `total` shown is the exact number of sources. A word with punctuation (`next.js`), more than 64 words after expansion or a word Mopple drops as a stop word keeps the search local (`routed_local`, `last_local_reason`).
- `semantic` keeps Mopple's ranking: one call (100 hits, OR plus meaning), Mopple's order, `total` counts that window, pages page through it.

- Shadow log row (`data/mopple-shadow.jsonl`, one JSON object per line): `ts`, `query_sha` (first 12 hex characters of the SHA-256 of the trimmed, lower-cased query) and `query_len` (never the query), `filtered`, `lane` (`text`; `filtered`: a filter besides the text; `lookup`: an exact `#radar`, repository or URL lookup; `ordered`: an order other than `recent`), `local_ids`, `mopple_ids`, `overlap_at_k`, `local_recall` (share of the local page the central answer also lists; `null` when the local page is empty or the call failed), `k`, `missing_in_mopple`, `missing_in_local`, `unmapped_mopple_uris`, `local_ms`, `mopple_ms`, `error`. Every call to Mopple goes through the shared client's public `recall`.

In both modes ids that no longer exist locally drop out, and if Mopple fails, takes longer than 2 s (all the calls of one search) or finds nothing where the local search finds something, the local answer is served and counted in `knowledge` (`served_by_mopple`, `fallbacks`, `last_fallback_reason`, `match`, `last_mopple_ms`, `last_mopple_calls`, `last_terms`); exact lookups (`#<radar>`, a repository, a URL), searches without text and any order other than `recent` stay local (`local_only`). The local search runs only when it is needed. Writes are always local.

## Project layout

| Path | Contents |
|---|---|
| `darwin_hoard/` | the app (FastAPI backend, page, vendored `hoard_link`) |
| `darwin_ingest/` | ingestion of radar files and other sources |
| `mcp_server.py` | stdio MCP bridge |
| `darwin.ps1` | PowerShell caller for tools |
| `faustus-plugin.json` | plugin manifest |
| `docs/` | `INGESTION.md`, `RADAR.md`, `ICONS.md`, `SKILL-IMPACTS.md` |
| `tests/` | test suite |
| `data/` | database, settings, token (not tracked) |

## Tests

```
.venv\Scripts\python.exe -m pytest
```

The test suite uses pytest from the `dev` extra. Tests use temporary data folders and fixtures.

## Licence

MIT. See `LICENSE`.
