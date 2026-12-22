"""The page in a real (headless) browser: a first visit in a clean profile with service workers allowed loads once and
settles (no reload loop), the header never makes the page wider than a 390 px phone, and a hoard:// URI in a
discovery's detail becomes a family link.

Needs Playwright and a Chromium (``playwright install chromium``, or an installed Chrome); without them the module is
skipped. The server runs in its own process (this interpreter, or ``DARWIN_TEST_SERVER_PYTHON``) on a free port, with
a temporary data folder, events off and no hub, so nothing real is read or written."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
SEED = """
import os, sys
sys.path.insert(0, os.getcwd())
import uvicorn
from pathlib import Path
from darwin_hoard.config import Config
from darwin_hoard.main import create_app
from darwin_hoard.services import Services
data = Path(sys.argv[1]); port = int(sys.argv[2])
(data / "hoards").mkdir(parents=True, exist_ok=True)
cfg = Config(data_dir=data / "data", port=port, data_dir_configured=True, hub_url="http://127.0.0.1:9", hoards_root=data / "hoards")
svc = Services(cfg)
app = create_app(cfg, services=svc, background=False)
source = svc.store.upsert_source(
    url="https://example.test/invented-tide-tool", title="Invented tide tool",
    summary="A made-up tool. See hoard://kafka/document/41 in the other app. <b>Literal text</b>")
svc.store.upsert_source(url="https://example.test/private", title="Invented private tool", meta={"private": True})
svc.store.upsert_source(title="Invented remote article", key="fixture-url")
svc.store.upsert_idea(key="invented-idea", source_id=source, title="Invented wave plan", benefit="A synthetic plan")
svc.store.add_capture(capture_key="invented-capture", channel="manual", source_id=source, text="Invented capture")
svc.store.add_capture(capture_key="loose-capture", channel="manual", text="Unlinked synthetic capture")
svc.store.upsert_proposal(key="invented-proposal", source_id=source, target="fiction", reason="Invented proposal")
svc.store.upsert_delivery(key="invented-delivery", source_id=source, target="fiction", declared={"what": "Invented delivery"})
with svc.store.tx() as c:
    c.execute("UPDATE sources SET url=? WHERE id=3", ("javascript:void(0)",))
    c.execute("INSERT INTO gaps(id,title,detail) VALUES (10,'Invented gap','Synthetic detail')")
    c.execute("INSERT INTO capabilities(key,level,name,app_id) VALUES ('faustus','root','Workspace','faustus')")
    c.execute("INSERT INTO capabilities(key,parent_key,level,name,app_id) VALUES ('hoardhub','faustus','hub','Hub','hoardhub')")
    c.execute("INSERT INTO capabilities(id,key,parent_key,level,name) VALUES (11,'invented/node','hoardhub','capability','Invented node')")
    c.execute("INSERT INTO suits(id,slug,name,objective) VALUES (12,'demo','Invented suit','Synthetic objective')")
    c.execute("INSERT INTO suit_evaluations(id,suit_id,eval_id,imported,payload) VALUES (13,12,'invented-earlier',5,'{}')")
    c.execute("INSERT INTO suit_evaluations(id,suit_id,eval_id,imported,payload) VALUES (19,12,'invented-latest',9,'{}')")
    c.execute("INSERT INTO history(id,entity,entity_id,field,at,note) VALUES (14,'sources',1,'state',1,'Invented earlier change')")
    c.execute("INSERT INTO imports(id,name,at) VALUES (15,'Invented import',1)")
    c.execute("INSERT INTO watches(id,question) VALUES (16,'Invented watch question')")
uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server_data(tmp_path_factory):
    return tmp_path_factory.mktemp("darwin-browser")


