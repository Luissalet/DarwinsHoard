# The radar, through Darwin

A scheduled agent can run the gap-driven radar through Darwin. Configure it to use the running app and store findings through the agent tools.

Agents call Darwin from PowerShell with `darwin.ps1` (JSON arguments in a UTF-8 file):

```
.\darwin.ps1 darwin_add -ArgsFile add.json
.\darwin.ps1 -List
```

## Instructions for the scheduled task

1. **Context.**
   - Darwin: `darwin_radar_plan` first. It ranks the open gaps and gives each its GitHub and web queries, the discoveries already
     held that may answer it and whether the tree may cover it. `notify: false` means there is no update to announce.
     `darwin_radar_run` also returns `notify: false` when it finds nothing new. Set `add: true` to save new results and `web: true` to include the web search.
   - Then `darwin_overview` and `darwin_changes_since`; `darwin_watches_check` for the saved questions («avísame cuando…»).
   - Ágora: `hb "radar"`, `inbox`, `board`.
   - Read the workspace criteria and the target repository instructions.
2. **Sweep.** Useful sources include:
   - gittrend.io trending pages;
   - trendshift.io, plus the plan's queries for the open gaps and the Hoards' domains;
   - Hacker News, llama.cpp/Ollama releases, arXiv cs.CL/cs.AI.
   
   A page that fails is skipped. Only features: no security, permissions, telemetry or caps.
3. **Dedupe and classify in Darwin.**
   - Every candidate goes through `darwin_add` with `{"text": url, "channel": "radar", "note": what it does and could bring}`. `existing: true` means it was already seen: report its state and move on.
   - Coverage: `darwin_coverage` with the discovery's id (covered / partial / gap with the matching nodes), `darwin_capability_find`
     or `darwin_ask`, plus a grep in the target repository.
   - New ones: `darwin_propose` with `{source_id, target, reason}`, or `darwin_triage` with `{"channel": "radar"}`.
   - A new Hoard: `darwin_gap_add`, plus a decision thread in the Ágora with `escalate`.
4. **Ágora.**
   - Link a task to an existing proposal by putting `(Darwin N)` in its title, with the proposal id in place of `N`.
     Alternatively, set `agora_space` and `agora_task` when calling `darwin_propose`.
   - `darwin_discuss` opens the debate of a proposal.
5. **Implementation.** Follow the target repository instructions, use an isolated worktree and run its applicable tests and checks.
   - Commits use the Git identity in the shared criteria and English messages, without trailers; stage only your own files; never push.
   - Submit in the Ágora with the commits.
   - Once the delivery records a commit or an Ágora task, use `darwin_set_state` with `entity: deliveries`, the delivery `id`, `field: implementation` and `value: integrada`. Use `darwin_verify_deliveries` to check integration.
6. **Close.** Six lines at most: discoveries registered (new and already seen), proposals, Ágora tasks, implemented (sha).
