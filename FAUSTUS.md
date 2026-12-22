# Darwin's Hoard — for Faustus and agents

`darwin_overview` and `GET /api/overview` report `storage.backend`. With
`mopple`, `revision` is the loaded workspace revision and `indexed` the last
indexed revision. Use the existing Darwin tools for writes. Reopen Darwin
if another writer has changed the workspace. A previous local database is
an older snapshot.

**Purpose:** before proposing, researching or building something, ask Darwin whether it was already seen, proposed, delivered or covered by another app.

Pass complete Gittrend card URLs (`gittrend.io/repo/owner/project`) directly to `darwin_add`. They share the GitHub source key. Preserve the capture text, including spaces introduced by OCR.

For a reviewed parallel delivery, call `darwin_collect_delivery` with `parallel_to` set to the original task, `verify_main=true` and the later closed `task_id` in the same space. Cite the proposal URI in the task or refer only to its original task number. Check the returned delivery separately.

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
| What is waiting for a decision, and deciding it | `darwin_decisions` (the queue, by app), `darwin_decision` (everything needed to decide one), `darwin_decide` (`go`, `later`, `no`, `covered`, with `apps`, `reason` and `tonight`), `darwin_decide_undo` |
| Links saved for Darwin | `darwin_import_links` (tag `darwin` in Links, or any GitHub repository) |
| Darwin in the Brain | `darwin_brain_export` (Notes/Darwin, linked notes; also every few hours) |
| Read the posts behind discoveries | `darwin_accounts`, `darwin_account_login` (the account holder signs in in Links' window), `darwin_read_posts` (a reel or video post is also digested by Links; the card becomes the summary) |
| Screenshots with no link | `darwin_read_screenshots` (family OCR; every GitHub repository checked, a cut or misread name completed from the owner's repositories when exactly one fits, otherwise not taken; Kafka stopped → the Hub starts it, failing that the vision model reads the picture; each image read once) |
| A discovery that was a misreading of another | `darwin_source_correct` (captures, proposals and deliveries move to the right one; the wrong key, title and summary are kept) |
| How long the chat has gone unsynced | `darwin_overview` (`whatsapp.days_without_sync`); Darwin catches up on start |
| Re-read the legacy radar files and Ágora | `darwin_import_legacy` (idempotent; never changes the state, reason, destination or links of a decided proposal, nor adds one without destination to a discovery that already has proposals per app) |
| «¿Qué encargos sabes resolver?» (trajes) | `darwin_suits` (estado: proposed, partial, backed, evaluated), `darwin_suit_get` (operaciones con su prueba), `darwin_suit_save`, `darwin_suits_seed` |
| Marcar una capacidad como implementada | `darwin_capability_mark` (exige prueba: commit, test o fichero de QA; sin ella se rechaza) |
| Carencias que ya podrían estar resueltas | `darwin_gaps_reconcile` (marca «posiblemente obsoleta» con la prueba; `semantic: true` compara por significado con el modelo local; confirmar/descartar lo decide una persona) |
| Carencias desde los diarios de objetivos de Faustus y Writer | `darwin_gaps_import` (idempotente; cada carencia guarda fichero, sección y línea; `log_pending` = candidatas por clasificar) |
| Corregir el repositorio, el commit o la tarea de una entrega | `darwin_delivery_fix` (guarda lo declarado antes, la vuelve a comprobar; `clear_commit` para un commit que nunca existió) |
| Resultados de evaluar un traje en Pygmalion | `darwin_suit_import_eval` (JSON `pygmalion-suit-eval/1` o ruta del fichero, hasta 4 MiB) |
| "Does an app already do this?" for a discovery or a text | `darwin_coverage` (covered / partial / gap with the matching apps and nodes; matches node names, not descriptions, and ignores words that name nodes in many apps; covered needs two of the ideas in one node; `unmatched_terms` are words no node is called after, so a gap made of them needs other words; explains, never blocks) |
| Compare the public agent directory with history | `darwin_harness_refresh` reads the index. Page through `darwin_harness_catalog` with scope `unseen`, `new`, `known` or `all`. Save a selected `repo` and the returned `revision` with `darwin_harness_save`. Toggle the optional background check using `darwin_harness_weekly` and a boolean `enabled`. |
| What the radar should look for next | `darwin_radar_plan` (gaps ranked, GitHub and web queries, candidates already held; `notify: false` = nothing new, stay quiet) |
| Search GitHub for the top gaps | `darwin_radar_run` (`add: true` registers the new repositories; link collections are left out; `web: true` also searches the keyless web and reports or registers the pages) |
| «Avísame cuando…» | `darwin_watch_add`, `darwin_watches`, `darwin_watches_check` (notify only with news), `darwin_watch_update` |
| Recover a rewritten closure | Pass `recover_rewrites=true` to `darwin_collect_delivery` only for a reviewed closed task whose original commits are missing. Requires a unique filter-repo map and integration of the mapped change or exact file changes on the primary branch. Inspect `declared.rewrites` and record a fresh check. |
| Proposals across the family | `darwin_proposals` (state, target, origin, query, work). Use work=decidir, implementar, verificar, aplazada, resuelta or historica. work_counts covers the filtered set before pagination and before applying work. receipts and untested identify matching delivery records. Filter by check=fallida, bloqueada, repetir, sin_prueba, correcta or sin_detalle. checks lists integrated and partial receipts with current results. check_counts counts each proposal once per result before the check filter. Open /?app=prospero&work=verificar#proposals to inspect them. |
| Rewritten commits | The delivery check follows a unique local history rewrite map for a missing object in the named repository. The mapped commit must be in the main branch or have an equivalent patch there. |
| Review a discovery | Read `darwin_source`, then use `darwin_review_source` with its capture count, review revision (initially 0), verdict and conclusion. This preserves proposals and deliveries. New captures appear in `darwin_find` with queue `revisar`. When the conclusion asks work of an app, pass `propose=[{target, reason}]`: a conclusion kept only in the page reaches no queue. `darwin_review_routes` lists the reviews that name an app without a proposal and `apply=true` creates them as pending. |
| A discovery that comes back | `darwin_find` with queue `vuelve`: settled (covered, dismissed, integrated) and then sent again. `follow_up.returned` has the date of the decision and the captures after it. Reopen with `darwin_set_state` citing what is new, or keep the decision with `darwin_review_source`. |
| Check attribution | Read `shared_receipts` in `darwin_source`. If present, confirm the tested `proposal_id` in `darwin_check_delivery`. For a mistaken link call `darwin_delivery_attribution` with `delivery_id`, `proposal_id`, `revision` from `check_revision`, `action` (retirar or restaurar) and a reason in `note`. For an incorrect tracker link on the last active receipt of that task, also pass `unlink_task` equal to its `unlinkable_task` when withdrawing. Omit it to keep the tracker link. The history is retained. Restored deliveries need a new test. Unimplemented tasks can be withdrawn and restored without granting implementation credit. Replaying Agora does not restore withdrawn associations or reopen covered, rejected or deferred proposals. For an Agora import without receipts or thread, pass the exact `unlink_imported_task` and a `note` to `darwin_set_state` when marking it cubierta, descartada or aplazada. |
| Record functional evidence | Read the delivery in `darwin_source`. Pass its `id` as `delivery_id` and `check_revision` as `revision` to `darwin_check_delivery` with `scenario`, `observed`, `environment` (aislado or habitual), `result` (correcta, fallida or bloqueada) and optional plain text `evidence_ref`. The UI uses the same tool via POST /api/ui/call. Inspect `checks` and `previous_reference` before relying on old evidence. After a conflict read again and verify the current reference before recording another test. |
| Continue a partial receipt | Cite `hoard://darwin/proposal/ID` in the later task. Call `darwin_collect_delivery` with that task, `verify_main=true`, `continuation_of` set to the last partial receipt ID and `parent_revision` set to its check_revision. Provide the new scope and contribution. Verify the new receipt separately. A task already closed in the Ágora (also in a shared space such as mejoras) needs no pending approval; its commits must still be full IDs on main. The partial receipt's stored commits count when each declared ID is the unique prefix of one of them or when a recorded fix replaced the declaration; an ambiguity names the clashing commits. |
| Collect results | Use `darwin_collect_delivery` with proposal_id, task_id, implementation (parcial or integrada) and what. Requires a closed linked task with commits by default. Several repositories may come in `repositories`, `commits_by_repo` or one field (`Hoard Hub + Faustus`); without groups each commit is found in its own local repository (or its history rewrite's map) and the split is stored as `commits_by_repo` in the receipt. Use the receipt's `repo` and `commit_sha`, not its key, for attribution. If ambiguous, review the repositories and the final commit list. Import reports explain skipped tasks. Verifying every commit preserves partial scope and test level. Set verify_main=true to check all reviewed commits of a pending, approved single-repository task against local `main`. If it is absent, `master` must track a resolvable `origin/master` with no conflicting local origin references. This preserves the task status at collection and never closes the task. Review functional evidence separately. When the linked task cannot be a receipt (no repository, an unrecoverable closure), pass `replace_invalid_task=true` with a later closed task that names the proposal (`task_id`, `task_space`) or with `evidence_repo` and `evidence_commits` on its primary branch; the history keeps the invalid receipt and why. |
| Close what the owner accepted or deferred | `darwin_set_state` with `cubierta` or `descartada` and the evidence in `note` (receipt, commit, capability or reason, 10+ characters). The history keeps who closed it and why. Agents never reopen an owner decision nor change one the owner rejected or vetoed (a refusal says so). The author of the current decision can correct its note by setting the same state with the new note. |
| Follow-up | Use `darwin_find` with queue `sin_revision`, `con_decision`, `revisada`, `faltan_datos` or `revisar` for evidence. Work queues `decidir`, `implementar`, `verificar`, `aplazada` can overlap. `resuelta` has no open work. Use target to scope actions. `darwin_proposals` with current=true excludes superseded pending radar entries. |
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

## Relacionado en la familia

El detalle de un descubrimiento consulta `GET /api/family/related` cuando el panel entra en pantalla. El servidor obtiene el título del registro a partir de `hoard://darwin/source/<id>`, fija el ámbito a la esfera personal y excluye los resultados de Darwin. Si el registro es privado o está archivado, omite la consulta. El panel distingue una consulta lenta, una memoria parada, un error y una búsqueda sin coincidencias. Comparte con los enlaces `hoard://` la apertura a través de `/api/family/open`. Las herramientas de Faustus pueden consultar la memoria central directamente.

## Abrir por dirección

`x-family.open` del manifiesto publica las direcciones de descubrimiento, captura y su documento, idea, propuesta, entrega, carencia, nodo del árbol, traje, evaluación, pregunta guardada, cambio de estado e importación. `GET /api/locate/<tipo>/<id>` identifica el registro que debe abrir la página cuando la dirección necesita resolver su ubicación. La interfaz centra y enfoca el elemento o fragmento, lo resalta durante cuatro segundos y ofrece volver a la lista si falta. Los alias, las relaciones y los registros internos de indexación pertenecen a los elementos que los contienen.

## Imported tracking rows

Read `darwin_import_legacy` → `tracker.skipped` for ambiguous app headings and rows without commit IDs. Check the capture and actual task repository before collecting a receipt. A task number alone cannot identify an app. When the result names several apps, verify each proposal separately.

Revisa `tracker.skipped` y la captura antes de recoger una entrega. Los resultados con varios destinos se contrastan por aplicación. El número de una tarea por sí solo no identifica el repositorio.
