# Darwin's Hoard — for Faustus and agents

**Purpose:** before proposing, researching or building something, ask Darwin whether it was already seen, proposed, delivered or covered by another app.

The attribution fields in the WhatsApp panel configure the owner’s display name and account separately. The browser records owner actions; agent calls record an agent action. Chat filtering uses the bridge’s `from_me` flag. Stored account values, origins and previous authors remain in history. Existing unqualified owner origins classify as owner, and a legacy `from_<account>` reply filter is accepted alongside `from_me`. An additional historical identifier can be configured in `legacy_owner_ids`.

## When to call what

| Need | Tool |
|---|---|
| "Have we seen this repo/URL?" | `darwin_add` (returns the existing record, never duplicates) or `darwin_find` |
| Full story of a discovery | `darwin_source` (genealogy: appearances, proposals, deliveries, proof in main) |
| "Which app already does X?" | `darwin_capability_find` (answers with the tree path) |
| Browse the family | `darwin_tree` (subtree from a node key, e.g. `hoardhub`, `app:writer`) |
| Propose an idea for an app | `darwin_propose` |
| Mark state | `darwin_set_state` (`integrada` requires a commit or an Ágora task) |
| What changed recently | `darwin_changes_since`, `darwin_overview` |
| Things nobody does yet | `darwin_gaps`, `darwin_gap_add` |
| Notes with no link yet | `darwin_inbox` |
| Bulk ingestion from another app | `darwin_ingest` |
| Refresh evidence | `darwin_verify_deliveries` (git ancestry, no fetch; `via` says the proof: direct, other_repository, cherry_pick_trailer, patch_id, subject_date, agora_*; `imported` for apps folded in without history), `darwin_tree_refresh` |
| Where an old repository name lives today | `darwin_repo_aliases` (built-in + configured aliases, folded apps' subfolders, names nothing resolves), `darwin_repo_alias_set` |
| WhatsApp «Gittrend» | `darwin_whatsapp_chats`, `darwin_sync_whatsapp` (read only, incremental by cursor; `from_start` reads every retained page again and completes what is stored) |
| What the account holder said about a discovery (a chat reply quoting it) | `darwin_comments` (sender, quote and linked discoveries; `source_id`, `query`, `from_me`), the same lines in `darwin_source` (`comments`, `own_comments`) and `darwin_find` (`commented` filter; `own_comment` per result). Read it before proposing or triaging: it is the main context. |
| A question in plain words | `darwin_ask` (local retrieval + the family's local model; cites discoveries `[#id]`) |
| Suggest apps for unproposed discoveries | `darwin_triage` (pending proposals with origin agent) |
| Debate a proposal | `darwin_discuss` (one Ágora thread per proposal, space `darwin`) |
| What is most worth a look | `darwin_find` with `order: fitness` (score and reasons per discovery) |
| Links saved for Darwin | `darwin_import_links` (tag `darwin` in Links, or any GitHub repository) |
| Darwin in the Brain | `darwin_brain_export` (Notes/Darwin, linked notes; also every few hours) |
| Read the posts behind discoveries | `darwin_accounts`, `darwin_account_login` (the account holder signs in in Links' window), `darwin_read_posts` (a reel or video post is also digested by Links; the card becomes the summary) |
| Screenshots with no link | `darwin_read_screenshots` (family OCR; every GitHub repository checked, a cut or misread name completed from the owner's repositories when exactly one fits, otherwise not taken; Kafka stopped → the Hub starts it, failing that the vision model reads the picture; each image read once) |
| A discovery that was a misreading of another | `darwin_source_correct` (captures, proposals and deliveries move to the right one; the wrong key, title and summary are kept) |
| How long the chat has gone unsynced | `darwin_overview` (`whatsapp.days_without_sync`); Darwin catches up on start |
| Re-read the legacy radar files and Ágora | `darwin_import_legacy` (idempotent) |
| «¿Qué encargos sabes resolver?» (trajes) | `darwin_suits` (estado: proposed, partial, backed, evaluated), `darwin_suit_get` (operaciones con su prueba), `darwin_suit_save`, `darwin_suits_seed` |
| Marcar una capacidad como implementada | `darwin_capability_mark` (exige prueba: commit, test o fichero de QA; sin ella se rechaza) |
| Carencias que ya podrían estar resueltas | `darwin_gaps_reconcile` (marca «posiblemente obsoleta» con la prueba; `semantic: true` compara por significado con el modelo local; confirmar/descartar lo decide una persona) |
| Carencias desde los diarios de objetivos de Faustus y Writer | `darwin_gaps_import` (idempotente; cada carencia guarda fichero, sección y línea; `log_pending` = candidatas por clasificar) |
| Corregir el repositorio, el commit o la tarea de una entrega | `darwin_delivery_fix` (guarda lo declarado antes, la vuelve a comprobar; `clear_commit` para un commit que nunca existió) |
| Resultados de evaluar un traje en Pygmalion | `darwin_suit_import_eval` (JSON `pygmalion-suit-eval/1` o ruta del fichero, hasta 4 MiB) |
| "Does an app already do this?" for a discovery or a text | `darwin_coverage` (covered / partial / gap with the matching apps and nodes; matches node names, not descriptions, and ignores words that name nodes in many apps; explains, never blocks) |
| What the radar should look for next | `darwin_radar_plan` (gaps ranked, GitHub and web queries, candidates already held; `notify: false` = nothing new, stay quiet) |
| Search GitHub for the top gaps | `darwin_radar_run` (`add: true` registers the new repositories; link collections are left out; `web: true` also searches the keyless web and reports or registers the pages) |
| «Avísame cuando…» | `darwin_watch_add`, `darwin_watches`, `darwin_watches_check` (notify only with news), `darwin_watch_update` |
| Proposals across the family | `darwin_proposals` (state, app, origin, words) |
| Named history filters | `darwin_saved_filters`, then `darwin_find` with `saved` |
| What Darwin knows about one Hoard (or the family) | `darwin_panel` (`app`, `space` or `project`; what Faustus's project overview shows) |

## Rules

- When the Hub is unreachable, `darwin_tree_refresh` reads local manifests. The live tool catalogue is queried
  independently. `darwin_capability_find` can return both declared manifest capabilities and live tool matches.

- Never fold states: proposal, implementation, verification and operation are separate axes.
- A declared delivery is not proof; `evidence.commit_ancestry = integrated` is code proof, not a functional test. With `via` other than `direct` the proof is an equivalent commit (`equivalent_of` = the declared one) or what the Ágora task says reached main; `imported` means the declared commit cannot be checked locally.
- Un nombre de capacidad en el árbol no prueba que funcione: un traje solo está «backed» si cada operación necesaria existe y tiene prueba registrada.
- Una carencia marcada «posiblemente obsoleta» sigue abierta hasta que alguien la confirme; no la cierres por tu cuenta sin comprobarla.
- WhatsApp access is read only through Faustus's bridge; nothing is sent or marked as read.

## What it cannot do (yet)

- Run a schedule by itself: the gap-driven radar and the saved questions are tools (`darwin_radar_plan`, `darwin_radar_run`, `darwin_watches_check`) that a scheduled task calls; Darwin checks the saved questions on its own every four hours, but the daily radar task's instructions ([docs/RADAR.md](docs/RADAR.md)) are applied to that task by the owner.
- Read WhatsApp history the bridge never received.

## Icono de familia (2026-11-02)

Dragon verde y arbol evolutivo dorado preparados para el Hub (PNG512) y Windows (ICO de seis tamanos). Cabecera, favicon y PWA conservan el icono anterior hasta sustituir los dos PNG static, reservados por la tarea1866. Referencia en docs/ICONS.md.

## Skills for the agents that connect

This app carries procedures from the skill library of the family's workspace for the agents that connect to it: `discovery-to-capability`, `learn-this-repo`, `codebase-onboarding`, `search-first`, `reuse-before-you-write`, `deep-research`. They are named in what an agent reads on connecting, read with `skills_list` and `skill_read`, searched and assigned with `skills_library` and `skills_assign`, and offered as prompts. The person chooses them on the skills page (`/api/agent/skills/page`) or in the hub's Skills tab; the `skills` block of `faustus-plugin.json` holds what the app asks for by default.

## App Dock

When opened beside a Faustus chat, this page registers `darwin_open`, `darwin_filter`, `darwin_view` through `window.HoardApp`. These tools resolve records by id or unique name, apply the app's filters and switch sections. Ambiguous names return candidates. The current section, selected discovery or capability, and history filters are reported. Discovery lookup uses the existing read API.

`dock/changed` refreshes the mounted views without a page reload. Existing pending form fields are retained by the app's refresh handlers. The standalone interface continues to use its normal routes and controls. The Dock tools are exposed through the host's `app_view` and `app_act`; the existing backend tool catalogue is unchanged.

## Related across the family

`openDetail(id)` in `darwin_hoard/static/app.js` ends the detail with `<hoard-related uri="hoard://darwin/source/<id>" title="<title or repo>" text-from="#detail-summary" lang="es">` (the summary paragraph carries `id="detail-summary"`); `index.html` loads `/api/family/related.js` as a module. `darwin_hoard/main.py` calls `fam_related.install_fastapi(app, scope=RELATED_SCOPE, exclude_app=APP_ID)` before `install_spa`; `RELATED_SCOPE` is `{sphere: "personal"}` (the importer's rule), so the page's `scope` is ignored. Agents do not need it: it is a view for people; agents ask the central memory directly. Tests: `tests/test_family_related.py`.

## Open by URI

`faustus-plugin.json` → `x-family.open` (7 patterns): `source/<id>` opens `/?open=<id>#history`; `capture`, `document/capture-<id>`, `idea`, `proposal` and `delivery` open `/?item=<kind>:<id>#history` (`app.js` `focusItem` asks `GET /api/locate/<kind>/<id>` for the discovery, opens it and marks `#<kind>-<id>`; an idea has no block of its own, so only its discovery opens) and `gap/<id>` opens `/?item=gap:<id>#gaps`. Without a page of their own: `entity` (tree nodes load lazily by key, not by id), `suit`, `history`, `import`, `watch` and every digest-keyed kind (aliases, capture-source links, flags, backing). Tests: `tests/test_open_uri.py` (runs the Hub's own resolver when the Hub repo sits next to this one).
