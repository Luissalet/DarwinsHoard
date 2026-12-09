import pytest

from tests.test_browser_page import browser, server, sync_api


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
