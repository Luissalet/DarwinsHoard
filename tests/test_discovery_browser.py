from urllib.parse import urlencode

import pytest

from tests.test_browser_page import browser, go, server, sync_api


@pytest.fixture(scope="module")
def server_data(tmp_path_factory):
    return tmp_path_factory.mktemp("discovery-browser")


def test_mobile_header_opens_capture_and_links_to_the_saved_discovery(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="es-ES") as context:
        page = context.new_page()
        page.goto(server + "/")
        page.locator(".mobile-discovery-add").click()
        text = page.locator("#add-full")
        sync_api.expect(text).to_be_focused()
        text.fill("Synthetic field notebook")
        page.locator("#add-save").click()
        page.locator("#add-result").get_by_role("link", name="Synthetic field notebook").click()
        sync_api.expect(page.locator("#detail h2")).to_have_text("Synthetic field notebook")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_family_capture_link_prefills_the_existing_form(server, browser):
    reference = "hoard://fixture/document/72#page:3"
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/?" + urlencode({"capture": reference}))
        sync_api.expect(page.locator("#add-full")).to_have_value(reference)
        assert page.evaluate("!new URL(location.href).searchParams.has('capture')")
        with page.expect_response(lambda response: response.url.endswith("/api/ui/call") and
                                  response.request.post_data_json["name"] == "darwin_add") as saved:
            page.locator("#add-save").click()
        item = saved.value.json()["sources"][0]["source"]
        assert item["summary"] == reference
        assert item["meta"]["family_uri"] == "hoard://fixture/document/72"


def test_copy_discovery_address_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async value => { window.copiedDiscovery = value; } },
        });""")
        page.goto(server + "/?open=1#history")
        page.get_by_role("button", name="Copy address").click()
        sync_api.expect(page.get_by_text("Address copied.")).to_be_visible()
        assert page.evaluate("window.copiedDiscovery") == "hoard://darwin/source/1"
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_back_to_mobile_results_restores_focus_and_the_search(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/#history")
        query = page.locator("#f-q")
        query.fill("Invented tide")
        result = page.locator("#list").get_by_role("button", name="Invented tide tool")
        result.click()
        page.get_by_role("button", name="Back to results").click()
        sync_api.expect(result).to_be_focused()
        sync_api.expect(query).to_have_value("Invented tide")


def test_history_link_restores_filters_in_another_tab(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async value => { window.historyLink = value; } },
        });""")
        page.goto(server + "/#history")
        page.locator("#f-q").fill("Invented tide")
        page.locator("#f-order").select_option("oldest")
        page.locator("#f-toggle").click()
        page.locator("#f-pinned").check()
        page.get_by_role("button", name="Copy search link").click()
        sync_api.expect(page.get_by_text("Link copied.")).to_be_visible()
        address = page.evaluate("window.historyLink")
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(address)
        sync_api.expect(page.locator("#view-history")).to_be_visible()
        sync_api.expect(page.locator("#f-q")).to_have_value("Invented tide")
        sync_api.expect(page.locator("#f-order")).to_have_value("oldest")
        sync_api.expect(page.locator("#f-pinned")).to_be_checked()
        go(page, "inbox")
        page.reload()
        sync_api.expect(page.locator("#view-inbox")).to_be_visible()