@pytest.fixture(scope="module")
def server(server_data):
    port = _free_port()
    data = server_data
    env = {**os.environ, "HOARD_EVENTS": "0", "HOARD_HUB_URL": "http://127.0.0.1:9", "HOARD_FAUSTUS_URL": "http://127.0.0.1:9",
           "DARWIN_HUB_URL": "http://127.0.0.1:9"}
    python = os.environ.get("DARWIN_TEST_SERVER_PYTHON") or sys.executable
    base = f"http://127.0.0.1:{port}"
    logfile = data / "server.log"
    with logfile.open("w+", encoding="utf-8") as log:
        proc = subprocess.Popen([python, "-c", SEED, str(data), str(port)], cwd=str(ROOT), env=env,
                                stdout=log, stderr=log)
        try:
            for _ in range(150):
                try:
                    with urllib.request.urlopen(base + "/api/health", timeout=1) as response:
                        assert response.status == 200
                    break
                except OSError:
                    if proc.poll() is not None:
                        pytest.fail(f"The isolated Darwin server exited. See {logfile}")
                    time.sleep(0.2)
            else:
                pytest.fail(f"The isolated Darwin server did not start. See {logfile}")
            yield base
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        launched = None
        for kwargs in ({}, {"channel": "chrome"}):
            try:
                launched = p.chromium.launch(headless=True, **kwargs)
                break
            except Exception:  # noqa: BLE001 - this browser is not installed; try the next one
                continue
        if launched is None:
            pytest.skip("no Chromium or Chrome for Playwright")
        yield launched
        launched.close()


def go(page, view):
    """To a section the way a person does: the side list, which on a phone is behind «More»."""
    if not page.locator(f".tab[data-view={view}]").is_visible():
        page.locator("#dock-more").click()
    page.locator(f".tab[data-view={view}]").click()


def test_first_visit_in_a_clean_profile_loads_once_with_service_workers_allowed(server, browser):
    context = browser.new_context(service_workers="allow")
    try:
        page = context.new_page()
        documents = []
        page.on("request", lambda r: documents.append(r.url) if r.resource_type == "document" else None)
        page.goto(server + "/", wait_until="load")
        page.wait_for_selector(".tab.active", timeout=20000)
        page.wait_for_timeout(4000)
        assert len(documents) == 1, documents
        assert page.evaluate("document.querySelector('.tab.active')?.dataset.view") == "decide"
        # if a service worker ever takes the page, it must not make it load again
        page.reload(wait_until="load")
        page.wait_for_timeout(2000)
        assert len(documents) == 2, documents
    finally:
        context.close()


