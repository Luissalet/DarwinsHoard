"""The Decide screen in a real browser: one answer per key, taking it back, an agent's proposal taken in place, and what
it says when the Hub is not there. Nothing real is read: the server and its data are those of ``test_browser_page``."""

import pytest

from tests.test_browser_page import browser, server, sync_api  # noqa: F401

expect = sync_api.expect
TIDE = "Invented tide tool"
ARTICLE = "Invented remote article"


@pytest.fixture(scope="module")
def server_data(tmp_path_factory):
    return tmp_path_factory.mktemp("decide-browser")


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["desk", "phone"])
def page(server, browser, request):  # noqa: F811
    width, height = request.param
    with browser.new_context(viewport={"width": width, "height": height}, locale="en-GB") as context:
        page = context.new_page()
        page.problems = []
        page.on("pageerror", lambda error: page.problems.append(str(error)))
        page.goto(server + "/")
        expect(page.locator("#dc-one h1")).to_be_visible()
        yield page
        while page.locator("#dc-undo").is_visible():      # the other size starts from the same queue
            page.locator("#dc-undo").click()
            expect(page.locator("#dc-said")).to_be_hidden()
        assert page.problems == []
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def title(page):
    return page.locator("#dc-one h1")


def show(page, name):
    for _ in range(5):
        if title(page).inner_text() == name:
            return
        page.locator("body").press("ArrowDown")
        page.wait_for_timeout(250)
    raise AssertionError(f"{name} is not in the queue")


def test_a_key_answers_and_ctrl_z_takes_it_back(page):
    show(page, TIDE)
    title(page).click()
    page.keyboard.press("1")
    said = page.locator("#dc-said")
    expect(said).to_contain_text(f"{TIDE}: go ahead for fiction")
    expect(title(page)).not_to_have_text(TIDE)
    page.keyboard.press("Control+z")
    expect(title(page)).to_have_text(TIDE)
    expect(said).to_be_hidden()


def test_going_ahead_needs_an_app_and_dismissing_takes_a_reason(page, server):  # noqa: F811
    show(page, ARTICLE)
    title(page).click()
    page.keyboard.press("1")
    expect(page.locator(".toast")).to_contain_text("Tick the app it is for.")
    expect(title(page)).to_have_text(ARTICLE)
    page.locator("#dc-reason").fill("Nothing to do with us 5")      # digits typed in a field are not answers
    expect(title(page)).to_have_text(ARTICLE)
    page.get_by_role("button", name="Dismiss").click()
    expect(page.locator("#dc-said")).to_contain_text(f"{ARTICLE}: dismissed")
    seen = page.request.post(server + "/api/ui/call", data={"name": "darwin_source", "arguments": {"id": 3}}).text()
    assert "Nothing to do with us 5" in seen


def test_tonight_without_a_hub_decides_and_says_that_nobody_was_asked(page):
    show(page, TIDE)
    page.get_by_role("button", name="Study it tonight").click()
    expect(page.locator("#dc-said")).to_contain_text("It could not be left for tonight: the Hub does not answer.")


def test_an_agents_proposal_is_taken_in_place_and_undone(page, server):  # noqa: F811
    uri = "hoard://darwin/source/1"
    api = page.request
    made = api.post(server + "/api/family/proposals", data={"uri": uri, "request": "Say it better", "agent": "assistant"}).json()
    ident = (made.get("proposal") or made)["id"]
    assert api.post(f"{server}/api/family/proposals/{ident}/changes", data={"changes": [{"path": "title", "after": "Invented tide reader"}]}).ok
    assert api.post(f"{server}/api/family/proposals/{ident}/ready", data={"summary": "A clearer name"}).ok
    page.reload()
    show(page, TIDE)
    proposal = page.locator("#dc-one hoard-proposal")
    expect(proposal).to_contain_text("A clearer name")
    proposal.get_by_role("button", name="Keep", exact=True).first.click()
    expect(title(page)).to_have_text("Invented tide reader")
    page.locator("#dc-one hoard-proposal").get_by_role("button", name="Undo").first.click()
    expect(title(page)).to_have_text(TIDE)


def test_what_the_family_knows_is_shown_with_the_discovery(page):
    """Beside it on a wide screen, after it on a phone; it is asked for even though the panel is empty until then."""
    page.route("**/api/family/known", lambda route: route.fulfill(json={
        "ok": True, "subject": {"uri": "hoard://darwin/source/1"}, "title": TIDE, "names": [], "facts": [], "links": [], "mentions": [], "differs": [], "ahead": [],
        "notes": [{"uri": "hoard://fixture/note/1", "title": TIDE, "app": "fixture", "kind": "note", "when": "2026-12-01T10:00:00+00:00", "held": True, "text": "Ask Nico for the tide table first."}]}))
    page.reload()
    show(page, TIDE)
    note = page.locator("hoard-known").get_by_text("Ask Nico for the tide table first.")
    expect(note).to_be_visible()
    if page.viewport_size["width"] > 1240:
        assert note.bounding_box()["x"] > title(page).bounding_box()["x"] + title(page).bounding_box()["width"]