def test_resume_last_discovery_from_overview_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/?open=1#history")
        sync_api.expect(page.locator("#detail h2")).to_have_text("Invented tide tool")
        sync_api.expect(page.get_by_role("button", name="Copy address")).to_be_visible()
        page.goto(server + "/#overview")
        page.reload()
        panel = page.locator(".resume-discovery")
        sync_api.expect(panel.get_by_role("heading", name="Continue where you left off")).to_be_visible()
        panel.get_by_role("link", name="Invented tide tool").click()
        sync_api.expect(page.locator("#detail h2")).to_have_text("Invented tide tool")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_copy_markdown_brief_from_discovery_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async value => { window.discoveryBrief = value; } },
        });""")
        page.goto(server + "/?open=1#history")
        page.get_by_role("button", name="Copy Markdown brief").click()
        sync_api.expect(page.get_by_text("Brief copied.")).to_be_visible()
        brief = page.evaluate("window.discoveryBrief")
        assert brief.startswith("# Invented tide tool\n")
        assert "https://example.test/invented-tide-tool" in brief
        assert "<hoard://darwin/source/1>" in brief
        assert "## Proposals" in brief and "Invented proposal" in brief
        assert "## Deliveries" in brief and "hoard://darwin/delivery/1" in brief
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_clear_history_filters_preserves_named_searches_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="es-ES") as context:
        page = context.new_page()
        page.goto(server + "/?history=1&query=Synthetic+absent&order=oldest&pinned=1#history")
        assert page.request.put(server + "/api/filters/Synthetic", data={"query": "Invented"}).ok
        page.reload()
        query = page.locator("#f-q")
        sync_api.expect(query).to_have_value("Synthetic absent")
        sync_api.expect(page.locator("#f-pinned")).to_be_checked()
        page.get_by_role("button", name="Limpiar filtros").click()
        sync_api.expect(query).to_have_value("")
        sync_api.expect(page.locator("#f-order")).to_have_value("recent")
        sync_api.expect(page.locator("#f-pinned")).not_to_be_checked()
        sync_api.expect(page.locator("#list").get_by_role("button", name="Invented tide tool")).to_be_visible()
        assert "history=1" not in page.url
        page.locator("#f-saved").select_option("Synthetic")
        sync_api.expect(query).to_have_value("Invented")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_working_note_reopens_without_replacing_the_summary(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/?open=1#history")
        page.get_by_text("Edit discovery", exact=True).click()
        note = page.get_by_role("textbox", name="Working note")
        note.fill("Compare the synthetic readings before drafting.")
        page.get_by_role("button", name="Save changes").click()
        sync_api.expect(page.get_by_text("Note saved.")).to_be_visible()
        page.reload()
        page.get_by_text("Edit discovery", exact=True).click()
        sync_api.expect(note).to_have_value("Compare the synthetic readings before drafting.")
        sync_api.expect(page.locator("#detail-summary")).to_contain_text("A made-up tool.")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_family_search_shortcut_opens_and_focuses_the_query(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/#overview")
        shortcut = page.get_by_role("link", name="Search the family")
        target = shortcut.get_attribute("href")
        shortcut.click()
        query = page.get_by_role("searchbox", name="Search the family")
        sync_api.expect(query).to_be_focused()

        go(page, "inbox")
        page.keyboard.press("Control+k")
        palette = page.get_by_role("dialog")
        palette.get_by_role("combobox").fill("search the family")
        page.keyboard.press("Enter")
        sync_api.expect(query).to_be_focused()
        page.goto(server + target)
        sync_api.expect(query).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_recent_discoveries_restore_the_legacy_entry_and_order_new_visits(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.goto(server + "/#overview")
        page.evaluate("""localStorage.setItem('darwin.last-discovery',
                        JSON.stringify({id: 2, title: 'Invented private tool'}))""")
        page.reload()
        panel = page.locator(".resume-discovery")
        sync_api.expect(panel.get_by_role("link", name="Invented private tool")).to_be_visible()

        page.goto(server + "/?open=1#history")
        sync_api.expect(page.get_by_role("button", name="Copy address")).to_be_visible()
        page.goto(server + "/?open=2#history")
        sync_api.expect(page.get_by_role("button", name="Copy address")).to_be_visible()
        page.goto(server + "/#overview")
        sync_api.expect(panel.get_by_role("link")).to_have_text(["Invented private tool", "Invented tide tool"])
        panel.get_by_role("link", name="Invented tide tool").click()
        sync_api.expect(page.locator("#detail h2")).to_have_text("Invented tide tool")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_family_search_can_attach_a_result_to_the_open_discovery(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        address = "hoard://fixture/document/93#page:8"

        def search_fixture(route):
            if route.request.post_data_json["name"] != "darwin_search_family":
                route.continue_()
                return
            route.fulfill(json={"items": [{"address": address, "app": "fixture", "title": "Synthetic study"}]})

        page.route("**/api/ui/call", search_fixture)
        page.goto(server + "/?open=1#history")
        page.get_by_text("Family references", exact=True).click()
        page.get_by_role("button", name="Search for references").click()
        search = page.get_by_role("searchbox", name="Search the family")
        sync_api.expect(search).to_be_focused()
        sync_api.expect(page.get_by_text("Add references to Invented tide tool")).to_be_visible()
        search.fill("Synthetic")
        search.press("Enter")
        page.get_by_role("button", name="Add as reference").click()
        sync_api.expect(page.get_by_text("Reference added to Invented tide tool.")).to_be_visible()
        panel = page.locator(".source-references")
        sync_api.expect(panel.get_by_role("link", name="Synthetic study")).to_have_attribute("data-hoard-locator", "page:8")
        sync_api.expect(search).to_have_value("Synthetic")
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_filter_working_hypotheses_by_text_and_case_status(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="es-ES") as context:
        page = context.new_page()

        def mock_index(route):
            if route.request.post_data_json["name"] != "darwin_hypothesis_index":
                route.continue_()
                return
            route.fulfill(json={"items": [
                {"idea_id": 1, "claim": "Viento y presión", "sent": True, "verdict": True,
                 "source_id": 7, "discovery_title": "Estudio de salinidad"},
                {"idea_id": 2, "claim": "Cambio de estación", "incomplete": True,
                 "source_id": 8, "discovery_title": "Estudio del litoral"},
                {"idea_id": 3, "claim": "Viento y oleaje"},
            ]})

        page.route("**/api/ui/call", mock_index)
        page.goto(server + "/#overview")
        page.get_by_text("Hipótesis de trabajo", exact=True).click()
        index = page.locator(".hypothesis-index")
        claims = index.locator('a[href^="/?item=idea:"]')
        sync_api.expect(claims).to_have_count(3)
        index.get_by_role("searchbox", name="Buscar hipótesis").fill("presion viento")
        sync_api.expect(claims).to_have_text(["Viento y presión"])
        state = index.get_by_role("combobox", name="Estado de hipótesis")
        state.select_option("incomplete")
        sync_api.expect(index.get_by_text("No hay hipótesis con esos filtros.")).to_be_visible()
        index.get_by_role("searchbox", name="Buscar hipótesis").clear()
        sync_api.expect(index.get_by_role("link", name="Cambio de estación", exact=True)).to_have_attribute("href", "/?item=idea:2#history")

        state.select_option("all")
        search = index.get_by_role("searchbox", name="Buscar hipótesis")
        search.fill("salinidad")
        sync_api.expect(claims).to_have_text(["Viento y presión"])
        sync_api.expect(index.get_by_text("Estudio de salinidad", exact=False)).to_be_visible()
        association = index.get_by_role("combobox", name="Vínculo con hallazgo")
        association.select_option("unlinked")
        sync_api.expect(index.get_by_text("No hay hipótesis con esos filtros.")).to_be_visible()
        search.clear()
        sync_api.expect(claims).to_have_text(["Viento y oleaje"])
        page.reload()
        page.get_by_text("Hipótesis de trabajo", exact=True).click()
        sync_api.expect(association).to_have_value("unlinked")
        sync_api.expect(claims).to_have_text(["Viento y oleaje"])
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_back_to_working_hypotheses_restores_the_filters_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        response = page.request.post(server + "/api/ui/call", data={
            "name": "discovery_from_evidence",
            "arguments": {
                "v": 1, "request_id": "fictional-return-wind", "flow_id": "wind-study",
                "origin": {"uri": "hoard://fixture/note/wind", "revision": "note-r1"},
                "scope": {"sphere": "work"},
                "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
                "payload": {"claim": "Return to a fictional wind study",
                            "evidence": [{"source": {"uri": "hoard://fixture/document/wind",
                                                     "locator": "page:8", "revision": "r3"},
                                          "excerpt": "A fictional reading."}]},
            },
        })
        assert response.ok
        page.goto(server + "/#overview")
        page.get_by_text("Working hypotheses", exact=True).click()
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        state = index.get_by_role("combobox", name="Hypothesis status")
        query.fill("fictional wind")
        state.select_option("unsent")
        index.get_by_role("link", name="Return to a fictional wind study").click()
        page.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_be_visible()
        sync_api.expect(query).to_have_value("fictional wind")
        sync_api.expect(state).to_have_value("unsent")
        sync_api.expect(index.get_by_role("link", name="Return to a fictional wind study")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_hypothesis_permalink_opens_the_exact_claim_and_works_without_clipboard(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async value => {
            if (window.denyClipboard) throw new Error('Unavailable');
            window.hypothesisPermalink = value;
          } },
        });""")
        evidence = {"source": {"uri": "hoard://fixture/document/demo", "locator": "page:8", "revision": "r3"},
                    "excerpt": "A fictional reading."}
        claim = "Share the fictional wind hypothesis."
        response = page.request.post(server + "/api/ui/call", data={
            "name": "discovery_from_evidence",
            "arguments": {
                "v": 1, "request_id": "fictional-link-wind", "flow_id": "wind-study",
                "origin": {"uri": "hoard://fixture/note/demo", "revision": "note-r1"},
                "scope": {"sphere": "work"},
                "project": {"uri": "hoard://atlas/project/test", "revision": "p1"},
                "payload": {"claim": claim, "evidence": [evidence]},
            },
        })
        assert response.ok
        idea_id = response.json()["result"]["uri"].rsplit("/", 1)[1]
        link = server + f"/?item=idea:{idea_id}#history"
        page.goto(link)
        card = page.locator("[data-hypothesis-arrival]")
        copy = card.get_by_role("button", name="Copy hypothesis link")
        copy.click()
        sync_api.expect(card.get_by_text("Address copied.")).to_be_visible()
        assert page.evaluate("window.hypothesisPermalink") == link
        page.evaluate("window.denyClipboard = true")
        copy.click()
        fallback = card.get_by_role("textbox", name="Direct hypothesis link")
        sync_api.expect(fallback).to_be_focused()
        sync_api.expect(fallback).to_have_value(link)
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        target = context.new_page()
        target.goto(link)
        sync_api.expect(target.locator("[data-hypothesis-arrival]").get_by_text(claim, exact=True)).to_be_visible()