def test_a_390_px_phone_fits_every_section_and_reaches_them_from_the_foot(server, browser):
    with browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        page.goto(server + "/", wait_until="load")
        sync_api.expect(page.locator("#dock")).to_be_visible()
        sync_api.expect(page.locator("#tabs")).to_be_hidden()
        for view in ("history", "proposals", "inbox", "changes", "tree", "gaps", "suits", "research", "overview", "decide"):
            go(page, view)
            sync_api.expect(page.locator(f"#view-{view}")).to_be_visible()
            sync_api.expect(page.locator("#tabs")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth") <= 390, view


def test_a_family_uri_in_the_detail_becomes_a_link(server, browser):
    context = browser.new_context(viewport={"width": 1280, "height": 860})
    try:
        page = context.new_page()
        page.goto(server + "/?open=1#history", wait_until="load")
        link = page.wait_for_selector("#detail .hoard-uri", timeout=10000)
        assert link.get_attribute("data-hoard-uri") == "hoard://kafka/document/41"
        assert "kafka" in (link.text_content() or "").lower()
    finally:
        context.close()


@pytest.mark.parametrize(("path", "target", "content"), [
    ("?open=1#history", "#detail", "Invented tide tool"),
    ("?item=idea:1#history", "#idea-1", "Invented wave plan"),
    ("?item=capture:1#history", "#capture-1", "Invented capture"),
    ("?item=capture:2#history", "#family-arrival", "Unlinked synthetic capture"),
    ("?item=proposal:1#history", "#proposal-1", "Invented proposal"),
    ("?item=delivery:1#history", "#delivery-1", "Invented delivery"),
    ("?item=gap:10#gaps", "#gap-10", "Invented gap"),
    ("?item=entity:11#tree", "#node-detail", "Invented node"),
    ("?item=suit:12#suits", "#su-detail", "Invented suit"),
    ("?item=suit-evaluation:13#suits", "#suit-evaluation", "invented-earlier"),
    ("?item=watch:16#research", "#watch-16", "Invented watch question"),
    ("?item=history:14#changes", "#family-arrival", "Invented earlier change"),
    ("?item=import:15#overview", "#family-arrival", "Invented import"),
])
def test_each_address_marks_its_record(server, browser, path, target, content):
    with browser.new_context(locale="es-ES", reduced_motion="reduce") as context:
        page = context.new_page()
        page.goto(f"{server}/{path}")
        arrived = page.locator(f"{target}[data-hoard-arrived]")
        sync_api.expect(arrived).to_contain_text(content, timeout=10000)
        sync_api.expect(arrived).to_be_focused()
        sync_api.expect(page.locator("#family-announcement")).to_contain_text("Abierto desde la familia:")


@pytest.mark.parametrize(("width", "locale"), [(1440, "es-ES"), (390, "en-GB")])
def test_related_states_links_and_keyboard(server, browser, width, locale):
    is_english = locale.startswith("en")
    states = ["slow", "stopped", "error", "ready"]
    queries = []
    opens = []
    with browser.new_context(viewport={"width": width, "height": 900}, locale=locale, reduced_motion="reduce") as context:
        page = context.new_page()
        issues = []
        page.on("pageerror", lambda error: issues.append(str(error)))
        page.on("console", lambda message: issues.append((message.text, message.location.get("url"))) if message.type == "error" else None)

        def ask(route):
            queries.append(route.request.url)
            state = states.pop(0)
            if state in ("stopped", "error"):
                route.fulfill(json={"ok": False, "reason": "memory_unavailable" if state == "stopped" else "memory_error"})
            elif state == "ready":
                route.fulfill(json={"ok": True, "items": [{"uri": "hoard://fixture/document/7", "app": "fixture",
                                                          "title": "Synthetic related item", "kind": "document"}], "apps": []})
            else:
                route.fulfill(json={"ok": True, "items": []})

        def open_item(route):
            if route.request.method == "POST":
                opens.append(route.request.post_data_json)
                route.fulfill(json={"ok": True, "opened": True})
            else:
                route.fulfill(json={"ok": True, "url": server + "/?open=1#history", "exact": True,
                                    "app": "fixture", "app_name": "Fixture", "action": "open"})

        page.add_init_script("""(() => {
          const fetch = window.fetch.bind(window);
          let delayed = false;
          window.fetch = async (input, ...options) => {
            const response = await fetch(input, ...options);
            if (!delayed && String(input).includes('/api/family/related?')) {
              delayed = true;
              await new Promise(resolve => setTimeout(resolve, 3000));
            }
            return response;
          };
        })();""")
        page.route("**/api/family/related?*", ask)
        page.route("**/api/family/open**", open_item)
        page.goto(server + "/?open=1#history")
        detail = page.locator("#detail")
        sync_api.expect(detail).to_be_focused()
        sync_api.expect(page.locator("#detail-summary")).to_contain_text("<b>Literal text</b>")
        assert page.locator("#detail-summary b").count() == 0
        sync_api.expect(page.locator("#detail-summary .hoard-uri")).to_be_visible()
        assert page.locator("html").get_attribute("lang") == ("en" if is_english else "es")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement?.closest('#detail') !== null")
        panel = page.locator("darwin-related")
        assert panel.get_attribute("text-from") is None
        panel.scroll_into_view_if_needed()
        sync_api.expect(panel.get_by_role("status").filter(has_text="Still looking…" if is_english else "Sigue buscando…")).to_be_visible()
        sync_api.expect(panel.get_by_text("Nothing related in other apps" if is_english else "Nada relacionado en otras aplicaciones")).to_be_visible()
        panel.evaluate("(element) => element.refresh()")
        sync_api.expect(panel.get_by_text("The central memory is not running." if is_english else "La memoria central no está en marcha.")).to_be_visible()
        retry = panel.get_by_role("button", name="Retry" if is_english else "Reintentar")
        retry.focus()
        page.keyboard.press("Enter")
        sync_api.expect(panel.get_by_text("The central memory could not answer." if is_english else "La memoria central no ha podido contestar.")).to_be_visible()
        retry.click()
        result = panel.get_by_role("link", name="Synthetic related item", exact=False)
        sync_api.expect(result).to_be_visible()
        jump = detail.get_by_role("button", name="Related (1)" if is_english else "Relacionado (1)")
        jump.click()
        sync_api.expect(panel.locator(".head")).to_be_focused()
        result.focus()
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('darwin-related').shadowRoot.querySelector('a').getAttribute('aria-busy') !== 'true'")
        assert [(o["uri"], o["start"]) for o in opens] == [("hoard://fixture/document/7", False)]
        assert opens[0]["origin"]["uri"] == "hoard://darwin/source/1"      # so that going back comes to this record
        assert len(queries) == 4 and all("text=" not in url and "scope=" not in url for url in queries)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert detail.evaluate("(e) => e.scrollWidth <= e.clientWidth")
        assert not issues
        if directory := os.environ.get("DARWIN_TEST_ARTIFACTS"):
            page.screenshot(path=str(Path(directory) / f"related-{width}.png"), full_page=True)


def test_missing_private_and_unsafe_addresses(server, browser):
    with browser.new_context(locale="en-GB", viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        queries = []
        page.on("request", lambda request: queries.append(request.url) if "/api/family/related?" in request.url else None)
        page.goto(server + "/?open=999#history")
        notice = page.locator("#family-arrival")
        sync_api.expect(notice).to_contain_text("This item is no longer available.")
        sync_api.expect(notice).to_be_focused()
        notice.get_by_role("button", name="Open the list").press("Enter")
        sync_api.expect(notice).to_be_hidden()
        sync_api.expect(page.locator("#dock [data-go=history]")).to_be_focused()
        page.goto(server + "/?open=2#history")
        panel = page.locator("darwin-related")
        panel.scroll_into_view_if_needed()
        sync_api.expect(panel.get_by_text("Private item: the memory is not asked.")).to_be_visible()
        assert queries == []
        page.goto(server + "/?open=3#history")
        sync_api.expect(page.locator("#detail")).to_contain_text("javascript:void(0)")
        assert page.locator("#detail a[href^='javascript:']").count() == 0


def test_sdk_mcp_reads_the_same_records_as_the_address_views(server, server_data):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def verify():
        env = {"DARWIN_URL": server, "DARWIN_DATA_DIR": str(server_data / "data"), "HOARD_EVENTS": "0"}
        params = StdioServerParameters(command=sys.executable, args=["mcp_server.py"], cwd=str(ROOT), env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                discovered = await session.list_tools()
                assert {"darwin_source", "darwin_tree", "darwin_suit_get"} <= {tool.name for tool in discovered.tools}
                for name, args, expected in [
                    ("darwin_source", {"id": 1}, "Invented wave plan"),
                    ("darwin_tree", {"root": "invented/node"}, "Invented node"),
                    ("darwin_suit_get", {"slug": "demo"}, "Invented suit"),
                ]:
                    result = await session.call_tool(name, args)
                    assert not result.isError and expected in json.dumps(result.model_dump())

    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(asyncio.run, verify()).result(timeout=30)


def test_in_english_the_screens_leave_no_spanish_of_their_own(server, browser):
    """What the app writes is in the chosen language; what people wrote is left alone (the invented data is in English)."""
    with browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-GB") as context:
        page = context.new_page()
        for view in ("decide", "proposals", "inbox", "changes", "tree", "gaps", "suits", "research", "overview"):
            page.goto(f"{server}/?at={view}#{view}")
            sync_api.expect(page.locator(f"#view-{view}")).to_be_visible()
            page.wait_for_timeout(700)
            text = page.locator(f"#view-{view}").inner_text()
            left = [line for line in text.splitlines() if set(line) & set("áéíóúñ¿¡") and "Español" not in line and "Ágora" not in line]
            assert left == [], view
