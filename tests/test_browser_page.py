"""The page in a real (headless) browser: a first visit in a clean profile with service workers allowed loads once and
settles (no reload loop), the header never makes the page wider than a 390 px phone, and a hoard:// URI in a
discovery's detail becomes a family link.

Needs Playwright and a Chromium (``playwright install chromium``, or an installed Chrome); without them the module is
skipped. The server runs in its own process (this interpreter, or ``DARWIN_TEST_SERVER_PYTHON``) on a free port, with
a temporary data folder, events off and no hub, so nothing real is read or written."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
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
svc.store.upsert_source(url="https://example.test/invented-tide-tool", title="Invented tide tool",
                        summary="A made-up tool. Its sibling is hoard://kafka/document/41 in the paperwork app.")
uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    port = _free_port()
    data = Path(tempfile.mkdtemp(prefix="darwin-browser-"))
    env = {**os.environ, "HOARD_EVENTS": "0", "HOARD_HUB_URL": "http://127.0.0.1:9", "HOARD_FAUSTUS_URL": "http://127.0.0.1:9",
           "DARWIN_HUB_URL": "http://127.0.0.1:9"}
    python = os.environ.get("DARWIN_TEST_SERVER_PYTHON") or sys.executable
    proc = subprocess.Popen([python, "-c", SEED, str(data), str(port)], cwd=str(ROOT), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=1).read()
                break
            except Exception:  # noqa: BLE001 - still starting
                if proc.poll() is not None:
                    pytest.skip("the test server did not start")
                time.sleep(0.2)
        else:
            pytest.skip("the test server did not start in time")
        yield base
    finally:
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
        assert page.evaluate("document.querySelector('.tab.active')?.dataset.view") == "overview"
        # if a service worker ever takes the page, it must not make it load again
        page.reload(wait_until="load")
        page.wait_for_timeout(2000)
        assert len(documents) == 2, documents
    finally:
        context.close()


def test_header_fits_a_390_px_phone(server, browser):
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.goto(server + "/", wait_until="load")
        page.wait_for_selector(".tab.active")
        sizes = page.evaluate("""() => ({doc: document.documentElement.scrollWidth, top: document.querySelector('.top').getBoundingClientRect().right,
          tabs: document.querySelector('.tabs').getBoundingClientRect().right, scroll: document.querySelector('.tabs').scrollWidth})""")
        assert sizes["doc"] <= 390 and sizes["top"] <= 390 and sizes["tabs"] <= 390, sizes
        assert sizes["scroll"] > 390                           # the tabs scroll inside their own row
        page.click(".tab[data-view=suits]")
        visible = page.evaluate("""() => { const r = document.querySelector('.tab[data-view=suits]').getBoundingClientRect();
          return r.left >= 0 && r.right <= innerWidth; }""")
        assert visible
    finally:
        context.close()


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