def test_retry_working_hypotheses_keeps_the_filters_and_last_results_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        attempts = 0

        def mock_index(route):
            nonlocal attempts
            if route.request.post_data_json["name"] != "darwin_hypothesis_index":
                route.continue_()
                return
            attempts += 1
            if attempts in (1, 3):
                route.fulfill(status=503, json={"error": "Synthetic failure"})
                return
            route.fulfill(json={"items": [
                {"idea_id": 1, "claim": "Fictional wind changes"},
                {"idea_id": 2, "claim": "Fictional tide changes"},
            ]})

        page.route("**/api/ui/call", mock_index)
        page.goto(server + "/#overview")
        heading = page.get_by_text("Working hypotheses", exact=True)
        heading.click()
        index = page.locator(".hypothesis-index")
        retry = index.get_by_role("button", name="Retry")
        sync_api.expect(index.get_by_text("Could not load hypotheses.")).to_be_visible()
        query = index.get_by_role("searchbox", name="Search hypotheses")
        query.fill("wind")
        retry.click()
        sync_api.expect(index.get_by_role("link")).to_have_text(["Fictional wind changes"])
        sync_api.expect(query).to_have_value("wind")
        heading.click()
        heading.click()
        sync_api.expect(index.get_by_text("Could not refresh hypotheses. Showing the last loaded data.")).to_be_visible()
        sync_api.expect(index.get_by_role("link")).to_have_text(["Fictional wind changes"])
        query.fill("tide")
        sync_api.expect(index.get_by_role("link")).to_have_text(["Fictional tide changes"])
        retry.click()
        sync_api.expect(retry).to_be_hidden()
        sync_api.expect(index.get_by_role("link")).to_have_text(["Fictional tide changes"])
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_add_exact_case_proof_to_a_revision_preserves_the_working_draft(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        citation = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                    "excerpt": "A fictional reading."}
        proof = {"source": {"uri": "hoard://coase/source/estuary", "locator": "chars:7-22", "revision": "proof-r1"},
                 "excerpt": "The water rose."}
        original = tool("darwin_create_hypothesis", {"claim": "A fictional tide affected the buoy.", "evidence": [citation]})
        tool("hypothesis_verdict_from_case", {
            "v": 1, "request_id": "estuary-proof-edit", "flow_id": "estuary",
            "origin": {"uri": "hoard://coase/hypothesis/test", "revision": "r2"},
            "project": {"uri": "hoard://atlas/project/test", "revision": "p1"}, "scope": {"sphere": "work"},
            "payload": {"hypothesis": original["ref"], "verdict": "support", "proof": proof},
        })
        page.goto(server + f"/?item=idea:{original['idea_id']}#history")
        card = page.locator("[data-hypothesis-arrival]")
        card.get_by_text("Revise claim and passages", exact=True).click()
        claim = card.get_by_role("textbox", name="Testable claim")
        revised_claim = "The fictional buoy reading changed at high tide."
        claim.fill(revised_claim)
        add = card.get_by_role("button", name="Add proof to revision")
        add.click()
        add.click()
        sync_api.expect(card.locator("fieldset:visible")).to_have_count(2)
        new_quote = card.get_by_role("group", name="Passage 2")
        sync_api.expect(new_quote.get_by_label("Address with locator")).to_be_focused()
        sync_api.expect(new_quote.get_by_label("Passage revision")).to_have_value("proof-r1")
        sync_api.expect(new_quote.get_by_label("Quoted text")).to_have_value(proof["excerpt"])
        sync_api.expect(claim).to_have_value(revised_claim)
        card.get_by_role("button", name="Save revision").click()
        card.get_by_role("link", name="Open saved revision").click()
        revised_id = int(page.url.split("idea:")[1].split("#")[0])
        amended = tool("darwin_hypothesis", {"idea_id": revised_id})
        assert amended["evidence"] == [citation, proof] and amended["claim"] == revised_claim
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_find_a_revision_by_its_previous_claim_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        citation = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                    "excerpt": "A fictional reading."}
        old_claim = "The fictional sunrise changed the tide."
        alternative_claim = "Rainfall was observed."
        revised_claim = "The weather station was relocated."
        original = tool("darwin_create_hypothesis", {"claim": old_claim, "evidence": [citation]})
        tool("darwin_fork_hypothesis", {"idea_id": original["idea_id"], "claim": alternative_claim})
        revision = tool("darwin_revise_hypothesis", {
            "idea_id": original["idea_id"], "claim": revised_claim, "evidence": [citation],
        })
        page.goto(server + "/?hypotheses=1#overview")
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        query.fill("fictional sunrise")
        sync_api.expect(index.get_by_role("link")).to_have_text([revised_claim, alternative_claim, old_claim])
        sync_api.expect(index.get_by_text("Revision of " + old_claim, exact=False)).to_be_visible()
        sync_api.expect(index.get_by_text("Alternative to " + old_claim, exact=False)).to_be_visible()
        index.get_by_role("link", name=revised_claim, exact=True).click()
        assert page.url.endswith(f"/?item=idea:{revision['idea_id']}#history")
        card = page.locator("[data-hypothesis-arrival]")
        sync_api.expect(card.get_by_text(revised_claim, exact=True)).to_be_visible()
        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_have_value("fictional sunrise")
        sync_api.expect(index.get_by_role("link", name=revised_claim, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_open_working_note_directly_from_the_filtered_hypothesis_index_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()
        claim = "The fictional flood moved the buoy."
        response = page.request.post(server + "/api/ui/call", data={
            "name": "darwin_create_hypothesis",
            "arguments": {"claim": claim, "evidence": [
                {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A fictional reading."},
            ]},
        })
        assert response.ok
        page.goto(server + "/?hypotheses=1#overview")
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        query.fill("fictional flood")
        index.get_by_role("link", name=claim, exact=True).click()
        card = page.locator("[data-hypothesis-arrival]")
        card.locator(".hypothesis-working-note summary").click()
        editor = card.get_by_role("textbox", name="Working note")
        note = "Check the fictional flood baseline."
        editor.fill(note)
        card.get_by_role("button", name="Save note").click()
        sync_api.expect(card.get_by_text("Note saved.")).to_be_visible()

        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_have_value("fictional flood")
        index.get_by_role("link", name="Open note for " + claim).click()
        sync_api.expect(editor).to_have_value(note)
        sync_api.expect(editor).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        editor.clear()
        card.get_by_role("button", name="Save note").click()
        sync_api.expect(card.get_by_text("Note removed.")).to_be_visible()
        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(index.get_by_role("link", name=claim, exact=True)).to_be_visible()
        sync_api.expect(index.get_by_role("link", name="Open note for " + claim)).to_have_count(0)


def test_open_remaining_steps_from_the_filtered_hypothesis_index_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        claim = "The fictional calibration drifted at dawn."
        original = tool("darwin_create_hypothesis", {"claim": claim, "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]})
        args = {"idea_id": original["idea_id"]}
        completed = tool("darwin_add_hypothesis_step", {**args, "title": "Retrieve the calibration."})
        tool("darwin_set_hypothesis_step_state", {**args, "step_id": completed["id"], "done": True})
        tool("darwin_add_hypothesis_step", {**args, "title": "Compare the timestamps."})
        page.goto(server + "/?hypotheses=1#overview")
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        query.fill("fictional calibration")
        shortcut = index.get_by_role("link", name="1 pending step for " + claim, exact=True)
        shortcut.click()
        card = page.locator("[data-hypothesis-arrival]")
        sync_api.expect(card.get_by_role("textbox", name="New step")).to_be_focused()
        sync_api.expect(card.get_by_role("checkbox", name="Retrieve the calibration.")).to_be_checked()
        card.get_by_role("checkbox", name="Compare the timestamps.").check()
        sync_api.expect(card.get_by_text("Step completed.")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_have_value("fictional calibration")
        sync_api.expect(index.get_by_role("link", name=claim, exact=True)).to_be_visible()
        sync_api.expect(shortcut).to_have_count(0)



def test_filter_pending_steps_by_discovery_and_keep_the_filter_on_return(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        evidence = [{"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                     "excerpt": "A fictional reading."}]
        pending = "Pending fictional calibration."
        finished = "Finished fictional calibration."
        tool("darwin_create_hypothesis", {"claim": finished, "evidence": evidence})
        idea = tool("darwin_create_hypothesis", {"claim": pending, "evidence": evidence})
        tool("darwin_add_hypothesis_step", {"idea_id": idea["idea_id"], "title": "Check the timestamps."})
        page.goto(server + "/?hypotheses=1#overview")
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        state = index.get_by_label("Hypothesis status")
        association = index.get_by_label("Discovery link")
        query.fill("fictional calibration")
        association.select_option("unlinked")
        state.select_option(label="With pending steps")
        sync_api.expect(index.get_by_role("link", name=finished, exact=True)).to_have_count(0)
        index.get_by_role("link", name="1 pending step for " + pending, exact=True).click()

        card = page.locator("[data-hypothesis-arrival]")
        card.get_by_role("checkbox", name="Check the timestamps.").check()
        sync_api.expect(card.get_by_text("Step completed.")).to_be_visible()
        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_have_value("fictional calibration")
        sync_api.expect(state).to_have_value("pending")
        sync_api.expect(association).to_have_value("unlinked")
        sync_api.expect(index.get_by_text("No hypotheses match these filters.")).to_be_visible()


def test_a_step_link_opens_and_focuses_only_the_selected_step_at_mobile_width(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB",
                             permissions=["clipboard-read", "clipboard-write"]) as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        idea = tool("darwin_create_hypothesis", {"claim": "The fictional calibration drifted.", "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]})
        args = {"idea_id": idea["idea_id"]}
        tool("darwin_add_hypothesis_step", {**args, "title": "Retrieve the calibration."})
        second = tool("darwin_add_hypothesis_step", {**args, "title": "Compare the timestamps."})
        section_url = server + f"/?hypothesis_steps={idea['idea_id']}"
        page.goto(section_url + "#history")
        card = page.locator("[data-hypothesis-arrival]")
        row = card.locator("li").filter(has=page.get_by_role("checkbox", name="Compare the timestamps.", exact=True))
        row.get_by_role("button", name="Copy step link").click()
        sync_api.expect(row.get_by_text("Address copied.")).to_be_visible()
        link = page.evaluate("navigator.clipboard.readText()")
        assert link == section_url + f"&step={second['id']}#history"

        page.goto(link)
        sync_api.expect(row).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        page.goto(section_url + "&step=unavailable#history")
        sync_api.expect(card.get_by_text("This step could not be found.")).to_be_visible()
        sync_api.expect(card.get_by_role("textbox", name="New step")).to_be_focused()
        sync_api.expect(card.get_by_role("checkbox", name="Retrieve the calibration.")).to_be_visible()


def test_revise_from_a_step_keeps_the_draft_and_opens_its_exact_origin(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        sources = [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:10", "revision": "r4"},
             "excerpt": "An amended fictional reading."},
        ]
        original = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": sources})
        scope = {"idea_id": original["idea_id"]}
        step = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the fictional buoy."})
        edit = {**scope, "step_id": step["id"], "title": step["title"]}
        outcome = "The later fictional reading corrected the first."
        tool("darwin_edit_hypothesis_step", {**edit, "outcome": outcome, "quote_index": 1})
        page.goto(server + f"/?hypothesis_steps={original['idea_id']}#history")
        card = page.locator("[data-hypothesis-arrival]")
        card.get_by_text("Revise claim and passages", exact=True).click()
        claim = card.get_by_role("textbox", name="Testable claim")
        revised = "The fictional buoy corrected a higher reading."
        claim.fill(revised)
        card.get_by_role("group", name="Passage 2").get_by_role("button", name="Remove passage").click()
        card.get_by_role("button", name="Revise from this step").click()
        sync_api.expect(claim).to_have_value(revised)
        sync_api.expect(claim).to_be_focused()
        restored = card.get_by_role("group", name="Passage 2")
        sync_api.expect(restored.get_by_role("textbox", name="Passage revision")).to_have_value("r4")
        sync_api.expect(restored.get_by_role("textbox", name="Quoted text")).to_have_value(sources[1]["excerpt"])
        card.get_by_role("button", name="Save revision").click()
        card.get_by_role("link", name="Open saved revision").click()

        tool("darwin_edit_hypothesis_step", {**edit, "outcome": "Updated fictional result."})
        page.reload()
        sync_api.expect(card.get_by_text(revised, exact=True)).to_be_visible()
        sync_api.expect(card.get_by_text(outcome, exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        card.get_by_role("link", name="Open source step").click()
        row = card.locator("li").filter(has=page.get_by_role("checkbox", name=step["title"], exact=True))
        sync_api.expect(row).to_be_focused()
        sync_api.expect(row.get_by_text("Updated fictional result.")).to_be_visible()


def test_filter_hypothesis_steps_as_their_state_changes(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        idea = tool("darwin_create_hypothesis", {"claim": "A fictional tide rose.", "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]})
        scope = {"idea_id": idea["idea_id"]}
        pending = tool("darwin_add_hypothesis_step", {**scope, "title": "Check the timestamps."})
        completed = tool("darwin_add_hypothesis_step", {**scope, "title": "Retrieve the readings."})
        tool("darwin_set_hypothesis_step_state", {**scope, "step_id": completed["id"], "done": True})
        section_url = server + f"/?hypothesis_steps={idea['idea_id']}"
        page.goto(section_url + "#history")
        card = page.locator("[data-hypothesis-arrival]")
        control = card.get_by_label("Show steps")
        pending_box = card.get_by_role("checkbox", name="Check the timestamps.")
        completed_box = card.get_by_role("checkbox", name="Retrieve the readings.")
        control.select_option("pending")
        sync_api.expect(completed_box).to_have_count(0)
        pending_box.check()
        sync_api.expect(card.get_by_text("No pending steps.", exact=True)).to_be_visible()
        control.select_option("done")
        sync_api.expect(completed_box).to_be_checked()
        pending_box.uncheck()
        sync_api.expect(pending_box).to_have_count(0)

        page.goto(section_url + f"&step={pending['id']}#history")
        row = card.locator("li").filter(has=page.get_by_role("checkbox", name="Check the timestamps."))
        sync_api.expect(row).to_be_focused()
        sync_api.expect(pending_box).not_to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_compare_a_revision_with_the_original_claim_across_intermediate_revisions(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        first = {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
                 "excerpt": "A first fictional reading."}
        second = {"source": {**first["source"], "revision": "r4"}, "excerpt": "A second fictional reading."}
        third = {"source": {**first["source"], "revision": "r5"}, "excerpt": "A third fictional reading."}
        original = tool("darwin_create_hypothesis", {"claim": "Initial fictional tide.", "evidence": [first]})
        middle = tool("darwin_revise_hypothesis", {
            "idea_id": original["idea_id"], "claim": "Intermediate fictional tide.", "evidence": [second],
        })
        step = tool("darwin_add_hypothesis_step", {"idea_id": middle["idea_id"], "title": "Check the fictional tide."})
        outcome = "The later fictional reading corrected the first."
        tool("darwin_edit_hypothesis_step", {"idea_id": middle["idea_id"], "step_id": step["id"], "title": step["title"],
                                            "outcome": outcome, "quote_index": 0})
        latest = tool("darwin_revise_hypothesis", {"idea_id": middle["idea_id"], "claim": "Latest fictional tide.",
                                                    "evidence": [third], "from_step_id": step["id"]})
        page.goto(server + f"/?item=idea:{latest['idea_id']}#history")
        card = page.locator("[data-hypothesis-arrival]")
        summary = card.get_by_text("Compare revisions", exact=True)
        summary.click()
        comparison = summary.locator("..")
        selector = comparison.get_by_label("Compare with")
        sync_api.expect(selector).to_have_value(str(middle["idea_id"]))
        sync_api.expect(comparison.get_by_text(outcome, exact=True)).to_be_visible()
        selector.select_option(str(original["idea_id"]))
        sync_api.expect(comparison.get_by_role("link", name=original["claim"], exact=True)).to_be_visible()
        sync_api.expect(comparison.get_by_text(first["excerpt"], exact=True)).to_be_visible()
        sync_api.expect(comparison.get_by_text(third["excerpt"], exact=True)).to_be_visible()
        sync_api.expect(comparison.get_by_text(second["excerpt"], exact=True)).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_open_assessment_from_the_filtered_hypothesis_index(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB") as context:
        page = context.new_page()

        def tool(name, args):
            response = page.request.post(server + "/api/ui/call", data={"name": name, "arguments": args})
            assert response.ok
            return response.json()

        claim = "The fictional contrast was interrupted."
        idea = tool("darwin_create_hypothesis", {"claim": claim, "evidence": [
            {"source": {"uri": "hoard://fixture/document/buoy", "locator": "page:8", "revision": "r3"},
             "excerpt": "A fictional reading."},
        ]})
        sent = tool("darwin_send_hypothesis", {
            "idea_id": idea["idea_id"], "case": {"uri": "hoard://coase/case/fictional", "revision": "r1"},
            "project": {"uri": "hoard://atlas/project/test", "revision": "p1"}, "scope": {"sphere": "work"},
        })
        assert sent["status"] in {"pending", "failed"}
        page.goto(server + "/?hypotheses=1#overview")
        index = page.locator(".hypothesis-index")
        query = index.get_by_role("searchbox", name="Search hypotheses")
        state = index.get_by_role("combobox", name="Hypothesis status")
        query.fill("fictional contrast")
        state.select_option("incomplete")
        link = index.get_by_role("link", name="Open assessment for " + claim, exact=True)
        link.click()

        card = page.locator("[data-hypothesis-arrival]")
        heading = card.get_by_text("Case for assessment", exact=True)
        sync_api.expect(heading).to_be_focused()
        sync_api.expect(card.get_by_role("button", name="Resume delivery")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        card.get_by_role("link", name="Back to working hypotheses").click()
        sync_api.expect(query).to_have_value("fictional contrast")
        sync_api.expect(state).to_have_value("incomplete")
        sync_api.expect(link).to_be_visible()