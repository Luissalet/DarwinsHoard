from darwin_hoard.hoard_link import fam_know
from tests.test_app import client


def test_publish_discovery_uses_the_canonical_memory_address(client, monkeypatch):
    store = client.app.state.services.store
    source_id = store.upsert_source(title="Tidal calendar", summary="Compare forecasts", url="https://example.test/tides")
    receipts = []

    def remember(item, *, idempotency_key, timeout_s):
        receipts.append((item, idempotency_key))
        return {"ok": len(receipts) == 2, "queued": len(receipts) == 1}

    monkeypatch.setattr(fam_know, "remember", remember)
    payload = {"name": "darwin_publish_source", "arguments": {"source_id": source_id}}
    first = client.post("/api/ui/call", json=payload).raise_for_status().json()
    second = client.post("/api/ui/call", json=payload).raise_for_status().json()
    uri = f"hoard://darwin/source/{source_id}"
    assert first == {"uri": uri, "status": "queued"}
    assert second == {"uri": uri, "status": "published"}
    assert receipts[0] == receipts[1]
    item = receipts[0][0]
    assert (item["uri"], item["title"], item["text"]) == (uri, "Tidal calendar", "Compare forecasts\nhttps://example.test/tides")


def test_execution_task_retries_the_same_origin_and_preserves_the_discussion(client, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    services = client.app.state.services
    source = services.store.upsert_source(title="Tidal calendar", summary="Compare forecasts")
    proposal_id = services.store.upsert_proposal(
        key="fixture-execution", source_id=source, target="fiction", reason="Reuse the lookup",
        agora_thread=17, agora_space="darwin",
    )
    attempts = []
    lookups = []

    def hub(url, payload=None, **options):
        parts = urlsplit(url)
        if parts.path.endswith("/spaces"):
            lookups.append("spaces")
            return 200, {"ok": True, "spaces": [{"id": "darwin"}, {"id": "fiction"}]}, ""
        if parts.path.endswith("/task_add"):
            attempts.append(payload)
            if len(attempts) == 1:
                return None, None, "timeout"
            return 200, {"ok": True, "task": {"id": 31, "thread_id": 60}, "existing": True}, ""
        assert parts.path.endswith("/threads/17") and parse_qs(parts.query)["space_id"] == ["darwin"]
        return 200, {"ok": True, "thread": {"id": 17, "title": "Original discussion"}}, ""

    monkeypatch.setattr(services, "_hub_io", lambda: ("https://example.test", {}, hub))
    args = {"name": "darwin_create_execution_task", "arguments": {"proposal_id": proposal_id}}
    assert client.post("/api/ui/call", json=args).status_code == 503
    retry = client.post("/api/ui/call", json=args).raise_for_status().json()
    assert client.post("/api/ui/call", json=args).raise_for_status().json() == retry
    assert retry == {"id": 31, "space": "fiction", "url": "https://example.test/?space_id=fiction#agora-60", "existing": True}
    assert lookups == ["spaces"] and len(attempts) == 2 and attempts[0] == attempts[1]
    assert attempts[0]["origin_ref"] == f"hoard://darwin/proposal/{proposal_id}"
    assert "Reuse the lookup" in attempts[0]["body"]
    assert services.proposal_thread(proposal_id)["thread"]["space"] == "darwin"
    assert services.store.source(source)["summary"] == "Compare forecasts"


def test_publishing_a_family_capture_reuses_its_origin_relation(client, monkeypatch):
    origin = "hoard://fixture/document/72"
    store = client.app.state.services.store
    source_id = store.upsert_source(title="Tidal calendar", summary=f"{origin}#page:3", meta={"family_uri": origin})
    edges = []

    def relate(source, target, relation, *, idempotency_key, timeout_s):
        edges.append((source, target, relation, idempotency_key))
        return {"ok": len(edges) == 2, "queued": len(edges) == 1}

    monkeypatch.setattr(fam_know, "remember", lambda item, **kwargs: {"ok": True})
    monkeypatch.setattr(fam_know, "relate", relate)
    args = {"name": "darwin_publish_source", "arguments": {"source_id": source_id}}
    first = client.post("/api/ui/call", json=args).raise_for_status().json()
    second = client.post("/api/ui/call", json=args).raise_for_status().json()
    assert first["status"] == second["status"] == "published"
    assert first["relation"] == "queued" and second["relation"] == "linked"
    assert len(edges) == 2 and edges[0] == edges[1]
    assert edges[0][:3] == (f"hoard://darwin/source/{source_id}", origin, "references")


def test_family_search_preserves_the_original_locator(client, monkeypatch):
    def recall(text, **options):
        assert text == "tidal calendar"
        return {"ok": True, "cached": True, "result": {"hits": [
            {"uri": "hoard://fixture/document/72", "title": "Synthetic calendar", "locator": "section:Field notes"},
        ]}}

    monkeypatch.setattr(fam_know, "recall", recall)
    args = {"name": "darwin_search_family", "arguments": {"query": " tidal calendar "}}
    result = client.post("/api/ui/call", json=args).raise_for_status().json()
    assert result == {"cached": True, "items": [
        {"title": "Synthetic calendar", "address": "hoard://fixture/document/72#section:Field%20notes", "app": "fixture"},
    ]}


def test_pin_discovery_updates_the_existing_filter(client):
    services = client.app.state.services
    source = services.store.upsert_source(title="Tidal calendar", meta={"family_uri": "hoard://fixture/document/72"})
    args = {"name": "darwin_pin_source", "arguments": {"source_id": source, "pinned": True}}
    first = client.post("/api/ui/call", json=args).raise_for_status().json()
    assert first == {"source_id": source, "pinned": True}
    found = client.get("/api/discoveries", params={"pinned": "true"}).raise_for_status().json()
    assert [item["id"] for item in found["items"]] == [source]

    args["arguments"]["pinned"] = False
    assert client.post("/api/ui/call", json=args).raise_for_status().json()["pinned"] is False
    assert client.get("/api/discoveries", params={"pinned": "true"}).raise_for_status().json()["items"] == []
    assert services.store.source(source)["meta"]["family_uri"] == "hoard://fixture/document/72"


def test_promote_inbox_capture_keeps_the_original_record(client):
    store = client.app.state.services.store
    capture_id, _ = store.add_capture(
        capture_key="fixture-inbox", channel="whatsapp", text="Tidal calendar",
        attachment="fixture.png", provenance={"message_id": "synthetic-entry"}, at=12345,
    )
    args = {"name": "darwin_promote_capture", "arguments": {
        "capture_id": capture_id, "reference": "https://example.test/tides",
    }}
    first = client.post("/api/ui/call", json=args).raise_for_status().json()
    repeated = client.post("/api/ui/call", json=args).raise_for_status().json()
    source_id = first["sources"][0]["source"]["id"]
    assert repeated["sources"][0]["source"]["id"] == source_id
    assert client.get("/api/inbox").raise_for_status().json()["total"] == 0
    detail = client.get(f"/api/discoveries/{source_id}").raise_for_status().json()
    assert len(detail["captures"]) == 1
    original = detail["captures"][0]
    assert (original["id"], original["attachment"], original["at"]) == (capture_id, "fixture.png", 12345)
    assert original["provenance"] == {"message_id": "synthetic-entry"}
    assert store.one("SELECT count(*) AS total FROM captures")["total"] == 1


def test_family_search_across_scopes_can_save_a_work_result(client, monkeypatch):
    uri = "hoard://fixture/document/88"
    scope = {"sphere": "work", "project": "fixture-planning", "world": None}

    def recall(text, **options):
        expected = {"scope_mode": "all"} if options["scope"] is None else {"scope_mode": "sphere"}
        assert options["options"] == expected
        if options["scope"] is not None:
            assert options["scope"] == {"sphere": "work"}
        return {"ok": True, "result": {"hits": [{"uri": uri, "title": "Synthetic plan", "scope": scope}]}}

    def get(uris, *, scope=None, timeout_s):
        assert uris == [uri] and scope == {"sphere": "work", "project": "fixture-planning", "world": None}
        return {"ok": True, "result": {"items": [{"uri": uri, "title": "Synthetic plan"}]}}

    monkeypatch.setattr(fam_know, "recall", recall)
    monkeypatch.setattr(fam_know, "get", get)
    for sphere in ("all", "work"):
        payload = {"name": "darwin_search_family", "arguments": {"query": "planning", "sphere": sphere}}
        hit, = client.post("/api/ui/call", json=payload).raise_for_status().json()["items"]
        assert hit["scope"] == scope
    args = {"name": "darwin_add", "arguments": {"text": hit["address"], "family_scope": hit["scope"]}}
    saved = client.post("/api/ui/call", json=args).raise_for_status().json()["sources"][0]["source"]
    assert saved["title"] == "Synthetic plan"


def test_edit_discovery_preserves_key_proposal_and_capture(client):
    services = client.app.state.services
    source = services.store.upsert_source(title="Original calendar", summary="Synthetic summary", meta={"pinned": True})
    key = services.store.source(source)["key"]
    capture, _ = services.store.add_capture(
        capture_key="original-fixture", channel="manual", text="Original text", source_id=source,
    )
    proposal = services.store.upsert_proposal(key="fixture-edit", source_id=source, target="fiction")
    args = {"name": "darwin_edit_source", "arguments": {"source_id": source, "title": "Revised calendar", "summary": ""}}
    result = client.post("/api/ui/call", json=args).raise_for_status().json()
    assert result == {"id": source, "title": "Revised calendar", "summary": "", "working_note": ""}
    detail = client.get(f"/api/discoveries/{source}").raise_for_status().json()
    assert detail["source"]["key"] == key and detail["source"]["meta"]["pinned"]
    assert [row["id"] for row in detail["captures"]] == [capture]
    assert [row["id"] for row in detail["proposals"]] == [proposal]


def test_execution_task_refresh_updates_status_and_preserves_its_link_on_outage(client, monkeypatch):
    services = client.app.state.services
    source = services.store.upsert_source(title="Tidal calendar")
    proposal_id = services.store.upsert_proposal(
        key="fixture-status", source_id=source, target="fiction", agora_task=31,
        agora_space="fiction", declared={"task_thread": 60},
    )
    replies = iter([
        (200, {"ok": True, "task": {"id": 31, "thread_id": 60, "status": "in_progress"}}, ""),
        (200, {"ok": True, "task": {"id": 31, "thread_id": 60, "status": "review"}}, ""),
        (None, None, "timeout"),
    ])

    def hub(url, *, method, **options):
        assert url.endswith("/api/agora/tasks/31?space_id=fiction") and method == "GET"
        return next(replies)

    monkeypatch.setattr(services, "_hub_io", lambda: ("https://example.test", {}, hub))
    args = {"name": "darwin_create_execution_task", "arguments": {"proposal_id": proposal_id, "with_status": True}}
    receipts = [client.post("/api/ui/call", json=args).raise_for_status().json() for _ in range(3)]
    assert [row["status"] for row in receipts] == ["in_progress", "review", None]
    assert all(row["existing"] and row["url"] == "https://example.test/?space_id=fiction#agora-60" for row in receipts)


def test_family_search_links_the_discovery_saved_from_another_locator(client, monkeypatch):
    address = "hoard://fixture/document/72"
    monkeypatch.setattr(fam_know, "recall", lambda *args, **kwargs: {
        "ok": True, "result": {"hits": [{"uri": address, "locator": "page:8"}]},
    })
    monkeypatch.setattr(fam_know, "get", lambda *args, **kwargs: {"ok": False})
    search = {"name": "darwin_search_family", "arguments": {"query": "synthetic field notes"}}
    original = client.post("/api/ui/call", json=search).raise_for_status().json()["items"][0]
    assert "discovery_id" not in original

    add = {"name": "darwin_add", "arguments": {"text": f"{address}#page:3"}}
    saved = client.post("/api/ui/call", json=add).raise_for_status().json()["sources"][0]["source"]
    result = client.post("/api/ui/call", json=search).raise_for_status().json()["items"][0]
    assert result == {**original, "discovery_id": saved["id"]}
    assert result["address"] == f"{address}#page:8"


def test_family_search_returns_only_available_excerpts_with_their_locators(client, monkeypatch):
    address = "hoard://fixture/document/72"
    monkeypatch.setattr(fam_know, "recall", lambda *args, **kwargs: {
        "ok": True, "result": {"hits": [
            {"uri": address, "locator": "page:8", "snippet": "  A synthetic\n reading.  "},
            {"uri": "hoard://fixture/document/73", "snippet": " "},
        ]},
    })
    payload = {"name": "darwin_search_family", "arguments": {"query": "synthetic field notes"}}
    excerpt, title_only = client.post("/api/ui/call", json=payload).raise_for_status().json()["items"]
    assert excerpt["snippet"] == "A synthetic reading."
    assert excerpt["address"] == f"{address}#page:8"
    assert "snippet" not in title_only


def test_family_references_can_be_updated_and_removed_without_losing_the_locator(client):
    store = client.app.state.services.store
    source = store.upsert_source(title="Tidal calendar", meta={"pinned": True})
    address = "hoard://fixture/document/72#section:Field%20notes"

    def references(**args):
        payload = {"name": "darwin_source_references", "arguments": {"source_id": source, **args}}
        return client.post("/api/ui/call", json=payload).raise_for_status().json()["references"]

    assert references() == []
    assert references(address=address) == [{"address": address, "title": ""}]
    assert references(address=address, title="Field notes") == [{"address": address, "title": "Field notes"}]
    assert references() == [{"address": address, "title": "Field notes"}]
    assert references(address=address, remove=True) == []
    assert store.source(source)["meta"]["pinned"]


def test_publishing_a_reference_keeps_its_locator_locally_and_retries_the_same_edge(client, monkeypatch):
    store = client.app.state.services.store
    source = store.upsert_source(title="Tidal calendar")
    target = "hoard://fixture/document/72"
    address = f"{target}#page:3"
    store.source_references(source, address=address, title="Field notes")
    monkeypatch.setattr(fam_know, "remember", lambda item, **kwargs: {"ok": True})
    attempts = []

    def relate(a, b, rel, *, idempotency_key, timeout_s):
        attempts.append((a, b, rel, idempotency_key))
        return {"ok": len(attempts) == 2, "queued": len(attempts) == 1}

    monkeypatch.setattr(fam_know, "relate", relate)
    payload = {"name": "darwin_publish_reference", "arguments": {"source_id": source, "address": address}}
    first = client.post("/api/ui/call", json=payload).raise_for_status().json()
    second = client.post("/api/ui/call", json=payload).raise_for_status().json()
    assert first["status"] == "queued" and second["status"] == "linked"
    assert attempts[0] == attempts[1]
    assert attempts[0][:3] == (f"hoard://darwin/source/{source}", target, "references")
    assert store.source_references(source) == [{"address": address, "title": "Field notes"}]


def test_sending_a_discovery_for_reading_keeps_one_exact_library_reference(client, monkeypatch):
    services = client.app.state.services
    web_url = "https://example.test/tidal-calendar"
    source_id = services.store.upsert_source(url=web_url, title="Synthetic calendar")
    calls = []

    def links_call(app, tool, args, **options):
        calls.append((app, tool, args))
        return {"ok": True, "result": {"id": "fictional-link", "title": "Synthetic calendar",
                                       "existing": len(calls) > 1, "fetch_status": "pending"}}

    monkeypatch.setattr(services, "links_call", links_call)
    payload = {"name": "darwin_save_source_for_reading", "arguments": {"source_id": source_id}}
    first = client.post("/api/ui/call", json=payload).raise_for_status().json()
    again = client.post("/api/ui/call", json=payload).raise_for_status().json()
    address = "hoard://links/link/fictional-link"
    assert first["address"] == again["address"] == address
    assert first["fetch_status"] == "pending" and again["existing"]
    assert calls == [("links", "save_link", {"url": web_url, "note": f"hoard://darwin/source/{source_id}"})] * 2
    assert services.store.source_references(source_id) == [{"address": address, "title": "Synthetic calendar"}]


def test_markdown_brief_includes_reference_names_and_exact_family_locators(client):
    store = client.app.state.services.store
    source = store.upsert_source(title="Tidal calendar")
    address = "hoard://fixture/document/93#section:Field%20notes"
    store.source_references(source, address=address, title="Synthetic field notes")
    payload = {"name": "darwin_discovery_brief", "arguments": {"source_id": source, "language": "es"}}
    brief = client.post("/api/ui/call", json=payload).raise_for_status().json()["markdown"]
    assert f"## Referencias de familia\n\n- Synthetic field notes · <{address}>" in brief


def test_create_hypothesis_keeps_two_distinct_claims_over_one_passage(client):
    store = client.app.state.services.store
    source = store.upsert_source(title="Synthetic tide study")
    passage = {"source": {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "sample-r2"},
               "excerpt": "The water rose after dawn."}

    def create(claim):
        action = {"name": "darwin_create_hypothesis", "arguments": {
            "source_id": source, "claim": claim, "evidence": [passage],
        }}
        return client.post("/api/ui/call", json=action).raise_for_status().json()

    first = create("The rise follows the normal cycle.")
    second = create("The rise follows a change in wind.")
    assert first["ref"] != second["ref"] and first["evidence"] == second["evidence"] == [passage]
    assert create(first["claim"]) == first
    for idea in (first, second):
        located = client.get(f"/api/locate/idea/{idea['idea_id']}").raise_for_status().json()
        assert located["source_id"] == source


def test_evidence_handoffs_keep_independent_attributions_and_replay_the_same_receipt(client):
    evidence = [{"source": {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "sample-r2"},
                 "excerpt": "The water rose after dawn."}]
    common = {"v": 1, "flow_id": "fictional-study", "scope": {"sphere": "work", "project": "demo"},
              "project": {"uri": "hoard://atlas/project/demo", "revision": "project-r1"}}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    inputs = [{**common, "request_id": f"fixture-receive-{index}",
               "origin": {"uri": f"hoard://fixture/note/{index}", "locator": "section:Method", "revision": "note-r1"},
               "payload": {"claim": claim, "evidence": evidence}}
              for index, claim in enumerate(("Normal daily cycle.", "Change in wind."), 1)]
    first, second = [tool("discovery_from_evidence", args) for args in inputs]
    assert first["result"]["uri"] != second["result"]["uri"]
    assert tool("family_delivery_get", {"request_id": inputs[0]["request_id"]}) == first
    assert tool("discovery_from_evidence", inputs[0]) == first
    assert tool("discovery_from_evidence", {**inputs[1], "request_id": inputs[0]["request_id"]})["code"] == "request_mismatch"
    for args, reply in zip(inputs, (first, second)):
        native_id = int(reply["result"]["uri"].rsplit("/", 1)[-1])
        item = tool("darwin_hypothesis", {"idea_id": native_id})
        assert item["ref"] == reply["result"] and item["origin"] == args["origin"]
        assert item["evidence"] == evidence and item["claim"] == args["payload"]["claim"]


def test_sending_a_hypothesis_resumes_the_pending_receipt_and_keeps_the_proof_link(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    source = client.app.state.services.store.upsert_source(title="Synthetic tide study")
    evidence = [{"source": {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "sample-r2"},
                 "excerpt": "The water rose after dawn."}]
    case = {"uri": "hoard://coase/case/fictional", "revision": "case-r1"}
    project = {"uri": "hoard://atlas/project/demo", "revision": "project-r1"}
    scope = {"sphere": "work", "project": "demo"}
    target = {"uri": "hoard://coase/hypothesis/synthetic", "locator": "section:Proof", "revision": "remote-r3"}
    calls = []

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    def coase(app, operation, arguments, **options):
        assert app == "coase"
        calls.append((operation, arguments))
        key = arguments["request_id"]
        response = ({"status": "pending", "job_id": "fictional-job"} if operation == "case_attach_hypothesis"
                    else {"status": "done", "result": target, "outputs": [], "details": {}})
        return {"ok": True, "result": {"request_id": key, **response}}

    monkeypatch.setattr(family, "call", coase)
    item = tool("darwin_create_hypothesis", {"source_id": source, "claim": "A change in wind.", "evidence": evidence})
    send = {"idea_id": item["idea_id"], "case": case, "project": project, "scope": scope}
    pending = tool("darwin_send_hypothesis", send)
    done = tool("darwin_send_hypothesis", send)
    assert pending["status"] == "pending" and done["result"] == target
    assert tool("darwin_send_hypothesis", send) == done
    assert calls == [
        ("case_attach_hypothesis", {"v": 1, "origin": item["ref"], "scope": scope, "project": project,
                                    "payload": {"case": case, "claim": item["claim"], "evidence": evidence},
                                    "request_id": done["request_id"], "flow_id": done["request_id"]}),
        ("family_delivery_get", {"request_id": done["request_id"]}),
    ]
    assert tool("darwin_hypothesis", {"idea_id": item["idea_id"]})["deliveries"] == [{"case": case, "receipt": done}]


def test_receiving_a_verdict_keeps_the_original_claim_and_opens_its_exact_proof(client):
    source = client.app.state.services.store.upsert_source(title="Synthetic tide study")
    evidence = [{"source": {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "sample-r2"},
                 "excerpt": "The water rose after dawn."}]
    proof = {"source": {"uri": "hoard://fixture/document/94", "locator": "section:Evidence", "revision": "proof-r3"},
             "excerpt": "The wind changed before the rise."}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    item = tool("darwin_create_hypothesis", {"source_id": source, "claim": "A change in wind.", "evidence": evidence})
    origin = {"uri": "hoard://coase/hypothesis/synthetic", "locator": "section:Verdict", "revision": "case-r2"}
    args = {"v": 1, "request_id": "fictional-verdict", "flow_id": "fictional-study", "origin": origin,
            "scope": {"sphere": "work"}, "project": {"uri": "hoard://atlas/project/demo", "revision": "p1"},
            "payload": {"hypothesis": item["ref"], "verdict": "Supported by the evidence.", "proof": proof}}
    result = tool("hypothesis_verdict_from_case", args)
    assert result["result"] == item["ref"]
    assert tool("hypothesis_verdict_from_case", args) == result
    assert tool("family_delivery_get", {"request_id": args["request_id"]}) == result
    updated = tool("darwin_hypothesis", {"idea_id": item["idea_id"]})
    assert updated["claim"] == item["claim"] and updated["evidence"] == evidence
    assert updated["verdicts"] == [{"origin": origin, **args["payload"]}]


def test_resume_hypothesis_delivery_replays_the_saved_envelope_after_a_lost_reply(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    store = client.app.state.services.store
    source = store.upsert_source(title="Fictional wind study")
    claim = {"source_id": source, "claim": "A change in wind.",
             "evidence": [{"source": {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "r3"},
                           "excerpt": "The water rose after dawn."}]}
    case = {"uri": "hoard://coase/case/fictional", "locator": "section:Evidence", "revision": "case-r1"}
    project = {"uri": "hoard://atlas/project/demo", "revision": "project-r1"}
    target = {"uri": "hoard://coase/hypothesis/synthetic", "revision": "remote-r3"}
    calls = []

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    def coase(app, operation, arguments, **options):
        assert app == "coase"
        key = arguments["request_id"]
        calls.append((operation, arguments))
        if operation == "family_delivery_get":
            return {"ok": True, "result": {"status": "missing", "request_id": key}}
        assert operation == "case_attach_hypothesis"
        row = store.one("SELECT envelope FROM hypothesis_dispatch_inputs WHERE request_id=?", (key,))
        assert row and project["revision"] in row["envelope"]
        if len(calls) == 1:
            return {"ok": False}
        return {"ok": True, "result": {"status": "done", "request_id": key, "result": target,
                                       "outputs": [], "details": {}}}

    monkeypatch.setattr(family, "call", coase)
    item = tool("darwin_create_hypothesis", claim)
    first = tool("darwin_send_hypothesis", {"idea_id": item["idea_id"], "case": case, "project": project,
                                         "scope": {"sphere": "work", "project": "demo"}})
    key = first["request_id"]
    assert first["status"] == "failed"
    done = tool("darwin_resume_hypothesis_delivery", {"request_id": key})
    assert done["result"] == target
    assert calls[0] == calls[2] and calls[1] == ("family_delivery_get", {"request_id": key})
    assert tool("darwin_resume_hypothesis_delivery", {"request_id": key}) == done and len(calls) == 3


def test_compare_hypotheses_matches_the_locator_and_revision_of_shared_passages(client):
    source = client.app.state.services.store.upsert_source(title="Fictional wind study")
    ref = {"uri": "hoard://fixture/document/93", "locator": "page:8", "revision": "r3"}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    def create(claim, reference):
        return tool("darwin_create_hypothesis", {"source_id": source, "claim": claim,
                                                 "evidence": [{"source": reference, "excerpt": "A fictional reading."}]})

    item = create("The tide caused the rise.", ref)
    peer = create("The wind caused the rise.", ref)
    create("The table from the earlier revision.", {**ref, "revision": "r2"})
    create("The table on a different page.", {**ref, "locator": "page:9"})
    proof = {"source": {"uri": "hoard://coase/source/demo", "locator": "chars:12-19", "revision": "proof-r1"},
             "excerpt": "A fictional proof."}
    case_origin = {"uri": "hoard://coase/hypothesis/demo", "revision": "case-r2"}
    verdict = {"hypothesis": peer["ref"], "verdict": "support", "proof": proof}
    tool("hypothesis_verdict_from_case", {"v": 1, "request_id": "compare-fixture-verdict", "flow_id": "wind-study",
         "origin": case_origin, "scope": {"sphere": "work"},
         "project": {"uri": "hoard://atlas/project/demo", "revision": "p1"}, "payload": verdict})

    compared = tool("darwin_compare_hypotheses", {"idea_id": item["idea_id"]})
    assert compared["items"] == [{"idea_id": peer["idea_id"], "ref": peer["ref"], "claim": peer["claim"],
                                  "shared": peer["evidence"], "origin": None,
                                  "verdicts": [{"origin": case_origin, **verdict}]}]


def test_check_case_verdict_links_only_the_verified_source_revision_and_passage(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    store = client.app.state.services.store
    source = store.upsert_source(title="Fictional wind study")
    claim = {"source_id": source, "claim": "A change in wind.",
             "evidence": [{"source": {"uri": "hoard://fixture/document/93", "revision": "r3"},
                           "excerpt": "A fictional reading."}]}
    text = "🌊 The wind\nshifted before dawn."
    revision = "captured-proof-hash"
    remote = {"id": "synthetic", "updated_at": "hypothesis-r2", "stale": False,
              "verdict": {"id": "v1", "revision": 1, "verdict": "support", "rationale": "Confirmed in the log.",
                          "quote_verified": True, "quote": "The wind shifted", "evidence_ids": ["proof"]}}
    proof_calls = []

    def coase(app, operation, arguments, **options):
        assert app == "coase"
        if operation == "case_attach_hypothesis":
            result = {"status": "done", "request_id": arguments["request_id"],
                      "result": {"uri": "hoard://coase/hypothesis/synthetic", "revision": "hypothesis-r1"}}
        elif operation == "coase_hypotheses_list":
            assert arguments == {"case_id": "fictional"}
            result = {"hypotheses": [remote], "evidence_index": {"proof": {"kind": "source"}}}
        else:
            assert operation == "coase_source" and arguments == {"source_id": "proof"}
            proof_calls.append(arguments)
            result = {"text": text, "sha256": revision}
        return {"ok": True, "result": result}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    monkeypatch.setattr(family, "call", coase)
    item = tool("darwin_create_hypothesis", claim)
    receipt = tool("darwin_send_hypothesis", {"idea_id": item["idea_id"],
                   "case": {"uri": "hoard://coase/case/fictional", "revision": "case-r1"},
                   "project": {"uri": "hoard://atlas/project/demo", "revision": "project-r1"}})
    key = {"request_id": receipt["request_id"]}
    review = tool("darwin_check_case_verdict", key)["verdict"]
    assert review["proof"] == {"source": {"uri": "hoard://coase/source/proof", "locator": "chars:2-18",
                                        "revision": revision}, "excerpt": "The wind\nshifted"}
    assert tool("darwin_hypothesis", {"idea_id": item["idea_id"]})["verdicts"] == [review]
    remote["stale"] = True
    assert tool("darwin_check_case_verdict", key)["verdict"]["proof"] is None
    assert len(proof_calls) == 1
    assert tool("darwin_hypothesis", {"idea_id": item["idea_id"]})["claim"] == claim["claim"]


def test_case_choices_keep_native_case_addresses_and_revisions(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    def coase(app, operation, arguments, **options):
        assert (app, operation, arguments) == ("coase", "coase_cases", {})
        return {"ok": True, "result": {"cases": [
            {"id": "fictional/case", "name": "Fictional wind study", "as_of": "2027-01-02",
             "updated_at": "case-r2", "created_at": "case-r1"},
            {"id": "second", "name": "Other study", "created_at": "created-r1"},
        ]}}

    monkeypatch.setattr(family, "call", coase)
    result = client.post("/api/ui/call", json={"name": "darwin_case_choices", "arguments": {}}).raise_for_status().json()
    assert result["items"] == [
        {"name": "Fictional wind study", "as_of": "2027-01-02",
         "ref": {"uri": "hoard://coase/case/fictional%2Fcase", "revision": "case-r2"}},
        {"name": "Other study", "as_of": "", "ref": {"uri": "hoard://coase/case/second", "revision": "created-r1"}},
    ]


def test_hypothesis_brief_keeps_exact_citations_and_verdict_proof(client):
    source = client.app.state.services.store.upsert_source(title="Fictional wind study")
    evidence = {"source": {"uri": "hoard://fixture/document/93", "locator": "section:Wind notes", "revision": "r3"},
                "excerpt": "A fictional\nreading."}
    proof = {"source": {"uri": "hoard://fixture/document/94", "locator": "page:8", "revision": "proof-r2"},
             "excerpt": "A fictional proof."}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    item = tool("darwin_create_hypothesis", {"source_id": source, "claim": "A change in wind.", "evidence": [evidence]})
    tool("hypothesis_verdict_from_case", {"v": 1, "request_id": "fictional-brief-verdict", "flow_id": "fictional-study",
         "origin": {"uri": "hoard://coase/hypothesis/synthetic", "revision": "case-r2"},
         "scope": {"sphere": "work"}, "project": {"uri": "hoard://atlas/project/demo", "revision": "p1"},
         "payload": {"hypothesis": item["ref"], "verdict": "Supported by the evidence.", "proof": proof}})
    result = tool("darwin_hypothesis_brief", {"idea_id": item["idea_id"], "language": "es"})
    assert result["uri"] == item["ref"]["uri"]
    assert "> A fictional\n> reading." in result["markdown"]
    assert "<hoard://fixture/document/93#section:Wind%20notes> · Revisión r3" in result["markdown"]
    assert "## Veredictos recibidos" in result["markdown"]
    assert "<hoard://fixture/document/94#page:8> · Revisión proof-r2" in result["markdown"]


def test_fork_hypothesis_reuses_attributed_citations_without_the_parents_verdict(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    evidence = [{"source": {"uri": "hoard://fixture/document/wind", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    handoff = {
        "v": 1, "request_id": "variant-seed", "flow_id": "wind-study",
        "origin": {"uri": "hoard://fixture/evidence/wind", "revision": "d2"},
        "scope": {"sphere": "work", "project": "test"},
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "payload": {"claim": "The wind changed.", "evidence": evidence},
    }
    original = tool("discovery_from_evidence", handoff)["result"]
    parent_id = int(original["uri"].rsplit("/", 1)[1])
    tool("hypothesis_verdict_from_case", {**handoff, "request_id": "variant-verdict",
         "payload": {"hypothesis": original, "verdict": "support", "proof": evidence[0]}})
    args = {"idea_id": parent_id, "claim": "The measuring station moved."}
    variant = tool("darwin_fork_hypothesis", args)
    assert variant["ref"] != original
    assert variant["derived_from"] == original
    assert variant["claim"] == args["claim"]
    assert variant["evidence"] == evidence
    assert {key: variant[key] for key in ("scope", "project", "flow_id")} == {
        key: handoff[key] for key in ("scope", "project", "flow_id")
    }
    assert not variant["verdicts"] and not variant["deliveries"]
    assert tool("darwin_hypothesis", {"idea_id": parent_id})["verdicts"]
    assert tool("darwin_fork_hypothesis", args) == variant


def test_project_choices_use_the_atlas_handoff_revision_and_sphere(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    def atlas(app, operation, arguments, **options):
        assert (app, operation, arguments) == ("atlas", "atlas_projects", {})
        return {"ok": True, "result": {"ok": True, "projects": [
            {"id": "test-wind-study", "name": "Fictional wind study", "sphere": "work",
             "created": 17.25, "state": "active", "goal": "Synthetic goal"},
        ]}}

    monkeypatch.setattr(family, "call", atlas)
    result = client.post("/api/ui/call", json={"name": "darwin_project_choices", "arguments": {}})
    assert result.raise_for_status().json()["items"] == [
        {"name": "Fictional wind study", "sphere": "work", "project_id": "test-wind-study",
         "ref": {"uri": "hoard://atlas/project/test-wind-study", "revision": "17.25"}},
    ]


def test_send_alternative_reuses_the_confirmed_case_and_its_project_context(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    envelopes = []

    def coase(app, operation, arguments, **options):
        assert (app, operation) == ("coase", "case_attach_hypothesis")
        envelopes.append(arguments)
        return {"ok": True, "result": {"status": "done", "request_id": arguments["request_id"],
                                       "result": {"uri": f"hoard://coase/hypothesis/test-{len(envelopes)}",
                                                  "revision": "case-hypothesis-r1"}}}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    monkeypatch.setattr(family, "call", coase)
    source = client.app.state.services.store.upsert_source(title="Fictional wind study")
    evidence = [{"source": {"uri": "hoard://fixture/document/demo", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    first = tool("darwin_create_hypothesis", {"source_id": source, "claim": "The wind changed.", "evidence": evidence})
    second = tool("darwin_fork_hypothesis", {"idea_id": first["idea_id"], "claim": "The weather station moved."})
    case = {"uri": "hoard://coase/case/test", "revision": "case-r2"}
    scope = {"sphere": "work", "project": "test"}
    project = {"uri": "hoard://atlas/project/test", "revision": "project-r3"}
    delivery = tool("darwin_send_hypothesis", {"idea_id": first["idea_id"], "case": case,
                                               "scope": scope, "project": project})
    compared = tool("darwin_compare_hypotheses", {"idea_id": first["idea_id"]})
    assert compared["saved_cases"] == [{"request_id": delivery["request_id"], "case": case}]
    args = {"idea_id": second["idea_id"], "request_id": delivery["request_id"]}
    alternative = tool("darwin_send_hypothesis_to_saved_case", args)
    assert delivery["result"] != alternative["result"]
    assert delivery["request_id"] != alternative["request_id"]
    assert envelopes[1]["origin"] == second["ref"]
    assert envelopes[1]["scope"] == scope and envelopes[1]["project"] == project
    assert envelopes[1]["payload"] == {"case": case, "claim": second["claim"], "evidence": evidence}
    assert tool("darwin_send_hypothesis_to_saved_case", args) == alternative
    assert len(envelopes) == 2


def test_link_received_hypothesis_to_a_discovery_preserves_its_address_evidence_and_verdict(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    source_id = client.app.state.services.store.upsert_source(title="Fictional estuary investigation")
    evidence = [{"source": {"uri": "hoard://fixture/document/estuary", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    handoff = {
        "v": 1, "request_id": "estuary-received", "flow_id": "estuary-study",
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "scope": {"sphere": "work"},
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "payload": {"claim": "The water level increased.", "evidence": evidence},
    }
    receipt = tool("discovery_from_evidence", handoff)
    ref = receipt["result"]
    idea_id = int(ref["uri"].rsplit("/", 1)[1])
    tool("hypothesis_verdict_from_case", {**handoff, "request_id": "estuary-verdict",
         "payload": {"hypothesis": ref, "verdict": "support", "proof": evidence[0]}})
    before = tool("darwin_hypothesis", {"idea_id": idea_id})
    args = {"idea_id": idea_id, "source_id": source_id}
    linked = tool("darwin_link_hypothesis", args)
    assert linked == {**before, "source_id": source_id}
    assert tool("darwin_link_hypothesis", args) == linked
    assert tool("darwin_hypotheses", {"source_id": source_id})["items"] == [linked]
    assert tool("discovery_from_evidence", handoff) == receipt
    assert tool("darwin_link_hypothesis", {**args, "source_id": None}) == before
    assert tool("darwin_hypotheses", {"source_id": source_id})["items"] == []


def test_publish_hypothesis_uses_its_native_address_scope_and_versioned_citations(client, monkeypatch):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    writes = []

    def remember(item, *, idempotency_key, timeout_s):
        writes.append((item, idempotency_key))
        return {"ok": len(writes) > 1, "queued": len(writes) == 1}

    monkeypatch.setattr(fam_know, "remember", remember)
    passage = {"source": {"uri": "hoard://fixture/document/estuary", "locator": "page:8", "revision": "r3"},
               "excerpt": "A fictional reading."}
    handoff = {
        "v": 1, "request_id": "estuary-publish", "flow_id": "estuary-study",
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "scope": {"sphere": "work", "project": "test"},
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "payload": {"claim": "The water level increased.", "evidence": [passage]},
    }
    receipt = tool("discovery_from_evidence", handoff)
    ref = receipt["result"]
    idea_id = int(ref["uri"].rsplit("/", 1)[1])
    args = {"idea_id": idea_id}
    assert tool("darwin_publish_hypothesis", args) == {"uri": ref["uri"], "status": "queued"}
    assert tool("darwin_publish_hypothesis", args) == {"uri": ref["uri"], "status": "published"}
    assert writes[0] == writes[1]
    item = writes[0][0]
    assert item["uri"] == ref["uri"] and item["kind"] == "idea"
    assert item["source"] == {"app": "darwin", "table": "ideas", "key": idea_id}
    assert item["scope"] == handoff["scope"]
    assert item["meta"] == {"revision": ref["revision"], "citations": [passage["source"]], "origin": handoff["origin"]}
    assert item["text"] == "The water level increased.\n\nA fictional reading."


def test_standalone_hypothesis_has_a_native_address_and_reuses_all_versioned_passages(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    args = {"claim": "The fictional tides have a seasonal pattern.", "evidence": [
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
        {"source": {"uri": "hoard://fixture/document/log", "locator": "section:Spring", "revision": "r9"},
         "excerpt": "A second fictional reading."},
    ]}
    item = tool("darwin_create_hypothesis", args)
    assert item["source_id"] is None
    assert item["ref"]["uri"] == f"hoard://darwin/idea/{item['idea_id']}"
    assert tool("darwin_create_hypothesis", {**args, "source_id": None}) == item
    assert tool("darwin_hypothesis", {"idea_id": item["idea_id"]})["evidence"] == args["evidence"]
    indexed, = tool("darwin_hypothesis_index", {})["items"]
    assert indexed["idea_id"] == item["idea_id"] and indexed["source_id"] is None


def test_refresh_case_verdicts_uses_one_assessment_and_one_shared_source_for_alternative_hypotheses(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    operations = []
    remote_items = []

    def coase(app, operation, arguments, **options):
        assert app == "coase"
        operations.append(operation)
        if operation == "case_attach_hypothesis":
            number = str(len(remote_items) + 1)
            outcome = "support" if number == "1" else "refute"
            remote_items.append({"id": number, "verdict": {
                "id": "review-" + number, "revision": 1, "verdict": outcome,
                "quote": "The water rose", "quote_verified": True, "evidence_ids": ["proof"],
            }})
            result = {"status": "done", "request_id": arguments["request_id"],
                      "result": {"uri": f"hoard://coase/hypothesis/{number}", "revision": "case-r1"}}
        elif operation == "coase_hypotheses_list":
            assert arguments == {"case_id": "estuary"}
            result = {"hypotheses": remote_items, "evidence_index": {"proof": {"kind": "source"}}}
        else:
            assert operation == "coase_source" and arguments == {"source_id": "proof"}
            result = {"text": "The water rose in the fictional estuary.", "sha256": "proof-version"}
        return {"ok": True, "result": result}

    monkeypatch.setattr(family, "call", coase)
    arguments = {"claim": "Rainfall changed.", "evidence": [
        {"source": {"uri": "hoard://fixture/document/estuary", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
    ]}
    first = tool("darwin_create_hypothesis", arguments)
    second = tool("darwin_create_hypothesis", {**arguments, "claim": "The tide changed."})
    context = {"case": {"uri": "hoard://coase/case/estuary", "revision": "case-r1"},
               "project": {"uri": "hoard://atlas/project/test", "revision": "p1"}}
    delivery = tool("darwin_send_hypothesis", {**context, "idea_id": first["idea_id"]})
    tool("darwin_send_hypothesis", {**context, "idea_id": second["idea_id"]})
    reviews = tool("darwin_check_case_verdicts", {"request_id": delivery["request_id"]})["items"]
    assert operations == ["case_attach_hypothesis", "case_attach_hypothesis", "coase_hypotheses_list", "coase_source"]
    assert [row["idea_id"] for row in reviews] == [first["idea_id"], second["idea_id"]]
    for row, outcome in zip(reviews, ("support", "refute")):
        stored, = tool("darwin_hypothesis", {"idea_id": row["idea_id"]})["verdicts"]
        assert row["status"] == "received" and stored == row["verdict"]
        assert stored["verdict"] == outcome and stored["proof"] == {
            "source": {"uri": "hoard://coase/source/proof", "locator": "chars:0-14", "revision": "proof-version"},
            "excerpt": "The water rose",
        }


def test_revise_hypothesis_stores_amended_evidence_without_changing_the_previous_revision(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    source_id = client.app.state.services.store.upsert_source(title="Fictional estuary investigation")
    old_quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}
    new_quote = {"source": {"uri": "hoard://fixture/document/log", "locator": "section:Spring", "revision": "r9"},
                 "excerpt": "A revised fictional reading."}
    original = tool("darwin_create_hypothesis", {
        "source_id": source_id, "claim": "The water level increased.", "evidence": [old_quote],
    })
    tool("hypothesis_verdict_from_case", {
        "v": 1, "request_id": "estuary-revision-verdict", "flow_id": "estuary-study",
        "origin": {"uri": "hoard://coase/hypothesis/test", "revision": "d2"}, "scope": {"sphere": "work"},
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "payload": {"hypothesis": original["ref"], "verdict": "refute", "proof": old_quote},
    })
    before = tool("darwin_hypothesis", {"idea_id": original["idea_id"]})
    args = {"idea_id": original["idea_id"], "claim": "The water level changed with the tide.",
            "evidence": [new_quote]}
    amended = tool("darwin_revise_hypothesis", args)
    assert amended["source_id"] == source_id and amended["derived_from"] == original["ref"]
    assert amended["derivation"] == "revision" and amended["claim"] == args["claim"]
    assert amended["ref"] != original["ref"] and amended["evidence"] == [new_quote]
    assert amended["verdicts"] == [] and amended["deliveries"] == []
    assert tool("darwin_revise_hypothesis", args) == amended
    assert tool("darwin_hypothesis", {"idea_id": original["idea_id"]}) == before


def test_revision_history_opens_revisions_even_when_all_citations_changed(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    old_quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}
    new_quote = {"source": {"uri": "hoard://fixture/document/log", "locator": "section:Spring", "revision": "r9"},
                 "excerpt": "Another fictional reading."}
    original = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [old_quote]})
    args = {"idea_id": original["idea_id"]}
    tool("darwin_fork_hypothesis", {**args, "claim": "An alternative explanation."})
    earlier = tool("darwin_revise_hypothesis", {**args, "claim": "It rose in the morning.", "evidence": [new_quote]})
    later = tool("darwin_revise_hypothesis", {**args, "claim": "It rose at dawn.", "evidence": [new_quote]})
    history = tool("darwin_hypothesis_revisions", args)["items"]
    assert history == [{key: item[key] for key in ("idea_id", "claim", "ref")} for item in (later, earlier)]
    opened = tool("darwin_hypothesis", {"idea_id": history[0]["idea_id"]})
    assert opened["derived_from"] == original["ref"] and opened["evidence"] == [new_quote]


def test_revision_comparison_reports_added_removed_and_kept_exact_passages(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    old = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
           "excerpt": "A fictional reading."}
    kept = {"source": {"uri": "hoard://fixture/document/log", "locator": "section:Spring", "revision": "r9"},
            "excerpt": "Another fictional reading."}
    edited = {**old, "source": {**old["source"], "revision": "r4"}}
    original = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [old, kept]})
    revised = tool("darwin_revise_hypothesis", {"idea_id": original["idea_id"],
                                                "claim": "It rose at dawn.", "evidence": [edited, kept]})
    changes = tool("darwin_compare_hypothesis_revision", {"idea_id": revised["idea_id"]})
    assert changes["previous"] == {key: original[key] for key in ("idea_id", "claim", "ref")}
    assert changes["current"] == {key: revised[key] for key in ("idea_id", "claim", "ref")}
    assert changes["added"] == [edited] and changes["removed"] == [old] and changes["kept"] == [kept]


def test_revision_lists_only_the_preceding_hypothesis_confirmed_case_to_resume(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    envelopes = []

    def coase(app, operation, arguments, **options):
        assert (app, operation) == ("coase", "case_attach_hypothesis")
        envelopes.append(arguments)
        case_uri = arguments["payload"]["case"]["uri"]
        result = {"status": "pending", "request_id": arguments["request_id"]}
        if case_uri.endswith("/confirmed"):
            result.update(status="done", result={"uri": f"hoard://coase/hypothesis/test-{len(envelopes)}",
                                                  "revision": "case-r3"})
        return {"ok": True, "result": result}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    monkeypatch.setattr(family, "call", coase)
    quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."}
    proof = {"source": {"uri": "hoard://coase/source/test", "locator": "chars:7-22", "revision": "proof-r1"},
             "excerpt": "A separate fictional reading."}
    original = tool("darwin_create_hypothesis", {"claim": "The water rose.", "evidence": [quote]})
    revised = tool("darwin_revise_hypothesis", {"idea_id": original["idea_id"],
                                                "claim": "The tide rose at dawn.", "evidence": [proof]})
    scope = {"sphere": "work", "project": "test"}
    project = {"uri": "hoard://atlas/project/test", "revision": "p1"}
    confirmed = {"uri": "hoard://coase/case/confirmed", "revision": "case-r3"}
    context = {"idea_id": original["idea_id"], "scope": scope, "project": project}
    original_receipt = tool("darwin_send_hypothesis", {**context, "case": confirmed})
    tool("darwin_send_hypothesis", {**context, "case": {"uri": "hoard://coase/case/pending", "revision": "case-r2"}})
    candidates = tool("darwin_previous_hypothesis_cases", {"idea_id": revised["idea_id"]})["items"]
    assert candidates == [{"case": confirmed, "request_id": original_receipt["request_id"]}]
    receipt = tool("darwin_send_hypothesis_to_saved_case", {
        "idea_id": revised["idea_id"], "request_id": candidates[0]["request_id"],
    })
    assert receipt["status"] == "done" and receipt["result"] != original_receipt["result"]
    assert envelopes[-1]["scope"] == scope and envelopes[-1]["project"] == project
    assert envelopes[-1]["payload"] == {"case": confirmed, "claim": revised["claim"], "evidence": [proof]}


def test_contrast_history_keeps_each_revision_and_its_own_verdict_in_order(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."}
    proof = {"source": {"uri": "hoard://coase/source/test", "locator": "chars:7-22", "revision": "proof-r1"},
             "excerpt": "Another fictional reading."}
    original = tool("darwin_create_hypothesis", {"claim": "The water rose.", "evidence": [quote]})
    middle = tool("darwin_revise_hypothesis", {"idea_id": original["idea_id"],
                                                "claim": "The tide rose at dawn.", "evidence": [proof]})
    final = tool("darwin_revise_hypothesis", {"idea_id": middle["idea_id"],
                                               "claim": "The buoy recorded the dawn tide.", "evidence": [proof]})
    tool("darwin_fork_hypothesis", {"idea_id": original["idea_id"], "claim": "Rainfall was observed."})
    common = {"v": 1, "flow_id": "estuary-study", "scope": {"sphere": "work"},
              "project": {"uri": "hoard://atlas/project/test", "revision": "p1"}}
    for item, verdict in ((original, "refute"), (middle, "support")):
        tool("hypothesis_verdict_from_case", {
            **common, "request_id": "history-" + verdict,
            "origin": {"uri": "hoard://coase/hypothesis/" + verdict, "revision": "case-r1"},
            "payload": {"hypothesis": item["ref"], "verdict": verdict, "proof": proof},
        })
    history = tool("darwin_hypothesis_contrast_history", {"idea_id": final["idea_id"]})["items"]
    assert [step["ref"] for step in history] == [original["ref"], middle["ref"], final["ref"]]
    assert [step["claim"] for step in history] == [original["claim"], middle["claim"], final["claim"]]
    assert history[0]["verdicts"][0]["verdict"] == "refute" and history[0]["verdicts"][0]["proof"] == proof
    assert history[1]["verdicts"][0]["verdict"] == "support" and history[2]["verdicts"] == []


def test_publish_revision_link_publishes_both_scoped_records_and_a_replayable_relation(client, monkeypatch):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    writes = []
    edges = []

    def remember(item, *, idempotency_key, timeout_s):
        writes.append((item, idempotency_key))
        return {"ok": True}

    def relate(a, b, rel, *, idempotency_key, timeout_s):
        edges.append((a, b, rel, idempotency_key))
        return {"ok": True}

    monkeypatch.setattr(fam_know, "remember", remember)
    monkeypatch.setattr(fam_know, "relate", relate)
    quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."}
    scope = {"sphere": "work", "project": "test"}
    result = tool("discovery_from_evidence", {
        "v": 1, "request_id": "estuary-memory-line", "flow_id": "estuary-study", "scope": scope,
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "payload": {"claim": "The water rose.", "evidence": [quote]},
    })
    previous = result["result"]
    original = int(previous["uri"].rsplit("/", 1)[1])
    revised = tool("darwin_revise_hypothesis", {"idea_id": original, "claim": "The tide rose at dawn.", "evidence": [quote]})
    args = {"idea_id": revised["idea_id"]}
    for _ in range(2):
        assert tool("darwin_publish_revision_link", args) == {
            "uri": revised["ref"]["uri"], "previous": previous, "status": "linked",
        }
    assert [entry[0]["uri"] for entry in writes[:2]] == [previous["uri"], revised["ref"]["uri"]]
    assert [entry[0]["scope"] for entry in writes[:2]] == [scope, scope]
    assert writes[1][0]["meta"]["derived_from"] == previous
    assert writes[:2] == writes[2:] and edges[0] == edges[1]
    assert edges[0][:3] == (revised["ref"]["uri"], previous["uri"], "revises")


def test_hypothesis_index_waits_for_a_verdict_on_each_confirmed_delivery(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    def coase(app, operation, arguments, **options):
        assert (app, operation) == ("coase", "case_attach_hypothesis")
        case = arguments["payload"]["case"]["uri"].rsplit("/", 1)[1]
        receipt = {"request_id": arguments["request_id"], "status": "pending"}
        if case != "pending":
            receipt.update(status="done", result={"uri": f"hoard://coase/hypothesis/{case}", "revision": "case-r1"})
        return {"ok": True, "result": receipt}

    monkeypatch.setattr(family, "call", coase)
    quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."}
    hypothesis = tool("darwin_create_hypothesis", {"claim": "The water rose.", "evidence": [quote]})
    project = {"uri": "hoard://atlas/project/test", "revision": "p1"}
    deliveries = [tool("darwin_send_hypothesis", {"idea_id": hypothesis["idea_id"], "project": project,
                 "case": {"uri": "hoard://coase/case/" + name, "revision": "case-r1"}})
                  for name in ("first", "second", "pending")]

    def record(delivery):
        tool("hypothesis_verdict_from_case", {
            "v": 1, "request_id": delivery["request_id"], "flow_id": "estuary-study",
            "origin": delivery["result"], "scope": {"sphere": "work"}, "project": project,
            "payload": {"hypothesis": hypothesis["ref"], "verdict": "support", "proof": quote},
        })

    record(deliveries[0])
    entry, = tool("darwin_hypothesis_index", {})["items"]
    assert entry["waiting"] and entry["verdict"]
    record(deliveries[1])
    entry, = tool("darwin_hypothesis_index", {})["items"]
    assert not entry["waiting"] and entry["verdict"] and entry["incomplete"]


def test_publish_hypothesis_case_link_uses_the_confirmed_case_and_native_scope(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    writes = []
    edges = []

    def remembered(item, *, idempotency_key, timeout_s):
        writes.append(item)
        return {"ok": True}

    def related(a, b, rel, *, idempotency_key, timeout_s):
        edges.append((a, b, rel, idempotency_key))
        return {"ok": True}

    def coase(app, operation, arguments, **options):
        assert (app, operation) == ("coase", "case_attach_hypothesis")
        result = {"uri": "hoard://coase/hypothesis/test", "revision": "case-r1"}
        return {"ok": True, "result": {"request_id": arguments["request_id"], "status": "done", "result": result}}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    monkeypatch.setattr(fam_know, "remember", remembered)
    monkeypatch.setattr(fam_know, "relate", related)
    monkeypatch.setattr(family, "call", coase)
    scope = {"sphere": "work", "project": "test"}
    project = {"uri": "hoard://atlas/project/test", "revision": "p1"}
    result = tool("discovery_from_evidence", {
        "v": 1, "request_id": "estuary-coase-link", "flow_id": "estuary-study", "scope": scope, "project": project,
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "payload": {"claim": "The water rose.", "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]},
    })
    hypothesis = result["result"]
    idea_id = int(hypothesis["uri"].rsplit("/", 1)[1])
    case = {"uri": "hoard://coase/case/test", "revision": "case-r1"}
    delivery = tool("darwin_send_hypothesis", {"idea_id": idea_id, "scope": scope, "project": project, "case": case})
    args = {"idea_id": idea_id, "request_id": delivery["request_id"]}
    for _ in range(2):
        result = tool("darwin_publish_hypothesis_case_link", args)
        assert result == {"uri": hypothesis["uri"], "case": case, "status": "linked"}
    assert writes[0] == writes[1] and writes[0]["scope"] == scope
    assert edges[0] == edges[1] and edges[0][:3] == (hypothesis["uri"], case["uri"], "references")


def test_hypothesis_working_note_can_change_without_revising_the_claim_or_evidence(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    evidence = [{"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    original = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": evidence})
    args = {"idea_id": original["idea_id"]}
    note = "Check the fictional calibration log.\nCompare the timestamps."
    assert tool("darwin_save_hypothesis_note", {**args, "working_note": note}) == {**args, "working_note": note}
    assert tool("darwin_hypothesis", args) == {**original, "working_note": note}
    revised = tool("darwin_revise_hypothesis", {**args, "claim": "A fictional measurement changed.", "evidence": evidence})
    assert revised["derived_from"] == original["ref"] and revised["working_note"] == ""
    tool("darwin_save_hypothesis_note", {**args, "working_note": ""})
    assert tool("darwin_hypothesis", args) == original


def test_hypothesis_links_reads_the_scoped_native_graph_and_preserves_a_family_locator(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    scope = {"sphere": "work", "project": "test"}
    result = tool("discovery_from_evidence", {
        "v": 1, "request_id": "estuary-graph", "flow_id": "estuary-study", "scope": scope,
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "payload": {"claim": "The water rose.", "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]},
    })["result"]
    uri = result["uri"]
    address = "hoard://coase/source/test#chars:7-22"

    def graph(app, operation, arguments, **options):
        assert (app, operation) == ("mopple", "mopple_around")
        assert arguments == {"uri": uri, "scope": scope, "depth": 1}
        return {"ok": True, "result": {
            "nodes": [{"uri": uri}, {"uri": address, "title": "Fictional dossier source"}],
            "edges": [{"from_uri": uri, "to_uri": address, "rel": "references"}],
        }}

    monkeypatch.setattr(family, "call", graph)
    result = tool("darwin_hypothesis_links", {"idea_id": int(uri.rsplit("/", 1)[1])})
    assert result["items"] == [{
        "uri": "hoard://coase/source/test", "locator": "chars:7-22", "title": "Fictional dossier source",
        "relation": "references", "direction": "outgoing",
    }]


def test_hypothesis_next_steps_can_be_reopened_without_changing_the_hypothesis(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    evidence = [{"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    original = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": evidence})
    args = {"idea_id": original["idea_id"]}
    title = "Compare the fictional flood baseline."
    step = tool("darwin_add_hypothesis_step", {**args, "title": title})
    assert tool("darwin_add_hypothesis_step", {**args, "title": title}) == step
    assert step["title"] == title and not step["done"]
    state = {**args, "step_id": step["id"]}
    completed = tool("darwin_set_hypothesis_step_state", {**state, "done": True})
    assert tool("darwin_hypothesis_steps", args)["items"] == [completed] and completed["done"]
    assert tool("darwin_set_hypothesis_step_state", {**state, "done": False}) == step
    assert tool("darwin_hypothesis", args) == original
    revision = tool("darwin_revise_hypothesis", {**args, "claim": "The fictional sensor changed.", "evidence": evidence})
    assert tool("darwin_hypothesis_steps", {"idea_id": revision["idea_id"]})["items"] == []


def test_send_hypothesis_step_to_agora_replays_the_same_origin_and_keeps_the_receipt(client, monkeypatch):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    attempts = []

    def hub(url, payload, **options):
        assert url.endswith("/api/agora/task_add") and options["method"] == "POST"
        attempts.append(payload)
        if len(attempts) == 1:
            return None, None, "timeout"
        return 200, {"ok": True, "task": {"id": 31, "thread_id": 60}, "existing": True}, ""

    monkeypatch.setattr(client.app.state.services, "_hub_io", lambda: ("https://example.test", {}, hub))
    evidence = [{"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."}]
    idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": evidence})
    title = "Compare the fictional flood baseline."
    step = tool("darwin_add_hypothesis_step", {"idea_id": idea["idea_id"], "title": title})
    args = {"idea_id": idea["idea_id"], "step_id": step["id"]}
    error = client.post("/api/ui/call", json={"name": "darwin_send_hypothesis_step_to_agora", "arguments": args})
    assert error.status_code == 503
    receipt = tool("darwin_send_hypothesis_step_to_agora", args)
    assert tool("darwin_send_hypothesis_step_to_agora", args) == receipt
    assert receipt == {"id": 31, "space": "darwin", "url": "https://example.test/?space_id=darwin#agora-60", "existing": True}
    assert attempts[0] == attempts[1] and len(attempts) == 2
    assert attempts[0]["origin_ref"] == f"{idea['ref']['uri']}#step:{step['id']}"
    assert "<hoard://fixture/document/buoy#page:8> · Revisión r3" in attempts[0]["body"]
    assert tool("darwin_hypothesis_steps", {"idea_id": idea["idea_id"]})["items"] == [{**step, "task": receipt}]



def test_edit_hypothesis_step_preserves_its_completion_and_linked_task(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
    ]})
    scope = {"idea_id": idea["idea_id"]}
    step = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the fictional buoy."})
    args = {**scope, "step_id": step["id"]}
    tool("darwin_set_hypothesis_step_state", {**args, "done": True})
    with client.app.state.services.store.tx() as connection:
        connection.execute("INSERT INTO hypothesis_step_tasks(step_id,agora_task,agora_thread) VALUES (?,?,?)",
                           (step["id"], 31, 60))

    title = "Check the fictional buoy at dawn."
    assert tool("darwin_edit_hypothesis_step", {**args, "title": title}) == {**step, "title": title, "done": True}
    saved, = tool("darwin_hypothesis_steps", scope)["items"]
    assert (saved["id"], saved["title"], saved["done"], saved["task"]["id"]) == (step["id"], title, True, 31)
    assert tool("darwin_hypothesis", scope) == idea


def test_refresh_hypothesis_step_task_saves_status_and_only_completes_on_a_new_closure(client, monkeypatch):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    status = "in_progress"

    def hub(url, payload=None, **options):
        assert url.endswith("/api/agora/tasks/31?space_id=darwin") and options["method"] == "GET"
        if status is None:
            return None, None, "timeout"
        return 200, {"ok": True, "task": {"id": 31, "thread_id": 60, "status": status}}, ""

    monkeypatch.setattr(client.app.state.services, "_hub_io", lambda: ("https://example.test", {}, hub))
    idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
    ]})
    scope = {"idea_id": idea["idea_id"]}
    step = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the fictional buoy."})
    with client.app.state.services.store.tx() as connection:
        connection.execute("INSERT INTO hypothesis_step_tasks(step_id,agora_task,agora_thread) VALUES (?,?,?)",
                           (step["id"], 31, 60))

    args = {**scope, "step_id": step["id"]}
    operation = "darwin_refresh_hypothesis_step_task"
    active = tool(operation, args)
    assert active["task"]["status"] == "in_progress" and not active["done"]

    status = None
    response = client.post("/api/ui/call", json={"name": operation, "arguments": args})
    assert response.status_code == 503
    assert tool("darwin_hypothesis_steps", scope)["items"] == [{**step, "task": active["task"]}]

    status = "done"
    closed = tool(operation, args)
    assert closed["task"]["status"] == "done" and closed["done"]
    assert tool("darwin_hypothesis_steps", scope)["items"] == [{**step, "done": True, "task": closed["task"]}]
    tool("darwin_set_hypothesis_step_state", {**args, "done": False})
    assert tool(operation, args) == {**closed, "done": False}


def test_save_step_outcome_without_replacing_the_hypothesis_or_its_state(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
    ]})
    scope = {"idea_id": idea["idea_id"]}
    step = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the fictional buoy."})
    args = {**scope, "step_id": step["id"]}
    outcome = "The fictional buoy recorded a higher tide.\nThe wind did not change."
    saved = tool("darwin_edit_hypothesis_step", {**args, "title": step["title"], "outcome": outcome})
    assert saved == {**step, "outcome": outcome}
    title = "Compare the fictional buoy at dusk."
    assert tool("darwin_edit_hypothesis_step", {**args, "title": title})["outcome"] == outcome
    completed = tool("darwin_set_hypothesis_step_state", {**args, "done": True})
    assert tool("darwin_hypothesis_steps", scope)["items"] == [completed]
    assert completed == {**saved, "done": True, "title": title}
    cleared = tool("darwin_edit_hypothesis_step", {**args, "title": title, "outcome": ""})
    assert tool("darwin_hypothesis_steps", scope)["items"] == [cleared] and "outcome" not in cleared
    assert tool("darwin_hypothesis", scope) == idea


def test_attach_a_cited_family_passage_to_a_hypothesis_step(client):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    evidence = [
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
         "excerpt": "A fictional reading."},
        {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:10", "revision": "r4"},
         "excerpt": "An amended fictional reading."},
    ]
    idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": evidence})
    scope = {"idea_id": idea["idea_id"]}
    step = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the fictional buoy."})
    edit = {**scope, "step_id": step["id"], "title": step["title"]}
    tool("darwin_edit_hypothesis_step", {**edit, "quote_index": 1})
    tool("darwin_edit_hypothesis_step", {**edit, "outcome": "The amended reading is higher."})
    linked, = tool("darwin_hypothesis_steps", scope)["items"]
    assert linked["id"] == step["id"] and linked["evidence"] == evidence[1] and linked["quote_index"] == 1
    tool("darwin_edit_hypothesis_step", {**edit, "quote_index": None})
    detached, = tool("darwin_hypothesis_steps", scope)["items"]
    assert "evidence" not in detached and detached["outcome"] == "The amended reading is higher."
    assert tool("darwin_hypothesis", scope)["evidence"] == evidence


def test_publish_revision_with_step_outcome_and_exact_origin_in_its_original_scope(client, monkeypatch):
    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    writes = []

    def remember(item, *, idempotency_key, timeout_s):
        writes.append((item, idempotency_key))
        return {"ok": True}

    monkeypatch.setattr(fam_know, "remember", remember)
    passage = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
               "excerpt": "A fictional reading."}
    scope = {"sphere": "work", "project": "test"}
    received = tool("discovery_from_evidence", {
        "v": 1, "request_id": "fictional-step-memory", "flow_id": "fictional-research", "scope": scope,
        "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
        "origin": {"uri": "hoard://fixture/note/estuary", "revision": "d2"},
        "payload": {"claim": "A fictional tide rose.", "evidence": [passage]},
    })
    original = {"idea_id": int(received["result"]["uri"].rsplit("/", 1)[1])}
    step = tool("darwin_add_hypothesis_step", {**original, "title": "Check the fictional buoy."})
    outcome = "The later fictional reading corrected the first."
    tool("darwin_edit_hypothesis_step", {**original, "step_id": step["id"], "title": step["title"],
                                        "outcome": outcome, "quote_index": 0})
    revision = tool("darwin_revise_hypothesis", {
        **original, "from_step_id": step["id"], "claim": "The fictional buoy corrected a higher reading.",
        "evidence": [passage],
    })
    for _ in range(2):
        receipt = tool("darwin_publish_hypothesis", {"idea_id": revision["idea_id"]})
        assert receipt == {"uri": revision["ref"]["uri"], "status": "published"}
    item, key = writes[0]
    assert writes[1] == (item, key)
    assert item["scope"] == scope and item["meta"]["derived_from"] == received["result"]
    assert item["meta"]["source_step"] == {"id": step["id"], "title": step["title"], "outcome": outcome,
                                           "evidence": passage}
    assert item["text"] == "\n\n".join((revision["claim"], outcome, passage["excerpt"]))


def test_reuse_a_case_from_multiple_revisions_back_with_the_saved_delivery_context(client, monkeypatch):
    from darwin_hoard.hoard_link import family

    envelopes = []

    def coase(app, operation, arguments, **options):
        assert (app, operation) == ("coase", "case_attach_hypothesis")
        envelopes.append(arguments)
        return {"ok": True, "result": {"status": "done", "request_id": arguments["request_id"],
                                       "result": {"uri": f"hoard://coase/hypothesis/test-{len(envelopes)}",
                                                  "revision": "case-r3"}}}

    def tool(name, args):
        return client.post("/api/ui/call", json={"name": name, "arguments": args}).raise_for_status().json()

    monkeypatch.setattr(family, "call", coase)
    quote = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."}
    proof = {**quote, "source": {**quote["source"], "revision": "r4"}}
    original = tool("darwin_create_hypothesis", {"claim": "Initial fictional tide.", "evidence": [quote]})
    middle = tool("darwin_revise_hypothesis", {"idea_id": original["idea_id"], "claim": "Intermediate fictional tide.",
                                             "evidence": [quote]})
    latest = tool("darwin_revise_hypothesis", {"idea_id": middle["idea_id"], "claim": "Latest fictional tide.",
                                             "evidence": [proof]})
    case = {"uri": "hoard://coase/case/fictional", "revision": "case-r3"}
    project = {"uri": "hoard://atlas/project/test", "revision": "p1"}
    scope = {"sphere": "work", "project": "test"}
    delivery = tool("darwin_send_hypothesis", {"idea_id": original["idea_id"], "case": case,
                                               "scope": scope, "project": project})
    args = {"idea_id": latest["idea_id"]}
    assert tool("darwin_previous_hypothesis_cases", args)["items"] == []
    inherited, = tool("darwin_previous_hypothesis_cases", {**args, "include_earlier": True})["items"]
    assert inherited["case"] == case and inherited["request_id"] == delivery["request_id"]
    assert inherited["from_hypothesis"]["ref"] == original["ref"]
    sent = tool("darwin_send_hypothesis_to_saved_case", {**args, "request_id": inherited["request_id"]})
    assert sent["status"] == "done" and sent["result"] != delivery["result"]
    envelope = envelopes[-1]
    assert (envelope["scope"], envelope["project"]) == (scope, project)
    assert envelope["payload"] == {"case": case, "claim": latest["claim"], "evidence": [proof]}